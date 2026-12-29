// API simulada: cosecha y granos (docs/api-panel.md, "Cosecha y granos"). Las reglas de carga y los mensajes son los de
// micampo/operaciones/granos.py. Simplificaciones: lo que sale de una silobolsa se reparte según todo lo que entró, no
// calcula el margen (va en null), toma los precios en dólares y no busca cosechas repetidas.
import { http, HttpResponse } from "msw";
import type { CargaGrano, DeCampana, Granos, OpcionesCosecha, ResultadoLote, SilobolsaConGrano } from "../tipos";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto, mulDiv } from "./decimal";
import { CULTIVOS, nuevoId, normalizarEscala, type EstadoSim, type GranoSim, type SilobolsaSim, type UsuarioSim } from "./estado";

const ESCALA = 5;
const MAXIMO = "20000";
const sinCeros = (t: string) => (t.includes(".") ? t.replace(/\.?0+$/, "") : t);
const normalizar = (t: string) => t.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim().replace(/\s+/g, " ");
const visible = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim() : null);
const big = (t: string) => aBig(t, ESCALA)!;
const texto = (n: bigint) => sinCeros(aTexto(n, ESCALA));
const sumar = (ns: bigint[]) => ns.reduce((a, b) => a + b, 0n);
const conRotulo = (nombre: string) => (/^silo ?bolsa\b/i.test(nombre) ? nombre : `Silobolsa ${nombre}`);
const veTodo = (e: EstadoSim, u: UsuarioSim) => u.rol === "dueno" || e.establecimiento.visibilidad_encargado === "todo";

const vigentes = (e: EstadoSim) => e.movimientos.filter((m) => !m.anulada_en);
const cultivoDe = (id: string) => { const c = CULTIVOS.find((x) => x.id === id)!; return { id: c.id, nombre: c.nombre }; };
const loteDe = (e: EstadoSim, id: string | null) => {
  const l = e.lotes.find((x) => x.id === id);
  return l ? { id: l.id, nombre: l.nombre, campo: e.campos.find((c) => c.id === l.campo_id)!.nombre } : null;
};

/** Lo que entró a la bolsa, por lote: lo que se le puso al armarla y las cosechas. */
function entradas(e: EstadoSim, s: SilobolsaSim) {
  const partes = new Map<string | null, bigint>();
  const poner = (lote: string | null, t: string) => partes.set(lote, (partes.get(lote) ?? 0n) + big(t));
  if (s.toneladas !== "0") poner(s.lote_origen_id, s.toneladas);
  for (const m of vigentes(e)) if (m.tipo === "cosecha" && m.silobolsa_id === s.id) poner(m.lote_id, m.toneladas);
  return partes;
}

/** Lo que tiene hoy la silobolsa. */
export const enBolsa = (e: EstadoSim, s: SilobolsaSim) =>
  sumar([...entradas(e, s).values()]) - sumar(vigentes(e).filter((m) => m.tipo !== "cosecha" && m.silobolsa_id === s.id).map((m) => big(m.toneladas)));

const enAcopio = (e: EstadoSim, acopio: string, cultivo: string) => sumar(vigentes(e).filter((m) => m.acopio_id === acopio && m.cultivo_id === cultivo)
  .map((m) => (m.tipo === "cosecha" || m.tipo === "envio" ? big(m.toneladas) : -big(m.toneladas))));

/** "2026/27", del nombre del ciclo del lote; null si no se sabe el lote o tiene otro grano. */
function campanaDe(e: EstadoSim, lote: string | null, cultivo: string): string | null {
  const ciclo = e.lotes.find((l) => l.id === lote)?.ciclo;
  return ciclo?.cultivo?.id === cultivo ? /\d{4}\/\d{2}$/.exec(ciclo.nombre)?.[0] ?? null : null;
}

function porCampana(partes: [string | null, bigint][]): DeCampana[] {
  const suma = new Map<string | null, bigint>();
  for (const [campana, t] of partes) suma.set(campana, (suma.get(campana) ?? 0n) + t);
  return [...suma].filter(([, t]) => t !== 0n).sort(([a], [b]) => (b ?? "").localeCompare(a ?? "")).map(([campana, t]) => ({ campana, toneladas: texto(t) }));
}

/** De un acopio, según las cosechas y los envíos que le entraron. */
const campanasDelAcopio = (e: EstadoSim, acopio: string, cultivo: string, hay: bigint) => {
  const suyos = vigentes(e).filter((m) => m.acopio_id === acopio && m.cultivo_id === cultivo && (m.tipo === "cosecha" || m.tipo === "envio"));
  const total = sumar(suyos.map((m) => big(m.toneladas)));
  const delEnvio = (m: GranoSim) => [...entradas(e, e.silobolsas.find((s) => s.id === m.silobolsa_id)!).keys()][0];
  return total === 0n ? porCampana([[null, hay]]) : porCampana(suyos.map((m) => [campanaDe(e, m.tipo === "cosecha" ? m.lote_id : delEnvio(m), cultivo), mulDiv(big(m.toneladas), hay, total)]));
};

export function totalesDeGranos(silobolsas: SilobolsaConGrano[], acopios: Granos["acopios"]) {
  const suma = new Map<string, { cultivo: SilobolsaConGrano["cultivo"]; campana: string | null; s: bigint; a: bigint; silobolsas: number }>();
  const de = (cultivo: SilobolsaConGrano["cultivo"], campana: string | null) => {
    const clave = `${cultivo.id} ${campana}`;
    return suma.get(clave) ?? suma.set(clave, { cultivo, campana, s: 0n, a: 0n, silobolsas: 0 }).get(clave)!;
  };
  for (const b of silobolsas) for (const c of b.campanas) { const x = de(b.cultivo, c.campana); x.s += big(c.toneladas); x.silobolsas++; }
  for (const b of acopios) for (const c of b.campanas) de(b.cultivo, c.campana).a += big(c.toneladas);
  const delGrano = (id: string) => sumar([...suma.values()].filter((x) => x.cultivo.id === id).map((x) => x.s + x.a));
  return [...suma.values()].sort((a, b) => {
    const [x, y] = [delGrano(a.cultivo.id), delGrano(b.cultivo.id)];
    return x !== y ? (x < y ? 1 : -1) : a.cultivo.nombre.localeCompare(b.cultivo.nombre, "es") || (b.campana ?? "").localeCompare(a.campana ?? "");
  });
}

export function bolsas(e: EstadoSim, cultivo?: string): SilobolsaConGrano[] {
  return e.silobolsas.filter((s) => !s.anulada_en && (!cultivo || s.cultivo_id === cultivo)).map((s) => ({ s, hay: enBolsa(e, s) })).filter(({ hay }) => hay !== 0n)
    .sort((a, b) => b.s.fecha.localeCompare(a.s.fecha) || b.s.creado_en.localeCompare(a.s.creado_en) || b.s.id.localeCompare(a.s.id))
    .map(({ s, hay }) => {
      const partes = entradas(e, s);
      const total = sumar([...partes.values()]);
      const donde = loteDe(e, s.lote_id);
      return {
        id: s.id, nombre: s.nombre, cultivo: cultivoDe(s.cultivo_id), fecha: s.fecha, donde: donde && { nombre: donde.nombre, campo: donde.campo }, toneladas: texto(hay), faltante: texto(hay < 0n ? -hay : 0n),
        campanas: porCampana([...partes].map(([id, t]) => [campanaDe(e, id, s.cultivo_id), mulDiv(t, hay, total)])),
        lotes: [...partes].sort((a, b) => (a[1] < b[1] ? 1 : -1)).map(([id, t]) => {
          const l = loteDe(e, id);
          return { id: l?.id ?? null, nombre: l?.nombre ?? null, campo: l?.campo ?? null, toneladas: texto(mulDiv(t, hay, total)) };
        }),
      };
    });
}

/** "Casa-01": el lugar y el número que sigue. */
function nombreSiguiente(e: EstadoSim, lugar: string): string {
  const n = e.silobolsas.filter((s) => !s.anulada_en).map((s) => normalizar(s.nombre)).filter((x) => x.startsWith(`${normalizar(lugar)}-`))
    .map((x) => Number(x.slice(lugar.length + 1))).filter((x) => Number.isInteger(x));
  return `${lugar}-${String(Math.max(0, ...n) + 1).padStart(2, "0")}`;
}

/** El último ciclo sembrado del lote, también si ya se cerró. */
function cicloDe(e: EstadoSim, loteId: string) {
  const c = e.lotes.find((l) => l.id === loteId)?.ciclo;
  return c?.cultivo && c.estado !== "en_preparacion" ? { id: c.id, nombre: c.nombre, ha: c.ha_limpias, cultivo: c.cultivo } : null;
}

function resultado(e: EstadoSim, u: UsuarioSim, loteId: string): ResultadoLote | null {
  const c = cicloDe(e, loteId);
  const suyas = vigentes(e).filter((m) => m.tipo === "cosecha" && m.ciclo_id === c?.id);
  if (!c || suyas.length === 0) return null;
  const total = sumar(suyas.map((m) => big(m.toneladas)));
  const vendido = suyas.filter((m) => m.vendido);
  return {
    ciclo: { id: c.id, nombre: c.nombre }, ha: c.ha, cosechado: texto(total), rinde: aTexto(mulDiv(total, 1000n, big(c.ha)), 0),
    vendido: texto(sumar(vendido.map((m) => big(m.toneladas)))), vendido_sin_precio: texto(sumar(vendido.filter((m) => !m.precio).map((m) => big(m.toneladas)))),
    alquiler: "0", ajustado: "0", guardado: texto(sumar(suyas.filter((m) => !m.vendido).map((m) => big(m.toneladas)))),
    precio_promedio_t: null, precio_referencia_t: null, margen: null, faltan: veTodo(e, u) ? ["precio"] : [],
  };
}

export function aGrano(e: EstadoSim, m: GranoSim, u: UsuarioSim): CargaGrano {
  const cultivo = cultivoDe(m.cultivo_id).nombre;
  const silobolsa = e.silobolsas.find((s) => s.id === m.silobolsa_id)?.nombre ?? null;
  const acopio = e.acopios.find((a) => a.id === m.acopio_id)?.nombre ?? null;
  const lote = loteDe(e, m.lote_id);
  const campo = lote?.campo ?? e.campos.find((c) => c.id === m.campo_id)?.nombre ?? null;
  const cuanto = `${m.toneladas.replace(".", ",")} t de ${cultivo.toLowerCase()}`;
  const bolsa = silobolsa && `la ${conRotulo(silobolsa)}`;
  const comprador = m.comprador && veTodo(e, u) ? ` a ${m.comprador}` : "";
  const frases: Record<GranoSim["tipo"], string> = {
    cosecha: m.vendido ? `Cosecha de ${cuanto}, vendidas${comprador}` : `Cosecha de ${cuanto} a ${bolsa ?? acopio}`,
    envio: `Envío de ${cuanto} de ${bolsa} a ${acopio}`, venta: `Venta de ${cuanto} de ${bolsa ?? acopio}${comprador}`,
    alquiler: `Alquiler de ${campo} con ${cuanto} de ${bolsa ?? acopio}`, ajuste: `Salida de ${cuanto} de ${bolsa ?? acopio}, sin venta${m.motivo ? `: ${m.motivo}` : ""}`, vaciado: `${conRotulo(silobolsa ?? "")} vacía: salieron del stock ${cuanto}`,
  };
  return {
    id: m.id, tipo: m.tipo, fecha: m.fecha, cultivo, toneladas: m.toneladas, que_fue: frases[m.tipo], lote, campo, silobolsa, acopio, vendido: m.vendido,
    precio_t: veTodo(e, u) ? m.precio : null, condicion: veTodo(e, u) ? m.condicion : null, comprador: veTodo(e, u) ? m.comprador : null, humedad: m.humedad, origen: m.origen, revisar: false,
    precio_dicho_t: null, precio_tipo_cambio: null, motivo: m.motivo ?? null, camiones: null, patente: null, carta_porte: null, kg_brutos: null, tara_kg: null,
    creado_por: { id: m.creado_por, nombre: e.usuarios[m.creado_por]?.nombre ?? null }, creado_en: m.creado_en,
    puede_anular: u.rol === "dueno" || m.creado_por === u.id, anulada: !!m.anulada_en,
  };
}

/** Las toneladas de una carga, o el error. */
function toneladasDe(v: unknown): string | Response {
  if (!visible(v)) return invalido("Falta la cantidad.", "toneladas");
  const t = aBig(String(v), ESCALA);
  if (t === null) return invalido("La cantidad tiene que ser un número.", "toneladas");
  if (t <= 0n) return invalido("La cantidad tiene que ser más que cero.", "toneladas");
  if (t > big(MAXIMO)) return invalido("Son demasiadas toneladas para una sola carga. ¿No serán kilos?", "toneladas", "parecen_kilos");
  return texto(t);
}

function venta(c: Record<string, unknown>): Pick<GranoSim, "vendido" | "precio" | "condicion" | "comprador"> | Response {
  const precio = visible(c.precio_t) ? normalizarEscala(String(c.precio_t), 4) : null;
  if (visible(c.precio_t) && (!precio || Number(precio) <= 0)) return invalido("El precio tiene que ser más que cero.", "precio");
  if (![undefined, null, 1, 2].includes(c.condicion as number)) return invalido("La condición es 1 o 2.", "condicion");
  return { vendido: true, precio: precio && sinCeros(precio), condicion: (c.condicion as number) ?? 1, comprador: visible(c.comprador) };
}

/** Uno de la lista o, por su nombre, el que ya está o uno nuevo. */
function acopioDe(e: EstadoSim, id: unknown, nombre: unknown): string | null {
  if (id) return e.acopios.some((a) => a.id === id) ? String(id) : null;
  const n = visible(nombre);
  if (!n) return null;
  const esta = e.acopios.find((a) => normalizar(a.nombre) === normalizar(n));
  if (esta) return esta.id;
  e.acopios.push({ id: nuevoId(), nombre: n });
  return e.acopios.at(-1)!.id;
}

const SIN_VENTA = { vendido: false, precio: null, condicion: null, comprador: null };

export function handlersGranos(estado: () => EstadoSim) {
  const nuevo = (u: UsuarioSim, m: Pick<GranoSim, "tipo" | "fecha" | "cultivo_id" | "toneladas"> & Partial<GranoSim>): GranoSim => ({
    lote_id: null, ciclo_id: null, silobolsa_id: null, acopio_id: null, campo_id: null, ...SIN_VENTA, humedad: null, ...m,
    id: nuevoId(), origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
  });
  /** La fecha de una carga: que exista y que no sea futura. */
  const fechaDe = (v: unknown, que: string): string | Response => {
    const f = validarFecha(v, "fecha");
    return f instanceof Response || f <= estado().hoy ? f : invalido(`La fecha ${que} no puede ser futura.`, "fecha");
  };
  const conClave = (request: Request, u: UsuarioSim) => { const c = request.headers.get("Idempotency-Key"); return c && `${u.id}:${c}`; };
  const respuestaCosecha = (e: EstadoSim, u: UsuarioSim, ids: string[]) => {
    const cargas = ids.map((id) => e.movimientos.find((m) => m.id === id)!);
    return HttpResponse.json({ cargas: cargas.map((m) => aGrano(e, m, u)), resultado: resultado(e, u, cargas[0].lote_id!) }, { status: 201 });
  };

  return [
    http.get("*/api/granos", ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const acopios = e.acopios.flatMap((a) => CULTIVOS.map((c) => ({ acopio: a, cultivo: cultivoDe(c.id), t: enAcopio(e, a.id, c.id) }))).filter((x) => x.t !== 0n);
      const silobolsas = bolsas(e);
      const enAcopios = acopios.map(({ acopio, cultivo, t }) => ({ acopio, cultivo, toneladas: texto(t), faltante: texto(t < 0n ? -t : 0n), campanas: campanasDelAcopio(e, acopio.id, cultivo.id, t) }));
      const cuerpo: Granos = {
        silobolsas, acopios: enAcopios,
        totales: totalesDeGranos(silobolsas, enAcopios).map((x) => ({ cultivo: x.cultivo, campana: x.campana, toneladas: texto(x.s + x.a), en_silobolsas: texto(x.s), en_acopios: texto(x.a) })),
        sin_precio: vigentes(e).filter((m) => m.vendido && !m.precio).map((m) => {
          const g = aGrano(e, m, u);
          return { id: g.id, fecha: g.fecha, cultivo: g.cultivo, toneladas: g.toneladas, de: g.silobolsa ? conRotulo(g.silobolsa) : g.acopio ?? g.lote!.nombre, comprador: g.comprador, condicion: g.condicion };
        }),
        lista_acopios: e.acopios,
      };
      return HttpResponse.json(cuerpo);
    }),

    http.get("*/api/cosechas/opciones", ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const id = new URL(request.url).searchParams.get("lote_id") ?? "";
      const lote = loteDe(e, id);
      if (!lote) return noExiste("El lote no existe.");
      const ciclo = cicloDe(e, id);
      if (!ciclo) return invalido("Ese lote no tiene la siembra cargada. Cargala primero y después cargá la cosecha.", "lote_id", "ciclo_sin_siembra");
      const r = resultado(e, u, id);
      return HttpResponse.json({
        ciclo, cosechado: r?.cosechado ?? "0", rinde: r?.rinde ?? null, silobolsas: bolsas(e, ciclo.cultivo.id),
        nombre_en_lote: nombreSiguiente(e, lote.campo), nombre_en_casa: nombreSiguiente(e, "Casa"), acopios: e.acopios,
        vacias: e.productos.filter((p) => p.categoria === "silobolsa").map((p) => ({ id: p.id, nombre: p.nombre, stock: sinCeros(p.stock) })),
      } satisfies OpcionesCosecha);
    }),

    http.get("*/api/lotes/:id/cosecha", ({ request, params }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      return loteDe(e, String(params.id)) ? HttpResponse.json({ resultado: resultado(e, u, String(params.id)) }) : noExiste("El lote no existe.");
    }),

    http.post("*/api/cosechas", async ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const clave = conClave(request, u);
      if (clave && e.claves[clave]) return respuestaCosecha(e, u, e.claves[clave].split(","));
      const c = await leerCuerpo(request);
      if (!esObjeto(c)) return invalido("El pedido no es válido.");
      const fecha = fechaDe(c.fecha, "de la cosecha");
      if (fecha instanceof Response) return fecha;
      const loteId = String(c.lote_id ?? "");
      if (!loteId) return invalido("Elegí el lote.", "lote_id");
      const ciclo = cicloDe(e, loteId);
      if (!ciclo) return invalido("Ese lote no tiene la siembra cargada. Cargala primero y después cargá la cosecha.", "lote_id", "ciclo_sin_siembra");
      if (c.ciclo_id && c.ciclo_id !== ciclo.id) return invalido(`Ese día el lote tiene ${ciclo.cultivo.nombre.toLowerCase()}, no lo que mostraba la pantalla. Fijate de nuevo.`, "lote_id", "ciclo_cambio");
      if (!Array.isArray(c.partes) || c.partes.length === 0) return invalido("Decí cuánto salió y a dónde fue.", "partes");
      const humedad = visible(c.humedad) ? normalizarEscala(String(c.humedad), 1) : null;
      if (visible(c.humedad) && (!humedad || aBig(humedad, 1)! >= 1000n)) return invalido("La humedad tiene que ser menos de 100 %.", "humedad");

      // Todas las partes o ninguna: se arma todo aparte y recién al final se guarda.
      const bolsasNuevas: SilobolsaSim[] = [], movimientos: GranoSim[] = [];
      for (const [n, p] of (c.partes as Record<string, unknown>[]).entries()) {
        const mal = (mensaje: string, campo: string, codigo?: string) => invalido(mensaje, `partes.${n}.${campo}`, codigo);
        const t = toneladasDe(p.toneladas);
        if (t instanceof Response) { const x = await t.json() as { mensaje: string; codigo?: string }; return mal(x.mensaje, "toneladas", x.codigo); }
        const m = nuevo(u, { tipo: "cosecha", fecha, cultivo_id: ciclo.cultivo.id, toneladas: t, lote_id: loteId, ciclo_id: ciclo.id, humedad });
        if (p.destino === "bolson" && p.silobolsa_id) {
          const s = e.silobolsas.find((x) => x.id === p.silobolsa_id && !x.anulada_en);
          if (!s) return noExiste("La silobolsa no existe o ya está anulada.");
          m.silobolsa_id = s.id;
        } else if (p.destino === "bolson") {
          const nombre = visible(p.silobolsa);
          if (!nombre) return mal("Falta la silobolsa.", "silobolsa");
          if ([...e.silobolsas.filter((s) => !s.anulada_en), ...bolsasNuevas].some((s) => normalizar(s.nombre) === normalizar(nombre))) return mal("Ya hay una silobolsa con ese nombre.", "silobolsa");
          bolsasNuevas.push({
            id: nuevoId(), nombre, fecha, lote_id: (p.lote_silobolsa_id as string | null) ?? null, cultivo_id: ciclo.cultivo.id, toneladas: "0", variedad: null, humedad, lote_origen_id: null,
            origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
          });
          m.silobolsa_id = bolsasNuevas.at(-1)!.id;
        } else if (p.destino === "acopio") {
          m.acopio_id = acopioDe(e, p.acopio_id, p.acopio);
          if (!m.acopio_id) return mal("Elegí el acopio.", "acopio_id");
        } else if (p.destino === "directa") {
          const v = venta(p);
          if (v instanceof Response) { const x = await v.json() as { mensaje: string; campo: string }; return mal(x.mensaje, x.campo); }
          Object.assign(m, v);
        } else return mal("Decí a dónde fue el grano: silobolsa, acopio o vendido.", "destino");
        movimientos.push(m);
      }
      e.silobolsas.push(...bolsasNuevas);
      e.movimientos.push(...movimientos);
      const ids = movimientos.map((m) => m.id);
      if (clave) e.claves[clave] = ids.join(",");
      return respuestaCosecha(e, u, ids);
    }),

    http.post("*/api/granos/salidas", async ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const queda = (m: GranoSim) => texto(m.silobolsa_id ? enBolsa(e, e.silobolsas.find((s) => s.id === m.silobolsa_id)!) : enAcopio(e, m.acopio_id!, m.cultivo_id));
      const responder = (m: GranoSim) => HttpResponse.json({ carga: aGrano(e, m, u), queda: queda(m), avisos: [] }, { status: 201 });
      const clave = conClave(request, u);
      if (clave && e.claves[clave]) return responder(e.movimientos.find((m) => m.id === e.claves[clave])!);
      const c = await leerCuerpo(request);
      if (!esObjeto(c)) return invalido("El pedido no es válido.");
      const tipo = c.tipo as GranoSim["tipo"];
      if (!["envio", "venta", "alquiler", "ajuste", "vaciado"].includes(tipo)) return invalido("Elegí qué se hizo con el grano.", "tipo");
      const fecha = fechaDe(c.fecha, "del movimiento");
      if (fecha instanceof Response) return fecha;
      if (!c.silobolsa_id === !c.acopio_id) return invalido("Decí de dónde sale el grano: una silobolsa o un acopio.", "desde");
      const s = e.silobolsas.find((x) => x.id === c.silobolsa_id && !x.anulada_en);
      if (c.silobolsa_id && !s) return noExiste("La silobolsa no existe o ya está anulada.");
      const t = tipo === "vaciado" ? texto(enBolsa(e, s!)) : toneladasDe(c.toneladas);
      if (t instanceof Response) return t;
      const m = nuevo(u, { tipo, fecha, cultivo_id: s?.cultivo_id ?? String(c.cultivo_id), toneladas: t, silobolsa_id: s?.id ?? null, acopio_id: s ? null : String(c.acopio_id) });
      if (tipo === "envio") {
        m.acopio_id = acopioDe(e, c.acopio_destino_id, c.acopio_destino);
        if (!m.acopio_id) return invalido("Elegí a qué acopio fue.", "acopio_destino_id");
      }
      if (tipo === "alquiler") {
        if (!c.campo_id) return invalido("Elegí el campo que se paga.", "campo_id");
        m.campo_id = String(c.campo_id);
      }
      if (tipo === "ajuste") m.motivo = visible(c.motivo);
      if (tipo === "venta") {
        const v = venta(c);
        if (v instanceof Response) return v;
        Object.assign(m, v);
      }
      e.movimientos.push(m);
      if (clave) e.claves[clave] = m.id;
      return responder(m);
    }),

    http.post("*/api/granos/movimientos/:id/precio", async ({ request, params }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const m = vigentes(e).find((x) => x.id === params.id && x.vendido);
      if (!m) return noExiste("La venta no existe o ya está anulada.");
      const c = await leerCuerpo(request);
      if (!esObjeto(c) || !visible(c.precio_t)) return invalido("Falta el precio.", "precio");
      const v = venta({ precio_t: c.precio_t });
      if (v instanceof Response) return v;
      m.precio = v.precio;
      return HttpResponse.json(aGrano(e, m, u));
    }),

    http.post("*/api/granos/movimientos/:id/anular", async ({ request, params }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const m = vigentes(e).find((x) => x.id === params.id);
      if (!m) return noExiste("La carga no existe o ya está anulada.");
      if (u.rol !== "dueno" && m.creado_por !== u.id) return sinPermiso("Solo podés anular lo que cargaste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      Object.assign(m, { anulada_en: horaArgentina(), anulada_por: u.id, motivo_anulacion: motivo });
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
