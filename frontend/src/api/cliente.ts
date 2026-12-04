import type { CodigoError, CuerpoError } from "./tipos";

/** Un error de la API con su mensaje listo para mostrar (docs/api-panel.md, "Errores"). */
export class ErrorApi extends Error {
  constructor(
    readonly estado: number,
    readonly codigo: CodigoError,
    mensaje: string,
    readonly campo?: string,
    /** Caso concreto que el panel puede resolver (`codigo` del cuerpo de error): "otro_ciclo_abierto", "en_uso"… */
    readonly caso?: string,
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

export type Metodo = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface OpcionesPedido {
  /**
   * Clave contra duplicados de una carga (docs/api-panel.md, "Cargas sin duplicados"). La misma carga reintentada
   * lleva la misma clave, y el backend no la carga dos veces.
   */
  clave?: string;
}

export interface Cliente {
  pedir<T>(metodo: Metodo, ruta: string, cuerpo?: unknown, consulta?: Record<string, string | undefined>, opciones?: OpcionesPedido): Promise<T>;
}

/** Una clave nueva para una carga. */
export function nuevaClave(): string {
  // randomUUID solo existe con https o en localhost; por http en la red local (celular, desarrollo) se arma a mano.
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

const MENSAJE_SIN_CONEXION = "No hay conexión. Revisá la señal y probá de nuevo.";
const MENSAJE_SERVIDOR = "Algo falló del lado del sistema. Probá de nuevo en un rato.";
const MENSAJE_SESION = "Tu sesión venció. Volvé a entrar.";
/**
 * Al guardar, un corte o una respuesta ilegible no dicen si el backend llegó a guardar: no se puede asegurar que no
 * quedó cargada. Se avisa para que la persona mire la lista antes de repetir (RNF-01).
 */
const MENSAJE_INCIERTO = "No sabemos si se guardó: se cortó la conexión. Fijate en la lista antes de volver a cargarla.";

export function crearCliente({ baseUrl, obtenerToken, alPerderSesion, alPerderAcceso }: OpcionesCliente): Cliente {
  return {
    async pedir<T>(metodo: Metodo, ruta: string, cuerpo?: unknown, consulta?: Record<string, string | undefined>, opciones?: OpcionesPedido) {
      const url = new URL(ruta, baseUrl || window.location.origin);
      for (const [clave, valor] of Object.entries(consulta ?? {})) if (valor !== undefined) url.searchParams.set(clave, valor);

      const token = await obtenerToken();
      const encabezados: Record<string, string> = { Accept: "application/json" };
      if (token) encabezados.Authorization = `Bearer ${token}`;
      if (cuerpo !== undefined) encabezados["Content-Type"] = "application/json";
      if (opciones?.clave) encabezados["Idempotency-Key"] = opciones.clave;

      let respuesta: Response;
      try {
        respuesta = await fetch(url, { method: metodo, headers: encabezados, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
      } catch {
        throw new ErrorApi(0, "sin_conexion", metodo === "GET" ? MENSAJE_SIN_CONEXION : MENSAJE_INCIERTO);
      }

      if (respuesta.ok) {
        if (respuesta.status === 204) return undefined as T;
        try {
          return (await respuesta.json()) as T;
        } catch {
          // Un portal de Wi-Fi o un proxy que devuelve HTML: no es la respuesta del sistema.
          throw new ErrorApi(respuesta.status, "servidor", metodo === "GET" ? MENSAJE_SERVIDOR : MENSAJE_INCIERTO);
        }
      }

      let error: Partial<CuerpoError> = {};
      try {
        error = await respuesta.json();
      } catch {
        /* sin cuerpo: se arma un error genérico abajo */
      }
      if (respuesta.status === 401) {
        alPerderSesion();
        throw new ErrorApi(401, "sin_sesion", error.mensaje ?? MENSAJE_SESION);
      }
      // /api/yo no avisa: es justamente el pedido que muestra el acceso cortado (avisar ahí sería un ciclo sin fin).
      if (respuesta.status === 403 && error.error === "sin_acceso" && !url.pathname.endsWith("/api/yo")) alPerderAcceso();
      // 503 no_disponible: un servicio del que depende el backend no responde; es pasajero y trae su mensaje.
      if (respuesta.status === 503 && error.error === "no_disponible") {
        throw new ErrorApi(503, "no_disponible", error.mensaje ?? MENSAJE_SERVIDOR);
      }
      if (respuesta.status >= 500 || !error.error) {
        throw new ErrorApi(respuesta.status, "servidor", error.mensaje ?? MENSAJE_SERVIDOR);
      }
      throw new ErrorApi(respuesta.status, error.error, error.mensaje ?? MENSAJE_SERVIDOR, error.campo, error.codigo);
    },
  };
}
