// API simulada: labores y cierre de lote (docs/api-panel.md, "Labores"). Calcula costos y stock como la base
// (RN-10, RN-11, RN-13, RN-17, RN-32, RN-34 a RN-36), con aritmética exacta, y copia sus mensajes.
import { http, HttpResponse } from "msw";
import type { CambioLabor, CategoriaProducto, CostoReal, DatosLabor, Labor, Lote, RevisionLabor, TipoLabor, UnidadInsumo } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { formatearSinCeros } from "../../util/numeros";
import { esObjeto, horaArgentina, invalido, leerCuerpo, noExiste, quienDe, sinPermiso, validarFecha } from "./comun";
import { referenciaDe } from "./referencias";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { aLote } from "./campos";
import { ivaDeCostos, ivaDeLabores, muestraIva } from "./iva";
import { veCostos, stockDe } from "./productos";
import {
  CULTIVOS, TC_SIM, TIPOS_LABOR, nuevoId, valorA, type CatalogoSim, type CicloSim, type EstadoSim, type LaborSim, type LoteSim, type ProductoSim, type UsuarioSim,
} from "./estado";

/** Tipo de cambio fijo de la simulada (ARS por US$), si la labor es en pesos y no dice otro. */
// Toda carga en pesos usa el tipo de cambio actual: no se dice en la labor (RN-01, RN-16; decisión del 4/12/2026).
const TC = aBig(TC_SIM, 4)!;
const NO_SE_CARGA_TC = "El tipo de cambio no se carga: se usa el actual.";

const dmy = (f: string) => f.split("-").reverse().join("/");
const sinCeros = (t: string) => formatearSinCeros(t);

/** El año agrícola de la siembra va de mayo a abril (RN-31): "Soja 2026/27". */
function nombreCiclo(cultivo: string, fecha: string): string {
  const anio = Number(fecha.slice(0, 4));
  const inicio = Number(fecha.slice(5, 7)) >= 5 ? anio : anio - 1;
  return `${cultivo} ${inicio}/${String((inicio + 1) % 100).padStart(2, "0")}`;
}

interface Info {
  clave: string;
  producto: ProductoSim | null;
  catalogo: CatalogoSim | null;
  nombre: string;
  categoria: CategoriaProducto;
  unidad: string;
  cultivo_id: string | null;
  kg_por_bolsa: string | null;
  semillas_por_bolsa: number | null;
  precio: string | null;
  stock: bigint;
}

interface InsumoEv {
  info: Info;
  dosis_ha: string | null;
  unidad_dosis: string;
  cantidad: bigint; // en la unidad del producto, milésimas
  stock_despues: bigint;
  precio: bigint | null; // 4 decimales
  costo: bigint | null; // centavos
}

interface Evaluacion {
  lote: LoteSim;
  campoNombre: string;
  fecha: string;
  tipo: TipoLabor;
  ha: bigint; // 2 decimales
  cicloExistente: CicloSim | null;
  /** Lo cargado, ya con lo que la base completa: el tipo de cambio actual. */
  datos: Omit<DatosLabor, "costo_real"> & { costo_real: CostoReal | null };
  insumos: InsumoEv[];
  costos: LaborSim["costos"];
  avisos: string[];
}

function esTexto(v: unknown): v is string {
  return typeof v === "string";
}
const vacio = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim());

export function aLabor(estado: EstadoSim, l: LaborSim, u: UsuarioSim): Labor {
  const lote = estado.lotes.find((x) => x.id === l.lote_id)!;
  const campo = estado.campos.find((x) => x.id === lote.campo_id)!;
  const tipo = TIPOS_LABOR.find((t) => t.codigo === l.tipo)!;
  const actual = lote.ciclo?.id === l.ciclo_id ? lote.ciclo : undefined;
  const cerrado = lote.cerrados.find((k) => k.id === l.ciclo_id);
  const ciclo = actual ? { id: actual.id, nombre: actual.nombre, estado: actual.estado } : { id: l.ciclo_id, nombre: cerrado?.nombre ?? "", estado: "cerrado" as const };
  const ve = veCostos(estado, u);
  return {
    id: l.id, fecha: l.fecha, lote: { id: lote.id, nombre: lote.nombre, campo: campo.nombre }, ciclo,
    tipo: { codigo: tipo.codigo, nombre: l.resiembra ? "Resiembra" : tipo.nombre, equipo: tipo.equipo }, ha: l.ha, distancia_surcos_cm: l.distancia_surcos_cm, resiembra: !!l.resiembra, notas: l.notas ?? null, descripcion: l.descripcion,
    contratado: l.contratado, personal_propio: l.personal_propio,
    // El pago, la moneda, el tipo de cambio y el costo de los temporales no le llegan a quien no ve costos (RB-18).
    temporales: l.temporales && (ve ? l.temporales : { personas: l.temporales.personas, dias: l.temporales.dias }),
    insumos: l.insumos.map((i) => {
      const p = estado.productos.find((x) => x.id === i.producto_id)!;
      return {
        producto: { id: p.id, nombre: p.nombre, unidad: p.unidad }, dosis_ha: i.dosis_ha, unidad_dosis: i.unidad_dosis, cantidad_producto: i.cantidad_producto,
        ...(ve ? { precio_unitario_usd: i.precio_unitario, costo_usd: i.costo } : {}),
      };
    }),
    ...(ve ? { costos: { precio_servicio_ha_usd: l.costos.precio_servicio_ha_usd, costo_servicio_usd: l.costos.costo_servicio_usd, costo_insumos_usd: l.costos.costo_insumos_usd, costo_total_usd: l.costos.costo_total_usd, costo_total_ha_usd: l.costos.costo_total_ha_usd, costo_incompleto: l.costos.costo_incompleto, ...(muestraIva(estado, u) ? { iva: ivaDeLabores(estado, [l]) } : {}) }, costo_real: l.costo_real } : {}),
    origen: l.origen,
    creado_por: { id: l.creado_por, nombre: estado.usuarios[l.creado_por]?.nombre ?? null },
    creado_en: l.creado_en,
    // El dueño anula cualquiera; el encargado, solo las suyas; nadie si el ciclo está cerrado.
    puede_anular: ciclo.estado !== "cerrado" && (u.rol === "dueno" || l.creado_por === u.id),
  };
}

/** Como `cambios_de_labor` del backend: lo que cambia entre una labor y su corrección. */
export function cambiosDe(estado: EstadoSim, a: LaborSim, d: LaborSim, u: UsuarioSim): CambioLabor[] {
  const [antes, despues] = [aLabor(estado, a, u), aLabor(estado, d, u)];
  const comoSeHizo = (l: Labor) => (l.contratado ? "Servicio contratado" : l.tipo.codigo === "carpida" || l.tipo.codigo === "otra" ? null : "Servicio propio");
  const lote = (l: Labor) => (a.lote_id === d.lote_id ? null : `${l.lote.nombre} (${l.lote.campo})`);
  const surcos = (l: Labor) => l.distancia_surcos_cm && `${sinCeros(l.distancia_surcos_cm)} cm`;
  const plata = (n: string | null | undefined) => (n === null || n === undefined ? "sin costo" : `US$ ${sinCeros(n)}`);
  const porHa = (l: Labor) => (l.costos ? plata(l.costos.costo_servicio_usd && aTexto(mulDiv(aBig(l.costos.costo_servicio_usd, 2)!, 100n, aBig(l.ha, 2)!), 2)) : null);
  const pares: [string, string | null, string | null][] = [
    ["Labor", antes.tipo.nombre, despues.tipo.nombre], ["Lote", lote(antes), lote(despues)], ["Fecha", dmy(antes.fecha), dmy(despues.fecha)],
    ["Hectáreas", `${sinCeros(antes.ha)} ha`, `${sinCeros(despues.ha)} ha`], ["Entre surcos", surcos(antes), surcos(despues)],
    ["Notas", antes.notas, despues.notas], ["Qué se hizo", antes.descripcion, despues.descripcion], ["Cómo se hizo", comoSeHizo(antes), comoSeHizo(despues)],
  ];
  const nombres = new Map([...antes.insumos, ...despues.insumos].map((i) => [i.producto.id, i.producto.nombre]));
  for (const [id, nombre] of nombres) {
    const usado = (l: Labor) => l.insumos.filter((i) => i.producto.id === id)
      .map((i) => (i.dosis_ha ? `${sinCeros(i.dosis_ha)} ${i.unidad_dosis}/ha` : `${sinCeros(i.cantidad_producto)} ${i.producto.unidad} en total`)).join(" y ") || null;
    pares.push([nombre, usado(antes), usado(despues)]);
  }
  pares.push(["Costo del servicio por ha", porHa(antes), porHa(despues)]);
  if (antes.costos && despues.costos) pares.push(["Costo total", plata(antes.costos.costo_total_usd), plata(despues.costos.costo_total_usd)]);
  return pares.filter(([, x, y]) => x !== y).map(([dato, x, y]) => ({ dato, antes: x, despues: y }));
}

/** Como `repartir` del backend: partes proporcionales a las ha que suman exactamente el total. */
function repartir(total: bigint, ha: bigint[]): bigint[] {
  const suma = ha.reduce((s, h) => s + h, 0n);
  const partes = ha.map((h) => (total * h) / suma);
  const porResto = ha.map((_, n) => n).sort((a, b) => Number(((total * ha[b]) % suma) - ((total * ha[a]) % suma)) || a - b);
  const sobran = Number(total - partes.reduce((s, p) => s + p, 0n));
  for (const n of porResto.slice(0, sobran)) partes[n] += 1n;
  return partes;
}

export function handlersLabores(obtener: () => EstadoSim) {
  function infoDe(estado: EstadoSim, raw: Record<string, unknown>, base: string): Info | Response {
    const pid = esTexto(raw.producto_id) ? raw.producto_id : null;
    const cid = esTexto(raw.catalogo_id) ? raw.catalogo_id : null;
    if (!pid && !cid) return invalido("Falta el producto.", `${base}.producto_id`);
    const prod = pid ? estado.productos.find((p) => p.id === pid) : undefined;
    // Un producto del catálogo que el establecimiento ya copió se usa como propio.
    const cat = !pid && cid ? estado.catalogo.find((c) => c.id === cid) : undefined;
    const copia = cat ? estado.productos.find((p) => p.catalogo_id === cat.id) : undefined;
    const fuente = prod ?? copia ?? cat;
    if (!fuente) return invalido("El producto no existe.", `${base}.producto_id`);
    const propio = prod ?? copia ?? null;
    return {
      clave: propio?.id ?? `cat:${cat!.id}`, producto: propio, catalogo: propio ? null : cat!,
      nombre: fuente.nombre, categoria: fuente.categoria, unidad: fuente.unidad, cultivo_id: fuente.cultivo_id,
      kg_por_bolsa: fuente.kg_por_bolsa, semillas_por_bolsa: fuente.semillas_por_bolsa, precio: fuente.precio,
      stock: propio ? stockDe(estado, propio) : 0n,
    };
  }

  /** Valida y calcula todo sin escribir: lo que hacen `revisar` y `cargar`. */
  function evaluar(estado: EstadoSim, cuerpo: unknown, corrige?: LaborSim): Evaluacion | Response {
    if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
    const c = cuerpo;
    if (vacio(c.lote_id)) return invalido("Falta el lote.", "lote_id");
    const lote = estado.lotes.find((l) => l.id === c.lote_id);
    const campo = lote && estado.campos.find((x) => x.id === lote.campo_id);
    if (!lote || !campo) return invalido("El lote no existe.", "lote_id");
    if (vacio(c.fecha)) return invalido("Falta la fecha.", "fecha");
    const fecha = validarFecha(c.fecha, "fecha");
    if (fecha instanceof Response) return fecha;
    if (fecha > estado.hoy) return invalido("La fecha de la labor no puede ser futura.", "fecha");
    if (vacio(c.tipo)) return invalido("Falta el tipo de labor.", "tipo");
    const tipo = TIPOS_LABOR.find((t) => t.codigo === c.tipo);
    if (!tipo) return invalido("Ese tipo de labor no existe.", "tipo");
    if (vacio(c.ha)) return invalido("Faltan las ha.", "ha");
    if (!esTexto(c.ha)) return invalido('Las ha tienen que ir como texto, por ejemplo "12.5".', "ha");
    const ha = aBig(c.ha, 2);
    if (ha === null) return invalido("Las ha tienen que ser un número.", "ha");
    if (ha <= 0n) return invalido("Las ha tienen que ser más que cero.", "ha");

    const contratado = c.contratado === true;
    const costoReal = esObjeto(c.costo_real) ? c.costo_real : null;
    const esSiembra = tipo.codigo === "siembra";
    const cultivo = CULTIVOS.find((x) => x.id === c.cultivo_id);
    if (esSiembra && !cultivo) return invalido("Falta el cultivo de la siembra.", "cultivo_id");
    if (!esSiembra && !vacio(c.cultivo_id)) return invalido("El cultivo se indica solo en la siembra.", "cultivo_id");
    // Distancia entre surcos: opcional, en cm, solo en la siembra. No cambia costos ni stock.
    let distancia: string | null = null;
    if (!vacio(c.distancia_surcos_cm)) {
      const campoSurcos = "distancia_surcos_cm";
      if (!esTexto(c.distancia_surcos_cm)) return invalido('La distancia entre surcos tiene que ir como texto, por ejemplo "12.5".', campoSurcos);
      const exacta = aBig(c.distancia_surcos_cm, 4);
      if (exacta === null) return invalido("La distancia entre surcos tiene que ser un número.", campoSurcos);
      if (!esSiembra) return invalido("La distancia entre surcos se indica solo en la siembra.", campoSurcos);
      if (exacta < 15n * pot10(4) || exacta > 100n * pot10(4)) return invalido("La distancia entre surcos va de 15 a 100 cm.", campoSurcos);
      distancia = aTexto(aBig(c.distancia_surcos_cm, 1)!, 1);
    }
    const resiembra = c.resiembra === true;
    if (resiembra && !esSiembra) return invalido("La resiembra se indica solo en la siembra.", "resiembra");
    const notas = esTexto(c.notas) && c.notas.trim() ? c.notas.trim() : null;
    if (notas && !esSiembra) return invalido("Las notas se indican solo en la siembra.", "notas");
    if (notas && notas.length > 500) return invalido("Las notas pueden tener hasta 500 caracteres.", "notas");
    const descripcion = esTexto(c.descripcion) && c.descripcion.trim() ? c.descripcion.trim() : null;
    if (tipo.codigo === "otra" && !descripcion) return invalido('Una labor "otra" lleva una descripción de lo que se hizo.', "descripcion");
    // Desde el 17/12/2026 no se cargan temporales ni personal propio; la carpida y "otra" llevan el costo sin "contraté".
    if (!vacio(c.temporales)) return invalido("Los temporales ya no se cargan: la carpida manual va con el costo o con su precio por ha de referencia.", "temporales");
    if (c.personal_propio === true) return invalido("El personal propio ya no se carga: la carpida manual va con el costo o con su precio por ha de referencia.", "personal_propio");
    const sinContratar = tipo.costeo === "costo_dicho" || tipo.codigo === "carpida";
    if (!sinContratar && !contratado && costoReal && !corrige) return invalido("El costo real del servicio se carga solo si la labor fue contratada.", "costo_real");

    // costo real dicho
    let real: CostoReal | null = null;
    let realUsd: bigint | null = null; // centavos
    if (costoReal) {
      if (!esTexto(costoReal.importe) || aBig(costoReal.importe, 4) === null) return invalido("El importe tiene que ser un número.", "costo_real.importe");
      const imp = aBig(costoReal.importe, 4)!;
      if (imp < 0n) return invalido("El importe no puede ser negativo.", "costo_real.importe");
      if (costoReal.por !== "ha" && costoReal.por !== "total") return invalido("Elegí si el importe es por ha o total.", "costo_real.por");
      if (costoReal.moneda !== "USD" && costoReal.moneda !== "ARS") return invalido("Elegí la moneda del importe.", "costo_real.moneda");
      if (!vacio(costoReal.tipo_cambio)) return invalido(NO_SE_CARGA_TC, "costo_real.tipo_cambio");
      const base6 = costoReal.por === "ha" ? imp * ha : imp * 100n;
      realUsd = costoReal.moneda === "USD" ? mulDiv(base6, 1n, pot10(4)) : mulDiv(base6, 1n, TC);
      real = { importe: costoReal.importe, por: costoReal.por, moneda: costoReal.moneda, tipo_cambio: costoReal.moneda === "ARS" ? TC_SIM : null };
    }
    // Ciclo (RN-02): cerrados, otro ciclo abierto, ha del ciclo (RN-34).
    const ultimoCierre = lote.cerrados.reduce((m, x) => (x.fecha_cierre > m ? x.fecha_cierre : m), "");
    if (ultimoCierre && fecha < ultimoCierre) {
      const x = lote.cerrados.find((k) => fecha >= k.fecha_inicio && fecha < k.fecha_cierre) ?? lote.cerrados.find((k) => k.fecha_cierre === ultimoCierre)!;
      return invalido(`La labor del ${dmy(fecha)} cae en el ciclo de ${x.nombre} del lote, cerrado el ${dmy(x.fecha_cierre)}: solo el dueño puede reabrirlo.`, "fecha", "ciclo_cerrado");
    }
    const ciclo = lote.ciclo;
    if (esSiembra && ciclo?.estado === "abierto" && ciclo.cultivo?.id !== cultivo!.id) {
      return invalido(`El lote tiene abierto el ciclo de ${ciclo.nombre}: hay que cerrarlo antes de sembrar ${cultivo!.nombre}.`, "lote_id", "otro_ciclo_abierto");
    }
    const limpias = ciclo?.ha_limpias ?? lote.ha_limpias;
    if (ha > aBig(limpias, 2)!) {
      return invalido(`El lote tiene ${sinCeros(limpias)} ha limpias en este ciclo y la labor dice ${sinCeros(aTexto(ha, 2))} ha.`, "ha", "ha_de_mas");
    }

    // Insumos
    if (c.insumos !== undefined && !Array.isArray(c.insumos)) return invalido("El pedido no es válido.");
    const corrida = new Map<string, bigint>();
    const insumos: InsumoEv[] = [];
    for (const [i, raw] of ((c.insumos as unknown[] | undefined) ?? []).entries()) {
      const base = `insumos.${i}`;
      if (!esObjeto(raw)) return invalido("El pedido no es válido.");
      const info = infoDe(estado, raw, base);
      if (info instanceof Response) return info;
      // Lo que se cuenta por unidad no es insumo de una labor (RN-36): lo frena la base.
      if (info.unidad === "m") return invalido(`${info.nombre} se cuenta por metro: no es un insumo de una labor.`, `${base}.producto_id`);
      if (info.unidad === "unidad") {
        return invalido(info.categoria === "repuesto" ? "Los repuestos no son insumos de una labor: se cargan como uso de repuesto."
          : `${info.nombre} se cuenta por unidad: no es un insumo de una labor.`, `${base}.producto_id`);
      }
      if (info.categoria === "semilla" && (!esSiembra || info.cultivo_id !== cultivo!.id)) {
        return invalido(`La semilla ${info.nombre} solo se usa en una siembra de su cultivo.`, `${base}.producto_id`);
      }
      const hayDosis = !vacio(raw.dosis_ha);
      const hayCant = !vacio(raw.cantidad);
      if (hayDosis && hayCant) return invalido("Se carga la dosis por ha o la cantidad total, no las dos.", `${base}.dosis_ha`);
      if (!hayDosis && !hayCant) return invalido("Falta la dosis o la cantidad.", `${base}.dosis_ha`);
      const nombreCampo = hayDosis ? "dosis_ha" : "cantidad";
      const palabra = hayDosis ? "La dosis" : "La cantidad";
      const valor = raw[nombreCampo];
      if (!esTexto(valor)) return invalido(`${palabra} tiene que ir como texto, por ejemplo "12.5".`, `${base}.${nombreCampo}`);
      const n = aBig(valor, hayDosis ? 4 : 3);
      if (n === null) return invalido(`${palabra} tiene que ser un número.`, `${base}.${nombreCampo}`);
      if (n <= 0n) return invalido(`${palabra} tiene que ser más que cero.`, `${base}.${nombreCampo}`);
      const unidad = esTexto(raw.unidad) ? raw.unidad : "";
      const admitidas = info.categoria === "semilla" ? ["kg", "bolsa", "semilla"] : [info.unidad];
      if (!admitidas.includes(unidad)) return invalido(`${info.nombre} se carga en ${info.unidad}, no en ${unidad}.`, `${base}.unidad`);
      if (unidad === "semilla" && !info.semillas_por_bolsa) {
        return invalido(`${info.nombre} no tiene cargadas las semillas por bolsa: cargá la dosis en bolsas o en kg.`, `${base}.unidad`);
      }
      const total3 = hayDosis ? mulDiv(n, ha, pot10(3)) : n;
      let cantidad = total3;
      if (unidad === "kg" && info.categoria === "semilla") cantidad = mulDiv(total3, 100n, aBig(info.kg_por_bolsa!, 2)!);
      if (unidad === "semilla") cantidad = mulDiv(total3, 1n, BigInt(info.semillas_por_bolsa!));
      // Como la base: las bolsas van enteras, para arriba (decisión del 17/12/2026).
      if (info.unidad === "bolsa") cantidad = ((cantidad + 999n) / 1000n) * 1000n;
      if (cantidad === 0n) return invalido("La cantidad es demasiado chica.", `${base}.${nombreCampo}`);
      // Al editar, lo que ya estaba conserva el precio con que se cargó (RN-10).
      const usado = corrige?.insumos.find((x) => x.producto_id === info.producto?.id)?.precio_unitario ?? info.precio;
      const precio = usado === null ? null : aBig(usado, 4)!;
      const costo = precio === null ? null : mulDiv(cantidad, precio, pot10(5));
      const antes = corrida.get(info.clave) ?? info.stock;
      corrida.set(info.clave, antes - cantidad);
      insumos.push({ info, dosis_ha: hayDosis ? aTexto(n, 4) : null, unidad_dosis: unidad, cantidad, stock_despues: antes - cantidad, precio, costo });
    }

    // Costos (RN-10, RN-11, RN-17)
    const avisos: string[] = [];
    let servicio: bigint | null = null;
    let precioHa: bigint | null = null;
    let incompleto = false;
    if (tipo.costeo === "por_ha") {
      if ((contratado || sinContratar || corrige) && realUsd !== null) {
        servicio = realUsd;
        precioHa = mulDiv(realUsd, pot10(4), ha);
      } else {
        // Al editar sin un precio nuevo sigue el que tenía, salvo que cambie el tipo de labor (dueño, 28/12/2026).
        const igual = corrige && !corrige.costo_real && corrige.tipo === tipo.codigo;
        const ref = (igual && corrige.costos.precio_servicio_ha_usd) || valorA(estado, `servicio:${tipo.codigo}`);
        if (ref !== null) {
          precioHa = aBig(ref, 4)!;
          servicio = mulDiv(precioHa, ha, pot10(4));
        } else {
          incompleto = true;
          avisos.push(`No hay precio de referencia para ${tipo.nombre}: la labor queda con costo incompleto hasta que se cargue.`);
        }
      }
    } else if (realUsd !== null) {
      servicio = realUsd;
    } else {
      incompleto = true;
      avisos.push("La labor queda con costo incompleto: falta el costo de lo que se hizo.");
    }
    const sinPrecio = new Set<string>();
    for (const i of insumos) {
      if (i.precio === null && !sinPrecio.has(i.info.clave)) {
        sinPrecio.add(i.info.clave);
        incompleto = true;
        avisos.push(`${i.info.nombre} no tiene precio: la labor queda con costo incompleto hasta que el dueño lo cargue.`);
      }
    }
    // RN-32: el stock puede quedar negativo; se avisa y se marca para revisar.
    const vistos = new Set<string>();
    for (const i of insumos.slice().reverse()) {
      if (vistos.has(i.info.clave)) continue;
      vistos.add(i.info.clave);
      if (i.stock_despues < 0n) avisos.push(`Ojo: el stock de ${i.info.nombre} queda en ${sinCeros(aTexto(i.stock_despues, 3))} ${i.info.unidad === "bolsa" ? "bolsas" : i.info.unidad}.`);
    }

    const costoInsumos = insumos.reduce((s, i) => s + (i.costo ?? 0n), 0n);
    const total = (servicio ?? 0n) + costoInsumos;
    return {
      lote, campoNombre: campo.nombre, fecha, tipo, ha, cicloExistente: ciclo, insumos, avisos,
      datos: {
        lote_id: lote.id, fecha, tipo: tipo.codigo, ha: aTexto(ha, 2), cultivo_id: esSiembra ? cultivo!.id : null, distancia_surcos_cm: distancia, resiembra, notas, descripcion,
        contratado, costo_real: real, insumos: [],
      },
      costos: {
        precio_servicio_ha_usd: precioHa === null ? null : aTexto(precioHa, 4),
        costo_servicio_usd: servicio === null ? null : aTexto(servicio, 2),
        costo_insumos_usd: aTexto(costoInsumos, 2),
        costo_total_usd: aTexto(total, 2),
        costo_total_ha_usd: aTexto(mulDiv(total, 100n, ha), 2),
        costo_incompleto: incompleto,
      },
    };
  }

  function revision(estado: EstadoSim, u: UsuarioSim, ev: Evaluacion): RevisionLabor {
    const ve = veCostos(estado, u);
    const ciclo = ev.cicloExistente;
    return {
      lote: { id: ev.lote.id, nombre: ev.lote.nombre, campo: ev.campoNombre },
      fecha: ev.fecha,
      tipo: { codigo: ev.tipo.codigo, nombre: ev.datos.resiembra ? "Resiembra" : ev.tipo.nombre, equipo: ev.tipo.equipo },
      ha: aTexto(ev.ha, 2),
      distancia_surcos_cm: ev.datos.distancia_surcos_cm,
      resiembra: ev.datos.resiembra,
      notas: ev.datos.notas,
      ciclo: { nombre: ciclo?.nombre ?? "en preparación", ha_limpias: ciclo?.ha_limpias ?? ev.lote.ha_limpias, nuevo: ciclo === null },
      contratado: ev.datos.contratado,
      insumos: ev.insumos.map((i) => ({
        producto: { id: i.info.producto?.id ?? null, catalogo_id: i.info.catalogo?.id ?? i.info.producto?.catalogo_id ?? null, nombre: i.info.nombre, unidad: i.info.unidad as "l" },
        dosis_ha: i.dosis_ha, unidad_dosis: i.unidad_dosis as "l", cantidad_producto: aTexto(i.cantidad, 3), stock_despues: aTexto(i.stock_despues, 3),
        ...(ve ? { precio_unitario_usd: i.precio === null ? null : aTexto(i.precio, 4), costo_usd: i.costo === null ? null : aTexto(i.costo, 2) } : {}),
      })),
      ...(ve ? { costos: { ...ev.costos, ...(muestraIva(estado, u) ? { iva: ivaDeCostos(ev.insumos.map((i) => ({ producto: i.info, costo: i.costo === null ? null : aTexto(i.costo, 2) }))) } : {}) }, costo_real: ev.datos.costo_real } : {}),
      avisos: ev.avisos,
    };
  }

  /** Escribe lo evaluado: ciclo, productos copiados y la labor. */
  function anotar(estado: EstadoSim, u: UsuarioSim, ev: Evaluacion): LaborSim {
    const lote = ev.lote;
    // El ciclo: se crea en preparación con la primera labor; la siembra lo abre con su cultivo (RN-02).
    let ciclo = lote.ciclo;
    if (!ciclo) {
      ciclo = { id: nuevoId(), estado: "en_preparacion", nombre: "en preparación", cultivo: null, fecha_inicio: ev.fecha, ha_limpias: lote.ha_limpias };
    } else if (ev.fecha < ciclo.fecha_inicio) {
      ciclo = { ...ciclo, fecha_inicio: ev.fecha };
    }
    if (ev.tipo.codigo === "siembra") {
      const cultivo = CULTIVOS.find((c) => c.id === ev.datos.cultivo_id)!;
      ciclo = { ...ciclo, estado: "abierto", cultivo: { id: cultivo.id, nombre: cultivo.nombre }, nombre: nombreCiclo(cultivo.nombre, ev.fecha) };
    }
    lote.ciclo = ciclo;
    // Los productos del catálogo se copian al establecimiento al usarlos por primera vez (RF-03).
    const copias = new Map<string, ProductoSim>();
    const lineas = ev.insumos.map((i) => {
      let p = i.info.producto ?? copias.get(i.info.catalogo!.id);
      if (!p) {
        const c = i.info.catalogo!;
        p = { id: nuevoId(), catalogo_id: c.id, nombre: c.nombre, categoria: c.categoria, unidad: c.unidad, cultivo_id: c.cultivo_id, kg_por_bolsa: c.kg_por_bolsa, semillas_por_bolsa: c.semillas_por_bolsa, precio: c.precio, stock: "0.000" };
        estado.productos.push(p);
        copias.set(c.id, p);
      }
      return { producto_id: p.id, dosis_ha: i.dosis_ha, unidad_dosis: i.unidad_dosis as UnidadInsumo, cantidad_producto: aTexto(i.cantidad, 3), precio_unitario: i.precio === null ? null : aTexto(i.precio, 4), costo: i.costo === null ? null : aTexto(i.costo, 2) };
    });
    const nueva: LaborSim = {
      id: nuevoId(), fecha: ev.fecha, lote_id: lote.id, ciclo_id: ciclo.id, tipo: ev.tipo.codigo, ha: aTexto(ev.ha, 2),
      distancia_surcos_cm: ev.datos.distancia_surcos_cm, resiembra: ev.datos.resiembra, notas: ev.datos.notas, descripcion: ev.datos.descripcion, contratado: ev.datos.contratado, personal_propio: false,
      temporales: null, costo_real: ev.datos.costo_real, insumos: lineas, costos: ev.costos,
      origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
    };
    estado.labores.push(nueva);
    return nueva;
  }

  /**
   * La misma labor en varios lotes: se hace lote por lote sobre una copia del estado, así cada uno ve el stock que
   * dejó el anterior. Quien guarda aplica la copia; si algo falla, no queda nada.
   */
  async function varias(estado: EstadoSim, u: UsuarioSim, cuerpo: unknown) {
    if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
    const pedidos = Array.isArray(cuerpo.lotes) ? (cuerpo.lotes as { lote_id: string; ha: string }[]) : [];
    if (pedidos.length === 0) return invalido("Elegí al menos un lote.", "lotes");
    const copia = structuredClone(estado);
    const ha = pedidos.map((p) => aBig(p.ha, 2) ?? 0n);
    const haValidas = ha.every((h) => h > 0n);
    const insumos = (Array.isArray(cuerpo.insumos) ? cuerpo.insumos : []) as Record<string, unknown>[];
    const cantidades: (string[] | null)[] = [];
    for (const [k, i] of insumos.entries()) {
      const total = esTexto(i.cantidad) ? aBig(i.cantidad, 3) : null;
      if (total === null || total <= 0n || !haValidas) { cantidades.push(null); continue; }
      const info = infoDe(copia, i, `insumos.${k}`);
      if (info instanceof Response) return info;
      // Lo que se cuenta en bolsas se reparte en bolsas enteras; `porBolsa` en milésimas de la unidad dicha.
      const porBolsa = info.unidad !== "bolsa" ? null : i.unidad === "kg" ? aBig(info.kg_por_bolsa!, 3)!
        : i.unidad === "semilla" ? BigInt(info.semillas_por_bolsa!) * 1000n : 1000n;
      let partes: bigint[];
      if (porBolsa === null) partes = repartir(total, ha);
      else {
        const bolsas = (total + porBolsa - 1n) / porBolsa;
        const enteras = repartir(bolsas, ha);
        partes = enteras.map((b) => b * porBolsa);
        const mayor = enteras.indexOf(enteras.reduce((m, b) => (b > m ? b : m), 0n));
        if (partes.every((p) => p > 0n)) partes[mayor] += total - bolsas * porBolsa;
      }
      if (partes.some((p) => p <= 0n)) {
        return invalido(`No alcanza para los ${pedidos.length} lotes: ${porBolsa === null ? "la cantidad es muy chica" : "las bolsas van enteras"}. Cargá la dosis por ha o cada lote por separado.`, `insumos.${k}.cantidad`);
      }
      cantidades.push(partes.map((p) => aTexto(p, 3)));
    }
    const real = esObjeto(cuerpo.costo_real) ? cuerpo.costo_real : null;
    const totalCosto = real && real.por === "total" && esTexto(real.importe) ? aBig(real.importe, 2) : null;
    const costos = totalCosto === null || !haValidas ? null : repartir(totalCosto, ha).map((p) => aTexto(p, 2));
    const labores: LaborSim[] = [];
    const revisiones: RevisionLabor[] = [];
    for (const [n, p] of pedidos.entries()) {
      const ev = evaluar(copia, {
        ...cuerpo, lote_id: p.lote_id, ha: p.ha,
        costo_real: costos ? { ...real, importe: costos[n] } : cuerpo.costo_real,
        insumos: insumos.map((i, k) => (cantidades[k] ? { ...i, cantidad: cantidades[k]![n] } : i)),
      });
      if (ev instanceof Response) {
        const e = (await ev.json()) as { mensaje: string; campo?: string; codigo?: string };
        const delLote = e.codigo === "ha_de_mas" || e.codigo === "otro_ciclo_abierto" || e.codigo === "ciclo_cerrado" || e.campo === "lote_id" || e.campo === "ha";
        const lote = copia.lotes.find((l) => l.id === p.lote_id);
        const nombre = lote && `${lote.nombre} (${copia.campos.find((c) => c.id === lote.campo_id)!.nombre})`;
        if (!delLote) return invalido(e.mensaje, e.campo, e.codigo);
        const campo = e.codigo === "ciclo_cerrado" ? e.campo : `lotes.${n}.${e.codigo === "ha_de_mas" ? "ha" : e.codigo === "otro_ciclo_abierto" ? "lote_id" : e.campo}`;
        return invalido(nombre ? `${nombre}: ${e.mensaje}` : e.mensaje, campo, e.codigo);
      }
      revisiones.push(revision(copia, u, ev));
      labores.push(anotar(copia, u, ev));
    }
    // Los avisos, juntos: el de stock una vez por producto, con lo que queda después de todos los lotes.
    const stock = new Map<string, string>();
    const otros = new Set<string>();
    for (const a of revisiones.flatMap((r) => r.avisos)) {
      if (a.startsWith("Ojo: el stock de ")) stock.set(a.split(" queda en ")[0], a);
      else otros.add(a);
    }
    return { copia, labores, revisiones: revisiones.map((r) => ({ ...r, avisos: [] })), avisos: [...stock.values(), ...otros] };
  }

  /** Editar: sobre una copia del estado se anula la labor y se carga corregida, como el backend. */
  function editar(estado: EstadoSim, u: UsuarioSim, id: string, cuerpo: unknown) {
    const copia = structuredClone(estado);
    const antes = copia.labores.find((x) => x.id === id && !x.anulada_en);
    if (!antes) return noExiste("La labor no existe o ya está anulada.");
    if (u.rol !== "dueno" && antes.creado_por !== u.id) return sinPermiso("Solo podés anular las labores que cargaste vos.");
    if (!aLabor(copia, antes, u).puede_anular) return invalido("La labor es de un ciclo cerrado: solo se edita si el dueño lo reabre.", undefined, "ciclo_cerrado");
    if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
    Object.assign(antes, { anulada_en: horaArgentina(), anulada_por: u.id, motivo_anulacion: "Editada" });
    const guardado = antes.costo_real && { importe: antes.costo_real.importe, por: antes.costo_real.por, moneda: antes.costo_real.moneda };
    const ev = evaluar(copia, cuerpo.mantener_costo === true || (!cuerpo.costo_real && !veCostos(estado, u)) ? { ...cuerpo, costo_real: cuerpo.tipo === antes.tipo ? guardado : null } : cuerpo, antes);
    if (ev instanceof Response) return ev;
    const r = revision(copia, u, ev);
    const nueva = anotar(copia, u, ev);
    nueva.corrige_id = antes.id;
    const cambios = cambiosDe(copia, antes, nueva, u);
    if (cambios.length === 0) return invalido("No cambiaste nada.");
    return { copia, nueva, revision: { ...r, cambios }, avisos: ev.avisos };
  }

  const entrar = (request: Request) => {
    const estado = obtener();
    const u = quienDe(estado, request);
    return u instanceof Response ? u : { estado, u };
  };

  return [
    http.post("*/api/labores/revisar", async ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const ev = evaluar(e.estado, await leerCuerpo(request));
      if (ev instanceof Response) return ev;
      return HttpResponse.json(revision(e.estado, e.u, ev));
    }),

    http.post("*/api/labores", async ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado, u } = e;
      const clave = request.headers.get("Idempotency-Key");
      const ya = clave ? estado.claves[`${u.id}:${clave}`] : undefined;
      if (ya) return HttpResponse.json({ ...aLabor(estado, estado.labores.find((x) => x.id === ya)!, u), avisos: [] }, { status: 201 });
      const cuerpo = await leerCuerpo(request);
      const ev = evaluar(estado, cuerpo);
      if (ev instanceof Response) return ev;
      const nueva = anotar(estado, u, ev);
      if (clave) estado.claves[`${u.id}:${clave}`] = nueva.id;
      return HttpResponse.json({ ...aLabor(estado, nueva, u), avisos: ev.avisos }, { status: 201 });
    }),

    http.post("*/api/labores/:id/editar/revisar", async ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const r = editar(e.estado, e.u, String(params.id), await leerCuerpo(request));
      return r instanceof Response ? r : HttpResponse.json(r.revision);
    }),

    http.post("*/api/labores/:id/editar", async ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado, u } = e;
      const clave = `${u.id}:${request.headers.get("Idempotency-Key")}`;
      const ya = estado.labores.find((x) => x.id === estado.claves[clave]);
      if (ya) return HttpResponse.json({ ...aLabor(estado, ya, u), avisos: [] });
      const r = editar(estado, u, String(params.id), await leerCuerpo(request));
      if (r instanceof Response) return r;
      Object.assign(estado, r.copia);
      estado.claves[clave] = r.nueva.id;
      return HttpResponse.json({ ...aLabor(estado, r.nueva, u), avisos: r.avisos });
    }),

    http.post("*/api/labores/varias/revisar", async ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const r = await varias(e.estado, e.u, await leerCuerpo(request));
      if (r instanceof Response) return r;
      return HttpResponse.json({ labores: r.revisiones, avisos: r.avisos });
    }),

    http.post("*/api/labores/varias", async ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado, u } = e;
      const clave = request.headers.get("Idempotency-Key");
      const ya = clave ? estado.claves[`${u.id}:${clave}`] : undefined;
      const responder = (ids: string[], avisos: string[]) =>
        HttpResponse.json({ labores: ids.map((id) => aLabor(estado, estado.labores.find((x) => x.id === id)!, u)), avisos }, { status: 201 });
      if (ya) return responder(ya.split(","), []);
      const r = await varias(estado, u, await leerCuerpo(request));
      if (r instanceof Response) return r;
      Object.assign(estado, r.copia);
      const ids = r.labores.map((l) => l.id);
      if (clave) estado.claves[`${u.id}:${clave}`] = ids.join(",");
      return responder(ids, r.avisos);
    }),

    http.get("*/api/labores", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado, u } = e;
      const url = new URL(request.url);
      const pHasta = url.searchParams.get("hasta");
      const hasta = pHasta ? validarFecha(pHasta, "hasta") : estado.hoy;
      if (hasta instanceof Response) return hasta;
      const pDesde = url.searchParams.get("desde");
      const desde = pDesde ? validarFecha(pDesde, "desde") : sumarDias(hasta, -30);
      if (desde instanceof Response) return desde;
      if (desde > hasta) return invalido("La fecha desde no puede ser posterior a la fecha hasta.", "desde");
      const lote = url.searchParams.get("lote_id");
      const lista = estado.labores
        .filter((l) => !l.anulada_en && l.fecha >= desde && l.fecha <= hasta && (!lote || l.lote_id === lote))
        .sort((a, b) => (a.fecha === b.fecha ? b.creado_en.localeCompare(a.creado_en) : b.fecha.localeCompare(a.fecha)));
      return HttpResponse.json({ desde, hasta, labores: lista.map((l) => aLabor(estado, l, u)) });
    }),

    http.post("*/api/labores/:id/anular", async ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado, u } = e;
      const l = estado.labores.find((x) => x.id === params.id && !x.anulada_en);
      if (!l) return noExiste("La labor no existe o ya está anulada.");
      if (u.rol !== "dueno" && l.creado_por !== u.id) return sinPermiso("Solo podés anular las labores que cargaste vos.");
      const vista = aLabor(estado, l, u);
      if (vista.ciclo.estado === "cerrado") {
        return invalido(`La labor es del ciclo de ${vista.ciclo.nombre}, que está cerrado: solo se anula si el dueño lo reabre.`, undefined, "ciclo_cerrado");
      }
      const cuerpo = await leerCuerpo(request);
      const motivo = esObjeto(cuerpo) ? cuerpo.motivo : undefined;
      if (motivo !== undefined && motivo !== null && typeof motivo !== "string") return invalido("El motivo tiene que ser un texto.", "motivo");
      l.anulada_en = horaArgentina();
      l.anulada_por = u.id;
      l.motivo_anulacion = typeof motivo === "string" && motivo.trim() ? motivo : null;
      return new HttpResponse(null, { status: 204 });
    }),

    http.post("*/api/lotes/:id/cerrar", async ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado } = e;
      const lote = estado.lotes.find((x) => x.id === params.id);
      if (!lote) return noExiste("El lote no existe.");
      const cuerpo = await leerCuerpo(request);
      const raw = esObjeto(cuerpo) ? cuerpo.fecha : undefined;
      if (vacio(raw)) return invalido("Falta la fecha.", "fecha");
      const fecha = validarFecha(raw, "fecha");
      if (fecha instanceof Response) return fecha;
      const ciclo = lote.ciclo;
      if (!ciclo) return invalido("El lote no tiene un ciclo abierto para cerrar.", "fecha", "sin_ciclo_abierto");
      if (fecha < ciclo.fecha_inicio) return invalido(`El ciclo de ${ciclo.nombre} empezó el ${dmy(ciclo.fecha_inicio)}: no se puede cerrar antes.`, "fecha");
      const ultima = estado.labores.filter((l) => l.ciclo_id === ciclo.id && !l.anulada_en).reduce((m, l) => (l.fecha > m ? l.fecha : m), "");
      if (ultima && fecha < ultima) {
        return invalido(`El ciclo de ${ciclo.nombre} tiene labores hasta el ${dmy(ultima)}: no se puede cerrar antes.`, "fecha", "labores_posteriores");
      }
      if (fecha > estado.hoy) return invalido("La fecha de cierre no puede ser futura.", "fecha");
      lote.cerrados.push({ id: ciclo.id, nombre: ciclo.nombre, fecha_inicio: ciclo.fecha_inicio, fecha_cierre: fecha, ha_limpias: ciclo.ha_limpias, referencia: ciclo.cultivo ? referenciaDe(estado, ciclo.cultivo) : undefined });
      lote.ciclo = null;
      return HttpResponse.json(aLote(lote, estado) satisfies Lote);
    }),
  ];
}

