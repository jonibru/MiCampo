import type { Lote } from "../api/tipos";

/**
 * El color de cada cultivo: soja verde, maíz amarillo, trigo naranja clarito, sorgo marrón, algodón gris clarito, girasol
 * naranja fuerte y verde cualquier otro. La tierra es de lo que está en preparación, también un lote sin ciclo.
 */
const SURCOS = ["soja", "maiz", "trigo", "sorgo", "algodon", "girasol"] as const;
export type Surco = (typeof SURCOS)[number] | "preparacion";

export function surcoDeCultivo(nombre: string): Surco {
  const clave = nombre.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
  return SURCOS.find((c) => c === clave) ?? "soja";
}

export function surcoDe(lote: Pick<Lote, "ciclo">): Surco {
  return lote.ciclo?.estado === "abierto" ? surcoDeCultivo(lote.ciclo.cultivo?.nombre ?? "") : "preparacion";
}
