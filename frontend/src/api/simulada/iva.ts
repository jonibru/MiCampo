// API simulada: IVA (docs/api-panel.md, "IVA"). Mismas cuentas que micampo/operaciones/iva.py: los costos van sin IVA y el
// IVA se calcula al mostrarlo, redondeado una vez por alícuota. 10,5% los fertilizantes y 21% el resto y el gasoil.
import { http, HttpResponse } from "msw";
import type { Iva, IvaCompra, LineaIva, Moneda } from "../tipos";
import { esObjeto, invalido, leerCuerpo, quienDe, sinPermiso } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { TC_SIM, type CombustibleSim, type EstadoSim, type LaborSim, type ProductoSim, type UsuarioSim } from "./estado";
import { veCostos } from "./productos";

type Alicuota = LineaIva["alicuota"];
const ALICUOTAS: Alicuota[] = ["21", "10.5"];
/** Milésimos: 21% = 210. */
const milesimos = (a: Alicuota) => aBig(a, 1)!;
const TC = aBig(TC_SIM, 4)!;

/** muestra_iva: está prendido y esta persona ve costos (RB-18). */
export const muestraIva = (e: EstadoSim, u: UsuarioSim) => e.establecimiento.muestra_iva && veCostos(e, u);

/** La semilla de uso propio no se compra: no lleva IVA. */
export const alicuotaDe = (p: Pick<ProductoSim, "nombre" | "categoria">): Alicuota | null =>
  p.categoria === "fertilizante" ? "10.5" : p.categoria === "semilla" && /uso propio/i.test(p.nombre) ? null : "21";

/** Un precio (4 decimales) con el IVA adentro, sin IVA. */
export const sinIva = (precio: bigint, a: Alicuota) => mulDiv(precio, 1000n, 1000n + milesimos(a));

const sumar = (xs: (string | null)[]): string | null =>
  xs.includes(null) ? null : aTexto(xs.reduce((s, x) => s + aBig(x!, 2)!, 0n), 2);

function armar(lineas: LineaIva[]): Iva {
  return { lineas, iva_usd: sumar(lineas.map((l) => l.iva_usd)) };
}

function conCosto(lineas: LineaIva[], usd: string | null, ars: string | null): IvaCompra {
  const total = (costo: string | null, iva: string | null) => (costo === null || iva === null ? null : sumar([costo, iva]));
  const iva = armar(lineas);
  return {
    ...iva, costo_usd: usd, total_usd: total(usd, iva.iva_usd),
    costo_ars: ars, total_ars: total(ars, sumar(lineas.map((l) => l.iva_ars))),
  };
}

/** El IVA de los insumos aplicados, sobre el costo guardado en cada labor. */
export function ivaDeLabores(e: EstadoSim, labores: Pick<LaborSim, "insumos">[]): Iva {
  return ivaDeCostos(labores.flatMap((l) => l.insumos).map((i) => ({ producto: e.productos.find((p) => p.id === i.producto_id)!, costo: i.costo })));
}

export function ivaDeCostos(insumos: { producto: Pick<ProductoSim, "nombre" | "categoria">; costo: string | null }[]): Iva {
  return armar(ALICUOTAS.flatMap((a): LineaIva[] => {
    const base = insumos.filter((i) => alicuotaDe(i.producto) === a).reduce((s, i) => s + (i.costo ? aBig(i.costo, 2)! : 0n), 0n);
    return base === 0n ? [] : [{ alicuota: a, base_usd: aTexto(base, 2), iva_usd: aTexto(mulDiv(base, milesimos(a), 1000n), 2), base_ars: null, iva_ars: null }];
  }));
}

export interface ItemConIva {
  producto: Pick<ProductoSim, "nombre" | "categoria">;
  cantidad: string;
  precio_unitario: string | null;
  precio_unitario_usd: string | null;
  precio_con_iva?: string | null;
}

/** El IVA de una compra. Si el precio se dijo con IVA, es la diferencia con lo dicho: el total da lo que se pagó. */
export function ivaDeCompra(items: ItemConIva[], moneda: Moneda, usd: string, ars: string | null): IvaCompra {
  const centavos = (x: bigint) => aTexto(mulDiv(x, 1n, pot10(8)), 2); // las sumas van con 10 decimales
  const enPesos = moneda === "ARS";
  const lineas = ALICUOTAS.flatMap((a): LineaIva[] => {
    const s = { base: 0n, iva: 0n, baseUsd: 0n, ivaUsd: 0n };
    for (const i of items) {
      if (alicuotaDe(i.producto) !== a || !i.precio_unitario_usd) continue;
      const cant = aBig(i.cantidad, 3)!, usdUnidad = aBig(i.precio_unitario_usd, 4)!;
      const unidad = i.precio_unitario ? aBig(i.precio_unitario, 4)! : enPesos ? mulDiv(usdUnidad, TC, pot10(4)) : usdUnidad;
      const base = cant * unidad * 1000n, baseUsd = cant * usdUnidad * 1000n;
      const con = i.precio_con_iva && cant * aBig(i.precio_con_iva, 4)! * 1000n;
      s.base += base;
      s.baseUsd += baseUsd;
      s.iva += con ? con - base : (base * milesimos(a)) / 1000n;
      s.ivaUsd += con ? (enPesos ? mulDiv(con, pot10(4), TC) : con) - baseUsd : (baseUsd * milesimos(a)) / 1000n;
    }
    return s.baseUsd === 0n ? [] : [{
      alicuota: a, base_usd: centavos(s.baseUsd), iva_usd: centavos(s.ivaUsd),
      base_ars: enPesos ? centavos(s.base) : null, iva_ars: enPesos ? centavos(s.iva) : null,
    }];
  });
  return conCosto(lineas, usd, ars);
}

/** El IVA de una compra de gasoil, desde el importe dicho. */
export function ivaDeGasoil(c: Pick<CombustibleSim, "importe_total" | "total_usd" | "precio_con_iva" | "moneda">): IvaCompra {
  const partir = (importe: string | null): [string | null, string | null] => {
    if (importe === null) return [null, null];
    const n = aBig(importe, 2)!;
    if (c.precio_con_iva === false) return [importe, aTexto(mulDiv(n, 210n, 1000n), 2)];
    const base = sinIva(n, "21");
    return [aTexto(base, 2), aTexto(n - base, 2)];
  };
  const [base_usd, iva_usd] = partir(c.total_usd);
  const [base_ars, iva_ars] = partir(c.moneda === "ARS" ? c.importe_total : null);
  return conCosto([{ alicuota: "21", base_usd, iva_usd, base_ars, iva_ars }], base_usd, base_ars);
}

/** El de varias compras, en US$. */
export function juntarIva(ivas: (Iva | undefined)[], costo: string | null): IvaCompra {
  const todas = ivas.flatMap((i) => i?.lineas ?? []);
  const lineas = ALICUOTAS.flatMap((a): LineaIva[] => {
    const de = todas.filter((l) => l.alicuota === a);
    return de.length ? [{ alicuota: a, base_usd: sumar(de.map((l) => l.base_usd)), iva_usd: sumar(de.map((l) => l.iva_usd)), base_ars: null, iva_ars: null }] : [];
  });
  return conCosto(lineas, costo ?? sumar(lineas.map((l) => l.base_usd)), null);
}

export const handlersIva = (estado: () => EstadoSim) => [
  http.put("*/api/configuracion/iva", async ({ request }) => {
    const e = estado();
    const u = quienDe(e, request);
    if (u instanceof Response) return u;
    const cuerpo = await leerCuerpo(request);
    const muestra = esObjeto(cuerpo) ? cuerpo.muestra_iva : undefined;
    if (typeof muestra !== "boolean") return invalido("Decí si querés ver el IVA o no.", "muestra_iva");
    if (u.rol !== "dueno") return sinPermiso("Solo el dueño puede prender o apagar el IVA.");
    e.establecimiento.muestra_iva = muestra;
    return HttpResponse.json({ muestra_iva: muestra });
  }),
];
