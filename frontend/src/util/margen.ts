// ¿Cuánto me deja? (mejoras de diciembre, punto 2): el margen de un lote, mientras se escriben los números. Es la misma cuenta
// que backend/micampo/operaciones/margen.py, con fracciones exactas y redondeo recién al final; las dos se prueban con los
// mismos casos (backend/tests/unit/casos_margen.json). Los números van como texto con punto.
import type { Calculadora, ParaPagar, ProyeccionGuardada, TipoCampo } from "../api/tipos";
import { dividido, fraccion, mas, menos, por, redondo, type Fraccion } from "./fracciones";

export interface DatosMargen {
  /** US$ por tonelada. */
  precio: string;
  flete: string;
  /** US$ por ha: lo gastado y lo que falta, o todo a mano. */
  gastos: string[];
  cosecha: string;
  campo: TipoCampo;
  /** Kilos por ha o %, según el campo. */
  alquiler: string | null;
}

const CERO: Fraccion = [0n, 1n];

/** Lo que queda por kilo: el precio menos el flete, y sin la parte del dueño del campo si se paga un porcentaje. */
const quedaPorKilo = (precio: string, flete: string, alquilerPct: string | null): Fraccion =>
  por(por(menos(fraccion(precio), fraccion(flete)), [1n, 1000n]), menos([1n, 1n], por(fraccion(alquilerPct ?? "0"), [1n, 100n])));

const paraArriba = ([n, d]: Fraccion): string => ((n + d - 1n) / d).toString();

export function calcularMargen(d: DatosMargen) {
  const queda = quedaPorKilo(d.precio, d.flete, d.campo === "alquilado_pct" ? d.alquiler : null);
  const kilosAlquiler = d.campo === "alquilado_kg" && d.alquiler ? fraccion(d.alquiler) : CERO;
  const costos = [...d.gastos, d.cosecha].map(fraccion).reduce(mas, CERO);
  /** Lo que vale la parte del dueño del campo, ya descontado el flete. */
  const pagoAlquiler = (rinde: string): Fraccion => {
    const neto = quedaPorKilo(d.precio, d.flete, null);
    if (neto[0] <= 0n) return CERO;
    return d.campo === "alquilado_pct" ? por(por(fraccion(rinde), neto), por(fraccion(d.alquiler ?? "0"), [1n, 100n])) : por(kilosAlquiler, neto);
  };
  const margen = (rinde: string) => menos(por(menos(fraccion(rinde), kilosAlquiler), queda), costos);
  return {
    porHa: (rinde: string, decimales = 2) => redondo(margen(rinde), decimales),
    delLote: (rinde: string, ha: string) => redondo(por(margen(rinde), fraccion(ha)), 2),
    /**
     * El margen en %: lo que deja de cada 100 dólares puestos en gastos, cosecha y alquiler. El flete no cuenta como puesto: ya
     * está descontado del precio. Entero; null si no se puso nada.
     */
    enPct: (rinde: string) => {
      const puesto = mas(costos, pagoAlquiler(rinde));
      return puesto[0] > 0n ? redondo(por(dividido(margen(rinde), puesto), [100n, 1n]), 0) : null;
    },
    /** El rinde que deja el margen en cero, en kilos enteros para arriba. Null si no hay rinde que alcance. */
    paraNoPerder: () => (queda[0] > 0n ? paraArriba(mas(dividido(costos, queda), kilosAlquiler)) : null),
  };
}

export type CuentaMargen = ReturnType<typeof calcularMargen>;

/** La cuenta con los datos del lote; null si falta alguno. La misma que `con_datos` del backend. */
export function cuentaConDatos(c: Calculadora): CuentaMargen | null {
  const { datos: d } = c, a = d.alquiler;
  if (!d.resultado || !a || c.precio === null || c.flete === null || d.cosecha === null || d.falta_gastar === null) return null;
  const otroGrano = a.usd_ha !== null;
  return calcularMargen({
    precio: c.precio, flete: c.flete, gastos: [c.gastado_ha, d.falta_gastar, ...(otroGrano ? [a.usd_ha!] : [])], cosecha: d.cosecha,
    campo: otroGrano ? "propio" : a.modo, alquiler: otroGrano ? null : a.alquiler,
  });
}

/** La cuenta que se guardó hecha a mano. */
export const cuentaAMano = (c: Calculadora, g: ProyeccionGuardada): CuentaMargen => calcularMargen({
  precio: g.precio, flete: g.flete, gastos: g.gastos_a_mano !== null ? [g.gastos_a_mano] : [c.gastado_ha, g.falta_gastar!], cosecha: g.cosecha, campo: g.campo, alquiler: g.alquiler,
});

/** Cuántos kilos de más por ha pagan una labor, en kilos enteros para arriba. Null si no hay rinde que alcance. */
export function kilosParaPagar(costoHa: Fraccion, precio: string, flete: string, alquilerPct: string | null): string | null {
  const queda = quedaPorKilo(precio, flete, alquilerPct);
  return queda[0] > 0n ? paraArriba(dividido(costoHa, queda)) : null;
}

/** La parte de lo cosechado que se lleva el dueño del campo: la del campo o, sin definir, la de la cuenta a mano. */
function alquilerPct({ datos: { alquiler: a }, guardada: g }: Pick<Calculadora, "datos" | "guardada">): string | null {
  if (a) return a.modo === "alquilado_pct" ? a.alquiler : null;
  return g?.campo === "alquilado_pct" ? g.alquiler : null;
}

/**
 * Lo mismo que `para_pagar` del backend (operaciones/proyecciones.py), mientras se arma la orden: los productos más el servicio, con los
 * precios de hoy, contra lo que deja el grano del lote. Un precio en null falta cargar.
 */
export function pagoDeLabor(
  c: Pick<Calculadora, "precio" | "flete" | "datos" | "guardada" | "cultivo">, equipo: string, servicio: string | null,
  productos: { nombre: string; dosis_ha: string; precio: string | null }[],
): ParaPagar {
  const falta = productos.filter((p) => p.precio === null).map((p) => `el precio de ${p.nombre}`);
  if (servicio === null) falta.push(`el valor de referencia del ${equipo}`);
  const costo = falta.length > 0 ? null : productos.map((p) => por(fraccion(p.dosis_ha), fraccion(p.precio!))).reduce(mas, fraccion(servicio!));
  if (c.precio === null || c.flete === null) falta.push(`el precio de venta de ${c.cultivo.nombre.toLowerCase()}`);
  return {
    costo_ha: costo && redondo(costo, 2),
    kg_ha: costo && falta.length === 0 ? kilosParaPagar(costo, c.precio!, c.flete!, alquilerPct(c)) : null,
    grano: c.cultivo.nombre, falta,
  };
}
