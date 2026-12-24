// ¿Cuánto me deja? (mejoras de diciembre, punto 2): el panel hace la cuenta mientras se escribe. Los casos son los mismos del
// backend: lo que se ve antes de guardar es lo que después dicen la lista y el bot.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { TipoCampo } from "../src/api/tipos";
import { fraccion } from "../src/util/fracciones";
import { calcularMargen, kilosParaPagar } from "../src/util/margen";

interface Margen {
  nombre: string; ha: string; precio: string; flete: string; gastos: string; cosecha: string; campo: TipoCampo; alquiler: string | null;
  rindes: string[]; por_ha: string[]; lote: string[]; para_no_perder: string | null;
}
interface ParaPagar { nombre: string; costo: string; precio: string; flete: string; alquiler_pct: string | null; kg: string | null }
const CASOS: { margenes: Margen[]; para_pagar: ParaPagar[] } = JSON.parse(readFileSync(resolve(__dirname, "../../backend/tests/unit/casos_margen.json"), "utf8"));

describe("margen: los mismos casos que el backend", () => {
  it.each(CASOS.margenes.map((c) => [c.nombre, c] as const))("%s", (_nombre, c) => {
    const cuenta = calcularMargen({ precio: c.precio, flete: c.flete, gastos: [c.gastos], cosecha: c.cosecha, campo: c.campo, alquiler: c.alquiler });
    expect(c.rindes.map((r) => cuenta.porHa(r))).toEqual(c.por_ha);
    expect(c.rindes.map((r) => cuenta.delLote(r, c.ha))).toEqual(c.lote);
    expect(cuenta.paraNoPerder()).toBe(c.para_no_perder);
  });

  it("los gastos pueden venir en partes: lo ya gastado más lo que falta", () => {
    const base = { precio: "300", flete: "55", cosecha: "45", campo: "propio", alquiler: null } as const;
    expect(calcularMargen({ ...base, gastos: ["84.65", "120"] }).porHa("2200")).toBe(calcularMargen({ ...base, gastos: ["204.65"] }).porHa("2200"));
  });

  it.each(CASOS.para_pagar.map((c) => [c.nombre, c] as const))("para pagar una labor: %s", (_nombre, c) => {
    expect(kilosParaPagar(fraccion(c.costo), c.precio, c.flete, c.alquiler_pct)).toBe(c.kg);
  });
});
