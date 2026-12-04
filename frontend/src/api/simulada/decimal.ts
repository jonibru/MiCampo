// Aritmética decimal exacta (BigInt) para la API simulada: los importes y cantidades nunca pasan por coma flotante.
import { normalizarEscala } from "./estado";

export const pot10 = (n: number): bigint => 10n ** BigInt(n);

/** Un decimal escrito como texto, como entero con la escala dada. null si no es un número. */
export function aBig(texto: string, escala: number): bigint | null {
  const t = normalizarEscala(texto, escala);
  if (t === null) return null;
  const negativo = t.startsWith("-");
  const v = BigInt((negativo ? t.slice(1) : t).replace(".", ""));
  return negativo ? -v : v;
}

export function aTexto(valor: bigint, escala: number): string {
  const negativo = valor < 0n;
  const digitos = (negativo ? -valor : valor).toString().padStart(escala + 1, "0");
  const t = escala ? `${digitos.slice(0, -escala)}.${digitos.slice(-escala)}` : digitos;
  return (negativo ? "-" : "") + t;
}

/** a × b ÷ c, redondeando hacia arriba en la mitad. */
export function mulDiv(a: bigint, b: bigint, c: bigint): bigint {
  const n = a * b;
  const negativo = (n < 0n) !== (c < 0n);
  const an = n < 0n ? -n : n;
  const ac = c < 0n ? -c : c;
  const r = (an * 2n + ac) / (2n * ac);
  return negativo ? -r : r;
}
