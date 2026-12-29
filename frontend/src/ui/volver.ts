import { useLocation } from "react-router-dom";
import { useCompu } from "./pantalla";

// "Volver" lleva a la pantalla de donde se vino (critique del 14/12/2026, F7): el enlace que abre una pantalla guarda
// su origen en el estado del router, y el origen guarda a su vez el suyo para no perder la cadena.

export interface Origen {
  a: string;
  texto: string;
  estado?: unknown;
}

const NOMBRE_PANTALLA: Record<string, string> = {
  "/inicio": "Inicio",
  "/historial": "Historial",
  "/lotes": "Lotes",
  "/mas": "Más",
  "/campos": "Campos y lotes",
  "/productos": "Stock",
  "/valores": "Valores de referencia",
  "/lluvias": "Lluvias",
  "/gasoil": "Gasoil",
  "/compras": "Compras",
  "/gastos": "Gastos",
  "/silobolsas": "Silobolsas",
  "/granos": "Granos",
  "/ordenes": "Órdenes",
  "/aplicacion": "Calcular aplicación",
  "/analisis": "Análisis",
  "/cuanto-me-deja": "Cuentas de rendimiento",
  "/cuanto-me-deja/sembrados": "Todos los lotes",
};

/** El "volver" de esta pantalla: de donde se vino o, si se entró directo, `porDefecto`. */
export function useVolver(porDefecto: Origen): Origen {
  const { state } = useLocation();
  return (state as { de?: Origen } | null)?.de ?? porDefecto;
}

/**
 * Lo mismo para Lluvias y la calculadora: en la compu tienen su lugar en la barra de arriba y, si no se vino de otra
 * pantalla, no hay a dónde volver; en el celular se entra por Más.
 */
export function useVolverAMas(): Origen | undefined {
  const compu = useCompu();
  const { state } = useLocation();
  return (state as { de?: Origen } | null)?.de ?? (compu ? undefined : { a: "/mas", texto: "Más" });
}

/** Para el `state` de un enlace o navegación que sale de esta pantalla. Sin nombre conocido, no guarda nada. */
export function useOrigen(): (destino?: string) => { de: Origen } | unknown {
  const { pathname, search, state } = useLocation();
  return (destino) => {
    // Ir a la misma pantalla (por ejemplo, "Cargar datos" en ella) conserva el origen que ya tenía.
    if (destino === pathname) return state;
    // El detalle de un lote (/lotes/:id) se nombra como "Lote": desde ahí se abre una labor y se vuelve. Desde la cuenta de un
    // lote se va a cargar lo que le falta.
    const texto = NOMBRE_PANTALLA[pathname] ?? (pathname.startsWith("/lotes/") ? "Lote" : pathname.startsWith("/cuanto-me-deja/") ? "Cuentas de rendimiento" : undefined);
    // Con la búsqueda: al volver, la lista sigue filtrada (por ejemplo, el Historial).
    return texto ? { de: { a: pathname + search, texto, estado: state } } : undefined;
  };
}
