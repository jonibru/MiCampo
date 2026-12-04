// Casos borde del commit 778bfd3: temporales por día y por persona, pago por día de referencia en pesos o US$, y la
// labor sin tipo de cambio (docs/api-panel.md: "Valores de referencia", "Cuerpo de una labor", "GET /api/labores",
// "Decidido (4/12/2026)"). it.fails = error reproducido.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

async function pedir(token: string, ruta: string, cuerpo?: unknown, extra: Record<string, string> = {}) {
  const r = await fetch(`http://localhost${ruta}`, {
    method: cuerpo !== undefined ? "POST" : "GET",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...extra },
    body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
  });
  const texto = await r.text();
  return { estado: r.status, cuerpo: texto ? JSON.parse(texto) : null };
}
const D = "sim-dueno";
const E = "sim-encargado";
const hoyS = () => estadoSimulada().hoy;
const carpida = () => ({ lote_id: "lo-1", fecha: hoyS(), tipo: "carpida", ha: "10", insumos: [] as unknown[] });
const claves = (o: unknown, acc: string[] = []): string[] => {
  if (Array.isArray(o)) o.forEach((x) => claves(x, acc));
  else if (o && typeof o === "object") for (const [k, v] of Object.entries(o)) { acc.push(k); claves(v, acc); }
  return acc;
};
let n = 0;
const guardarLabor = (token: string, cuerpo: unknown) => pedir(token, "/api/labores", cuerpo, { "Idempotency-Key": `pd-${++n}` });

/** personas × días × pago (÷ 1000 si es en pesos), redondeado a centavos, mitad hacia arriba. Exacto con BigInt. */
function esperado(personas: number, dias: string, pago: string, moneda: "ARS" | "USD"): string {
  const esc = (t: string, e: number) => { const [a, b = ""] = t.split("."); return BigInt(a + b.padEnd(e, "0").slice(0, e)); };
  const num = BigInt(personas) * esc(dias, 2) * esc(pago, 4); // escala 6, en la moneda
  const div = moneda === "ARS" ? 1000n * 10n ** 4n : 10n ** 4n; // a escala 2 en US$
  const c = (num * 2n + div) / (2n * div);
  const s = c.toString().padStart(3, "0");
  return `${s.slice(0, -2)}.${s.slice(-2)}`;
}

describe("plata: personas × días × pago por día", () => {
  it("el costo de los temporales coincide con costo_servicio_usd y con la cuenta exacta (revisar y guardar)", async () => {
    const casos: [number, string, string, "ARS" | "USD"][] = [
      [1, "1", "5", "ARS"], // 0,005 → 0,01
      [1, "1", "4", "ARS"], // 0,004 → 0,00
      [3, "1.5", "333", "ARS"], // 1,4985 → 1,50
      [7, "0.25", "12345.6789", "ARS"],
      [3, "1.5", "0.3333", "USD"], // 1,49985 → 1,50
      [1, "0.01", "0.0001", "USD"], // 0,000001 → 0,00
      [13, "2.33", "29999.99", "ARS"],
    ];
    for (const [personas, dias, pago_dia, moneda] of casos) {
      const temporales = { personas, dias, pago_dia, moneda };
      const r = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales });
      expect(r.estado).toBe(200);
      expect(r.cuerpo.costos.costo_servicio_usd, JSON.stringify(temporales)).toBe(esperado(personas, dias, pago_dia, moneda));
      const g = await guardarLabor(D, { ...carpida(), temporales });
      expect(g.cuerpo.temporales.costo_usd).toBe(r.cuerpo.costos.costo_servicio_usd);
      expect(g.cuerpo.costos.costo_servicio_usd).toBe(r.cuerpo.costos.costo_servicio_usd);
      expect(g.cuerpo.costos.costo_total_usd).toBe(r.cuerpo.costos.costo_servicio_usd); // sin insumos
    }
  });

  it("pago 0 dicho: servicio en cero, costo completo y sin aviso (no cae a la referencia)", async () => {
    for (const moneda of ["ARS", "USD"]) {
      const r = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 4, dias: "3", pago_dia: "0", moneda } });
      expect(r.cuerpo.costos).toMatchObject({ costo_servicio_usd: "0.00", costo_incompleto: false });
      expect(r.cuerpo.avisos).toEqual([]);
    }
  });

  it("importes enormes no pierden precisión", async () => {
    const r = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 1000000, dias: "365.25", pago_dia: "999999999999.9999", moneda: "USD" } });
    expect(r.cuerpo.costos.costo_servicio_usd).toBe(esperado(1000000, "365.25", "999999999999.9999", "USD"));
    const a = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 999, dias: "999.99", pago_dia: "123456789012.3456", moneda: "ARS" } });
    expect(a.cuerpo.costos.costo_servicio_usd).toBe(esperado(999, "999.99", "123456789012.3456", "ARS"));
  });

  it("días con más de 2 decimales se redondean; menos de medio centésimo da 'más que cero'", async () => {
    const r = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 1, dias: "0.004", pago_dia: "10", moneda: "USD" } });
    expect(r).toMatchObject({ estado: 422, cuerpo: { campo: "temporales.dias", mensaje: "Los días tienen que ser un número más que cero." } });
    const g = await guardarLabor(D, { ...carpida(), temporales: { personas: 1, dias: "1.005", pago_dia: "100", moneda: "USD" } });
    expect(g.cuerpo.temporales).toMatchObject({ dias: "1.01", costo_usd: "101.00" });
  });

  it("referencia en pesos (US$ con 4 decimales) y el mismo pago dicho en pesos dan el mismo costo con TC 1000", async () => {
    const v = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "pago_dia_temporal", valor: "33333.33", moneda: "ARS" }] });
    expect(v.cuerpo.pago_dia_temporal).toMatchObject({ valor: "33333.3300", moneda: "ARS", valor_usd: "33.3333", tipo_cambio: "1000.0000" });
    const ref = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 3, dias: "1", pago_dia: null } });
    const dicho = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 3, dias: "1", pago_dia: "33333.33", moneda: "ARS" } });
    expect(ref.cuerpo.costos.costo_servicio_usd).toBe("100.00");
    expect(dicho.cuerpo.costos.costo_servicio_usd).toBe("100.00");
  });

  it("la referencia que rige es la de la fecha de la labor (RN-29), no la que se carga hoy", async () => {
    await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "pago_dia_temporal", valor: "50000" }] });
    const ayer = await pedir(D, "/api/labores/revisar", { ...carpida(), fecha: "2026-12-02", temporales: { personas: 1, dias: "1" } });
    const hoy = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 1, dias: "1" } });
    expect(ayer.cuerpo.costos.costo_servicio_usd).toBe("30.00");
    expect(hoy.cuerpo.costos.costo_servicio_usd).toBe("50.00");
  });

  it("con pago de referencia, la labor guardada dice pago_dia null, moneda USD, sin tipo de cambio y el costo", async () => {
    const g = await guardarLabor(D, { ...carpida(), temporales: { personas: 2, dias: "3", pago_dia: null, moneda: "ARS" } });
    expect(g.cuerpo.temporales).toEqual({ personas: 2, dias: "3.00", pago_dia: null, moneda: "USD", tipo_cambio: null, costo_usd: "180.00" });
  });

  it("valor de referencia en pesos minúsculo queda en US$ 0 (se usa como pago cero, sin aviso)", async () => {
    const v = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "pago_dia_temporal", valor: "0.04" }] });
    expect(v.cuerpo.pago_dia_temporal).toMatchObject({ valor_usd: "0.0000" });
    const r = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 1, dias: "1" } });
    expect(r.cuerpo.costos).toMatchObject({ costo_servicio_usd: "0.00", costo_incompleto: false });
  });
});

describe("contrato: forma de las respuestas", () => {
  // Reglas comunes: los NUMERIC viajan como texto con punto; el backend acepta coma al recibir. La simulada devuelve
  // el pago dicho tal cual se escribió (con coma o espacios), a diferencia de `dias` que sí se normaliza.
  it("el pago por día dicho con coma vuelve con punto decimal, como los demás números", async () => {
    const g = await guardarLabor(D, { ...carpida(), temporales: { personas: 1, dias: "1", pago_dia: " 30000,5 ", moneda: "ARS" } });
    expect(g.cuerpo.temporales.costo_usd).toBe("30.00"); // 30,0005 → 30,00
    expect(g.cuerpo.temporales.pago_dia).toMatch(/^\d+(\.\d+)?$/);
  });

  // "Mensajes y reglas que la simulada ya aplica" y la lista de avisos de revisar no traen este aviso nuevo.
  it("el aviso de temporales sin referencia no figura en el contrato (diferencia a documentar)", async () => {
    delete estadoSimulada().valores.pago_dia_temporal;
    const r = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 1, dias: "1" } });
    expect(r.cuerpo.avisos).toEqual(["La labor queda con costo incompleto: falta el pago por día de referencia de los temporales."]);
  });

  it("campos viejos por hora se ignoran en silencio: la labor se costea con la referencia", async () => {
    const r = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 1, dias: "1", horas_dia: "8", pago_hora: "7.5" } });
    expect(r.estado).toBe(200);
    expect(r.cuerpo.costos.costo_servicio_usd).toBe("30.00");
  });

  it("moneda vacía cuenta como pesos, en valores y en labores", async () => {
    const v = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "pago_dia_temporal", valor: "100", moneda: "" }] });
    expect(v).toMatchObject({ estado: 200, cuerpo: { pago_dia_temporal: { moneda: "ARS", valor_usd: "0.1000" } } });
    const l = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 1, dias: "1", pago_dia: "1000", moneda: "" } });
    expect(l.cuerpo.costos.costo_servicio_usd).toBe("1.00");
  });

  it("valores: un servicio con moneda USD explícita se acepta", async () => {
    const v = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "servicio_labor", tipo_labor: "siembra", valor: "50", moneda: "USD" }] });
    expect(v.estado).toBe(200);
  });

  it("GET valores: en US$ el tipo de cambio es null y valor = valor_usd", async () => {
    const v = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "pago_dia_temporal", valor: "25.5", moneda: "USD" }] });
    expect(v.cuerpo.pago_dia_temporal).toEqual({ valor: "25.5000", moneda: "USD", valor_usd: "25.5000", tipo_cambio: null, vigente_desde: hoyS() });
  });
});

describe("RB-18: encargado sin costos", () => {
  it("ni revisar, ni la respuesta de guardar, ni el GET traen pago_dia, moneda, tipo_cambio ni costo_usd", async () => {
    const t = { personas: 2, dias: "1.5", pago_dia: "20000", moneda: "ARS" };
    const rev = await pedir(E, "/api/labores/revisar", { ...carpida(), temporales: t });
    const g = await guardarLabor(E, { ...carpida(), temporales: t });
    await guardarLabor(D, { ...carpida(), temporales: { ...t, moneda: "USD" } });
    await guardarLabor(D, { ...carpida(), lote_id: "lo-1", tipo: "otra", descripcion: "x", costo_real: { importe: "5000", por: "total", moneda: "ARS" } });
    const li = await pedir(E, `/api/labores?desde=${hoyS()}&hasta=${hoyS()}`);
    expect(g.estado).toBe(201);
    for (const r of [rev, g, li]) {
      const k = claves(r.cuerpo);
      for (const prohibida of ["pago_dia", "moneda", "tipo_cambio", "costo_usd", "costos", "costo_real", "importe"]) expect(k).not.toContain(prohibida);
    }
    expect(g.cuerpo.temporales).toEqual({ personas: 2, dias: "1.50" });
  });
});

describe("el panel nunca manda tipo de cambio", () => {
  function espiar() {
    const cuerpos: { ruta: string; cuerpo: unknown }[] = [];
    servidor.events.on("request:start", async ({ request }) => {
      if (request.method !== "POST") return;
      const t = await request.clone().text();
      cuerpos.push({ ruta: new URL(request.url).pathname, cuerpo: t ? JSON.parse(t) : null });
    });
    return cuerpos;
  }

  it("carpida con temporales en pesos, otra con costo dicho en pesos y valores en pesos: ningún tipo_cambio", async () => {
    const cuerpos = espiar();
    const { usuario } = abrir("dueno", "/labores");
    await usuario.click(await screen.findByRole("button", { name: "Cargar labor" }));
    await screen.findByRole("form", { name: "Cargar labor" });
    await screen.findByRole("option", { name: "La Loma · Lote 1" });
    await usuario.selectOptions(screen.getByLabelText("Lote"), "La Loma · Lote 1");
    await usuario.selectOptions(screen.getByLabelText("Labor"), "Carpida manual");
    await usuario.click(screen.getByRole("button", { name: "Temporales" }));
    await usuario.type(screen.getByLabelText("Personas"), "3");
    await usuario.type(screen.getByLabelText("Días"), "1,5");
    await usuario.type(screen.getByLabelText("Pago por día de cada persona"), "25000,5");
    await usuario.click(screen.getByRole("button", { name: "Guardar labor" }));
    await screen.findByText(/^Listo: carpida manual/);
    const l = estadoSimulada().labores.at(-1)!;
    expect(l.temporales).toMatchObject({ dias: "1.50", pago_dia: "25000.5000", moneda: "ARS", costo_usd: "112.50" });
    expect(l.costos.costo_servicio_usd).toBe("112.50");
    const posts = cuerpos.filter((c) => c.ruta.startsWith("/api/labores"));
    expect(posts.length).toBeGreaterThan(0);
    for (const c of posts) expect(claves(c.cuerpo)).not.toContain("tipo_cambio");
    expect(posts.at(-1)!.cuerpo).toMatchObject({ temporales: { personas: 3, dias: "1.5", pago_dia: "25000.5", moneda: "ARS" }, costo_real: null });
  });

  it("valores: el pago por día en pesos se manda sin tipo de cambio", async () => {
    const cuerpos = espiar();
    const { usuario } = abrir("dueno", "/valores");
    const pago = await screen.findByLabelText("Pago por día de temporales");
    await usuario.clear(pago);
    await usuario.type(pago, "45000");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await screen.findByText("Listo: los valores nuevos rigen desde hoy.");
    const post = cuerpos.find((c) => c.ruta === "/api/valores-referencia")!;
    expect(post.cuerpo).toEqual({ valores: [{ concepto: "pago_dia_temporal", valor: "45000", moneda: "ARS" }] });
  });

  it("valores: escribir '30.000' (miles con punto) en el pago en pesos se frena, no se guarda 30", async () => {
    const { usuario } = abrir("dueno", "/valores");
    const pago = await screen.findByLabelText("Pago por día de temporales");
    await usuario.clear(pago);
    await usuario.type(pago, "45.000");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText(/¿45\.000 son miles\?/)).toBeInTheDocument();
    expect(estadoSimulada().valores.pago_dia_temporal.valor).toBe("30.0000");
  });

  it("riesgo: un solo toque en 'US$' y Guardar convierte $ 30.000 en US$ 30.000 por día (1000 veces más)", async () => {
    const { usuario } = abrir("dueno", "/valores");
    await screen.findByLabelText("Pago por día de temporales");
    await usuario.type(screen.getByLabelText("Siembra"), "{backspace}{backspace}46"); // cambia otro valor
    await usuario.click(within(screen.getByRole("group", { name: "Moneda del pago por día" })).getByRole("button", { name: "US$" }));
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await screen.findByText("Listo: los valores nuevos rigen desde hoy.");
    expect(estadoSimulada().valores.pago_dia_temporal.valor).toBe("30000.0000"); // US$ 30.000 por persona y por día
  });
});
