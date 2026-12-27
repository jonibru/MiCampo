// API simulada: gasto (docs/api-panel.md, "Gasto por lote, campaña, establecimiento y período"; RN-10, RN-15, RN-18,
// RF-39, RB-18). Mismas reglas que micampo/operaciones/gastos.py: el gasto de un ciclo es servicio más insumos de sus
// labores vigentes con el costo guardado al cargarlas; el desmonte y lo usado de silobolsas,
// repuestos y otros son del establecimiento, y el gasoil no suma.
import { http, HttpResponse } from "msw";
import type {
  DesmonteDeGasto, GastoCampana, GastoCiclo, GastoEstablecimiento, GastoLote, GastoPeriodo, GastoPorLabor, PendienteGasto,
} from "../tipos";
import { sumarDias } from "../../util/fechas";
import { invalido, noExiste, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { CULTIVOS, TIPOS_LABOR, type EstadoSim, type LaborSim, type LoteSim, type UsoSim, type UsuarioSim } from "./estado";
import { ivaDeCostos, ivaDeLabores } from "./iva";
import { veCostos } from "./productos";

const SIN_COSTOS = "No tenés permiso para ver costos. Pedile al dueño que te los habilite.";
const MSJ_CAMPANA = "La campaña es el año en que empieza, por ejemplo 2026 para la 2026/27.";

/** Un ciclo de un lote, abierto, en preparación o cerrado, con lo que hace falta para su gasto. */
interface CicloGasto {
  id: string;
  nombre: string;
  estado: "en_preparacion" | "abierto" | "cerrado";
  cultivo: { id: string; nombre: string } | null;
  fecha_inicio: string;
  fecha_cierre: string | null;
  ha_limpias: string;
}

/** El año agrícola va del 1/5 al 30/4: la campaña es el año en que empieza. */
export const campanaDe = (fecha: string): number => (Number(fecha.slice(5, 7)) >= 5 ? Number(fecha.slice(0, 4)) : Number(fecha.slice(0, 4)) - 1);

function ciclosDe(lote: LoteSim): CicloGasto[] {
  const actual: CicloGasto[] = lote.ciclo
    ? [{ id: lote.ciclo.id, nombre: lote.ciclo.nombre, estado: lote.ciclo.estado, cultivo: lote.ciclo.cultivo, fecha_inicio: lote.ciclo.fecha_inicio, fecha_cierre: null, ha_limpias: lote.ciclo.ha_limpias }]
    : [];
  // Un ciclo cerrado guarda su nombre ("Maíz 2025/26"): el cultivo sale de la primera palabra.
  const cerrados = lote.cerrados.map((c): CicloGasto => {
    const cultivo = CULTIVOS.find((x) => c.nombre.startsWith(x.nombre)) ?? null;
    return { id: c.id, nombre: c.nombre, estado: "cerrado", cultivo: cultivo && { id: cultivo.id, nombre: cultivo.nombre }, fecha_inicio: c.fecha_inicio, fecha_cierre: c.fecha_cierre, ha_limpias: c.ha_limpias };
  });
  return [...actual, ...cerrados];
}

const suma = (xs: (string | null | undefined)[], escala = 2) => xs.reduce<bigint>((s, x) => s + (x ? aBig(x, escala) ?? 0n : 0n), 0n);
const porHa = (total: bigint, ha: bigint): string | null => (ha === 0n ? null : aTexto(mulDiv(total, pot10(2), ha), 2));

/** Lo que le falta a una labor con costo incompleto, como lo dice el backend. */
function faltaDe(estado: EstadoSim, l: LaborSim): string[] {
  const tipo = TIPOS_LABOR.find((t) => t.codigo === l.tipo)!;
  const falta: string[] = [];
  if (tipo.costeo === "por_ha" && l.costos.precio_servicio_ha_usd === null && !l.costo_real) falta.push(`el valor de referencia de ${tipo.nombre}`);
  if (tipo.costeo === "costo_dicho" && !l.costo_real) falta.push("el costo del servicio");
  if (l.temporales && !l.personal_propio && !l.costo_real && l.costos.costo_servicio_usd === null) falta.push("el costo del servicio (tiene temporales sin pago: anulala y cargala de nuevo)");
  for (const i of l.insumos) {
    if (i.precio_unitario === null) falta.push(`el precio de ${estado.productos.find((p) => p.id === i.producto_id)?.nombre ?? "un insumo"}`);
  }
  return falta.length ? falta : ["el costo del servicio"];
}

function pendientesDe(estado: EstadoSim, labores: LaborSim[]): PendienteGasto[] {
  return labores.filter((l) => l.costos.costo_incompleto).map((l) => {
    const lote = estado.lotes.find((x) => x.id === l.lote_id)!;
    return { labor_id: l.id, fecha: l.fecha, tipo_labor: TIPOS_LABOR.find((t) => t.codigo === l.tipo)!.nombre, lote: { id: lote.id, nombre: lote.nombre }, falta: faltaDe(estado, l) };
  });
}

function porLaborDe(labores: LaborSim[], ha: bigint): GastoPorLabor[] {
  const grupos = new Map<string, LaborSim[]>();
  for (const l of labores) grupos.set(l.tipo, [...(grupos.get(l.tipo) ?? []), l]);
  return [...grupos].map(([codigo, ls]): GastoPorLabor => {
    const total = suma(ls.map((l) => l.costos.costo_total_usd));
    return {
      tipo_labor: codigo, nombre: TIPOS_LABOR.find((t) => t.codigo === codigo)!.nombre, labores: ls.length,
      total_usd: total === 0n ? "0" : aTexto(total, 2), total_ha_usd: porHa(total, ha), incompletas: ls.filter((l) => l.costos.costo_incompleto).length,
    };
  }).sort((a, b) => Number(b.total_usd) - Number(a.total_usd));
}

const vigentes = (estado: EstadoSim) => estado.labores.filter((l) => !l.anulada_en);
const desmontesDe = (estado: EstadoSim, f: (d: EstadoSim["desmontes"][number]) => boolean): DesmonteDeGasto[] =>
  estado.desmontes.filter((d) => !d.anulada_en && f(d)).map((d) => ({ id: d.id, fecha: d.fecha, ha: d.ha, costo_usd: d.costo_usd }));

/** El IVA de los insumos de esas labores, aparte del total; nada si está apagado. */
const ivaDe = (estado: EstadoSim, labores: LaborSim[]) => (estado.establecimiento.muestra_iva ? { iva: ivaDeLabores(estado, labores) } : {});
/** El de esas labores más el de lo usado. */
const ivaConUsos = (estado: EstadoSim, labores: LaborSim[], usos: UsoSim[]) => (estado.establecimiento.muestra_iva ? {
  iva: ivaDeCostos([...labores.flatMap((l) => l.insumos).map((i) => ({ producto_id: i.producto_id, costo: i.costo })), ...usos.map((x) => ({ producto_id: x.producto_id, costo: x.costo_usd }))]
    .map((i) => ({ producto: estado.productos.find((p) => p.id === i.producto_id)!, costo: i.costo }))),
} : {});
const usosDe = (estado: EstadoSim, desde: string, hasta: string) => estado.usos.filter((x) => !x.anulada_en && x.fecha >= desde && x.fecha <= hasta);
function gastoUsos(usos: UsoSim[]) {
  const usd = suma(usos.map((x) => x.costo_usd));
  return { usd, campos: { usos_usd: usd === 0n ? "0" : aTexto(usd, 2), usos: usos.length, usos_sin_precio: usos.filter((x) => x.costo_usd === null).length } };
}
const deCiclos = (estado: EstadoSim, ciclos: { id: string }[]) => vigentes(estado).filter((l) => ciclos.some((c) => c.id === l.ciclo_id));

function gastoCiclo(estado: EstadoSim, lote: LoteSim, c: CicloGasto): GastoCiclo {
  const campo = estado.campos.find((x) => x.id === lote.campo_id)!;
  const labores = vigentes(estado).filter((l) => l.lote_id === lote.id && l.ciclo_id === c.id);
  const servicios = suma(labores.map((l) => l.costos.costo_servicio_usd)), insumos = suma(labores.map((l) => l.costos.costo_insumos_usd));
  const total = servicios + insumos, ha = aBig(c.ha_limpias, 2)!;
  // Los desmontes del lote desde el cierre del ciclo anterior hasta el cierre de este.
  const anterior = lote.cerrados.filter((x) => x.fecha_cierre <= c.fecha_inicio).map((x) => x.fecha_cierre).sort().pop() ?? "";
  const tope = c.fecha_cierre ?? estado.hoy;
  return {
    id: c.id, nombre: c.nombre, estado: c.estado, lote: { id: lote.id, nombre: lote.nombre, campo: campo.nombre }, cultivo: c.cultivo,
    campana: c.cultivo || c.estado === "cerrado" ? campanaDe(c.fecha_inicio) : null, fecha_inicio: c.fecha_inicio, fecha_cierre: c.fecha_cierre,
    servicios_usd: aTexto(servicios, 2), insumos_usd: aTexto(insumos, 2), embolsado_usd: "0", total_usd: aTexto(total, 2), total_ha_usd: porHa(total, ha),
    ha_limpias: c.ha_limpias, labores: labores.length, incompletas: labores.filter((l) => l.costos.costo_incompleto).length,
    por_labor: porLaborDe(labores, ha), pendientes: pendientesDe(estado, labores), ...ivaDe(estado, labores),
    desmontes: desmontesDe(estado, (d) => d.lote_id === lote.id && d.fecha > anterior && d.fecha <= tope),
  };
}

/** El gasto del ciclo en curso de un lote; null si no tiene. */
export function gastoActual(estado: EstadoSim, lote: LoteSim): GastoCiclo | null {
  const c = lote.ciclo && ciclosDe(lote)[0];
  return c ? gastoCiclo(estado, lote, c) : null;
}

/** El gasto de un ciclo del lote, en curso o cerrado. */
export const gastoDelCiclo = (estado: EstadoSim, lote: LoteSim, cicloId: string): GastoCiclo =>
  gastoCiclo(estado, lote, ciclosDe(lote).find((c) => c.id === cicloId)!);

/** Los ciclos de todos los lotes de campos activos, con su gasto. */
function todosLosCiclos(estado: EstadoSim): GastoCiclo[] {
  const activos = new Set(estado.campos.filter((c) => !c.archivado).map((c) => c.id));
  return estado.lotes.filter((l) => activos.has(l.campo_id)).flatMap((l) => ciclosDe(l).map((c) => gastoCiclo(estado, l, c)));
}

function agrupar(estado: EstadoSim, ciclos: GastoCiclo[], cultivo: { id: string; nombre: string }, campana: number, conCiclos: boolean): GastoCampana {
  const ha = suma(ciclos.map((c) => c.ha_limpias)), total = suma(ciclos.map((c) => c.total_usd));
  const porTipo = new Map<string, GastoPorLabor>();
  for (const g of ciclos.flatMap((c) => c.por_labor)) {
    const antes = porTipo.get(g.tipo_labor);
    porTipo.set(g.tipo_labor, antes
      ? { ...antes, labores: antes.labores + g.labores, incompletas: antes.incompletas + g.incompletas, total_usd: aTexto(suma([antes.total_usd, g.total_usd]), 2) }
      : { ...g });
  }
  const por_labor = [...porTipo.values()].map((g) => ({ ...g, total_ha_usd: porHa(aBig(g.total_usd, 2)!, ha) })).sort((a, b) => Number(b.total_usd) - Number(a.total_usd));
  return {
    cultivo, campana, nombre: `${cultivo.nombre} ${campana}/${String(campana + 1).slice(2)}`,
    servicios_usd: aTexto(suma(ciclos.map((c) => c.servicios_usd)), 2), insumos_usd: aTexto(suma(ciclos.map((c) => c.insumos_usd)), 2), embolsado_usd: "0",
    total_usd: total === 0n ? "0" : aTexto(total, 2), total_ha_usd: porHa(total, ha), ha_limpias: ha === 0n ? "0" : aTexto(ha, 2),
    labores: ciclos.reduce((s, c) => s + c.labores, 0), incompletas: ciclos.reduce((s, c) => s + c.incompletas, 0), por_labor,
    ...ivaDe(estado, deCiclos(estado, ciclos)),
    ...(conCiclos ? { ciclos } : {}),
  };
}

/** `campana` como número: un año de cuatro cifras. */
function validarCampana(texto: string | null, obligatoria: boolean): number | null | Response {
  if (texto === null || texto === "") return obligatoria ? invalido("Falta la campaña.", "campana") : null;
  if (!/^\d{4}$/.test(texto)) return invalido(MSJ_CAMPANA, "campana");
  return Number(texto);
}

export function handlersGastos(obtener: () => EstadoSim) {
  /** El usuario del pedido si ve costos; si no, 403 (RB-18). */
  function entrar(request: Request): { estado: EstadoSim; u: UsuarioSim } | Response {
    const estado = obtener();
    const u = quienDe(estado, request);
    if (u instanceof Response) return u;
    if (!veCostos(estado, u)) return sinPermiso(SIN_COSTOS);
    return { estado, u };
  }

  return [
    http.get("*/api/lotes/:id/gasto", ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado } = e;
      const lote = estado.lotes.find((l) => l.id === params.id);
      if (!lote) return noExiste("El lote no existe.");
      const url = new URL(request.url);
      const campana = validarCampana(url.searchParams.get("campana"), false);
      if (campana instanceof Response) return campana;
      const cultivoId = url.searchParams.get("cultivo_id");
      if (cultivoId && !CULTIVOS.some((c) => c.id === cultivoId)) return invalido("Ese cultivo no existe.", "cultivo_id");
      const campo = estado.campos.find((c) => c.id === lote.campo_id)!;
      const todos = ciclosDe(lote);
      let elegidos: CicloGasto[];
      if (campana !== null || cultivoId) {
        elegidos = todos.filter((c) => (campana === null || campanaDe(c.fecha_inicio) === campana) && (!cultivoId || c.cultivo?.id === cultivoId))
          .sort((a, b) => b.fecha_inicio.localeCompare(a.fecha_inicio));
      } else {
        // El ciclo abierto o en preparación; si no hay, el último cerrado.
        const ultimo = [...todos].sort((a, b) => (a.estado === "cerrado" ? 1 : 0) - (b.estado === "cerrado" ? 1 : 0) || (b.fecha_cierre ?? "").localeCompare(a.fecha_cierre ?? ""))[0];
        elegidos = ultimo ? [ultimo] : [];
      }
      const cuerpo: GastoLote = { lote: { id: lote.id, campo: campo.nombre, nombre: lote.nombre }, ciclos: elegidos.map((c) => gastoCiclo(estado, lote, c)) };
      return HttpResponse.json(cuerpo);
    }),

    http.get("*/api/campanas/gasto", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const url = new URL(request.url);
      const cultivoId = url.searchParams.get("cultivo_id");
      if (!cultivoId) return invalido("Falta el cultivo.", "cultivo_id");
      const cultivo = CULTIVOS.find((c) => c.id === cultivoId);
      if (!cultivo) return invalido("Ese cultivo no existe.", "cultivo_id");
      const campana = validarCampana(url.searchParams.get("campana"), true);
      if (campana instanceof Response) return campana;
      const ciclos = todosLosCiclos(e.estado)
        .filter((c) => c.cultivo?.id === cultivoId && campanaDe(c.fecha_inicio) === campana)
        .sort((a, b) => (a.lote?.campo ?? "").localeCompare(b.lote?.campo ?? "", "es") || (a.lote?.nombre ?? "").localeCompare(b.lote?.nombre ?? "", "es"));
      return HttpResponse.json(agrupar(e.estado, ciclos, { id: cultivo.id, nombre: cultivo.nombre }, campana as number, true));
    }),

    http.get("*/api/establecimiento/gasto", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado } = e;
      const pedida = validarCampana(new URL(request.url).searchParams.get("campana"), false);
      if (pedida instanceof Response) return pedida;
      const campana = pedida ?? campanaDe(estado.hoy);
      const desde = `${campana}-05-01`, hasta = `${campana + 1}-04-30`;
      const dentro = (f: string) => f >= desde && f <= hasta;
      const ciclos = todosLosCiclos(estado).filter((c) => dentro(c.fecha_inicio));
      const conCultivo = ciclos.filter((c) => c.cultivo);
      const campanas = [...new Map(conCultivo.map((c) => [c.cultivo!.id, c.cultivo!])).values()]
        .map((cu) => agrupar(estado, conCultivo.filter((c) => c.cultivo!.id === cu.id), cu, campana, false)).sort((a, b) => Number(b.total_usd) - Number(a.total_usd));
      const enPreparacion = ciclos.filter((c) => !c.cultivo && c.estado === "en_preparacion");
      const desmontes = desmontesDe(estado, (d) => dentro(d.fecha));
      const produccion = suma([...campanas.map((c) => c.total_usd), ...enPreparacion.map((c) => c.total_usd)]);
      const desmUsd = suma(desmontes.map((d) => d.costo_usd));
      const usos = usosDe(estado, desde, hasta), usado = gastoUsos(usos);
      const total = produccion + desmUsd + usado.usd, ha = suma(conCultivo.map((c) => c.ha_limpias));
      const cuerpo: GastoEstablecimiento = {
        campana, nombre: `${campana}/${String(campana + 1).slice(2)}`, desde, hasta,
        produccion_usd: produccion === 0n ? "0" : aTexto(produccion, 2),
        desmontes_usd: desmUsd === 0n ? "0" : aTexto(desmUsd, 2), desmontes_ha: desmontes.length ? aTexto(suma(desmontes.map((d) => d.ha)), 2) : "0", ...usado.campos,
        total_usd: total === 0n ? "0" : aTexto(total, 2), ha: ha === 0n ? "0" : aTexto(ha, 2), total_ha_usd: porHa(suma(campanas.map((c) => c.total_usd)), ha),
        incompletas: ciclos.reduce((s, c) => s + c.incompletas, 0), pendientes: ciclos.flatMap((c) => c.pendientes), campanas, en_preparacion: enPreparacion,
        ...ivaConUsos(estado, deCiclos(estado, [...conCultivo, ...enPreparacion]), usos),
      };
      return HttpResponse.json(cuerpo);
    }),

    http.get("*/api/gasto", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado } = e;
      const url = new URL(request.url);
      const pDesde = url.searchParams.get("desde");
      if (!pDesde) return invalido("Falta la fecha desde.", "desde");
      const desde = validarFecha(pDesde, "desde");
      if (desde instanceof Response) return desde;
      const pHasta = url.searchParams.get("hasta");
      const hasta = pHasta ? validarFecha(pHasta, "hasta") : estado.hoy;
      if (hasta instanceof Response) return hasta;
      if (desde > hasta) return invalido("La fecha desde no puede ser posterior a la fecha hasta.", "desde");
      if (hasta > sumarDias(desde, 3 * 366)) return invalido("El período puede ser de hasta tres años.", "hasta");
      const loteId = url.searchParams.get("lote_id");
      const lote = loteId ? estado.lotes.find((l) => l.id === loteId) : null;
      if (loteId && !lote) return invalido("Ese lote no existe.", "lote_id");
      const labores = vigentes(estado).filter((l) => l.fecha >= desde && l.fecha <= hasta && (!lote || l.lote_id === lote.id));
      const activos = new Set(estado.campos.filter((c) => !c.archivado).map((c) => c.id));
      const ha = lote ? aBig(lote.ha_limpias, 2)! : suma(estado.lotes.filter((l) => activos.has(l.campo_id)).map((l) => l.ha_limpias));
      const servicios = suma(labores.map((l) => l.costos.costo_servicio_usd)), insumos = suma(labores.map((l) => l.costos.costo_insumos_usd));
      const desm = desmontesDe(estado, (d) => d.fecha >= desde && d.fecha <= hasta && (!lote || d.lote_id === lote.id));
      // Con lote, el desmonte viene aparte y no suma; sin lote es todo el establecimiento, con los desmontes.
      const desmUsd = lote ? 0n : suma(desm.map((d) => d.costo_usd));
      const usos = lote ? [] : usosDe(estado, desde, hasta), usado = gastoUsos(usos);
      const total = servicios + insumos + desmUsd + usado.usd;
      const cuerpo: GastoPeriodo = {
        desde, hasta, lote: lote ? { id: lote.id, nombre: lote.nombre, campo: estado.campos.find((c) => c.id === lote.campo_id)!.nombre } : null,
        servicios_usd: aTexto(servicios, 2), insumos_usd: aTexto(insumos, 2), embolsado_usd: "0", labores_usd: aTexto(servicios + insumos, 2),
        desmontes_usd: desmUsd === 0n ? "0" : aTexto(desmUsd, 2), ...usado.campos,
        total_usd: aTexto(total, 2), ha: aTexto(ha, 2), total_ha_usd: porHa(total, ha), labores: labores.length,
        incompletas: labores.filter((l) => l.costos.costo_incompleto).length, por_labor: porLaborDe(labores, ha), pendientes: pendientesDe(estado, labores),
        desmontes: lote ? desm : [], ...ivaDe(estado, labores),
      };
      return HttpResponse.json(cuerpo);
    }),
  ];
}
