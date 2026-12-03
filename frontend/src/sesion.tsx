import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { QueryClientProvider, useQuery, type QueryClient } from "@tanstack/react-query";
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
  const [haySesion, setHaySesion] = useState<boolean | null>(null);

  useEffect(() => {
    let vigente = true;
    auth.token().then((t) => vigente && setHaySesion(t !== null));
    const dejar = auth.escuchar((hay) => {
      // Al salir se borra todo lo guardado: quien entre después no ve datos de la sesión anterior (RB-18).
      if (!hay) consultas.clear();
      setHaySesion(hay);
    });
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
      alPerderSesion: () => void salir(),
      // Se descarta todo lo guardado y se vuelve a pedir /api/yo, que responde sin_acceso y muestra ese aviso.
      alPerderAcceso: () => {
        consultas.removeQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
        void consultas.invalidateQueries({ queryKey: ["yo"] });
      },
    });
    return { auth, api, haySesion, salir };
  }, [auth, consultas, baseUrl, haySesion]);

  return (
    <QueryClientProvider client={consultas}>
      <Contexto.Provider value={valor}>{children}</Contexto.Provider>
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

/** Qué importes puede ver la persona (RB-18, HU-08). Para usar en cualquier pantalla con plata. */
export function puedeVerCostos(yo: Yo): boolean {
  return yo.visibilidad === "costos" || yo.visibilidad === "todo";
}

export function puedeVerTodo(yo: Yo): boolean {
  return yo.visibilidad === "todo";
}
