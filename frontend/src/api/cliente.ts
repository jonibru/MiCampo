import type { CodigoError, CuerpoError } from "./tipos";

/** Un error de la API con su mensaje listo para mostrar (docs/api-panel.md, "Errores"). */
export class ErrorApi extends Error {
  constructor(
    readonly estado: number,
    readonly codigo: CodigoError,
    mensaje: string,
    readonly campo?: string,
  ) {
    super(mensaje);
    this.name = "ErrorApi";
  }
}

export interface OpcionesCliente {
  /** URL del backend; vacío = mismo origen que el panel. */
  baseUrl?: string;
  obtenerToken: () => Promise<string | null>;
  /** Se llama ante un 401: la sesión venció o no es válida. */
  alPerderSesion: () => void;
  /** Se llama ante un 403 sin_acceso: la membresía se dio de baja (el acceso se corta en el momento). */
  alPerderAcceso: () => void;
}

export type Metodo = "GET" | "POST";

export interface Cliente {
  pedir<T>(metodo: Metodo, ruta: string, cuerpo?: unknown, consulta?: Record<string, string | undefined>): Promise<T>;
}

const MENSAJE_SIN_CONEXION = "No hay conexión. Revisá la señal y probá de nuevo.";
const MENSAJE_SERVIDOR = "Algo falló del lado del sistema. Probá de nuevo en un rato.";

export function crearCliente({ baseUrl, obtenerToken, alPerderSesion, alPerderAcceso }: OpcionesCliente): Cliente {
  return {
    async pedir<T>(metodo: Metodo, ruta: string, cuerpo?: unknown, consulta?: Record<string, string | undefined>) {
      const url = new URL(ruta, baseUrl || window.location.origin);
      for (const [clave, valor] of Object.entries(consulta ?? {})) if (valor !== undefined) url.searchParams.set(clave, valor);

      const token = await obtenerToken();
      const encabezados: Record<string, string> = { Accept: "application/json" };
      if (token) encabezados.Authorization = `Bearer ${token}`;
      if (cuerpo !== undefined) encabezados["Content-Type"] = "application/json";

      let respuesta: Response;
      try {
        respuesta = await fetch(url, { method: metodo, headers: encabezados, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
      } catch {
        throw new ErrorApi(0, "sin_conexion", MENSAJE_SIN_CONEXION);
      }

      if (respuesta.ok) {
        if (respuesta.status === 204) return undefined as T;
        return (await respuesta.json()) as T;
      }

      let error: Partial<CuerpoError> = {};
      try {
        error = await respuesta.json();
      } catch {
        /* sin cuerpo: se arma un error genérico abajo */
      }
      if (respuesta.status === 401) alPerderSesion();
      // /api/yo no avisa: es justamente el pedido que muestra el acceso cortado (avisar ahí sería un ciclo sin fin).
      if (respuesta.status === 403 && error.error === "sin_acceso" && url.pathname !== "/api/yo") alPerderAcceso();
      if (respuesta.status >= 500 || !error.error) {
        throw new ErrorApi(respuesta.status, respuesta.status === 401 ? "sin_sesion" : "servidor", error.mensaje ?? MENSAJE_SERVIDOR);
      }
      throw new ErrorApi(respuesta.status, error.error, error.mensaje ?? MENSAJE_SERVIDOR, error.campo);
    },
  };
}
