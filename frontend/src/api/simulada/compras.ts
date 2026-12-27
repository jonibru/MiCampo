// API simulada: compras de insumos (docs/api-panel.md, "Compras de insumos"; RF-04, RF-05, RN-01, RN-04, RN-09, RN-16,
// RB-18, RB-19, RB-28, RB-29). Suma stock y, con precio, el precio de referencia del producto pasa a ser ese; sin precio,
// el renglón se valúa al de referencia. Mismos mensajes que el backend; los importes no pasan por coma flotante.
import { http, HttpResponse } from "msw";
import type { CategoriaProducto, Compra, ItemCompra, ListaCompras, Moneda, RevisionCompra, UnidadProducto } from "../tipos";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, periodo, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { CULTIVOS, TC_SIM, nuevoId, normalizarEscala, type CompraSim, type EstadoSim, type ProductoSim, type UsuarioSim } from "./estado";
import { alicuotaDe, ivaDeCompra, juntarIva, muestraIva, sinIva } from "./iva";
import { stockDe, veCostos } from "./productos";

const TC = aBig(TC_SIM, 4)!;
const CATEGORIAS: CategoriaProducto[] = ["herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante", "semilla", "otro"];
const UNIDADES: UnidadProducto[] = ["l", "kg", "bolsa", "unidad"];
const normal = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const POR_UNIDAD: Record<string, string> = { l: "litro", kg: "kilo", bolsa: "bolsa", unidad: "unidad" };
/** "40,00": dos decimales y coma, como lo dice el backend en el aviso. */
const dinero = (x: bigint) => aTexto(mulDiv(x, 1n, pot10(2)), 2).replace(".", ",");
const vacio = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim());

interface Renglon {
  producto: ProductoSim;
  /** Producto que todavía no existe: se crea al guardar (del catálogo o nuevo). */
  alta: "catalogo" | "nuevo" | null;
  cantidad: string; // 3 decimales
  precio: string | null; // 4 decimales, sin IVA
  conIva: string | null; // el dicho, si traía el IVA adentro
}

interface Revisada {
  fecha: string;
  moneda: Moneda;
  proveedor: string | null;
  renglones: Renglon[];
}

/** El renglón con su producto resuelto, o el error con el campo `items.N...` que corresponde. */
function resolver(estado: EstadoSim, x: unknown, n: number, preciosConIva: boolean): Renglon | Response {
  const campo = `items.${n}`;
  if (!esObjeto(x)) return invalido("El pedido no es válido.", campo);
  const hay = ["producto_id", "catalogo_id", "nuevo"].filter((k) => !vacio(x[k]));
  if (hay.length === 0) return invalido("Falta el producto.", `${campo}.producto`);
  if (hay.length > 1) return invalido("Va un producto, uno del catálogo o uno nuevo; no más de uno.", `${campo}.producto`);

  let producto: ProductoSim;
  let alta: Renglon["alta"] = null;
  if (!vacio(x.producto_id)) {
    const p = estado.productos.find((q) => q.id === x.producto_id);
    if (!p) return invalido("El producto no existe.", `${campo}.producto_id`);
    producto = p;
  } else if (!vacio(x.catalogo_id)) {
    const c = estado.catalogo.find((q) => q.id === x.catalogo_id);
    if (!c) return invalido("El producto no existe.", `${campo}.catalogo_id`);
    const propio = estado.productos.find((q) => q.catalogo_id === c.id);
    if (propio) producto = propio;
    else {
      alta = "catalogo";
      producto = { id: nuevoId(), catalogo_id: c.id, nombre: c.nombre, categoria: c.categoria, unidad: c.unidad, cultivo_id: c.cultivo_id, kg_por_bolsa: c.kg_por_bolsa, semillas_por_bolsa: c.semillas_por_bolsa, precio: c.precio, stock: "0.000" };
    }
  } else {
    // Un producto nuevo lleva lo mismo que POST /api/productos, sin precio: queda pendiente para el dueño (RB-28, RN-30).
    const d = x.nuevo;
    if (!esObjeto(d)) return invalido("El pedido no es válido.", `${campo}.nuevo`);
    if (typeof d.nombre !== "string" || !d.nombre.trim()) return invalido("Falta el nombre.", `${campo}.nuevo.nombre`);
    const nombre = d.nombre.trim();
    if (estado.productos.some((p) => normal(p.nombre) === normal(nombre))) return invalido("Ya hay un producto con ese nombre.", `${campo}.nuevo.nombre`);
    if (!CATEGORIAS.includes(d.categoria as CategoriaProducto)) return invalido("Falta la categoría.", `${campo}.nuevo.categoria`);
    if (!UNIDADES.includes(d.unidad as UnidadProducto)) return invalido("Falta la unidad.", `${campo}.nuevo.unidad`);
    let cultivo_id: string | null = null;
    let kg: string | null = null;
    if (d.categoria === "semilla") {
      if (d.unidad !== "bolsa") return invalido("La semilla va en bolsas.", `${campo}.nuevo.unidad`);
      if (typeof d.cultivo_id !== "string" || !CULTIVOS.some((c) => c.id === d.cultivo_id)) return invalido("Falta el cultivo de la semilla.", `${campo}.nuevo.cultivo_id`);
      cultivo_id = d.cultivo_id;
      const k = typeof d.kg_por_bolsa === "string" ? normalizarEscala(d.kg_por_bolsa, 2) : null;
      if (k === null || k.startsWith("-") || Number(k) === 0) return invalido("Falta el peso por bolsa.", `${campo}.nuevo.kg_por_bolsa`);
      kg = k;
    }
    alta = "nuevo";
    producto = { id: nuevoId(), catalogo_id: null, nombre, categoria: d.categoria as CategoriaProducto, unidad: d.unidad as UnidadProducto, cultivo_id, kg_por_bolsa: kg, semillas_por_bolsa: null, precio: null, stock: "0.000" };
  }

  if (vacio(x.cantidad)) return invalido("Falta la cantidad.", `${campo}.cantidad`);
  const cantidad = typeof x.cantidad === "string" ? normalizarEscala(x.cantidad, 3) : null;
  if (cantidad === null) return invalido("La cantidad tiene que ser un número.", `${campo}.cantidad`);
  if (aBig(cantidad, 3)! <= 0n) return invalido("La cantidad tiene que ser más que cero.", `${campo}.cantidad`);

  let precio: string | null = null;
  if (!vacio(x.precio_unitario)) {
    const p = typeof x.precio_unitario === "string" ? normalizarEscala(x.precio_unitario, 4) : null;
    if (p === null) return invalido("El precio tiene que ser un número.", `${campo}.precio_unitario`);
    if (p.startsWith("-")) return invalido("El precio no puede ser negativo.", `${campo}.precio_unitario`);
    precio = p;
  }
  // Como la base: las bolsas van enteras, para arriba (decisión del 17/12/2026).
  const entera = producto.unidad === "bolsa" ? aTexto(((aBig(cantidad, 3)! + 999n) / 1000n) * 1000n, 3) : cantidad;
  const alicuota = preciosConIva && precio !== null ? alicuotaDe(producto) : null;
  if (alicuota === null) return { producto, alta, cantidad: entera, precio, conIva: null };
  return { producto, alta, cantidad: entera, precio: aTexto(sinIva(aBig(precio!, 4)!, alicuota), 4), conIva: precio };
}

function validar(estado: EstadoSim, cuerpo: unknown): Revisada | Response {
  if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
  if (cuerpo.tipo_cambio !== undefined && cuerpo.tipo_cambio !== null) return invalido("El tipo de cambio no se carga: se usa el actual.", "tipo_cambio");
  if (vacio(cuerpo.fecha)) return invalido("Falta la fecha.", "fecha");
  const fecha = validarFecha(cuerpo.fecha, "fecha");
  if (fecha instanceof Response) return fecha;
  if (fecha > estado.hoy) return invalido("La fecha de la compra no puede ser futura.", "fecha");
  const moneda = cuerpo.moneda === undefined || cuerpo.moneda === null ? "USD" : cuerpo.moneda;
  if (moneda !== "USD" && moneda !== "ARS") return invalido("Elegí la moneda del precio.", "moneda");
  const conIva = cuerpo.precios_con_iva ?? false;
  if (typeof conIva !== "boolean") return invalido("Decí si los precios son con IVA o sin IVA.", "precios_con_iva");
  const proveedor = typeof cuerpo.proveedor === "string" && cuerpo.proveedor.trim() ? cuerpo.proveedor.trim() : null;
  if (cuerpo.items !== undefined && !Array.isArray(cuerpo.items)) return invalido("Los productos tienen que ir en una lista.", "items");
  const items = (cuerpo.items ?? []) as unknown[];
  if (items.length === 0) return invalido("Falta al menos un producto.", "items");
  if (items.length > 50) return invalido("Una compra lleva hasta 50 productos.", "items");
  const renglones: Renglon[] = [];
  for (const [n, x] of items.entries()) {
    const r = resolver(estado, x, n, conIva);
    if (r instanceof Response) return r;
    renglones.push(r);
  }
  return { fecha, moneda, proveedor, renglones };
}

const aUsd = (precio: bigint, moneda: Moneda) => (moneda === "ARS" ? mulDiv(precio, pot10(4), TC) : precio);

/** Lo que valdría cada renglón y el total, con el precio dicho o el de referencia (RN-04). */
function valuar(v: Revisada) {
  let total = 0n;
  let montoArs = 0n;
  const lineas = v.renglones.map((r) => {
    const cant = aBig(r.cantidad, 3)!;
    const referencia = r.producto.precio === null ? null : aBig(r.producto.precio, 4)!;
    const dicho = r.precio === null ? null : aBig(r.precio, 4)!;
    const usd = dicho !== null ? aUsd(dicho, v.moneda) : referencia;
    if (usd !== null) total += mulDiv(cant, usd, pot10(3 + 2));
    // Como la base: lo que se valúa al de referencia también va en los pesos de la compra.
    const pesos = dicho ?? (usd === null ? null : mulDiv(usd, TC, pot10(4)));
    if (pesos !== null && v.moneda === "ARS") montoArs += mulDiv(cant, pesos, pot10(3 + 2));
    return { r, cant, dicho, usd, referencia };
  });
  return { lineas, total, montoArs };
}

/** El precio de un renglón que se aleja más de 5 veces del promedio (RB-29): nunca frena la carga. */
function avisos(val: ReturnType<typeof valuar>, ve: boolean): { producto: string; texto: string }[] {
  const out: { producto: string; texto: string }[] = [];
  for (const l of val.lineas) {
    if (l.dicho === null || l.usd === null) continue;
    const base = l.referencia;
    if (base === null || base === 0n) continue;
    if (l.usd > base * 5n || l.usd * 5n < base) {
      const nombre = l.r.producto.nombre;
      out.push({
        producto: nombre,
        texto: ve
          ? `${nombre}: ¿US$ ${dinero(l.usd)} por ${POR_UNIDAD[l.r.producto.unidad]}? El promedio es US$ ${dinero(base)}.`
          : `El precio de ${nombre} se aleja mucho de lo habitual.`,
      });
    }
  }
  return out;
}

function aItem(estado: EstadoSim, l: ReturnType<typeof valuar>["lineas"][number], ve: boolean, stock: bigint, moneda: Moneda, revision: boolean, iva: boolean): ItemCompra {
  const nuevoRef = l.dicho !== null ? aUsd(l.dicho, moneda) : l.referencia;
  const base: ItemCompra = { producto: { id: l.r.producto.id, nombre: l.r.producto.nombre, unidad: l.r.producto.unidad }, cantidad: l.r.cantidad, stock: aTexto(stock, 3) };
  void estado;
  if (revision) base.alta = l.r.alta;
  if (!ve) return base;
  return {
    ...base,
    precio_unitario: l.dicho === null ? null : aTexto(l.dicho, 4),
    ...(iva ? { precio_con_iva: l.r.conIva } : {}),
    precio_unitario_usd: l.usd === null ? null : aTexto(l.usd, 4),
    precio_de_referencia: l.dicho === null,
    precio_promedio_usd: nuevoRef === null ? null : aTexto(nuevoRef, 4),
    ...(revision ? { referencia_anterior_usd: l.referencia === null ? null : aTexto(l.referencia, 4) } : {}),
  };
}

export function aCompra(estado: EstadoSim, c: CompraSim, u: UsuarioSim): Compra {
  const ve = veCostos(estado, u);
  const conIva = muestraIva(estado, u);
  const base: Compra = {
    id: c.id, fecha: c.fecha, proveedor: c.proveedor,
    items: c.items.map((i): ItemCompra => {
      const p = estado.productos.find((x) => x.id === i.producto_id)!;
      const item: ItemCompra = { producto: { id: p.id, nombre: p.nombre, unidad: p.unidad }, cantidad: i.cantidad, stock: aTexto(stockDe(estado, p), 3) };
      return ve ? { ...item, precio_unitario: i.precio_unitario, ...(conIva ? { precio_con_iva: i.precio_con_iva ?? null } : {}), precio_unitario_usd: i.precio_unitario_usd, precio_de_referencia: i.precio_de_referencia, precio_promedio_usd: p.precio } : item;
    }),
    origen: c.origen, creado_por: { id: c.creado_por, nombre: estado.usuarios[c.creado_por]?.nombre ?? "?" }, creado_en: c.creado_en,
    // El dueño anula cualquiera; el encargado, solo las suyas (app.reglas_carga).
    puede_anular: u.rol === "dueno" || c.creado_por === u.id,
  };
  if (!ve) return base;
  const items = c.items.map((i) => ({ ...i, producto: estado.productos.find((x) => x.id === i.producto_id)! }));
  return {
    ...base, moneda: c.moneda, tipo_cambio: c.tipo_cambio, monto_ars: c.monto_ars, total_usd: c.total_usd,
    ...(conIva ? { iva: ivaDeCompra(items, c.moneda, c.total_usd, c.monto_ars) } : {}),
  };
}

export function handlersCompras(obtener: () => EstadoSim) {
  const vigentes = () => obtener().compras.filter((c) => c.anulada_en === null);

  return [
    http.get("*/api/compras", ({ request }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const p = periodo(request, e.hoy, 30);
      if (p instanceof Response) return p;
      const lista = vigentes()
        .filter((c) => c.fecha >= p.desde && c.fecha <= p.hasta)
        .sort((a, b) => (a.fecha === b.fecha ? b.creado_en.localeCompare(a.creado_en) : b.fecha.localeCompare(a.fecha)));
      const cuerpo: ListaCompras = { ...p, compras: lista.map((c) => aCompra(e, c, u)) };
      if (veCostos(e, u)) cuerpo.total_usd = aTexto(lista.reduce((s, c) => s + aBig(c.total_usd, 2)!, 0n), 2);
      if (muestraIva(e, u)) cuerpo.iva = juntarIva(cuerpo.compras.map((c) => c.iva), cuerpo.total_usd!);
      return HttpResponse.json(cuerpo);
    }),

    http.post("*/api/compras/revisar", async ({ request }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const v = validar(e, await leerCuerpo(request));
      if (v instanceof Response) return v;
      const ve = veCostos(e, u);
      const val = valuar(v);
      const stocks = new Map<string, bigint>();
      const items = val.lineas.map((l) => {
        const antes = stocks.get(l.r.producto.id) ?? stockDe(e, l.r.producto);
        const despues = antes + l.cant;
        stocks.set(l.r.producto.id, despues);
        return aItem(e, l, ve, despues, v.moneda, true, muestraIva(e, u));
      });
      const cuerpo: RevisionCompra = { fecha: v.fecha, proveedor: v.proveedor, items, avisos: avisos(val, ve) };
      if (ve) {
        cuerpo.moneda = v.moneda;
        cuerpo.tipo_cambio = v.moneda === "ARS" ? TC_SIM : null;
        cuerpo.monto_ars = v.moneda === "ARS" ? aTexto(val.montoArs, 2) : null;
        cuerpo.total_usd = aTexto(val.total, 2);
        if (muestraIva(e, u)) {
          cuerpo.iva = ivaDeCompra(val.lineas.map((l) => ({
            producto: l.r.producto, cantidad: l.r.cantidad, precio_unitario: l.r.precio, precio_con_iva: l.r.conIva, precio_unitario_usd: l.usd === null ? null : aTexto(l.usd, 4),
          })), v.moneda, cuerpo.total_usd, cuerpo.monto_ars);
        }
      }
      return HttpResponse.json(cuerpo);
    }),

    http.post("*/api/compras", async ({ request }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      // Clave contra duplicados: si ya se usó, no se carga de nuevo; se responde lo mismo, con lo que esa persona ve hoy.
      const clave = request.headers.get("Idempotency-Key");
      const ya = clave ? e.claves[`${u.id}:${clave}`] : undefined;
      if (ya) return HttpResponse.json(aCompra(e, e.compras.find((x) => x.id === ya)!, u), { status: 201 });
      const v = validar(e, await leerCuerpo(request));
      if (v instanceof Response) return v;
      const val = valuar(v);
      // Los productos del catálogo o nuevos se agregan al establecimiento en la misma transacción (RB-19, RB-28).
      for (const l of val.lineas) if (l.r.alta && !e.productos.some((p) => p.id === l.r.producto.id)) e.productos.push(l.r.producto);
      const nueva: CompraSim = {
        id: nuevoId(), fecha: v.fecha, moneda: v.moneda, proveedor: v.proveedor,
        tipo_cambio: v.moneda === "ARS" ? TC_SIM : null, monto_ars: v.moneda === "ARS" ? aTexto(val.montoArs, 2) : null, total_usd: aTexto(val.total, 2),
        items: val.lineas.map((l) => ({
          producto_id: l.r.producto.id, cantidad: l.r.cantidad, precio_unitario: l.dicho === null ? null : aTexto(l.dicho, 4), precio_con_iva: l.r.conIva,
          precio_unitario_usd: l.usd === null ? null : aTexto(l.usd, 4), precio_de_referencia: l.dicho === null,
          referencia_anterior: l.r.producto.precio,
        })),
        origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
      };
      // Con precio, el de referencia del producto pasa a ser ese (RN-04).
      for (const l of val.lineas) if (l.dicho !== null) l.r.producto.precio = aTexto(aUsd(l.dicho, v.moneda), 4);
      e.compras.push(nueva);
      if (clave) e.claves[`${u.id}:${clave}`] = nueva.id;
      return HttpResponse.json(aCompra(e, nueva, u), { status: 201 });
    }),

    http.post("*/api/compras/:id/anular", async ({ request, params }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const c = vigentes().find((x) => x.id === params.id);
      if (!c) return noExiste("La compra no existe o ya está anulada.");
      if (u.rol !== "dueno" && c.creado_por !== u.id) return sinPermiso("Solo podés anular las compras que cargaste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      c.anulada_en = horaArgentina();
      c.anulada_por = u.id;
      c.motivo_anulacion = motivo;
      // El stock se revierte solo (es la suma de movimientos) y el precio de referencia vuelve al de antes (RN-04, RN-09).
      for (const i of [...c.items].reverse()) {
        const p = e.productos.find((x) => x.id === i.producto_id);
        if (p && !i.precio_de_referencia) p.precio = i.referencia_anterior;
      }
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
