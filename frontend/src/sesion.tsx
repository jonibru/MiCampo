import { createContext, Fragment, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { QueryClientProvider, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import type { Autenticacion } from "./auth/autenticacion";
import { crearCliente, type Cliente } from "./api/cliente";
import { FRESCURA } from "./api/consultas";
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

  const valor = useMemo<ContextoSesion>(() => {
    const salir = async () => {
      consultas.clear();
      await auth.salir();
    };
    const api = crearCliente({
      baseUrl,
      obtenerToken: () => auth.token(),
      renovar: () => auth.renovar(),
      alPerderSesion: () => void salir(),
      // Se vuelve a pedir /api/yo: responde sin_acceso y la pantalla entera pasa al aviso de acceso cortado.
      alPerderAcceso: () => void consultas.invalidateQueries({ queryKey: ["yo"] }),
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

/** Quién soy: usuario, establecimiento, rol y qué puedo ver (GET /api/yo). */
export function useYo() {
  const { api, haySesion } = useSesion();
  return useQuery({
    queryKey: ["yo"],
    queryFn: () => api.pedir<Yo>("GET", "/api/yo"),
    enabled: haySesion === true,
    staleTime: FRESCURA.configuracion,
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
