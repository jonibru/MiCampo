// Piezas comunes de los handlers de la API simulada: errores, usuario del token, cuerpo y fechas.
import { HttpResponse } from "msw";
import type { CuerpoError } from "../tipos";
import { sumarDias } from "../../util/fechas";
import type { EstadoSim, UsuarioSim } from "./estado";

export function error(status: number, cuerpo: CuerpoError) {
  return HttpResponse.json(cuerpo, { status });
}

export function invalido(mensaje: string, campo?: string, codigo?: string) {
  return error(422, { error: "validacion", mensaje, campo, codigo });
}

export function noExiste(mensaje: string) {
  return error(404, { error: "no_existe", mensaje });
}

export function sinPermiso(mensaje: string) {
  return error(403, { error: "sin_permiso", mensaje });
}

/** Identifica al usuario por el token, como haría el backend con Supabase Auth y la membresía. */
export function quienDe(estado: EstadoSim, request: Request): UsuarioSim | Response {
  const token = request.headers.get("Authorization")?.replace(/^Bearer /, "");
  const id = token ? estado.tokens[token] : undefined;
  if (!id) return error(401, { error: "sin_sesion", mensaje: "Tu sesión venció. Volvé a entrar." });
  const usuario = estado.usuarios[id];
  if (!usuario.activa) return error(403, { error: "sin_acceso", mensaje: "Tu usuario no tiene acceso a ningún establecimiento." });
  return usuario;
}

/** El cuerpo del pedido, o null si no es JSON. */
export async function leerCuerpo(request: Request): Promise<unknown> {
  try {
    return await request.json();
  } catch {
    return null;
  }
}

export function esObjeto(x: unknown): x is Record<string, unknown> {
  return typeof x === "object" && x !== null && !Array.isArray(x);
}

/** Como el backend: la hora con el huso de Argentina (-03:00), sin milisegundos. */
export function horaArgentina(ahora: Date = new Date()): string {
  return new Date(ahora.getTime() - 3 * 3600_000).toISOString().slice(0, 19) + "-03:00";
}

/** El período de un listado, como rutas.py: un parámetro ausente o vacío toma el valor por defecto (hasta hoy, desde `dias` antes). */
export function periodo(request: Request, hoy: string, dias: number): { desde: string; hasta: string } | Response {
  const url = new URL(request.url);
  const pHasta = url.searchParams.get("hasta");
  const hasta = pHasta ? validarFecha(pHasta, "hasta") : hoy;
  if (hasta instanceof Response) return hasta;
  const pDesde = url.searchParams.get("desde");
  const desde = pDesde ? validarFecha(pDesde, "desde") : sumarDias(hasta, -dias);
  if (desde instanceof Response) return desde;
  if (desde > hasta) return invalido("La fecha desde no puede ser posterior a la fecha hasta.", "desde");
  return { desde, hasta };
}

/** El motivo de una anulación: opcional; en blanco queda nulo, nunca vacío (texto_opcional de la base). */
export function motivoDe(cuerpo: unknown): string | null | Response {
  const motivo = esObjeto(cuerpo) ? cuerpo.motivo : undefined;
  if (motivo !== undefined && motivo !== null && typeof motivo !== "string") return invalido("El motivo tiene que ser un texto.", "motivo");
  return typeof motivo === "string" && motivo.trim() ? motivo : null;
}

/** _fecha de micampo/panel/rutas.py: formato AAAA-MM-DD y fecha que exista. */
export function validarFecha(valor: unknown, campo: string): string | Response {
  if (typeof valor !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(valor)) return invalido("La fecha tiene que ser AAAA-MM-DD.", campo);
  const [a, m, d] = valor.split("-").map(Number);
  const f = new Date(`${valor}T00:00:00Z`);
  if (!a || f.getUTCFullYear() !== a || f.getUTCMonth() !== m - 1 || f.getUTCDate() !== d) return invalido("Esa fecha no existe.", campo);
  return valor;
}
