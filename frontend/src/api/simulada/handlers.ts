// API simulada (MSW): cumple docs/api-panel.md con un estado en memoria. Se usa al desarrollar (VITE_API_SIMULADA=1)
// y en los tests. Cuando el backend real exista, el panel no cambia: solo deja de usarse esto.
import { http, HttpResponse } from "msw";
import type { CargaDeLote, HistorialLote, Lluvia, ListaLluvias, Yo } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { TIPOS_LABOR, aDecimos, deDecimos, estadoInicial, nuevoId, type EstadoSim, type LluviaSim, type UsuarioSim } from "./estado";
import { error, esObjeto, horaArgentina, invalido, leerCuerpo, noExiste, quienDe, validarFecha } from "./comun";
import { aLote, handlersCampos } from "./campos";
import { handlersCombustible } from "./combustible";
import { aDesmonte, handlersDesmontes } from "./desmontes";
import { handlersCompras } from "./compras";
import { handlersCuenta } from "./cuenta";
import { handlersIva, muestraIva } from "./iva";
import { handlersGastos } from "./gastos";
import { aGrano, handlersGranos } from "./granos";
import { handlersHistorial } from "./historial";
import { handlersUsos } from "./usos";
import { handlersValores } from "./valores";
import { aLabor, handlersLabores } from "./labores";
import { handlersOrdenes } from "./ordenes";
import { handlersProductos } from "./productos";
import { handlersProyecciones } from "./proyecciones";
import { handlersReferencias } from "./referencias";
import { aSilobolsa, handlersSilobolsas } from "./silobolsas";
import { avisosGeneral, cuentaEnLote, handlersPuntosLluvia, mmPorDia, porZonas } from "./puntosLluvia";

let estado: EstadoSim = estadoInicial();

/** Para los tests: vuelve a empezar con un estado conocido. */
export function reiniciarSimulada(nuevo: EstadoSim = estadoInicial()): EstadoSim {
  estado = nuevo;
  return estado;
}

export function estadoSimulada(): EstadoSim {
  return estado;
}

const principalDe = (u: UsuarioSim) => u.propio ?? estado.establecimiento;

function establecimientosDe(u: UsuarioSim): Yo["establecimientos"] {
  const todos = [{ id: principalDe(u).id, nombre: principalDe(u).nombre, rol: u.rol }, ...(u.otros ?? [])];
  return todos.sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
}

function yoDe(u: UsuarioSim): Yo {
  const lista = establecimientosDe(u);
  const actual = lista.find((e) => e.id === u.elegido) ?? lista.find((e) => e.id === principalDe(u).id)!;
  return {
    usuario: { id: u.id, nombre: u.nombre },
    establecimiento: { id: actual.id, nombre: actual.nombre },
    rol: actual.rol,
    visibilidad: actual.rol === "dueno" ? "todo" : estado.establecimiento.visibilidad_encargado,
    es_administrador: false,
    establecimientos: lista,
    telefono_por_verificar: u.telefono_por_verificar ? u.telefono ?? null : null,
    muestra_iva: muestraIva(estado, u),
  };
}

/** Identifica al usuario por el token. */
function quien(request: Request): UsuarioSim | Response {
  return quienDe(estado, request);
}

function puntoDe(l: LluviaSim): Lluvia["punto"] {
  const p = estado.puntos.find((x) => x.id === l.punto_id);
  return p ? { id: p.id, nombre: p.nombre } : null;
}

function aLluvia(l: LluviaSim, u: UsuarioSim): Lluvia {
  return {
    id: l.id,
    fecha: l.fecha,
    mm: deDecimos(l.decimos),
    punto: puntoDe(l),
    origen: l.origen,
    creado_por: { id: l.creado_por, nombre: estado.usuarios[l.creado_por]?.nombre ?? "?" },
    creado_en: l.creado_en,
    // El dueño anula cualquiera; el encargado, solo las suyas (app.reglas_carga).
    puede_anular: u.rol === "dueno" || l.creado_por === u.id,
  };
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

export const handlers = [
  ...handlersCuenta(() => estado),
  ...handlersCampos(() => estado),
  ...handlersValores(() => estado),
  ...handlersPuntosLluvia(() => estado, validarLluvia, aLluvia),
  ...handlersProductos(() => estado),
  ...handlersLabores(() => estado),
  ...handlersOrdenes(() => estado),
  ...handlersCombustible(() => estado),
  ...handlersDesmontes(() => estado),
  ...handlersSilobolsas(() => estado),
  ...handlersUsos(() => estado),
  ...handlersGranos(() => estado),
  ...handlersCompras(() => estado),
  ...handlersIva(() => estado),
  ...handlersGastos(() => estado),
  ...handlersProyecciones(() => estado),
  ...handlersReferencias(() => estado),
  ...handlersHistorial(() => estado, aLluvia),

  http.get("*/api/yo", ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    return HttpResponse.json(yoDe(u));
  }),

  // Como rutas.py: solo uno de sus establecimientos activos; otro, o uno que no existe, da 404 y no cambia nada.
  http.post("*/api/yo/establecimiento", async ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const cuerpo = await leerCuerpo(request);
    if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
    const id = cuerpo.establecimiento_id;
    if (id === undefined || id === null) return invalido("Falta el establecimiento.", "establecimiento_id");
    if (!establecimientosDe(u).some((e) => e.id === id)) {
      return error(404, { error: "no_existe", mensaje: "Ese establecimiento no existe.", campo: "establecimiento_id" });
    }
    u.elegido = String(id);
    return HttpResponse.json(yoDe(u));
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
    const dias = mmPorDia(lista, estado.puntos);
    const cuerpo: ListaLluvias = {
      desde,
      hasta,
      total_mm: deDecimos(dias.reduce((s, d) => s + d.decimos, 0)),
      dias: dias.map((d) => ({ fecha: d.fecha, mm: deDecimos(d.decimos), puntos: d.puntos })),
      zonas_por_dia: Object.fromEntries(dias.filter((d) => d.zonas.length).map((d) => [
        d.fecha, Object.fromEntries(d.zonas.map((z) => [z.id, z.nombre])),
      ])),
      por_zonas: porZonas(lista, estado),
      lluvias: lista.map((l) => aLluvia(l, u)),
    };
    return HttpResponse.json(cuerpo);
  }),

  // Cargas de un lote (docs/api-panel.md, "GET /api/lotes/{id}/historial"): labores, desmontes y silobolsas del lote y las
  // lluvias de sus zonas, sin anuladas, de la más nueva a la más vieja; el mismo día, en ese orden y la lluvia primero.
  http.get("*/api/lotes/:id/historial", ({ request, params }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const lote = estado.lotes.find((l) => l.id === params.id);
    if (!lote) return noExiste("El lote no existe.");
    const url = new URL(request.url);
    const pHasta = url.searchParams.get("hasta");
    const hasta = pHasta ? validarFecha(pHasta, "hasta") : estado.hoy;
    if (hasta instanceof Response) return hasta;
    const pDesde = url.searchParams.get("desde");
    const desde = pDesde ? validarFecha(pDesde, "desde") : sumarDias(hasta, -365);
    if (desde instanceof Response) return desde;
    if (desde > hasta) return invalido("La fecha desde no puede ser posterior a la fecha hasta.", "desde");
    const tipoLabor = url.searchParams.get("tipo_labor");
    if (tipoLabor && !TIPOS_LABOR.some((t) => t.codigo === tipoLabor || (tipoLabor === "pulverizacion" && t.codigo.startsWith("pulverizacion")))) {
      return invalido("Ese tipo de labor no existe.", "tipo_labor");
    }
    const enPeriodo = (f: string) => f >= desde && f <= hasta;
    const orden = { lluvia: 0, labor: 1, desmonte: 2, silobolsa: 3, grano: 4 } as const;
    const cargas: (CargaDeLote & { creado_en: string })[] = [
      ...(tipoLabor ? [] : vigentes().filter((l) => enPeriodo(l.fecha) && cuentaEnLote(l, lote, estado)).map((l): CargaDeLote & { creado_en: string } => ({ tipo: "lluvia", fecha: l.fecha, creado_en: l.creado_en, lluvia: aLluvia(l, u) }))),
      ...estado.labores
        .filter((l) => !l.anulada_en && l.lote_id === lote.id && enPeriodo(l.fecha) && (!tipoLabor || l.tipo === tipoLabor || (tipoLabor === "pulverizacion" && l.tipo.startsWith("pulverizacion"))))
        .map((l): CargaDeLote & { creado_en: string } => ({ tipo: "labor", fecha: l.fecha, creado_en: l.creado_en, labor: aLabor(estado, l, u) })),
      ...(tipoLabor ? [] : estado.desmontes.filter((d) => !d.anulada_en && d.lote_id === lote.id && enPeriodo(d.fecha))
        .map((d): CargaDeLote & { creado_en: string } => ({ tipo: "desmonte", fecha: d.fecha, creado_en: d.creado_en, desmonte: aDesmonte(estado, d, u) }))),
      ...(tipoLabor ? [] : estado.silobolsas.filter((s) => !s.anulada_en && s.toneladas !== "0" && s.lote_id === lote.id && enPeriodo(s.fecha))
        .map((s): CargaDeLote & { creado_en: string } => ({ tipo: "silobolsa", fecha: s.fecha, creado_en: s.creado_en, silobolsa: aSilobolsa(estado, s, u) }))),
      ...(tipoLabor ? [] : estado.movimientos.filter((m) => !m.anulada_en && m.lote_id === lote.id && enPeriodo(m.fecha))
        .map((m): CargaDeLote & { creado_en: string } => ({ tipo: "grano", fecha: m.fecha, creado_en: m.creado_en, grano: aGrano(estado, m, u) }))),
    ].sort((a, b) => b.fecha.localeCompare(a.fecha) || orden[a.tipo] - orden[b.tipo] || b.creado_en.localeCompare(a.creado_en));
    const campo = estado.campos.find((c) => c.id === lote.campo_id)!;
    const cuerpo: HistorialLote = {
      lote: { ...aLote(lote, estado), campo_id: campo.id, campo: campo.nombre },
      desde, hasta,
      cargas: cargas.map(({ creado_en: _omitido, ...c }) => c as CargaDeLote),
    };
    return HttpResponse.json(cuerpo);
  }),

  http.post("*/api/lluvias/revisar", async ({ request }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const v = validarLluvia(await leerCuerpo(request));
    if (v instanceof Response) return v;
    const ya = vigentes().filter((l) => l.fecha === v.fecha);
    return HttpResponse.json({ fecha: v.fecha, mm: deDecimos(v.decimos), avisos: avisosGeneral(ya, estado.puntos) });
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
