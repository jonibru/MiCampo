// Bordes de números y fechas (sin pantalla): redondeo de la simulada contra normalize_mm del backend,
// ida y vuelta entre lo que el panel muestra y lo que el panel entiende, y "hoy" en Argentina.
import { describe, expect, it } from "vitest";
import { aDecimos, deDecimos } from "../src/api/simulada/estado";
import { hoy, sumarDias } from "../src/util/fechas";
import { formatearMm, formatearNumero, normalizarNumero } from "../src/util/numeros";

/**
 * Referencia exacta de normalizar_mm (Decimal(...).quantize(Decimal("0.1"), ROUND_HALF_UP)) con BigInt,
 * para textos "-?\d+(\.\d*)?" o "-?\.\d+". Devuelve décimos.
 */
function referenciaDecimos(texto: string): bigint | null {
  const t = texto.trim().replace(/,/g, ".");
  const m = /^(-?)(\d*)(?:\.(\d*))?$/.exec(t);
  if (!m || (m[2] === "" && (m[3] ?? "") === "")) return null;
  const [, signo, entero, frac = ""] = m;
  let d = BigInt(entero || "0") * 10n + BigInt(frac[0] ?? "0");
  // ROUND_HALF_UP de Decimal: se aleja del cero si lo descartado es >= 0,05.
  if (Number(frac[1] ?? "0") >= 5) d += 1n;
  return signo ? -d : d;
}

// Generador determinístico (sin Math.random, para que la corrida sea reproducible).
function generador(semilla: number) {
  let s = semilla >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

describe("redondeo de la simulada = backend (normalizar_mm, ROUND_HALF_UP)", () => {
  it.each([
    ["0.05", "0.1"],
    ["0,05", "0.1"],
    ["0.04", "0.0"],
    ["0.0499999", "0.0"],
    ["999.95", "1000.0"],
    ["999,94", "999.9"],
    ["1000.04", "1000.0"],
    ["12.25", "12.3"],
    ["12.35", "12.4"], // half-up, no half-even
    ["0.95", "1.0"],
    ["00012.50", "12.5"],
  ])("%s -> %s", (entrada, salida) => {
    expect(deDecimos(aDecimos(entrada)!)).toBe(salida);
  });

  it("negativos: -0,05 se redondea a -0,1 (se rechaza) y -0,04 a cero (se acepta), como en el backend", () => {
    expect(aDecimos("-0.05")).toBe(-1);
    expect(deDecimos(aDecimos("-0.04")!)).toBe("0.0");
  });

  it("propiedad: con 5000 textos al azar, la simulada da los mismos décimos que la referencia exacta", () => {
    const azar = generador(20261203);
    for (let i = 0; i < 5000; i++) {
      const largoEntero = Math.floor(azar() * 6);
      const largoFrac = Math.floor(azar() * 6);
      const digitos = (n: number) => Array.from({ length: n }, () => Math.floor(azar() * 10)).join("");
      const entero = digitos(largoEntero);
      const frac = digitos(largoFrac);
      const sep = azar() < 0.5 ? "." : ",";
      const texto = (azar() < 0.1 ? "-" : "") + entero + (largoFrac ? sep + frac : "");
      const ref = referenciaDecimos(texto);
      const sim = aDecimos(texto);
      if (ref === null) continue;
      expect(sim, texto).not.toBeNull();
      expect(BigInt(sim!), texto).toBe(ref === -0n ? 0n : ref);
    }
  });

  it("enteros enormes no pasan por debajo del máximo por pérdida de precisión", () => {
    expect(aDecimos("1".repeat(400))! > 10000).toBe(true);
    expect(aDecimos("9".repeat(17) + ".9")! > 10000).toBe(true);
  });
});

describe("lo que el panel entiende de lo que escribe la persona", () => {
  it.each([
    ["0,05", "0.05"],
    ["999,95", "999.95"],
    [" 12 , 5 ", "12.5"],
    ["1 000", "1000"], // espacio duro (teclados que pegan con NBSP)
    ["1.234,5", "1234.5"],
    ["1,000", "1.000"], // coma decimal: un mm
  ])("%j -> %j", (entrada, salida) => {
    expect(normalizarNumero(entrada)).toBe(salida);
  });

  it.each(["", "   ", "+5", "٣", "1_000", "1e2", "5,", "5.", "--5", "1.234.567", "١٢"])(
    "rechaza %j sin mandarlo",
    (entrada) => {
      expect(normalizarNumero(entrada)).toBeNull();
    },
  );

  it("un número muy largo se manda como texto, sin pasar por float", () => {
    const largo = "123456789012345678901234567890,123456789";
    expect(normalizarNumero(largo)).toBe("123456789012345678901234567890.123456789");
  });

  // ERROR: el panel muestra los miles con punto ("1.500") pero, sin coma, entiende el punto como decimal.
  // Lo que la persona ve no es lo que el panel lee: "1.500" escrito se guarda como 1,5. Con mm el impacto es chico
  // (solo "1.000"), pero normalizarNumero es la utilidad común para ha, cantidades e importes (RN-01).
  it("ida y vuelta: lo que el panel muestra, escrito de nuevo, es el mismo número o se rechaza por ambiguo, nunca otro", () => {
    for (const x of ["1500", "1000", "2500000", "12345.5", "12.5", "0.5"]) {
      const vuelta = normalizarNumero(formatearNumero(x));
      expect(vuelta === null || vuelta === x, `${x} -> ${vuelta}`).toBe(true);
    }
    expect(normalizarNumero(formatearNumero("12345.5"))).toBe("12345.5");
  });

  it("'1.000' (mil, a la argentina) no se toma en silencio como 1", () => {
    // Esperado: 1000, o rechazarlo como ambiguo. Pasa: "1.000" -> 1 mm sin ningún aviso.
    expect(normalizarNumero("1.000")).not.toBe("1.000");
  });

  it("formatea sin perder decimales ni pasar por number", () => {
    expect(formatearMm("1000.0")).toBe("1.000");
    expect(formatearMm("0.0")).toBe("0");
    expect(formatearNumero("123456789012345678901234567890.1")).toBe("123.456.789.012.345.678.901.234.567.890,1");
  });
});

describe("hoy en Argentina, sin importar la zona del celular", () => {
  it("propiedad: para 2000 instantes, hoy() es la fecha UTC-3 (Argentina no tiene horario de verano)", () => {
    const azar = generador(7);
    const base = Date.UTC(2026, 0, 1);
    for (let i = 0; i < 2000; i++) {
      const t = base + Math.floor(azar() * 3 * 365 * 86_400_000);
      const esperado = new Date(t - 3 * 3_600_000).toISOString().slice(0, 10);
      expect(hoy(new Date(t))).toBe(esperado);
    }
  });

  it("medianoche exacta: 00:00 del 4/12 en Argentina ya es 4/12; 23:59:59.999 es 3/12", () => {
    expect(hoy(new Date("2026-12-04T00:00:00-03:00"))).toBe("2026-12-04");
    expect(hoy(new Date("2026-12-03T23:59:59.999-03:00"))).toBe("2026-12-03");
  });

  it("sumarDias cruza fin de año y años bisiestos; 30 días antes de un 1/3", () => {
    expect(sumarDias("2026-12-31", 365)).toBe("2027-12-31");
    expect(sumarDias("2028-03-01", -30)).toBe("2028-01-31");
    expect(sumarDias("2026-01-01", -1)).toBe("2025-12-31");
  });
});
