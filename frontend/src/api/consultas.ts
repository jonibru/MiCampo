import { QueryClient } from "@tanstack/react-query";
import { ErrorApi } from "./cliente";

/**
 * Cuánto se considera fresco cada dato antes de volver a pedirlo. Pasado ese tiempo, lo guardado se muestra al
 * instante y se pide lo nuevo atrás. La caché también se guarda en el celular para la próxima apertura
 * (api/guardado.ts) y se borra al cerrar sesión.
 */
export const FRESCURA = {
  /** Tipos de labor, cultivos, catálogo: casi nunca cambian. */
  catalogo: 30 * 60_000,
  /** Campos, lotes, productos, valores de referencia, sesión. */
  configuracion: 5 * 60_000,
  /** Cargas, stock, lluvias, historial: cambian todo el tiempo, también por el bot. */
  cargas: 30_000,
} as const;

export function crearClienteConsultas(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: FRESCURA.cargas,
        // Lo que se vio queda en memoria todo el día, para guardarlo en el celular aunque no esté en pantalla.
        gcTime: 24 * 60 * 60_000,
        // Una carga hecha por el bot no avisa al panel: al volver a la pestaña se pide lo que esté vencido.
        refetchOnWindowFocus: true,
        refetchOnReconnect: true,
        // Solo se reintentan lecturas que fallaron por señal, por el servidor o por pedir de más; otro 4xx no cambia
        // reintentando.
        retry: (intentos, error) => (esDemasiados(error) ? intentos < 3 : intentos < 2 && esTransitorio(error)),
        retryDelay: demoraDeReintento,
      },
      // Una carga nunca se reintenta sola: un reintento automático podría duplicarla (RNF-01).
      mutations: { retry: false },
    },
  });
}

/** La cuenta pasó el tope de pedidos por minuto: no se ejecutó nada y se libera solo en segundos. */
export function esDemasiados(error: unknown): boolean {
  return error instanceof ErrorApi && error.codigo === "demasiados_pedidos";
}

/**
 * Cuánto esperar antes de reintentar una lectura. Si se pidió de más, lo que dice el backend y hasta 2 segundos al
 * azar, para que las consultas de una pantalla no vuelvan todas juntas; si no, 1, 2, 4… segundos.
 */
export function demoraDeReintento(intentos: number, error: unknown): number {
  if (esDemasiados(error)) return Math.min((error as ErrorApi).esperar ?? 5000, 60_000) + Math.random() * 2000;
  return Math.min(1000 * 2 ** intentos, 30_000);
}

/** Un error que pasa solo: sin señal o el servidor caído. Un 4xx (sin permiso, no existe) no lo es. */
export function esTransitorio(error: unknown): boolean {
  return error instanceof ErrorApi && (error.codigo === "sin_conexion" || error.codigo === "servidor" || error.codigo === "no_disponible");
}

/**
 * Si la pantalla tiene que mostrar el error en vez de los datos. Con datos ya guardados y un error que pasa solo,
 * se muestran los datos: la línea de arriba (ui/DatosGuardados) dice de cuándo son.
 */
export function falloSinDatos<T extends { isError: boolean; error: unknown; data: unknown }>(
  consulta: T,
): consulta is T & { isError: true; error: NonNullable<T["error"]> } {
  return consulta.isError && !(consulta.data !== undefined && (esTransitorio(consulta.error) || esDemasiados(consulta.error)));
}

type Pedido = { isPending: boolean; isError: boolean; error: Error | null; data: unknown; refetch: () => unknown };

/** Varias consultas que hacen falta juntas, como si fueran una: falla o espera si alguna lo hace, y reintentar vuelve a pedir todas las que fallaron. */
export function juntas(...consultas: Pedido[]): Pedido {
  const { isPending, isError, error, data } = consultas.find((c) => falloSinDatos(c)) ?? consultas.find((c) => c.isPending) ?? consultas[0];
  return { isPending, isError, error, data, refetch: () => consultas.filter((c) => c.isError).forEach((c) => void c.refetch()) };
}
