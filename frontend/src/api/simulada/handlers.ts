// API simulada (MSW): cumple docs/api-panel.md con un estado en memoria. Se usa al desarrollar (VITE_API_SIMULADA=1)
// y en los tests. Cuando el backend real exista, el panel no cambia: solo deja de usarse esto.
import { http, HttpResponse } from "msw";
import type { CuerpoError, Lluvia, ListaLluvias, Yo } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { aDecimos, deDecimos, estadoInicial, nuevoId, type EstadoSim, type LluviaSim, type UsuarioSim } from "./estado";

let estado: EstadoSim = estadoInicial();

/** Para los tests: vuelve a empezar con un estado conocido. */
export function reiniciarSimulada(nuevo: EstadoSim = estadoInicial()): EstadoSim {
  estado = nuevo;
  return estado;
}

export function estadoSimulada(): EstadoSim {
  return estado;
}

function error(status: number, cuerpo: CuerpoError) {
  return HttpResponse.json(cuerpo, { status });
}

/** Identifica al usuario por el token, como haría el backend con Supabase Auth y la membresía. */
function quien(request: Request): UsuarioSim | Response {
  const token = request.headers.get("Authorization")?.replace(/^Bearer /, "");
  const id = token ? estado.tokens[token] : undefined;
  if (!id) return error(401, { error: "sin_sesion", mensaje: "Tu sesión venció. Volvé a entrar." });
  const usuario = estado.usuarios[id];
  if (!usuario.activa) return error(403, { error: "sin_acceso", mensaje: "Tu usuario no tiene acceso a ningún establecimiento." });
  return usuario;
}

function aLluvia(l: LluviaSim, u: UsuarioSim): Lluvia {
  return {
    id: l.id,
    fecha: l.fecha,
    mm: deDecimos(l.decimos),
    origen: l.origen,
    creado_por: { id: l.creado_por, nombre: estado.usuarios[l.creado_por]?.nombre ?? "?" },
    creado_en: l.creado_en,
    // El dueño anula cualquiera; el encargado, solo las suyas (app.reglas_carga).
    puede_anular: u.rol === "dueno" || l.creado_por === u.id,
  };
}

/** El cuerpo del pedido, o null si no es JSON. */
async function leerCuerpo(request: Request): Promise<unknown> {
  try {
    return await request.json();
  } catch {
    return null;
  }
}

/** Como el backend: la hora con el huso de Argentina (-03:00), sin milisegundos. */
function horaArgentina(ahora: Date = new Date()): string {
  return new Date(ahora.getTime() - 3 * 3600_000).toISOString().slice(0, 19) + "-03:00";
}

function invalido(mensaje: string, campo?: string) {
  return error(422, { error: "validacion", mensaje, campo });
}

/** _fecha de micampo/panel/rutas.py: formato AAAA-MM-DD y fecha que exista. */
function validarFecha(valor: unknown, campo: string): string | Response {
  if (typeof valor !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(valor)) return invalido("La fecha tiene que ser AAAA-MM-DD.", campo);
  const [a, m, d] = valor.split("-").map(Number);
  const f = new Date(Date.UTC(a, m - 1, d));
  if (f.getUTCFullYear() !== a || f.getUTCMonth() !== m - 1 || f.getUTCDate() !== d) return invalido("Esa fecha no existe.", campo);
  return valor;
}

/** _datos_lluvia de rutas.py y validar_lluvia de operaciones/lluvias.py, con sus mismos mensajes. */
function validarLluvia(cuerpo: unknown): { fecha: string; decimos: number } | Response {
  if (typeof cuerpo !== "object" || cuerpo === null || Array.isArray(cuerpo)) return invalido("El pedido no es válido.");
  const datos = cuerpo as { fecha?: unknown; mm?: unknown };
  if (datos.fecha === undefined || datos.fecha === null) return invalido("Falta la fecha.", "fecha");
  const fecha = validarFecha(datos.fecha, "fecha");
  if (fecha instanceof Response) return fecha;
  if (datos.mm === undefined || datos.mm === null || (typeof datos.mm === "string" && !datos.mm.trim())) return invalido("Faltan los mm.", "mm");
  if (typeof datos.mm !== "string") return invalido('Los mm tienen que ir como texto, por ejemplo "12.5".', "mm");
  const decimos = aDecimos(datos.mm);
  if (decimos === null) return error(422, { error: "validacion", mensaje: "Los mm tienen que ser un número.", campo: "mm" });
  if (decimos < 0) return error(422, { error: "validacion", mensaje: "Los mm no pueden ser negativos.", campo: "mm" });
  if (decimos > 10000) return error(422, { error: "validacion", mensaje: "No puede haber más de 1000 mm en una lluvia.", campo: "mm" });
  if (fecha > estado.hoy) return error(422, { error: "validacion", mensaje: "La fecha de la lluvia no puede ser futura.", campo: "fecha" });
  return { fecha, decimos };
}

function vigentes(): LluviaSim[] {
  return estado.lluvias.filter((l) => l.anulada_en === null);
}

function fmtMm(decimos: number): string {
  return deDecimos(decimos).replace(/\.0$/, "").replace(".", ",");
}

export const handlers = [
  http.get("*/api/yo", ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const yo: Yo = {
      usuario: { id: u.id, nombre: u.nombre },
      establecimiento: { id: estado.establecimiento.id, nombre: estado.establecimiento.nombre },
      rol: u.rol,
      visibilidad: u.rol === "dueno" ? "todo" : estado.establecimiento.visibilidad_encargado,
      es_administrador: false,
    };
    return HttpResponse.json(yo);
  }),

  http.get("*/api/lluvias", ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const url = new URL(request.url);
    // Como rutas.py: un parámetro ausente o vacío toma el valor por defecto (hasta hoy, desde 30 días antes).
    const pHasta = url.searchParams.get("hasta");
    const hasta = pHasta ? validarFecha(pHasta, "hasta") : estado.hoy;
    if (hasta instanceof Response) return hasta;
    const pDesde = url.searchParams.get("desde");
    const desde = pDesde ? validarFecha(pDesde, "desde") : sumarDias(hasta, -30);
    if (desde instanceof Response) return desde;
    if (desde > hasta) return invalido("La fecha desde no puede ser posterior a la fecha hasta.", "desde");
    const lista = vigentes()
      .filter((l) => l.fecha >= desde && l.fecha <= hasta)
      .sort((a, b) => (a.fecha === b.fecha ? b.creado_en.localeCompare(a.creado_en) : b.fecha.localeCompare(a.fecha)));
    const cuerpo: ListaLluvias = {
      desde,
      hasta,
      total_mm: deDecimos(lista.reduce((s, l) => s + l.decimos, 0)),
      lluvias: lista.map((l) => aLluvia(l, u)),
    };
    return HttpResponse.json(cuerpo);
  }),

  http.post("*/api/lluvias/revisar", async ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const v = validarLluvia(await leerCuerpo(request));
    if (v instanceof Response) return v;
    const ya = vigentes().filter((l) => l.fecha === v.fecha);
    const avisos = ya.length ? [`Ojo: ese día ya hay ${fmtMm(ya.reduce((s, l) => s + l.decimos, 0))} mm cargados.`] : [];
    return HttpResponse.json({ fecha: v.fecha, mm: deDecimos(v.decimos), avisos });
  }),

  http.post("*/api/lluvias", async ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    // Clave contra duplicados: si ya se usó, no se carga de nuevo y se responde lo mismo que la primera vez.
    const clave = request.headers.get("Idempotency-Key");
    const yaCargada = clave ? estado.claves[`${u.id}:${clave}`] : undefined;
    if (yaCargada) {
      const l = estado.lluvias.find((x) => x.id === yaCargada)!;
      return HttpResponse.json(aLluvia(l, u), { status: 201 });
    }
    const v = validarLluvia(await leerCuerpo(request));
    if (v instanceof Response) return v;
    const nueva: LluviaSim = {
      id: nuevoId(), fecha: v.fecha, decimos: v.decimos, origen: "panel", creado_por: u.id,
      creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
    };
    estado.lluvias.push(nueva);
    if (clave) estado.claves[`${u.id}:${clave}`] = nueva.id;
    return HttpResponse.json(aLluvia(nueva, u), { status: 201 });
  }),

  http.post("*/api/lluvias/:id/anular", async ({ request, params }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const l = estado.lluvias.find((x) => x.id === params.id && x.anulada_en === null);
    if (!l) return error(404, { error: "no_existe", mensaje: "La lluvia no existe o ya está anulada." });
    if (u.rol !== "dueno" && l.creado_por !== u.id) {
      return error(403, { error: "sin_permiso", mensaje: "Solo podés anular las lluvias que cargaste vos." });
    }
    const cuerpo = await leerCuerpo(request);
    const motivo = typeof cuerpo === "object" && cuerpo !== null ? (cuerpo as { motivo?: unknown }).motivo : undefined;
    if (motivo !== undefined && motivo !== null && typeof motivo !== "string") return invalido("El motivo tiene que ser un texto.", "motivo");
    l.anulada_en = horaArgentina();
    l.anulada_por = u.id;
    // Como texto_opcional de la base: un motivo en blanco queda nulo, nunca vacío.
    l.motivo_anulacion = typeof motivo === "string" && motivo.trim() ? motivo : null;
    return new HttpResponse(null, { status: 204 });
  }),
];
