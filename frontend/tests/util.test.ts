import { describe, expect, it } from "vitest";
import { fechaCorta, fechaRelativa, hoy, sumarDias } from "../src/util/fechas";
import { formatearMm, formatearNumero, normalizarNumero } from "../src/util/numeros";
import { aDecimos, deDecimos } from "../src/api/simulada/estado";

describe("fechas en hora de Argentina (RB-25)", () => {
  it("hoy es el día de Argentina aunque en UTC ya sea mañana", () => {
    // 23:30 del 2/12 en Argentina = 02:30 del 3/12 en UTC.
    expect(hoy(new Date("2026-12-03T02:30:00Z"))).toBe("2026-12-02");
    expect(hoy(new Date("2026-12-03T03:00:00Z"))).toBe("2026-12-03");
  });

  it("suma días cruzando meses y años", () => {
    expect(sumarDias("2026-12-31", 1)).toBe("2027-01-01");
    expect(sumarDias("2026-03-01", -1)).toBe("2026-02-28");
    expect(sumarDias("2028-03-01", -1)).toBe("2028-02-29");
  });

  it("muestra fechas cortas, con el año solo si no es el actual", () => {
    expect(fechaCorta("2026-12-02", "2026-12-03")).toBe("mié 2/12");
    expect(fechaCorta("2025-12-02", "2026-12-03")).toBe("mar 2/12/2025");
    expect(fechaRelativa("2026-12-03", "2026-12-03")).toBe("hoy");
    expect(fechaRelativa("2026-12-02", "2026-12-03")).toBe("ayer");
    expect(fechaRelativa("2026-11-30", "2026-12-03")).toBe("lun 30/11");
  });
});

describe("números como texto, sin coma flotante", () => {
  it("acepta coma o punto decimal y espacios", () => {
    expect(normalizarNumero("12,5")).toBe("12.5");
    expect(normalizarNumero(" 25 ")).toBe("25");
    expect(normalizarNumero("12.5")).toBe("12.5");
    expect(normalizarNumero(",5")).toBe("0.5");
    expect(normalizarNumero("1.234,5")).toBe("1234.5");
    expect(normalizarNumero("-3")).toBe("-3");
  });

  it("rechaza lo que no es un número", () => {
    for (const t of ["", "   ", "abc", "12mm", "1,2,3", "1e3", "NaN", "Infinity"]) expect(normalizarNumero(t)).toBeNull();
  });

  it("formatea a la argentina sin perder decimales", () => {
    expect(formatearNumero("1234567.891")).toBe("1.234.567,891");
    expect(formatearNumero("0.1")).toBe("0,1");
    expect(formatearMm("25.0")).toBe("25");
    expect(formatearMm("12.5")).toBe("12,5");
  });
});

describe("la API simulada redondea los mm como el backend (normalizar_mm)", () => {
  it("un decimal, mitad hacia arriba", () => {
    expect(deDecimos(aDecimos("12.25")!)).toBe("12.3");
    expect(deDecimos(aDecimos("12.24")!)).toBe("12.2");
    expect(deDecimos(aDecimos("12,5")!)).toBe("12.5");
    expect(deDecimos(aDecimos("7")!)).toBe("7.0");
    expect(aDecimos("abc")).toBeNull();
  });
});
