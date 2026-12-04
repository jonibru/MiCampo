import { createContext, useContext, useEffect, useRef, type ReactNode } from "react";

/**
 * Qué formularios de carga tienen algo escrito sin guardar. "Cargar datos" lo consulta para no descartar una carga a
 * medias sin preguntar (RF-43).
 */
export type TipoCarga = "labor" | "lluvia";

const Contexto = createContext<Map<TipoCarga, boolean> | null>(null);

export function ProveedorCargaEnCurso({ children }: { children: ReactNode }) {
  const sucias = useRef(new Map<TipoCarga, boolean>());
  return <Contexto.Provider value={sucias.current}>{children}</Contexto.Provider>;
}

/** Lo llama cada formulario de carga con `sucia` = tiene algo escrito. Al desmontarse, deja de contar. */
export function useMarcarCarga(tipo: TipoCarga, sucia: boolean) {
  const sucias = useContext(Contexto);
  useEffect(() => {
    sucias?.set(tipo, sucia);
    return () => { sucias?.delete(tipo); };
  }, [sucias, tipo, sucia]);
}

/** La carga a medias que se perdería al ir a otra, o null. */
export function useCargaSinGuardar(): (salvo: TipoCarga) => TipoCarga | null {
  const sucias = useContext(Contexto);
  return (salvo) => {
    for (const [tipo, sucia] of sucias ?? []) if (sucia && tipo !== salvo) return tipo;
    return null;
  };
}
