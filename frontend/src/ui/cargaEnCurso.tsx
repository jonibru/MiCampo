import { createContext, useContext, useEffect, useRef, type ReactNode } from "react";

/**
 * Qué formularios tienen algo escrito sin guardar. "Cargar datos" y la guardia de salida (`GuardiaSalida` en App.tsx)
 * lo consultan para no descartar una carga a medias sin preguntar (RF-43; critique del 14/12/2026, F1).
 */
export type TipoCarga = "labor" | "lluvia" | "gasoil" | "compra" | "cosecha" | "grano" | "silobolsa" | "uso" | "orden" | "valores" | "calculadora";

/** Cómo se nombra lo que se perdería: "¿Descartar {nombre} sin guardar?". */
export const NOMBRE_CARGA: Record<TipoCarga, string> = {
  labor: "una labor",
  lluvia: "una lluvia",
  gasoil: "una carga de gasoil",
  compra: "una compra",
  uso: "un uso de insumo",
  silobolsa: "una silobolsa",
  cosecha: "una cosecha",
  grano: "una salida de grano",
  orden: "una orden",
  valores: "los cambios de los valores",
  calculadora: "los cambios de la cuenta",
};

interface Estado {
  sucias: Map<TipoCarga, boolean>;
  oyentes: Set<() => void>;
  /** Llama a `ir` cuando el historial está limpio. Lo pone la guardia de salida; sin ella, se va directo. */
  salir: (ir: () => void) => void;
}

const Contexto = createContext<Estado | null>(null);

export function ProveedorCargaEnCurso({ children }: { children: ReactNode }) {
  const estado = useRef<Estado>({ sucias: new Map(), oyentes: new Set(), salir: (ir) => ir() });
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

/**
 * Para un formulario que al guardar pasa solo a otra pantalla. La guardia deja una entrada de más en el historial mientras
 * hay algo escrito, y sacarla es un "atrás" que llega un rato después: si se navega antes, ese "atrás" deshace la salida.
 */
export function useSalirAlGuardar(): (ir: () => void) => void {
  const estado = useContext(Contexto);
  return (ir) => (estado ? estado.salir(ir) : ir());
}

/** Lo usa solo la guardia de salida, para decir cómo se sale. */
export function usePonerSalida(salir: (ir: () => void) => void) {
  const estado = useContext(Contexto);
  const ultimo = useRef(salir);
  ultimo.current = salir;
  useEffect(() => {
    if (!estado) return;
    estado.salir = (ir) => ultimo.current(ir);
    return () => { estado.salir = (ir) => ir(); };
  }, [estado]);
}
