// Qué va en cada tachada (mejoras de diciembre, punto B): el formulario hace la cuenta en el celular mientras se escribe.
// Los casos son los mismos del backend: lo que se ve antes de guardar es lo que sale en la orden, el mensaje y el PDF.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { calcularTachadas } from "../src/util/tachadas";

interface Caso {
  nombre: string; ha: string; tanque: string; caldo: string; productos: [string, string][];
  resumen: string; llenas: number; ha_llena: string | null; ha_ultima: string | null; filas: (string | null)[][]; agua: (string | null)[]; agua_ha: string;
}
const CASOS: Caso[] = JSON.parse(readFileSync(resolve(__dirname, "../../backend/tests/unit/casos_tachadas.json"), "utf8"));
const calcular = (ha: string, tanque: string, caldo: string, productos: [string, string][]) =>
  calcularTachadas(ha, tanque, caldo, productos.map(([unidad, dosis_ha], n) => ({ nombre: `P${n}`, unidad, dosis_ha })));

describe("tachadas: los mismos casos que el backend", () => {
  it.each(CASOS.map((c) => [c.nombre, c] as const))("%s", (_nombre, c) => {
    const t = calcular(c.ha, c.tanque, c.caldo, c.productos);
    if (!t || "error" in t) throw new Error(t?.error ?? "sin cuenta");
    const { filas, ...resto } = t;
    expect(resto).toEqual({ resumen: c.resumen, llenas: c.llenas, ha_llena: c.ha_llena, ha_ultima: c.ha_ultima });
    const productos = c.productos.map(([unidad, dosis], n) => ({ nombre: `P${n}`, unidad, dosis_ha: dosis, llena: c.filas[n][0], ultima: c.filas[n][1], total: c.filas[n][2] }));
    expect(filas).toEqual([...productos, { nombre: "Agua", unidad: "l", dosis_ha: c.agua_ha, llena: c.agua[0], ultima: c.agua[1], total: c.agua[2] }]);
  });

  it("si los productos superan el caldo no hay cuenta: dice por qué, como el backend", () => {
    expect(calcular("80", "40", "10", [["l", "12.5"]]))
      .toEqual({ error: "Los productos suman 12,5 litros por ha y el caldo es de 10. Revisá las dosis o el caldo." });
    expect(calcular("80", "40", "10", [["kg", "12.5"]])).not.toHaveProperty("error"); // los kilos no cuentan
  });

  it("redondea lo escrito como lo guarda la base: 2 decimales, y 4 en la dosis", () => {
    expect(calcular("80.004", "3000", "100", [["l", "2.50001"]])).toEqual(calcular("80", "3000", "100", [["l", "2.5"]]));
  });

  it.each([["0", "3000", "100", "1"], ["80", "0", "100", "1"], ["80", "3000", "0", "1"], ["80", "3000", "-1", "1"], ["80", "3000", "100", "0"], ["80", "3000", "0.001", "1"]])(
    "sin números que sirvan no hace la cuenta (%s ha, %s l, %s l/ha, dosis %s)", (ha, tanque, caldo, dosis) => {
      expect(calcular(ha, tanque, caldo, [["l", dosis]])).toBeNull();
    });
});
