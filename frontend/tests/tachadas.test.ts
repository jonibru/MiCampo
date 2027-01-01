// Qué va en cada tachada (mejoras de diciembre, punto B): el formulario hace la cuenta en el celular mientras se escribe.
// Los casos son los mismos del backend: lo que se ve antes de guardar es lo que sale en la orden, el mensaje y el PDF.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { calcularTachadas, caldoDe, litrosConTachadas, repartir } from "../src/util/tachadas";

interface Caso {
  nombre: string; ha: string; tanque: string | null; caldo: string | null; tachadas?: string[]; caldo_ha?: string; productos: [string, string | null, string?][]; resulta?: (string | null)[];
  resumen: string; llenas: number; ha_llena: string | null; ha_ultima: string | null; filas: (string | null)[][]; agua: (string | null)[] | null; agua_ha: string | null;
}
const CASOS: Caso[] = JSON.parse(readFileSync(resolve(__dirname, "../../backend/tests/unit/casos_tachadas.json"), "utf8"));
const calcular = (ha: string, tanque: string | null, caldo: string | null, productos: [string, string | null, string?][], tachadas?: string[]) =>
  calcularTachadas(ha, tanque, caldo, productos.map(([unidad, dosis, por_tachada], n) => ({ nombre: `P${n}`, unidad, dosis_ha: dosis ?? "", por_tachada })), tachadas);

describe("tachadas: los mismos casos que el backend", () => {
  it.each(CASOS.map((c) => [c.nombre, c] as const))("%s", (_nombre, c) => {
    const t = calcular(c.ha, c.tanque, c.caldo, c.productos, c.tachadas);
    if (!t || "error" in t) throw new Error(t?.error ?? "sin cuenta");
    const { filas: conPartes, grupos, ...resto } = t;
    const filas = conPartes.map(({ partes: _, ...f }) => f);
    expect(grupos!.reduce((s, g) => s + g.cantidad, 0)).toBe(c.tachadas?.length ?? c.llenas + (c.ha_ultima ? 1 : 0));
    expect(caldoDe(c.tanque, c.caldo, c.tachadas)).toBe(c.caldo_ha ?? c.caldo);
    expect(resto).toEqual({ dichas: !!c.tachadas, con_agua: c.agua !== null, resumen: c.resumen, llenas: c.llenas, ha_llena: c.ha_llena, ha_ultima: c.ha_ultima });
    const productos = c.productos.map(([unidad, dosis, por_tachada], n) => ({ nombre: `P${n}`, unidad, dosis_ha: dosis ?? c.resulta![n], ...(por_tachada && { por_tachada }), llena: c.filas[n][0], ultima: c.filas[n][1], total: c.filas[n][2] }));
    expect(filas).toEqual([...productos, ...(c.agua ? [{ nombre: "Agua", unidad: "l", dosis_ha: c.agua_ha, llena: c.agua[0], ultima: c.agua[1], total: c.agua[2] }] : [])]);
  });

  it("si los productos superan el caldo no hay cuenta: dice por qué, como el backend", () => {
    expect(calcular("80", "40", "10", [["l", "12.5"]]))
      .toEqual({ error: "Los productos suman 12,5 litros por ha y el caldo es de 10. Revisá las dosis o el caldo." });
    expect(calcular("80", "40", "10", [["kg", "12.5"]])).not.toHaveProperty("error"); // los kilos no cuentan
  });

  it("lo que va por tachada tiene que entrar en cada una", () => {
    expect(calcular("41", "100", "10", [["l", null, "15"]])).toEqual({ error: "En una tachada de 1 ha los productos suman 15 litros y no entran: lleva 10 litros en total." });
  });

  it("redondea lo escrito como lo guarda la base: 2 decimales, y 4 en la dosis", () => {
    expect(calcular("80.004", "3000", "100", [["l", "2.50001"]])).toEqual(calcular("80", "3000", "100", [["l", "2.5"]]));
  });

  it.each([["0", "3000", "100", "1"], ["80", "0", "100", "1"], ["80", "3000", "0", "1"], ["80", "3000", "-1", "1"], ["80", "3000", "100", "0"], ["80", "3000", "0.001", "1"]])(
    "sin números que sirvan no hace la cuenta (%s ha, %s l, %s l/ha, dosis %s)", (ha, tanque, caldo, dosis) => {
      expect(calcular(ha, tanque, caldo, [["l", dosis]])).toBeNull();
    });
});

// Las mismas cuentas que test_repartir y _litros_con_tachadas del backend (31/12/2026).
describe("tachadas dichas por sus ha", () => {
  it.each([
    ["110", [["2", "55"]], ["55", "55"]],
    ["100", [["2", "30"], ["1", "40"]], ["30", "30", "40"]],
    ["110", [["", "50"]], ["50", "50", "10"]],
    ["40", [["", "55"]], ["40"]],
    ["110", [["2", ""]], ["55", "55"]],
    ["110", [["2", "50"], ["1", ""]], ["50", "50", "10"]],
    ["110", [["3", ""]], ["36.6667", "36.6667", "36.6667"]],
    ["110", [["3", "36.67"]], ["36.67", "36.67", "36.67"]],
  ] as [string, [string, string][], string[]][])("%s ha en %j", (ha, pedidas, esperadas) => {
    expect(repartir(ha, pedidas.map(([cantidad, h]) => ({ cantidad, ha: h })))).toEqual(esperadas);
  });

  it.each([
    [[["2", "50"]], "Las tachadas suman 100 ha y la orden es de 110."],
    [[["3", "50"]], "Las tachadas suman 150 ha y la orden es de 110."],
    [[["2", "55"], ["1", ""]], "Las tachadas suman 110 ha y la orden es de 110."],
    [[["", "50"], ["2", ""]], "No queda claro cuántas tachadas son y de cuántas ha."],
    [[["", "0.1"]], "Una orden lleva hasta 200 tachadas."],
    [[["1", "10"], ["1", "20"], ["1", "30"], ["1", "15"], ["1", "35"]], "Las tachadas pueden ser de hasta 4 medidas distintas."],
  ] as [[string, string][], string][])("%j no cierra", (pedidas, error) => {
    expect(repartir("110", pedidas.map(([cantidad, ha]) => ({ cantidad, ha })))).toEqual({ error });
  });

  it.each([["0", "50"], ["1.5", "50"], ["2", "0"]])("%s de %s no es un reparto", (cantidad, ha) => {
    expect(repartir("110", [{ cantidad, ha }])).toBeNull();
  });

  it("usa el caldo de siempre si entra; si no, el tanque lleno, y el dicho tiene que entrar", () => {
    const cargado = { tanque: "3000", caldo: "100" }, nada = { tanque: null, caldo: null };
    expect(litrosConTachadas(["20", "20"], nada, cargado)).toEqual({ tanque: "3000", caldo: "100" });
    expect(litrosConTachadas(["55", "55"], nada, cargado)).toEqual({ tanque: "3000", caldo: null });
    expect(litrosConTachadas(["55", "55"], { tanque: "5500", caldo: null }, cargado)).toEqual({ tanque: "5500", caldo: "100" });
    expect(litrosConTachadas(["55", "55"], nada, null)).toEqual(nada);
    expect(litrosConTachadas(["40", "40"], { tanque: null, caldo: "100" }, cargado)).toEqual({ error: "En una tachada de 40 ha van 4.000 litros de caldo y el tanque es de 3.000." });
  });
});
