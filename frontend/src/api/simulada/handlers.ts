// API simulada (MSW): cumple docs/api-panel.md con un estado en memoria. Se usa al desarrollar (VITE_API_SIMULADA=1)
// y en los tests. Cuando el backend real exista, el panel no cambia: solo deja de usarse esto.
import { http, HttpResponse } from "msw";
import type { CargaDeLote, GastoCiclo, GastoLote, HistorialLote, Lluvia, ListaLluvias, Yo } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { TIPOS_LABOR, aDecimos, deDecimos, estadoInicial, nuevoId, type EstadoSim, type LluviaSim, type UsuarioSim } from "./estado";
import { error, horaArgentina, invalido, leerCuerpo, noExiste, quienDe, sinPermiso, validarFecha } from "./comun";
import { aLote, handlersCampos } from "./campos";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { veCostos } from "./productos";
import { handlersCombustible } from "./combustible";
import { aDesmonte, handlersDesmontes } from "./desmontes";
import { handlersCompras } from "./compras";
import { handlersValores } from "./valores";
import { aLabor, handlersLabores } from "./labores";
import { handlersProductos } from "./productos";

let estado: EstadoSim = estadoInicial();

/** Para los tests: vuelve a empezar con un estado conocido. */
export function reiniciarSimulada(nuevo: EstadoSim = estadoInicial()): EstadoSim {
  estado = nuevo;
  return estado;
}

export function estadoSimulada(): EstadoSim {
  return estado;
}

/** Identifica al usuario por el token. */
function quien(request: Request): UsuarioSim | Response {
  return quienDe(estado, request);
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
  ...handlersCampos(() => estado),
  ...handlersValores(() => estado),
  ...handlersProductos(() => estado),
  ...handlersLabores(() => estado),
  ...handlersCombustible(() => estado),
  ...handlersDesmontes(() => estado),
  ...handlersCompras(() => estado),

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

  // Cargas de un lote (docs/api-panel.md, "GET /api/lotes/{id}/historial"): labores y desmontes del lote y las lluvias
  // del establecimiento, sin anuladas, de la más nueva a la más vieja; el mismo día, lluvia, labores y desmonte.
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
    const orden = { lluvia: 0, labor: 1, desmonte: 2 } as const;
    const cargas: (CargaDeLote & { creado_en: string })[] = [
      ...(tipoLabor ? [] : vigentes().filter((l) => enPeriodo(l.fecha)).map((l): CargaDeLote & { creado_en: string } => ({ tipo: "lluvia", fecha: l.fecha, creado_en: l.creado_en, lluvia: aLluvia(l, u) }))),
      ...estado.labores
        .filter((l) => !l.anulada_en && l.lote_id === lote.id && enPeriodo(l.fecha) && (!tipoLabor || l.tipo === tipoLabor || (tipoLabor === "pulverizacion" && l.tipo.startsWith("pulverizacion"))))
        .map((l): CargaDeLote & { creado_en: string } => ({ tipo: "labor", fecha: l.fecha, creado_en: l.creado_en, labor: aLabor(estado, l, u) })),
      ...(tipoLabor ? [] : estado.desmontes.filter((d) => !d.anulada_en && d.lote_id === lote.id && enPeriodo(d.fecha))
        .map((d): CargaDeLote & { creado_en: string } => ({ tipo: "desmonte", fecha: d.fecha, creado_en: d.creado_en, desmonte: aDesmonte(estado, d, u) }))),
    ].sort((a, b) => b.fecha.localeCompare(a.fecha) || orden[a.tipo] - orden[b.tipo] || b.creado_en.localeCompare(a.creado_en));
    const campo = estado.campos.find((c) => c.id === lote.campo_id)!;
    const cuerpo: HistorialLote = {
      lote: { ...aLote(lote), campo_id: campo.id, campo: campo.nombre },
      desde, hasta,
      cargas: cargas.map(({ creado_en: _omitido, ...c }) => c as CargaDeLote),
    };
    return HttpResponse.json(cuerpo);
  }),

  // Gasto de un lote (docs/api-panel.md, "GET /api/lotes/{id}/gasto"): el ciclo abierto o en preparación, o el último
  // cerrado. Servicio más insumos de las labores vigentes; el desmonte viene aparte (RN-18). Solo con costos (RB-18).
  http.get("*/api/lotes/:id/gasto", ({ request, params }) => {
    const u = quien(request);
    if (u instanceof Response) return u;
    const lote = estado.lotes.find((l) => l.id === params.id);
    if (!lote) return noExiste("El lote no existe.");
    if (!veCostos(estado, u)) return sinPermiso("No tenés permiso para ver costos. Pedile al dueño que te los habilite.");
    const campo = estado.campos.find((c) => c.id === lote.campo_id)!;
    const ultimoCerrado = [...lote.cerrados].sort((a, b) => b.fecha_cierre.localeCompare(a.fecha_cierre))[0];
    const base = lote.ciclo
      ? { id: lote.ciclo.id, nombre: lote.ciclo.nombre, estado: lote.ciclo.estado, cultivo: lote.ciclo.cultivo, fecha_inicio: lote.ciclo.fecha_inicio, fecha_cierre: null as string | null, ha_limpias: lote.ciclo.ha_limpias }
      : ultimoCerrado
        ? { id: ultimoCerrado.id, nombre: ultimoCerrado.nombre, estado: "cerrado" as const, cultivo: null, fecha_inicio: ultimoCerrado.fecha_inicio, fecha_cierre: ultimoCerrado.fecha_cierre as string | null, ha_limpias: ultimoCerrado.ha_limpias }
        : null;
    const cuerpo: GastoLote = { lote: { id: lote.id, campo: campo.nombre, nombre: lote.nombre }, ciclos: [] };
    if (!base) return HttpResponse.json(cuerpo);
    const labores = estado.labores.filter((l) => !l.anulada_en && l.lote_id === lote.id && l.ciclo_id === base.id);
    const suma = (f: (l: (typeof labores)[number]) => string | null) => labores.reduce((s, l) => s + (aBig(f(l) ?? "0", 2) ?? 0n), 0n);
    const servicios = suma((l) => l.costos.costo_servicio_usd), insumos = suma((l) => l.costos.costo_insumos_usd);
    const total = servicios + insumos;
    const ha = aBig(base.ha_limpias, 2)!;
    const porTipo = new Map<string, GastoCiclo["por_labor"][number]>();
    for (const l of labores) {
      const t = TIPOS_LABOR.find((x) => x.codigo === l.tipo)!;
      const antes = porTipo.get(l.tipo) ?? { tipo_labor: l.tipo, nombre: t.nombre, labores: 0, total_usd: "0", incompletas: 0 };
      porTipo.set(l.tipo, {
        ...antes, labores: antes.labores + 1, incompletas: antes.incompletas + (l.costos.costo_incompleto ? 1 : 0),
        total_usd: aTexto((aBig(antes.total_usd, 2) ?? 0n) + (aBig(l.costos.costo_total_usd, 2) ?? 0n), 2),
      });
    }
    // Los desmontes del lote desde el cierre del ciclo anterior hasta el cierre de este.
    const anterior = lote.cerrados.filter((c) => c.fecha_cierre <= base.fecha_inicio).map((c) => c.fecha_cierre).sort().pop() ?? "";
    const tope = base.fecha_cierre ?? estado.hoy;
    const ciclo: GastoCiclo = {
      ...base, campana: base.cultivo || base.estado === "cerrado" ? Number(base.fecha_inicio.slice(0, 4)) : null,
      servicios_usd: aTexto(servicios, 2), insumos_usd: aTexto(insumos, 2), embolsado_usd: "0", total_usd: aTexto(total, 2),
      total_ha_usd: ha === 0n ? null : aTexto(mulDiv(total, pot10(2), ha), 2), ha_limpias: base.ha_limpias,
      labores: labores.length, incompletas: labores.filter((l) => l.costos.costo_incompleto).length,
      por_labor: [...porTipo.values()].sort((a, b) => Number(b.total_usd) - Number(a.total_usd)),
      desmontes: estado.desmontes.filter((d) => !d.anulada_en && d.lote_id === lote.id && d.fecha > anterior && d.fecha <= tope)
        .map((d) => ({ id: d.id, fecha: d.fecha, ha: d.ha, costo_usd: d.costo_usd })),
    };
    cuerpo.ciclos = [ciclo];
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
