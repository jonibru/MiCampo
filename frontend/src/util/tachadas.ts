// Qué va en cada tachada, mientras se arma la orden del plaguero (mejoras de diciembre, punto B). Es la misma cuenta que
// backend/micampo/operaciones/tachadas.py, con fracciones exactas y redondeo recién al final; las dos se prueban con los
// mismos casos (backend/tests/unit/casos_tachadas.json). Una vez guardada la orden, los números son los del backend.
import type { Tachadas } from "../api/tipos";
import { formatearSinCeros, multiplicarTextos, sumarTextos } from "./numeros";

type Fraccion = readonly [bigint, bigint]; // numerador y denominador, nunca negativos

const fraccion = (texto: string): Fraccion => {
  const [entero, decimales = ""] = texto.split(".");
  return [BigInt(entero + decimales), 10n ** BigInt(decimales.length)];
};
const por = (a: Fraccion, b: Fraccion): Fraccion => [a[0] * b[0], a[1] * b[1]];
const dividido = (a: Fraccion, b: Fraccion): Fraccion => [a[0] * b[1], a[1] * b[0]];
const menos = (a: Fraccion, b: Fraccion): Fraccion => [a[0] * b[1] - b[0] * a[1], a[1] * b[1]];

const sinCeros = (t: string) => (t.includes(".") ? t.replace(/\.?0+$/, "") : t);

/** Redondea a medio paso para arriba y lo deja como texto, sin ceros de más. */
function redondo([n, d]: Fraccion, decimales: number): string {
  const digitos = ((2n * n * 10n ** BigInt(decimales) + d) / (2n * d)).toString().padStart(decimales + 1, "0");
  return sinCeros(`${digitos.slice(0, -decimales)}.${digitos.slice(-decimales)}`);
}

/** Lo escrito, redondeado como lo guarda la base; null si no es un número mayor que cero. */
function comoLaBase(texto: string, decimales: number): string | null {
  const t = multiplicarTextos([texto], decimales);
  return t === null || t.startsWith("-") || /^[0.]+$/.test(t) ? null : sinCeros(t);
}

const cuantas = (n: number, ha: string) => `${n} ${n === 1 ? "tachada" : "tachadas"} de ${formatearSinCeros(ha)} ha`;

/**
 * Los números van como texto con punto. Devuelve null si alguno no sirve (no es un número o no es mayor que cero) y el
 * motivo si los productos no entran en el caldo.
 */
export function calcularTachadas(
  ha: string, tanque: string, caldo: string, productos: { nombre: string; unidad: string; dosis_ha: string }[],
): Tachadas | { error: string } | null {
  const h = comoLaBase(ha, 2), t = comoLaBase(tanque, 2), c = comoLaBase(caldo, 2);
  const dosis = productos.map((p) => comoLaBase(p.dosis_ha, 4));
  if (h === null || t === null || c === null || dosis.includes(null)) return null;

  const liquidos = sumarTextos(productos.flatMap((p, n) => (p.unidad === "l" ? [dosis[n]!] : [])));
  const agua = menos(fraccion(c), fraccion(liquidos));
  if (agua[0] < 0n) {
    return {
      error: `Los productos suman ${formatearSinCeros(multiplicarTextos([liquidos], 3)!)} litros por ha y el caldo es de ${formatearSinCeros(c)}. Revisá las dosis o el caldo.`,
    };
  }

  const porTachada = dividido(fraccion(t), fraccion(c));
  const entran = dividido(fraccion(h), porTachada);
  const llenas = entran[0] / entran[1];
  const resto = menos(fraccion(h), por([llenas, 1n], porTachada));
  const haUltima = redondo(resto, 2);
  const hayUltima = haUltima !== "0" || llenas === 0n; // un resto que se lee como 0 ha no es otra tachada

  const fila = (nombre: string, unidad: string, dosis_ha: string, porHa: Fraccion, decimales: number) => ({
    nombre, unidad, dosis_ha,
    llena: llenas > 0n ? redondo(por(porHa, porTachada), decimales) : null,
    ultima: hayUltima ? redondo(por(porHa, resto), decimales) : null,
    total: redondo(por(porHa, fraccion(h)), decimales),
  });
  const n = Number(llenas);
  const haLlena = n > 0 ? redondo(porTachada, 2) : null;
  return {
    resumen: haLlena === null ? cuantas(1, haUltima) : cuantas(n, haLlena) + (hayUltima ? ` y 1 de ${formatearSinCeros(haUltima)} ha` : ""),
    llenas: n, ha_llena: haLlena, ha_ultima: hayUltima ? haUltima : null,
    filas: [...productos.map((p, i) => fila(p.nombre, p.unidad, dosis[i]!, fraccion(dosis[i]!), 3)), fila("Agua", "l", redondo(agua, 1), agua, 1)],
  };
}
