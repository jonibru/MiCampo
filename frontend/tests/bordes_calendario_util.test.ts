// Utilidades del calendario de lluvias: meses (util/fechas.ts) y suma exacta de mm como texto (util/numeros.ts).
import { describe, expect, it } from "vitest";
import { limitesDelMes, mesDe, nombreMes, semanasDelMes, sumarDias, sumarMeses } from "../src/util/fechas";
import { formatearMm, sumarTextos } from "../src/util/numeros";

function diasDelMes(mes: string): number {
  const [a, m] = mes.split("-").map(Number);
  return new Date(Date.UTC(a, m, 0)).getUTCDate();
}

function todosLosMeses(desde: number, hasta: number): string[] {
  const meses: string[] = [];
  for (let a = desde; a <= hasta; a++) for (let m = 1; m <= 12; m++) meses.push(`${a}-${String(m).padStart(2, "0")}`);
  return meses;
}

describe("meses", () => {
  it("mesDe toma AAAA-MM", () => {
    expect(mesDe("2026-12-03")).toBe("2026-12");
    expect(mesDe("2027-01-01")).toBe("2027-01");
  });

  it("sumarMeses cruza años para los dos lados", () => {
    expect(sumarMeses("2027-01", -1)).toBe("2026-12");
    expect(sumarMeses("2026-12", 1)).toBe("2027-01");
    expect(sumarMeses("2026-12", 0)).toBe("2026-12");
    expect(sumarMeses("2026-12", 13)).toBe("2028-01");
    expect(sumarMeses("2026-01", -25)).toBe("2023-12");
    expect(sumarMeses("2026-03", -12)).toBe("2025-03");
  });

  it("sumarMeses ida y vuelta da el mismo mes", () => {
    for (const mes of todosLosMeses(2024, 2030)) for (const n of [-30, -13, -1, 1, 11, 12, 25]) {
      expect(sumarMeses(sumarMeses(mes, n), -n)).toBe(mes);
    }
  });

  it("limitesDelMes: primer y último día, con bisiestos y fin de año", () => {
    expect(limitesDelMes("2026-12")).toEqual({ desde: "2026-12-01", hasta: "2026-12-31" });
    expect(limitesDelMes("2026-11")).toEqual({ desde: "2026-11-01", hasta: "2026-11-30" });
    expect(limitesDelMes("2026-02")).toEqual({ desde: "2026-02-01", hasta: "2026-02-28" });
    expect(limitesDelMes("2028-02")).toEqual({ desde: "2028-02-01", hasta: "2028-02-29" });
    expect(limitesDelMes("2100-02")).toEqual({ desde: "2100-02-01", hasta: "2100-02-28" }); // no bisiesto
    expect(limitesDelMes("2000-02")).toEqual({ desde: "2000-02-01", hasta: "2000-02-29" }); // bisiesto
    for (const mes of todosLosMeses(2024, 2030)) {
      const { desde, hasta } = limitesDelMes(mes);
      expect(Number(hasta.slice(8))).toBe(diasDelMes(mes));
      expect(sumarDias(hasta, 1)).toBe(`${sumarMeses(mes, 1)}-01`);
      expect(desde).toBe(`${mes}-01`);
    }
  });

  it("nombreMes en castellano y minúscula", () => {
    expect(nombreMes("2026-12")).toBe("diciembre 2026");
    expect(nombreMes("2027-01")).toBe("enero 2027");
    expect(nombreMes("2026-09")).toBe("septiembre 2026");
  });
});

describe("semanasDelMes (lunes a domingo)", () => {
  it("noviembre 2026 empieza en domingo: seis huecos antes del 1", () => {
    const s = semanasDelMes("2026-11");
    expect(s[0]).toEqual([null, null, null, null, null, null, "2026-11-01"]);
    expect(s).toHaveLength(6);
  });

  it("junio 2026 empieza en lunes: ningún hueco antes del 1", () => {
    expect(semanasDelMes("2026-06")[0][0]).toBe("2026-06-01");
  });

  it("febrero 2027 (lunes, 28 días): cuatro semanas sin huecos", () => {
    const s = semanasDelMes("2027-02");
    expect(s).toHaveLength(4);
    expect(s.flat().every((d) => d !== null)).toBe(true);
  });

  it("febrero 2028 bisiesto incluye el 29", () => {
    expect(semanasDelMes("2028-02").flat()).toContain("2028-02-29");
    expect(semanasDelMes("2027-02").flat()).not.toContain("2027-02-29");
  });

  it("propiedad, 2024-2030: semanas de 7, cada día una vez en su columna, sin semanas vacías", () => {
    for (const mes of todosLosMeses(2024, 2030)) {
      const s = semanasDelMes(mes);
      expect(s.every((w) => w.length === 7)).toBe(true);
      expect(s.every((w) => w.some((d) => d !== null))).toBe(true);
      expect(s.length).toBeGreaterThanOrEqual(4);
      expect(s.length).toBeLessThanOrEqual(6);
      const dias = s.flat().filter((d): d is string => d !== null);
      expect(dias).toHaveLength(diasDelMes(mes));
      expect(new Set(dias).size).toBe(dias.length);
      dias.forEach((d, i) => expect(d).toBe(`${mes}-${String(i + 1).padStart(2, "0")}`));
      // La columna de cada día es su día de la semana (lunes = 0).
      s.forEach((w) => w.forEach((d, col) => {
        if (d) expect((new Date(`${d}T12:00:00Z`).getUTCDay() + 6) % 7).toBe(col);
      }));
      // Los huecos solo van al principio de la primera semana y al final de la última.
      const plano = s.flat();
      const primero = plano.findIndex((d) => d !== null);
      const ultimo = plano.length - 1 - [...plano].reverse().findIndex((d) => d !== null);
      expect(plano.slice(primero, ultimo + 1).every((d) => d !== null)).toBe(true);
      expect(primero).toBeLessThan(7);
      expect(plano.length - 1 - ultimo).toBeLessThan(7);
    }
  });
});

describe("sumarTextos: suma exacta de mm sin coma flotante", () => {
  it("0,1 + 0,2 = 0,3 (en float da 0,30000000000000004)", () => {
    expect(sumarTextos(["0.1", "0.2"])).toBe("0.3");
    expect(formatearMm(sumarTextos(["0.1", "0.2"]))).toBe("0,3");
  });

  it("diez veces 0,1 da 1", () => {
    expect(formatearMm(sumarTextos(Array(10).fill("0.1")))).toBe("1");
  });

  it("sin valores da 0", () => {
    expect(sumarTextos([])).toBe("0");
    expect(formatearMm(sumarTextos([]))).toBe("0");
  });

  it("mezcla de decimales distintos, enteros y ceros", () => {
    expect(sumarTextos(["25.0", "0.25"])).toBe("25.25");
    expect(sumarTextos(["25", "12.5"])).toBe("37.5");
    expect(sumarTextos(["0.0", "0.0"])).toBe("0.0");
    expect(formatearMm(sumarTextos(["0.0", "0.0"]))).toBe("0");
    expect(sumarTextos(["999.9", "0.1"])).toBe("1000.0");
    expect(formatearMm(sumarTextos(["999.9", "0.1"]))).toBe("1.000");
  });

  it("negativos y resultados que cruzan el cero", () => {
    expect(sumarTextos(["-0.5", "0.2"])).toBe("-0.3");
    expect(sumarTextos(["-1.5", "1.5"])).toBe("0.0");
    expect(sumarTextos(["-0.05"])).toBe("-0.05");
  });

  it("números más grandes que lo que number representa exacto", () => {
    expect(sumarTextos(["9007199254740993.1", "0.1"])).toBe("9007199254740993.2");
    expect(sumarTextos(["99999999999999999999.9", "0.1"])).toBe("100000000000000000000.0");
  });

  it("propiedad: coincide con la suma en décimos enteros (2000 casos con generador fijo)", () => {
    let semilla = 987654321;
    const azar = () => (semilla = (semilla * 1103515245 + 12345) % 2 ** 31) / 2 ** 31;
    for (let caso = 0; caso < 2000; caso++) {
      const n = Math.floor(azar() * 12);
      const decimos = Array.from({ length: n }, () => Math.floor(azar() * 10001));
      const textos = decimos.map((d) => `${Math.floor(d / 10)}.${d % 10}`);
      const total = decimos.reduce((s, d) => s + d, 0);
      const esperado = n === 0 ? "0" : `${Math.floor(total / 10)}.${total % 10}`;
      expect(sumarTextos(textos)).toBe(esperado);
    }
  });

  it("el orden no cambia el resultado", () => {
    const valores = ["12.5", "0.1", "40.0", "0.2", "999.9", "3"];
    const base = sumarTextos(valores);
    expect(sumarTextos([...valores].reverse())).toBe(base);
    expect(sumarTextos([...valores].sort())).toBe(base);
  });
});
