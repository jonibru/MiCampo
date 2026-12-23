import { createContext, useContext, useEffect, useRef, type ReactNode } from "react";

/**
 * Qué formularios tienen algo escrito sin guardar. "Cargar datos" y la guardia de salida (`GuardiaSalida` en App.tsx)
 * lo consultan para no descartar una carga a medias sin preguntar (RF-43; critique del 14/12/2026, F1).
 */
export type TipoCarga = "labor" | "lluvia" | "gasoil" | "compra" | "silobolsa" | "valores";

/** Cómo se nombra lo que se perdería: "¿Descartar {nombre} sin guardar?". */
export const NOMBRE_CARGA: Record<TipoCarga, string> = {
  labor: "una labor",
  lluvia: "una lluvia",
  gasoil: "una carga de gasoil",
  compra: "una compra",
  silobolsa: "una silobolsa",
  valores: "los cambios de los valores",
};

interface Estado {
  sucias: Map<TipoCarga, boolean>;
  oyentes: Set<() => void>;
}

const Contexto = createContext<Estado | null>(null);

export function ProveedorCargaEnCurso({ children }: { children: ReactNode }) {
  const estado = useRef<Estado>({ sucias: new Map(), oyentes: new Set() });
  return <Contexto.Provider value={estado.current}>{children}</Contexto.Provider>;
}

function avisar(estado: Estado | null) {
  estado?.oyentes.forEach((o) => o());
}

/** Lo llama cada formulario con `sucia` = tiene algo escrito. Al desmontarse, deja de contar. */
export function useMarcarCarga(tipo: TipoCarga, sucia: boolean) {
  const estado = useContext(Contexto);
  useEffect(() => {
    estado?.sucias.set(tipo, sucia);
    avisar(estado);
    return () => {
      estado?.sucias.delete(tipo);
      avisar(estado);
    };
  }, [estado, tipo, sucia]);
}

/** La carga a medias que se perdería al ir a otra (o a cualquier lado, sin `salvo`), o null. */
export function useCargaSinGuardar(): (salvo?: TipoCarga) => TipoCarga | null {
  const estado = useContext(Contexto);
  return (salvo) => {
    for (const [tipo, sucia] of estado?.sucias ?? []) if (sucia && tipo !== salvo) return tipo;
    return null;
  };
}

/** Avisa cada vez que un formulario pasa a tener algo sin guardar o deja de tenerlo. */
export function useAlCambiarCargas(alCambiar: () => void) {
  const estado = useContext(Contexto);
  const ultimo = useRef(alCambiar);
  ultimo.current = alCambiar;
  useEffect(() => {
    const oyente = () => ultimo.current();
    estado?.oyentes.add(oyente);
    return () => { estado?.oyentes.delete(oyente); };
  }, [estado]);
}
