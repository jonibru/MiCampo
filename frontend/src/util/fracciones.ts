// Fracciones exactas para las cuentas que el panel hace mientras se escribe (tachadas.ts, margen.ts): se redondea recién al
// final, igual que el backend.
export type Fraccion = readonly [bigint, bigint]; // numerador y denominador; el denominador, siempre positivo

/** Un número escrito con punto: "12.5", "-3". */
export const fraccion = (texto: string): Fraccion => {
  const [entero, decimales = ""] = texto.split(".");
  return [BigInt(entero + decimales), 10n ** BigInt(decimales.length)];
};
export const por = (a: Fraccion, b: Fraccion): Fraccion => [a[0] * b[0], a[1] * b[1]];
export const mas = (a: Fraccion, b: Fraccion): Fraccion => [a[0] * b[1] + b[0] * a[1], a[1] * b[1]];
export const menos = (a: Fraccion, b: Fraccion): Fraccion => [a[0] * b[1] - b[0] * a[1], a[1] * b[1]];
/** `b` tiene que ser más que cero. */
export const dividido = (a: Fraccion, b: Fraccion): Fraccion => [a[0] * b[1], a[1] * b[0]];

export const sinCeros = (t: string) => (t.includes(".") ? t.replace(/\.?0+$/, "") : t);

/** Como texto, sin ceros de más. El medio paso se redondea para afuera: 0,005 es 0,01 y −0,005 es −0,01. */
export function redondo([n, d]: Fraccion, decimales: number): string {
  const absoluto = n < 0n ? -n : n;
  const digitos = ((2n * absoluto * 10n ** BigInt(decimales) + d) / (2n * d)).toString().padStart(decimales + 1, "0");
  const t = decimales === 0 ? digitos : sinCeros(`${digitos.slice(0, -decimales)}.${digitos.slice(-decimales)}`);
  return n < 0n && t !== "0" ? `-${t}` : t;
}
