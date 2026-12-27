import { createContext, Fragment, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { QueryClientProvider, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { Autenticacion } from "./auth/autenticacion";
import { crearCliente, type Cliente } from "./api/cliente";
import { FRESCURA } from "./api/consultas";
import { borrarGuardado, guardar, restaurar } from "./api/guardado";
import type { Yo } from "./api/tipos";

interface ContextoSesion {
  auth: Autenticacion;
  api: Cliente;
  /** null mientras se averigua si hay sesión guardada. */
  haySesion: boolean | null;
  salir: () => Promise<void>;
}

const Contexto = createContext<ContextoSesion | null>(null);

export function useSesion(): ContextoSesion {
  const c = useContext(Contexto);
  if (!c) throw new Error("useSesion fuera de <ProveedorSesion>");
  return c;
}

export function useApi(): Cliente {
  return useSesion().api;
}

interface Props {
  auth: Autenticacion;
  consultas: QueryClient;
  baseUrl?: string;
  children: ReactNode;
}

export function ProveedorSesion({ auth, consultas, baseUrl, children }: Props) {
  // Quién tiene la sesión: undefined mientras se averigua, null sin sesión.
  const [usuario, setUsuario] = useState<string | null | undefined>(undefined);
  const anterior = useRef<string | null | undefined>(undefined);
  // Cuántas veces cambió quién está en esta pestaña: separa salir y volver a entrar con la misma cuenta.
  const cambios = useRef(0);
  const haySesion = usuario === undefined ? null : usuario !== null;

  useEffect(() => {
    let vigente = true;
    const cambiar = (u: string | null) => {
      // Si cambia la persona (salió, o en otra pestaña entró otra cuenta), se borra todo lo guardado: nadie ve datos
      // de la sesión anterior (RB-18, RNF-16).
      if (anterior.current !== undefined && anterior.current !== u) consultas.clear();
      // Lo guardado en el celular: el de esta persona vuelve a la caché antes de mostrar nada; sin sesión, se borra.
      if (anterior.current !== u) {
        cambios.current++;
        if (u) restaurar(consultas, u);
        else borrarGuardado();
      }
      anterior.current = u;
      setUsuario(u);
    };
    auth.usuario().then((u) => vigente && anterior.current === undefined && cambiar(u));
    const dejar = auth.escuchar((u) => vigente && cambiar(u));
    return () => {
      vigente = false;
      dejar();
    };
  }, [auth, consultas]);

  // Lo que llega se guarda en el celular, un momento después (varias respuestas juntas se guardan una vez) y
  // enseguida si la app pasa a segundo plano, que es cuando el celular puede cerrarla.
  useEffect(() => {
    if (!usuario) return;
    let espera: ReturnType<typeof setTimeout> | undefined;
    const ahora = () => {
      clearTimeout(espera);
      espera = undefined;
      guardar(consultas, usuario);
    };
    const programar = () => {
      if (espera === undefined) espera = setTimeout(ahora, 1000);
    };
    let cuenta = cuentaDe(consultas.getQueryData<Yo>(["yo"]));
    const dejar = consultas.getQueryCache().subscribe((evento) => {
      if (evento.type === "removed") return programar();
      if (evento.type !== "updated" || evento.action.type !== "success") return;
      // Si /api/yo dice otro establecimiento u otro permiso que lo guardado (se cambió desde otro aparato), lo demás
      // era de antes: se descarta y se pide de nuevo (RB-18, RNF-16).
      if (evento.query.queryKey[0] === "yo") {
        const nueva = cuentaDe(evento.query.state.data as Yo | undefined);
        if (cuenta !== undefined && nueva !== cuenta) void consultas.resetQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
        cuenta = nueva;
      }
      programar();
    });
    const alOcultar = () => document.visibilityState === "hidden" && espera !== undefined && ahora();
    document.addEventListener("visibilitychange", alOcultar);
    return () => {
      dejar();
      document.removeEventListener("visibilitychange", alOcultar);
      clearTimeout(espera);
    };
  }, [consultas, usuario]);

  const valor = useMemo<ContextoSesion>(() => {
    const salir = async () => {
      borrarGuardado();
      consultas.clear();
      await auth.salir();
    };
    // El cliente es de quien tiene la sesión ahora, y cada pedido, del ingreso que hay al hacerlo.
    const api = crearCliente({
      baseUrl,
      obtenerToken: () => auth.token(),
      renovar: () => auth.renovar(),
      originar: () => {
        const cambiosAlOriginar = cambios.current;
        // Sin nada guardado (o si el navegador no deja guardar) el ingreso lo dice la primera credencial.
        let ingreso = auth.sesionAhora()?.ingreso;
        return (credencial) => {
          if (cambios.current !== cambiosAlOriginar) return false;
          ingreso ??= credencial?.ingreso;
          // Se mira también lo guardado: el aviso de lo que hizo otra pestaña puede no haber llegado.
          return [credencial, auth.sesionAhora()].every((s) => !s || (s.usuario === usuario && s.ingreso === ingreso));
        };
      },
      alPerderSesion: () => void salir(),
      // Se vuelve a pedir /api/yo: responde sin_acceso y la pantalla entera pasa al aviso de acceso cortado.
      alPerderAcceso: () => void consultas.invalidateQueries({ queryKey: ["yo"] }),
    });
    return { auth, api, haySesion, salir };
  }, [auth, consultas, baseUrl, haySesion, usuario]);

  return (
    <QueryClientProvider client={consultas}>
      <Contexto.Provider value={valor}>
        {/* La clave por persona rearma toda la pantalla al cambiar de cuenta: no queda ni lo escrito en un formulario. */}
        <Fragment key={usuario ?? "sin-sesion"}>{children}</Fragment>
      </Contexto.Provider>
    </QueryClientProvider>
  );
}

/** El establecimiento y lo que puede ver la persona: si cambia, lo guardado de antes no sirve. */
function cuentaDe(yo: Yo | undefined): string | undefined {
  return yo && `${yo.establecimiento.id}|${yo.visibilidad}|${!!yo.muestra_iva}`;
}

/**
 * Quién soy: usuario, establecimiento, rol y qué puedo ver (GET /api/yo). Con `cada`, se vuelve a pedir cada tantos ms
 * mientras la pantalla está a la vista (solo para esperar que el bot active el WhatsApp).
 */
export function useYo(cada?: number) {
  const { api, haySesion } = useSesion();
  return useQuery({
    queryKey: ["yo"],
    queryFn: () => api.pedir<Yo>("GET", "/api/yo"),
    enabled: haySesion === true,
    staleTime: FRESCURA.configuracion,
    refetchInterval: cada ?? false,
  });
}

/**
 * Pasa a otro establecimiento propio (RF-28; POST /api/yo/establecimiento). Lo de antes se descarta: nada del
 * establecimiento anterior queda a la vista (RNF-16) y lo que está en pantalla se vuelve a pedir.
 */
export function useCambiarEstablecimiento() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.pedir<Yo>("POST", "/api/yo/establecimiento", { establecimiento_id: id }),
    onSuccess: async (yo) => {
      consultas.setQueryData(["yo"], yo);
      await consultas.resetQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
    },
  });
}

/**
 * Prende o apaga el IVA de insumos y gasoil para todo el establecimiento, en el panel y en el bot (solo el dueño). Al
 * cambiar /api/yo se vuelve a pedir todo lo demás (cuentaDe): ninguna pantalla queda con el IVA de antes.
 */
export function useMostrarIva() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (muestra: boolean) => api.pedir<{ muestra_iva: boolean }>("PUT", "/api/configuracion/iva", { muestra_iva: muestra }),
    onSuccess: ({ muestra_iva }) => { consultas.setQueryData<Yo>(["yo"], (yo) => yo && { ...yo, muestra_iva }); },
  });
}

/** Qué importes puede ver la persona (RB-18, HU-08). Para usar en cualquier pantalla con plata. */
export function puedeVerCostos(yo: Yo): boolean {
  return yo.visibilidad === "costos" || yo.visibilidad === "todo";
}

export function puedeVerTodo(yo: Yo): boolean {
  return yo.visibilidad === "todo";
}
