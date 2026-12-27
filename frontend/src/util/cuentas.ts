// Cuentas de rendimiento (27/12/2026): qué deja un cultivo por ha, en un lote o sin elegir ninguno. La cuenta es la de util/margen.ts; acá
// se junta lo que se puso. Los números van como texto con punto; null: sin poner o mal escrito.
import { fraccion, por, redondo } from "./fracciones";
import { calcularMargen, type CuentaMargen } from "./margen";

/** En qué se paga el alquiler: US$ por ha, kilos por ha del grano `grano` o % de lo cosechado. */
export type UnidadAlquiler = "usd" | "kg" | "pct";

export interface DatosCuenta {
  precio: string | null;
  /** US$ por ha: en partes, lo gastado y lo que falta, o todo junto. Sin ninguno no hay cuenta. */
  gastos: string[];
  /** Lo que no se puso cuenta como cero: la pantalla lo dice. */
  flete: string | null;
  cosecha: string | null;
  alquiler: { unidad: UnidadAlquiler; cuanto: string; /** Es el mismo grano que se siembra. */ mismoGrano: boolean; /** US$ por tonelada, si es otro. */ precioGrano: string | null } | null;
}

/** null si todavía falta el precio, los gastos o el precio del grano con que se paga el alquiler. */
export function cuentaDe({ precio, gastos, flete, cosecha, alquiler: a }: DatosCuenta): CuentaMargen | null {
  if (precio === null || gastos.length === 0) return null;
  const base = { precio, flete: flete ?? "0", cosecha: cosecha ?? "0" };
  if (!a) return calcularMargen({ ...base, gastos, campo: "propio", alquiler: null });
  if (a.unidad === "usd") return calcularMargen({ ...base, gastos: [...gastos, a.cuanto], campo: "propio", alquiler: null });
  if (a.unidad === "pct") return calcularMargen({ ...base, gastos, campo: "alquilado_pct", alquiler: a.cuanto });
  if (a.mismoGrano) return calcularMargen({ ...base, gastos, campo: "alquilado_kg", alquiler: a.cuanto });
  if (a.precioGrano === null) return null;
  // Los kilos de otro grano se pasan a dólares a su precio, sin descontar flete: igual que en la cuenta de un lote sembrado.
  return calcularMargen({ ...base, gastos: [...gastos, redondo(por(por(fraccion(a.cuanto), fraccion(a.precioGrano)), [1n, 1000n]), 9)], campo: "propio", alquiler: null });
}
