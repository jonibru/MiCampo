import { dehydrate, hydrate, type DehydratedState, type QueryClient } from "@tanstack/react-query";

/**
 * Lo último que se vio, guardado en el celular (pedido del 17/12/2026). Al abrir el panel se muestra al instante y
 * se pide lo nuevo atrás; mientras tanto, o si no hay señal, una línea arriba dice de cuándo son los datos
 * (ui/DatosGuardados).
 *
 * - Se guarda por persona: al entrar otra cuenta se borra lo de las demás, y al salir se borra todo (RB-18, RNF-16).
 * - Solo lecturas. Las cargas y anulaciones van siempre al servidor, que valida todo (RNF-01).
 * - Lo de más de 7 días no se muestra: se descarta.
 */

const PREFIJO = "micampo:datos:";
/** Cambia si cambia la forma de lo guardado: lo de otra versión se descarta. */
const VERSION = 2;
export const VIGENCIA = 7 * 24 * 60 * 60_000;

interface Guardado {
  version: number;
  guardado_en: number;
  estado: DehydratedState;
}

/** Cuándo se trajo lo guardado: lo que tenga fecha anterior es de una apertura pasada. */
let restauradoEn = 0;

export function momentoRestaurado(): number {
  return restauradoEn;
}

function almacen(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null; // navegador que no deja guardar (modo privado de algunos celulares)
  }
}

const clave = (usuario: string) => `${PREFIJO}${usuario}`;

function claves(s: Storage): string[] {
  return Array.from({ length: s.length }, (_, i) => s.key(i)).filter((k): k is string => !!k && k.startsWith(PREFIJO));
}

/** Borra lo guardado de todas las personas, o de todas menos una. */
export function borrarGuardado(salvo?: string): void {
  const s = almacen();
  if (!s) return;
  for (const k of claves(s)) if (!salvo || k !== clave(salvo)) s.removeItem(k);
}

/** Trae a la caché lo que la persona vio la última vez. Lo de otras cuentas se borra. */
export function restaurar(consultas: QueryClient, usuario: string): void {
  const s = almacen();
  if (!s) return;
  borrarGuardado(usuario);
  const crudo = s.getItem(clave(usuario));
  if (!crudo) return;
  try {
    const guardado = JSON.parse(crudo) as Guardado;
    if (guardado.version !== VERSION || Date.now() - guardado.guardado_en > VIGENCIA) {
      s.removeItem(clave(usuario));
      return;
    }
    restauradoEn = Date.now();
    hydrate(consultas, guardado.estado);
  } catch {
    s.removeItem(clave(usuario)); // roto o de otra forma: se empieza de cero
  }
}

/** Guarda lo que hay en la caché con datos: solo lecturas, y nada de más de 7 días. */
export function guardar(consultas: QueryClient, usuario: string): void {
  const s = almacen();
  if (!s) return;
  const limite = Date.now() - VIGENCIA;
  const estado = dehydrate(consultas, {
    shouldDehydrateQuery: (q) => q.state.data !== undefined && q.state.dataUpdatedAt > limite,
    shouldDehydrateMutation: () => false,
  });
  // Lo que falló sin señal se guarda con sus datos, como si hubiera salido bien: el error no se puede guardar y,
  // sin él, se mostraría como un error común en vez de los datos.
  estado.queries = estado.queries.map((q) => ({
    ...q,
    state: { ...q.state, status: "success", error: null, fetchStatus: "idle", fetchFailureCount: 0, fetchFailureReason: null },
  }));
  try {
    s.setItem(clave(usuario), JSON.stringify({ version: VERSION, guardado_en: Date.now(), estado } satisfies Guardado));
  } catch {
    s.removeItem(clave(usuario)); // sin lugar en el celular: mejor nada que algo a medias
  }
}
