import type { Lote } from "../api/tipos";

/**
 * Color de los surcos del lote: tierra si está en preparación o sin ciclo; si no, según el cultivo (soja verde, maíz
 * amarillo, trigo naranja clarito, sorgo marrón, algodón gris clarito, girasol naranja fuerte) y verde cualquier otro.
 */
const SURCOS = ["soja", "maiz", "trigo", "sorgo", "algodon", "girasol"] as const;
export type Surco = (typeof SURCOS)[number] | "preparacion";

export function surcoDe(lote: Lote): Surco {
  return lote.ciclo?.estado === "abierto" ? surcoDelCultivo(lote.ciclo.cultivo?.nombre ?? "") : "preparacion";
}

export function surcoDelCultivo(cultivo: string): Surco {
  const nombre = cultivo.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
  return SURCOS.find((c) => c === nombre) ?? "soja";
}
