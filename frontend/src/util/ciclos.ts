import type { CicloResumen } from "../api/tipos";
import { campanaDeFecha } from "./fechas";

/** La campaña de un ciclo sale de su nombre ("Soja 2026/27"), que lo pone el backend; si no está, de cuándo empezó. */
export function campanaDelCiclo(c: Pick<CicloResumen, "nombre" | "fecha_inicio">): number {
  const dicha = /\b(\d{4})\/\d{2}\b/.exec(c.nombre);
  return dicha ? Number(dicha[1]) : campanaDeFecha(c.fecha_inicio);
}
