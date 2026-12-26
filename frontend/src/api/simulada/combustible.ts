// API simulada: combustible (docs/api-panel.md, "Combustible"; RF-45, RN-01, RN-16). Gasoil comprado y traído, con el
// saldo a favor: ni costo ni stock, con el precio opcional en la compra. Mismos mensajes que el backend; los importes
// y los litros no pasan por coma flotante.
import { http, HttpResponse } from "msw";
import type { Combustible, ListaCombustible, Moneda, SaldoCombustible, TipoCombustible } from "../tipos";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, periodo, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { TC_SIM, nuevoId, normalizarEscala, type CombustibleSim, type EstadoSim, type UsuarioSim } from "./estado";
import { ivaDeGasoil, juntarIva, muestraIva } from "./iva";
import { veCostos } from "./productos";

const TC = aBig(TC_SIM, 4)!;
const PRECIO_EN_ENTREGA = "El precio va en la compra, no en lo que trajeron.";

const TIPOS: TipoCombustible[] = ["compra", "entrega", "compra_entregada"];

interface Revisado {
  tipo: TipoCombustible;
  proveedor: string | null;
  fecha: string;
  litros: string; // 2 decimales
  moneda: Moneda;
  precio_litro: string | null; // 4 decimales
  importe_total: string | null; // 2 decimales
  precio_con_iva: boolean;
}

/** _datos_combustible: el pedido validado, con sus mismos mensajes. */
function validar(estado: EstadoSim, cuerpo: unknown): Revisado | Response {
  if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
  if (cuerpo.tipo_cambio !== undefined && cuerpo.tipo_cambio !== null) return invalido("El tipo de cambio no se carga: se usa el actual.", "tipo_cambio");

  for (const campo of ["tipo", "proveedor"]) {
    const v = cuerpo[campo];
    if (v !== undefined && v !== null && typeof v !== "string") return invalido(`El ${campo} tiene que ser un texto.`, campo);
  }
  const proveedor = (cuerpo.proveedor as string | null | undefined)?.trim() || null;

  if (cuerpo.fecha === undefined || cuerpo.fecha === null || cuerpo.fecha === "") return invalido("Falta la fecha.", "fecha");
  const fecha = validarFecha(cuerpo.fecha, "fecha");
  if (fecha instanceof Response) return fecha;
  const tipo = TIPOS.find((x) => x === cuerpo.tipo);
  if (!tipo) return invalido("Decí si compraste el gasoil o si te lo trajeron.", "tipo");
  if (fecha > estado.hoy) return invalido("La fecha de la carga no puede ser futura.", "fecha");

  const textoLitros = typeof cuerpo.litros === "string" ? cuerpo.litros.trim() : cuerpo.litros;
  if (textoLitros === undefined || textoLitros === null || textoLitros === "") return invalido("Faltan los litros.", "litros");
  const litros = typeof textoLitros === "string" ? normalizarEscala(textoLitros, 2) : null;
  if (litros === null) return invalido("Los litros tienen que ser un número.", "litros");
  if (aBig(litros, 2)! <= 0n) return invalido("Los litros tienen que ser más que cero.", "litros");

  const moneda = cuerpo.moneda === undefined || cuerpo.moneda === null ? "ARS" : cuerpo.moneda;
  if (moneda !== "ARS" && moneda !== "USD") return invalido("Elegí la moneda del precio.", "moneda");

  const hayLitro = cuerpo.precio_litro !== undefined && cuerpo.precio_litro !== null && cuerpo.precio_litro !== "";
  const hayTotal = cuerpo.importe_total !== undefined && cuerpo.importe_total !== null && cuerpo.importe_total !== "";
  const conIva = cuerpo.precio_con_iva ?? true;
  if (typeof conIva !== "boolean") return invalido("Decí si el precio es con IVA o sin IVA.", "precio_con_iva");
  const base = { tipo, proveedor, fecha, litros, moneda: moneda as Moneda, precio_con_iva: conIva };
  if (!hayLitro && !hayTotal) return { ...base, precio_litro: null, importe_total: null };
  if (hayLitro && hayTotal) return invalido("Va el precio por litro o el total, no los dos.", "precio_litro");
  if (hayLitro) {
    const p = typeof cuerpo.precio_litro === "string" ? normalizarEscala(cuerpo.precio_litro, 4) : null;
    if (p === null || aBig(p, 4)! <= 0n) return invalido("El precio por litro tiene que ser más que cero.", "precio_litro");
    if (tipo === "entrega") return invalido(PRECIO_EN_ENTREGA, "precio_litro");
    return { ...base, precio_litro: p, importe_total: null };
  }
  const t = typeof cuerpo.importe_total === "string" ? normalizarEscala(cuerpo.importe_total, 2) : null;
  if (t === null || aBig(t, 2)! <= 0n) return invalido("El total tiene que ser más que cero.", "importe_total");
  if (tipo === "entrega") return invalido(PRECIO_EN_ENTREGA, "precio_litro");
  return { ...base, precio_litro: null, importe_total: t };
}

/** Lo que cada carga vigente suma o resta, de la más vieja a la más nueva, con lo que quedaba después (_SALDOS). */
function saldos(estado: EstadoSim): { carga: CombustibleSim; saldo: bigint }[] {
  let saldo = 0n;
  return estado.combustible
    .filter((c) => c.anulada_en === null)
    .sort((a, b) => a.fecha.localeCompare(b.fecha) || a.creado_en.localeCompare(b.creado_en))
    .map((carga) => {
      const l = aBig(carga.litros, 2)!;
      saldo += carga.tipo === "compra" ? l : carga.tipo === "entrega" ? -l : 0n;
      return { carga, saldo };
    });
}

/** saldo_combustible: lo que queda a favor y qué tan lleno va el camión, contra lo que había en la última compra. */
export function saldoCombustible(estado: EstadoSim): SaldoCombustible {
  const filas = saldos(estado);
  const sumar = (sin: TipoCombustible) => filas.reduce((s, f) => (f.carga.tipo === sin ? s : s + aBig(f.carga.litros, 2)!), 0n);
  const aFavor = filas.at(-1)?.saldo ?? 0n;
  const tope = filas.filter((f) => f.carga.tipo === "compra").at(-1)?.saldo ?? 0n;
  return {
    a_favor: aTexto(aFavor, 2), comprado: aTexto(sumar("entrega"), 2), traido: aTexto(sumar("compra"), 2), tope: aTexto(tope, 2),
    nivel: aFavor <= 0n ? 0 : Math.max(1, Number(mulDiv(aFavor, 100n, tope))),
  };
}

/** La carga como la ve esa persona: sin importes si no ve costos (RB-18). */
export function aCombustible(estado: EstadoSim, c: CombustibleSim, u: UsuarioSim): Combustible {
  const base: Combustible = {
    id: c.id,
    tipo: c.tipo,
    fecha: c.fecha,
    litros: c.litros,
    proveedor: c.proveedor,
    saldo: c.anulada_en ? null : aTexto(saldos(estado).find((f) => f.carga === c)!.saldo, 2),
    origen: c.origen,
    creado_por: { id: c.creado_por, nombre: estado.usuarios[c.creado_por]?.nombre ?? "?" },
    creado_en: c.creado_en,
    // El dueño anula cualquiera; el encargado, solo las suyas (app.reglas_carga).
    puede_anular: u.rol === "dueno" || c.creado_por === u.id,
  };
  if (!veCostos(estado, u)) return base;
  return {
    ...base,
    moneda: c.moneda, precio_litro: c.precio_litro, importe_total: c.importe_total, tipo_cambio: c.tipo_cambio,
    total_usd: c.total_usd, precio_litro_usd: c.precio_litro_usd,
    ...(muestraIva(estado, u) && c.importe_total !== null && c.tipo !== "entrega" ? { precio_con_iva: c.precio_con_iva ?? true, iva: ivaDeGasoil(c) } : {}),
  };
}

/** Los litros de una lista, sin contar las cargas de ese tipo. */
const litrosDe = (lista: CombustibleSim[], sin: TipoCombustible) =>
  aTexto(lista.reduce((s, c) => (c.tipo === sin ? s : s + aBig(c.litros, 2)!), 0n), 2);

/** Lo que costó en la moneda de la carga: el total dicho o litros por precio; null sin precio. */
const totalDe = (v: Revisado): bigint | null =>
  v.importe_total !== null ? aBig(v.importe_total, 2)! : v.precio_litro !== null ? mulDiv(aBig(v.litros, 2)!, aBig(v.precio_litro, 4)!, pot10(4)) : null;

export function handlersCombustible(estado: () => EstadoSim) {
  const vigentes = () => estado().combustible.filter((c) => c.anulada_en === null);

  return [
    http.get("*/api/combustible", ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const p = periodo(request, e.hoy, 30);
      if (p instanceof Response) return p;
      const lista = vigentes()
        .filter((c) => c.fecha >= p.desde && c.fecha <= p.hasta)
        .sort((a, b) => (a.fecha === b.fecha ? b.creado_en.localeCompare(a.creado_en) : b.fecha.localeCompare(a.fecha)));
      const cuerpo: ListaCombustible = {
        ...p,
        saldo: saldoCombustible(e),
        comprado: litrosDe(lista, "entrega"),
        traido: litrosDe(lista, "compra"),
        cargas: lista.map((c) => aCombustible(e, c, u)),
      };
      if (veCostos(e, u)) cuerpo.total_usd = aTexto(lista.reduce((s, c) => s + (c.total_usd === null ? 0n : aBig(c.total_usd, 2)!), 0n), 2);
      if (muestraIva(e, u)) cuerpo.iva = juntarIva(cuerpo.cargas.map((c) => c.iva), null);
      return HttpResponse.json(cuerpo);
    }),

    http.post("*/api/combustible/revisar", async ({ request }) => {
      const u = quienDe(estado(), request);
      if (u instanceof Response) return u;
      const v = validar(estado(), await leerCuerpo(request));
      if (v instanceof Response) return v;
      const { precio_con_iva, ...datos } = v;
      const total = totalDe(v);
      if (total === null || !muestraIva(estado(), u)) return HttpResponse.json(datos);
      // En pesos todavía no hay tipo de cambio: va sin dólares.
      const importe_total = aTexto(total, 2);
      const iva = ivaDeGasoil({ moneda: v.moneda, precio_con_iva, importe_total, total_usd: v.moneda === "ARS" ? null : importe_total });
      return HttpResponse.json({ ...datos, precio_con_iva, iva });
    }),

    http.post("*/api/combustible", async ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      // Clave contra duplicados: si ya se usó, no se carga de nuevo y se responde lo mismo que la primera vez.
      const clave = request.headers.get("Idempotency-Key");
      const yaCargada = clave ? e.claves[`${u.id}:${clave}`] : undefined;
      if (yaCargada) return HttpResponse.json(aCombustible(e, e.combustible.find((x) => x.id === yaCargada)!, u), { status: 201 });
      const v = validar(e, await leerCuerpo(request));
      if (v instanceof Response) return v;

      const litros = aBig(v.litros, 2)!;
      // El total (2 decimales) y el precio por litro (4): el dicho y el calculado, en la moneda de la carga.
      const importes = () => {
        const total = totalDe(v);
        if (total === null) return { precio_litro: null, importe_total: null, tipo_cambio: null, total_usd: null, precio_litro_usd: null };
        const porLitro = v.precio_litro !== null ? aBig(v.precio_litro, 4)! : mulDiv(total, pot10(4), litros);
        const enPesos = v.moneda === "ARS";
        const totalUsd = enPesos ? mulDiv(total, pot10(4), TC) : total;
        return {
          precio_litro: aTexto(porLitro, 4), importe_total: aTexto(total, 2), tipo_cambio: enPesos ? TC_SIM : null,
          total_usd: aTexto(totalUsd, 2), precio_litro_usd: aTexto(mulDiv(totalUsd, pot10(4), litros), 4),
        };
      };
      const nueva: CombustibleSim = {
        id: nuevoId(), tipo: v.tipo, proveedor: v.proveedor, fecha: v.fecha, litros: v.litros, moneda: v.moneda, ...importes(), precio_con_iva: v.precio_con_iva,
        origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
      };
      e.combustible.push(nueva);
      if (clave) e.claves[`${u.id}:${clave}`] = nueva.id;
      return HttpResponse.json(aCombustible(e, nueva, u), { status: 201 });
    }),

    http.post("*/api/combustible/:id/anular", async ({ request, params }) => {
      const u = quienDe(estado(), request);
      if (u instanceof Response) return u;
      const c = vigentes().find((x) => x.id === params.id);
      if (!c) return noExiste("La carga de combustible no existe o ya está anulada.");
      if (u.rol !== "dueno" && c.creado_por !== u.id) return sinPermiso("Solo podés anular las cargas de combustible que hiciste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      c.anulada_en = horaArgentina();
      c.anulada_por = u.id;
      c.motivo_anulacion = motivo;
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
