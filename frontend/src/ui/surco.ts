import type { Lote } from "../api/tipos";

/**
 * Color de los surcos del lote: tierra si está en preparación o sin ciclo; si no, según el cultivo (soja verde, maíz
 * amarillo, trigo naranja clarito, sorgo marrón, algodón gris clarito, girasol naranja fuerte) y verde cualquier otro.
 */
const SURCOS = ["soja", "maiz", "trigo", "sorgo", "algodon", "girasol"] as const;
export type Surco = (typeof SURCOS)[number] | "preparacion";

export function surcoDe(lote: Lote): Surco {
  if (lote.ciclo?.estado !== "abierto") return "preparacion";
  const nombre = (lote.ciclo.cultivo?.nombre ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
  return SURCOS.find((c) => c === nombre) ?? "soja";
}
