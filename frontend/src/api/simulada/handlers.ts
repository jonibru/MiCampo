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
  if (!usuario.activa) return error(403, { error: "sin_acceso", mensaje: "Tu acceso a este establecimiento fue dado de baja." });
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

/** validar_lluvia de micampo/operaciones/lluvias.py, con sus mismos mensajes. */
function validarLluvia(cuerpo: { fecha?: unknown; mm?: unknown }): { fecha: string; decimos: number } | Response {
  const fecha = typeof cuerpo.fecha === "string" && /^\d{4}-\d{2}-\d{2}$/.test(cuerpo.fecha) ? cuerpo.fecha : null;
  if (!fecha) return error(422, { error: "validacion", mensaje: "Falta la fecha de la lluvia.", campo: "fecha" });
  const decimos = aDecimos(cuerpo.mm);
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
    const hasta = url.searchParams.get("hasta") ?? estado.hoy;
    const desde = url.searchParams.get("desde") ?? sumarDias(hasta, -30);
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
    const v = validarLluvia((await request.json()) as object);
    if (v instanceof Response) return v;
    const ya = vigentes().filter((l) => l.fecha === v.fecha);
    const avisos = ya.length ? [`Ojo: ese día ya hay ${fmtMm(ya.reduce((s, l) => s + l.decimos, 0))} mm cargados.`] : [];
    return HttpResponse.json({ fecha: v.fecha, mm: deDecimos(v.decimos), avisos });
  }),

  http.post("*/api/lluvias", async ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const v = validarLluvia((await request.json()) as object);
    if (v instanceof Response) return v;
    const nueva: LluviaSim = {
      id: nuevoId(), fecha: v.fecha, decimos: v.decimos, origen: "panel", creado_por: u.id,
      creado_en: new Date().toISOString(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
    };
    estado.lluvias.push(nueva);
    return HttpResponse.json(aLluvia(nueva, u), { status: 201 });
  }),

  http.post("*/api/lluvias/:id/anular", async ({ request, params }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const l = estado.lluvias.find((x) => x.id === params.id && x.anulada_en === null);
    if (!l) return error(404, { error: "no_existe", mensaje: "La lluvia no existe o ya está anulada." });
    if (u.rol !== "dueno" && l.creado_por !== u.id) {
      return error(403, { error: "sin_permiso", mensaje: "Solo podés anular las cargas que hiciste vos." });
    }
    const { motivo } = (await request.json()) as { motivo?: string | null };
    l.anulada_en = new Date().toISOString();
    l.anulada_por = u.id;
    l.motivo_anulacion = motivo ?? null;
    return new HttpResponse(null, { status: 204 });
  }),
];
