import { createContext, Fragment, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { QueryClientProvider, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { Autenticacion } from "./auth/autenticacion";
import { crearCliente, ErrorApi, type Cliente } from "./api/cliente";
import { FRESCURA } from "./api/consultas";
import { accesoCortado, borrarGuardado, cortarAcceso, devolverAcceso, guardar, restaurar } from "./api/guardado";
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
  const haySesion = usuario === undefined ? null : usuario !== null;

  useEffect(() => {
    let vigente = true;
    const cambiar = (u: string | null) => {
      // Si cambia la persona (salió, o en otra pestaña entró otra cuenta), se borra todo lo guardado: nadie ve datos
      // de la sesión anterior (RB-18, RNF-16).
      if (anterior.current !== undefined && anterior.current !== u) consultas.clear();
      // Lo guardado en el celular: el de esta persona vuelve a la caché antes de mostrar nada; sin sesión, se borra.
      if (anterior.current !== u) {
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
      if (evento.type !== "updated") return;
      const { query, action } = evento;
      const esYo = query.queryKey[0] === "yo";
      if (esYo) {
        // La baja la confirma /api/yo. Si la avisó otro pedido y /api/yo no puede contestar (sin señal), vale igual.
        const baja = action.type === "error" && action.error instanceof ErrorApi && action.error.codigo === "sin_acceso";
        if (baja) cortarAcceso(usuario);
        const sinRespuesta = action.type === "error" || action.type === "failed" || query.state.fetchStatus === "paused";
        if (baja || (sinRespuesta && accesoCortado(usuario))) return olvidar(consultas);
      }
      if (action.type !== "success") return;
      // Si /api/yo dice otro establecimiento u otro permiso que lo guardado (se cambió desde otro aparato), lo demás
      // era de antes: se descarta y se pide de nuevo (RB-18, RNF-16).
      if (esYo) {
        devolverAcceso(usuario);
        const nueva = cuentaDe(query.state.data as Yo | undefined);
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
    const api = crearCliente({
      baseUrl,
      obtenerToken: () => auth.token(),
      renovar: () => auth.renovar(),
      alPerderSesion: () => void salir(),
      // Lo guardado se borra ya. Se vuelve a pedir /api/yo: responde sin_acceso y la pantalla entera pasa al aviso de
      // acceso cortado, y ahí se olvida también lo que está en memoria.
      alPerderAcceso: () => {
        if (anterior.current) cortarAcceso(anterior.current);
        void consultas.invalidateQueries({ queryKey: ["yo"] });
      },
    });
    return { auth, api, haySesion, salir };
  }, [auth, consultas, baseUrl, haySesion]);

  return (
    <QueryClientProvider client={consultas}>
      <Contexto.Provider value={valor}>
        {/* La clave por persona rearma toda la pantalla al cambiar de cuenta: no queda ni lo escrito en un formulario. */}
        <Fragment key={usuario ?? "sin-sesion"}>{children}</Fragment>
      </Contexto.Provider>
    </QueryClientProvider>
  );
}

/**
 * Saca de la memoria todo lo que se había visto. La consulta de /api/yo queda, sin sus datos, para que la pantalla
 * muestre su error en vez de entrar con lo de antes (RB-18, RNF-16).
 */
function olvidar(consultas: QueryClient): void {
  consultas.removeQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
  const yo = consultas.getQueryCache().find({ queryKey: ["yo"] });
  if (yo?.state.data !== undefined) {
    yo.setState({ data: undefined, dataUpdatedAt: 0, status: yo.state.status === "error" ? "error" : "pending" });
  }
}

/** El establecimiento y lo que puede ver la persona: si cambia, lo guardado de antes no sirve. */
function cuentaDe(yo: Yo | undefined): string | undefined {
  return yo && `${yo.establecimiento.id}|${yo.visibilidad}`;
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

/** Qué importes puede ver la persona (RB-18, HU-08). Para usar en cualquier pantalla con plata. */
export function puedeVerCostos(yo: Yo): boolean {
  return yo.visibilidad === "costos" || yo.visibilidad === "todo";
}

export function puedeVerTodo(yo: Yo): boolean {
  return yo.visibilidad === "todo";
}
