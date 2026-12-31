// API simulada: órdenes para el plaguero (docs/api-panel.md, "Órdenes para el plaguero"). Mismas reglas y mensajes que
// micampo/operaciones/ordenes.py. Marcarla como hecha carga la labor con los handlers de labores, como el backend.
import { getResponse, http, HttpResponse } from "msw";
import { AVISO_PRONOSTICO, FUENTE_PRONOSTICO } from "../pronostico";
import type { DiaVentana, EquipoOrden, Labor, ListaOrdenes, Orden, VentanaOrden } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { formatearSinCeros } from "../../util/numeros";
import { sinCeros } from "../../util/fracciones";
import { calcularTachadas, caldoDe, litrosConTachadas, repartir } from "../../util/tachadas";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, quienDe, sinPermiso } from "./comun";
import { aBig, aTexto } from "./decimal";
import { nuevoId, type EstadoSim, type OrdenSim, type ProductoSim, type UsuarioSim } from "./estado";
import { handlersLabores } from "./labores";
import { paraPagar } from "./proyecciones";
import { zonasDeUbicacion } from "./ubicacion";

const NO_EXISTE = "La orden no existe o ya está anulada.";
const YA_HECHA = "La orden ya está hecha.";
export const NOMBRE_EQUIPO: Record<EquipoOrden, string> = { mosquito: "Mosquito", dron: "Dron contratado" };

const falta = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim());

/** Un número que viaja como texto y tiene que ser más que cero, sin ceros de más; o el error con su campo. */
export function positivo(v: unknown, campo: string, nombre: string, escala: number): string | Response {
  const Nombre = nombre[0].toUpperCase() + nombre.slice(1);
  const plural = nombre === "las ha";
  if (falta(v)) return invalido(`${plural ? "Faltan" : "Falta"} ${nombre}.`, campo);
  if (typeof v !== "string") return invalido(`${Nombre} ${plural ? "tienen" : "tiene"} que ir como texto, por ejemplo "12.5".`, campo);
  const n = aBig(v, escala);
  if (n === null) return invalido(`${Nombre} ${plural ? "tienen" : "tiene"} que ser un número.`, campo);
  if (n <= 0n) return invalido(`${Nombre} ${plural ? "tienen" : "tiene"} que ser más que cero.`, campo);
  return sinCeros(aTexto(n, escala));
}

/** La labor vigente con la que se hizo: si se anula, la orden vuelve a quedar pendiente. */
const laborDe = (estado: EstadoSim, o: OrdenSim) => estado.labores.find((l) => l.id === o.labor_id && !l.anulada_en) ?? null;

function textoWhatsapp(o: Omit<Orden, "texto_whatsapp">): string {
  const t = o.tachadas;
  const grupos = t.grupos!;
  const titulos = grupos.length === 1 ? [grupos[0].cantidad > 1 ? "En cada tachada" : "En la tachada"]
    : !t.dichas ? ["Tachada llena", "Última tachada"]
    : grupos.map((g) => `${g.cantidad > 1 ? "En cada tachada" : "Tachada"} de ${formatearSinCeros(g.ha)} ha`);
  return [
    "*Orden de pulverización*", `${o.lote.campo}, ${o.lote.nombre}: ${formatearSinCeros(o.ha)} ha`,
    `${t.resumen}${o.caldo ? `. Caldo: ${formatearSinCeros(o.caldo)} l/ha` : ""}`,
    ...titulos.flatMap((titulo, n) => ["", `*${titulo}*`, ...t.filas.map((f) => `${f.nombre}: ${formatearSinCeros(f.partes![n])} ${f.unidad}`),
      ...(t.con_agua ? [] : ["Agua: hasta completar"])]),
  ].join("\n");
}

function aOrden(estado: EstadoSim, o: OrdenSim, u: UsuarioSim): Orden {
  const lote = estado.lotes.find((l) => l.id === o.lote_id)!;
  const labor = laborDe(estado, o);
  const insumos = o.insumos.map((i) => {
    const p = estado.productos.find((x) => x.id === i.producto_id)!;
    return { producto: { id: p.id, nombre: p.nombre, unidad: p.unidad as "l" | "kg" }, dosis_ha: i.dosis_ha, por_tachada: i.por_tachada ?? null };
  });
  const tachadas = calcularTachadas(o.ha, o.tanque, o.caldo, insumos.map((i) => ({ ...i.producto, dosis_ha: i.dosis_ha, por_tachada: i.por_tachada })), o.tachadas_ha);
  if (!tachadas || "error" in tachadas) throw new Error("Una orden guardada siempre tiene su cuenta.");
  const orden: Omit<Orden, "texto_whatsapp"> = {
    id: o.id, numero: o.numero, nombre: `Orden ${String(o.numero).padStart(3, "0")}`, fecha: o.fecha,
    lote: { id: lote.id, nombre: lote.nombre, campo: estado.campos.find((c) => c.id === lote.campo_id)!.nombre },
    ha: o.ha, equipo: { codigo: o.equipo, nombre: NOMBRE_EQUIPO[o.equipo] }, tanque: o.tanque, caldo: caldoDe(o.tanque, o.caldo, o.tachadas_ha),
    estado: labor ? "hecha" : "pendiente", labor: labor && { id: labor.id, fecha: labor.fecha }, insumos, tachadas, origen: o.origen,
    creado_por: { id: o.creado_por, nombre: estado.usuarios[o.creado_por]?.nombre ?? null }, creado_en: o.creado_en,
    puede_anular: !labor && (u.rol === "dueno" || o.creado_por === u.id),
  };
  return { ...orden, texto_whatsapp: textoWhatsapp(orden) };
}

function ventana(estado: EstadoSim, o: OrdenSim): VentanaOrden {
  if (o.equipo !== "mosquito" || laborDe(estado, o)) return { estado: "no_corresponde" };
  const campo = estado.campos.find((c) => c.id === estado.lotes.find((l) => l.id === o.lote_id)!.campo_id)!;
  if (!campo.ubicacion && !zonasDeUbicacion(campo, estado).length) return { estado: "sin_ubicacion" };
  const dia = (fecha: string, ...tramos: [number, number, string, string[]][]): DiaVentana => ({
    fecha, nombre: `${new Date(`${fecha}T12:00:00Z`).toLocaleDateString("es-AR", { weekday: "long", timeZone: "UTC" })} ${Number(fecha.slice(8))}/${Number(fecha.slice(5, 7))}`,
    motivo: null,
    tramos: tramos.map(([desde, hasta, resumen, avisos]) => ({
      horario: `de ${desde} a ${hasta} h`, desde: `${fecha}T${String(desde).padStart(2, "0")}:00:00-03:00`, hasta: `${fecha}T${hasta}:00:00-03:00`,
      de_noche: desde >= 18, con_cuidado: avisos.length > 0, avisos, resumen,
    })),
  });
  return estado.ventana ?? {
    estado: "tramos",
    dias: [
      dia(estado.hoy, [8, 12, "Delta T de 3 a 7, viento de 8 a 14 km/h, ráfagas de hasta 17.", []],
        [15, 20, "Delta T de 4 a 7, viento de 11 a 13 km/h, ráfagas de hasta 19.", ["Desde las 18 h puede haber inversión térmica: fijate que el aire se siga moviendo."]]),
      dia(sumarDias(estado.hoy, 1), [9, 13, "Delta T de 3 a 6, viento de 7 a 12 km/h, ráfagas de hasta 18.", []],
        [19, 23, "Delta T de 2 a 4, viento de 11 a 13 km/h, ráfagas de hasta 16.", ["Puede haber inversión térmica: fijate que el aire se mueva antes de arrancar."]]),
    ],
    nota: "Sin lluvia probable en esas horas ni en las 6 siguientes. Es un pronóstico: medí el viento y el Delta T en el lote antes de arrancar, y seguí el marbete.",
    actualizado_en: new Date().toISOString(),
    fuente: FUENTE_PRONOSTICO,
    aviso: AVISO_PRONOSTICO,
  };
}

export function handlersOrdenes(obtener: () => EstadoSim) {
  const labores = handlersLabores(obtener);

  const entrar = (request: Request) => {
    const estado = obtener();
    const u = quienDe(estado, request);
    return u instanceof Response ? u : { estado, u };
  };
  const vigente = (estado: EstadoSim, id: unknown) => estado.ordenes.find((o) => o.id === id && !o.anulada_en);

  function preparar(estado: EstadoSim, u: UsuarioSim, cuerpo: unknown): OrdenSim | Response {
    if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
    if (cuerpo.insumos !== undefined && !Array.isArray(cuerpo.insumos)) return invalido("Los productos tienen que ir en una lista.", "insumos");
    const elegidos: { producto: ProductoSim; dosis_ha: string; por_tachada: string | null }[] = [];
    for (const [n, i] of ((cuerpo.insumos as unknown[] | undefined) ?? []).entries()) {
      if (!esObjeto(i)) return invalido("El pedido no es válido.");
      const propio = estado.productos.find((p) => (i.producto_id ? p.id === i.producto_id : p.catalogo_id !== null && p.catalogo_id === i.catalogo_id));
      const catalogo = i.producto_id ? undefined : estado.catalogo.find((c) => c.id === i.catalogo_id);
      if (!propio && !catalogo) return invalido("El producto no existe.", `insumos.${n}.producto_id`);
      const deTachada = !falta(i.por_tachada);
      const dosis = deTachada ? positivo(i.por_tachada, `insumos.${n}.por_tachada`, "lo que va en cada tachada", 4) : positivo(i.dosis_ha, `insumos.${n}.dosis_ha`, "la dosis por ha", 4);
      if (dosis instanceof Response) return dosis;
      const producto = propio ?? { ...catalogo!, id: nuevoId(), catalogo_id: catalogo!.id, stock: "0.000" };
      if (producto.unidad !== "l" && producto.unidad !== "kg") return invalido("En una orden van productos en litros o en kilos.", `insumos.${n}.producto_id`);
      if (elegidos.some((e) => e.producto.id === producto.id)) return invalido("Ese producto ya está en la orden.", `insumos.${n}.producto_id`);
      elegidos.push({ producto, dosis_ha: dosis, por_tachada: deTachada ? dosis : null });
    }
    if (falta(cuerpo.lote_id)) return invalido("Falta el lote.", "lote_id");
    const lote = estado.lotes.find((l) => l.id === cuerpo.lote_id);
    if (!lote) return invalido("El lote no existe.", "lote_id");
    const limpias = sinCeros(lote.ciclo?.ha_limpias ?? lote.ha_limpias);
    const ha = falta(cuerpo.ha) ? limpias : positivo(cuerpo.ha, "ha", "las ha", 2);
    if (ha instanceof Response) return ha;
    if (cuerpo.equipo !== "mosquito" && cuerpo.equipo !== "dron") return invalido("Elegí con qué se aplica.", "equipo");
    const pedidas = (Array.isArray(cuerpo.tachadas) ? cuerpo.tachadas : []) as { cantidad: string | null; ha: string | null }[];
    const dichoTanque = pedidas.length > 0 && falta(cuerpo.tanque) ? null : positivo(cuerpo.tanque, "tanque", "el tanque", 2);
    if (dichoTanque instanceof Response) return dichoTanque;
    const dichoCaldo = pedidas.length > 0 && falta(cuerpo.caldo) ? null : positivo(cuerpo.caldo, "caldo", "el caldo", 2);
    if (dichoCaldo instanceof Response) return dichoCaldo;
    if (elegidos.length === 0) return invalido("Agregá al menos un producto.", "insumos");
    if (elegidos.length > 12) return invalido("Una orden lleva hasta 12 productos.", "insumos");
    if (aBig(ha, 2)! > aBig(limpias, 2)!) return invalido(`El lote tiene ${formatearSinCeros(limpias)} ha limpias.`, "ha", "ha_de_mas");
    let tanque = dichoTanque, caldo = dichoCaldo, tachadas_ha: string[] | null = null;
    if (pedidas.length > 0) {
      const partes = repartir(ha, pedidas.map((p) => ({ cantidad: p.cantidad ?? "", ha: p.ha ?? "" })));
      if (!partes) return invalido("Las tachadas y sus ha tienen que ser más que cero.", "tachadas");
      if ("error" in partes) return invalido(partes.error, "tachadas");
      const litros = litrosConTachadas(partes, { tanque, caldo }, estado.equipos[cuerpo.equipo]);
      if ("error" in litros) return invalido(litros.error, "tachadas", "tanque_chico");
      ({ tanque, caldo } = litros);
      tachadas_ha = partes;
    }
    const t = calcularTachadas(ha, tanque, caldo, elegidos.map((e) => ({ ...e.producto, dosis_ha: e.dosis_ha, por_tachada: e.por_tachada })), tachadas_ha);
    if (t && "error" in t) return invalido(t.error, tachadas_ha && !caldo ? "tachadas" : "caldo", "caldo_chico");
    // Todo validado: recién ahora se copia lo del catálogo y quedan el tanque y el caldo de la primera orden del dueño.
    for (const e of elegidos) if (!estado.productos.includes(e.producto)) estado.productos.push(e.producto);
    if (u.rol === "dueno" && dichoTanque && dichoCaldo) estado.equipos[cuerpo.equipo] ??= { tanque: dichoTanque, caldo: dichoCaldo };
    return {
      id: nuevoId(), numero: Math.max(0, ...estado.ordenes.map((o) => o.numero)) + 1, fecha: estado.hoy, lote_id: lote.id, ha, equipo: cuerpo.equipo, tanque, caldo, tachadas_ha,
      insumos: elegidos.map((e, n) => ({ producto_id: e.producto.id, dosis_ha: t ? t.filas[n].dosis_ha : e.dosis_ha, por_tachada: e.por_tachada })), labor_id: null, origen: "panel", creado_por: u.id, creado_en: horaArgentina(),
      anulada_en: null, anulada_por: null, motivo_anulacion: null,
    };
  }

  /** Lo que pasó de verdad, como el cuerpo de una labor. */
  async function pedirLabor(request: Request, estado: EstadoSim, o: OrdenSim, accion: string): Promise<Response> {
    if (laborDe(estado, o)) return invalido(YA_HECHA, undefined, "orden_hecha");
    const leido = await leerCuerpo(request);
    const c = esObjeto(leido) ? leido : {};
    const otras = (Array.isArray(c.insumos) ? c.insumos : []) as { producto_id: string; dosis_ha: string }[];
    if (otras.some((x) => !o.insumos.some((i) => i.producto_id === x.producto_id))) return invalido("Ese producto no está en la orden.", "insumos");
    const cuerpo = {
      lote_id: o.lote_id, tipo: `pulverizacion_${o.equipo}`, fecha: c.fecha ?? estado.hoy, ha: c.ha ?? o.ha, contratado: o.equipo === "dron", costo_real: c.costo_real ?? null,
      insumos: o.insumos.map((i) => ({
        producto_id: i.producto_id, dosis_ha: otras.find((x) => x.producto_id === i.producto_id)?.dosis_ha ?? i.dosis_ha, unidad: estado.productos.find((p) => p.id === i.producto_id)!.unidad,
      })),
    };
    const pedido = new Request(new URL(`/api/labores${accion}`, request.url), {
      method: "POST", headers: { Authorization: request.headers.get("Authorization") ?? "" }, body: JSON.stringify(cuerpo),
    });
    return (await getResponse(labores, pedido))!;
  }

  return [
    http.get("*/api/ordenes", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const ordenes = e.estado.ordenes.filter((o) => !o.anulada_en).map((o) => aOrden(e.estado, o, e.u))
        .sort((a, b) => Number(a.estado === "hecha") - Number(b.estado === "hecha") || b.numero - a.numero);
      return HttpResponse.json({ ordenes } satisfies ListaOrdenes);
    }),

    http.get("*/api/ordenes/:id", ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const o = vigente(e.estado, params.id);
      return o ? HttpResponse.json({ ...aOrden(e.estado, o, e.u), para_pagar: laborDe(e.estado, o) ? null : paraPagar(e.estado, o, e.u) } satisfies Orden) : noExiste(NO_EXISTE);
    }),

    http.get("*/api/ordenes/:id/ventana", ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const o = vigente(e.estado, params.id);
      if (!o) return noExiste(NO_EXISTE);
      return HttpResponse.json(ventana(e.estado, o));
    }),

    http.get("*/api/ordenes/:id/pdf", ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      if (!vigente(e.estado, params.id)) return noExiste(NO_EXISTE);
      return new HttpResponse("%PDF-1.4 simulado", { headers: { "Content-Type": "application/pdf" } });
    }),

    http.post("*/api/ordenes", async ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado, u } = e;
      const clave = request.headers.get("Idempotency-Key");
      const ya = clave ? estado.claves[`${u.id}:${clave}`] : undefined;
      if (ya) return HttpResponse.json(aOrden(estado, estado.ordenes.find((o) => o.id === ya)!, u), { status: 201 });
      const o = preparar(estado, u, await leerCuerpo(request));
      if (o instanceof Response) return o;
      estado.ordenes.push(o);
      if (clave) estado.claves[`${u.id}:${clave}`] = o.id;
      return HttpResponse.json(aOrden(estado, o, u), { status: 201 });
    }),

    http.post("*/api/ordenes/:id/hecha/revisar", async ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const o = vigente(e.estado, params.id);
      return o ? pedirLabor(request, e.estado, o, "/revisar") : noExiste(NO_EXISTE);
    }),

    http.post("*/api/ordenes/:id/hecha", async ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const { estado, u } = e;
      const o = vigente(estado, params.id);
      if (!o) return noExiste(NO_EXISTE);
      const clave = request.headers.get("Idempotency-Key");
      let avisos: string[] = [];
      if (!clave || !estado.claves[`${u.id}:${clave}`]) {
        const revision = await pedirLabor(request.clone(), estado, o, "/revisar");
        if (!revision.ok) return revision;
        avisos = ((await revision.json()) as { avisos: string[] }).avisos;
        const r = await pedirLabor(request, estado, o, "");
        if (!r.ok) return r;
        o.labor_id = ((await r.json()) as Labor).id;
        if (clave) estado.claves[`${u.id}:${clave}`] = o.id;
      }
      return HttpResponse.json({ ...aOrden(estado, o, u), avisos }, { status: 201 });
    }),

    http.post("*/api/ordenes/:id/anular", async ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const o = vigente(e.estado, params.id);
      if (!o) return noExiste(NO_EXISTE);
      if (laborDe(e.estado, o)) return invalido("La orden ya está hecha: anulá primero la labor.", undefined, "orden_hecha");
      if (e.u.rol !== "dueno" && o.creado_por !== e.u.id) return sinPermiso("Solo podés anular las órdenes que cargaste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      Object.assign(o, { anulada_en: horaArgentina(), anulada_por: e.u.id, motivo_anulacion: motivo });
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
