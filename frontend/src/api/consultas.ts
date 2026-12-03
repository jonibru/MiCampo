import { QueryClient } from "@tanstack/react-query";
import { ErrorApi } from "./cliente";

/**
 * Cuánto se considera fresco cada dato antes de volver a pedirlo. Pasado ese tiempo, lo guardado se muestra al
 * instante y se pide lo nuevo atrás. La caché vive solo en la memoria de la pestaña y se borra al cerrar sesión.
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
        // Una carga hecha por el bot no avisa al panel: al volver a la pestaña se pide lo que esté vencido.
        refetchOnWindowFocus: true,
        refetchOnReconnect: true,
        // Solo se reintentan lecturas que fallaron por señal o por el servidor; un 4xx no cambia reintentando.
        retry: (intentos, error) =>
          intentos < 2 && error instanceof ErrorApi &&
          (error.codigo === "sin_conexion" || error.codigo === "servidor" || error.codigo === "no_disponible"),
      },
      // Una carga nunca se reintenta sola: un reintento automático podría duplicarla (RNF-01).
      mutations: { retry: false },
    },
  });
}
