// La API simulada contra el contrato (docs/api-panel.md) y el backend real (micampo/operaciones/lluvias.py).
// Si la simulada acepta algo que el backend rechaza (o al revés), el panel se prueba contra un servidor que no existe.
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { aDecimos } from "../src/api/simulada/estado";

async function pedir(metodo: string, ruta: string, cuerpo?: unknown, token = "sim-dueno") {
  const r = await fetch(`http://localhost${ruta}`, {
    method: metodo,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
  });
  return { status: r.status, cuerpo: r.status === 204 ? null : await r.json().catch(() => null) };
}

describe("validaciones iguales al backend", () => {
  it.each([
    ["0.05", "0.1"],
    ["999,95", "1000.0"],
    [" 7 ", "7.0"],
    ["-0.04", "0.0"],
  ])("revisar %j devuelve %j", async (mm, normal) => {
    const r = await pedir("POST", "/api/lluvias/revisar", { fecha: "2026-12-03", mm });
    expect(r.status).toBe(200);
    expect(r.cuerpo.mm).toBe(normal);
  });

  it.each([
    ["-0.05", "Los mm no pueden ser negativos."],
    ["1000.05", "No puede haber más de 1000 mm en una lluvia."],
    ["NaN", "Los mm tienen que ser un número."],
    ["Infinity", "Los mm tienen que ser un número."],
    ["", "Faltan los mm."],
    ["   ", "Faltan los mm."],
    ["abc", "Los mm tienen que ser un número."],
  ])("revisar %j: 422 '%s'", async (mm, mensaje) => {
    const r = await pedir("POST", "/api/lluvias/revisar", { fecha: "2026-12-03", mm });
    expect(r.status).toBe(422);
    expect(r.cuerpo).toEqual({ error: "validacion", mensaje, campo: "mm" });
  });

  it("fecha de mañana: 422 en fecha; hoy: 200", async () => {
    expect((await pedir("POST", "/api/lluvias", { fecha: "2026-12-04", mm: "5" })).cuerpo).toMatchObject({ campo: "fecha" });
    expect((await pedir("POST", "/api/lluvias", { fecha: "2026-12-03", mm: "5" })).status).toBe(201);
  });

  it("el aviso cuenta solo las vigentes y suma bien con decimales", async () => {
    await pedir("POST", "/api/lluvias", { fecha: "2026-12-03", mm: "0.1" });
    await pedir("POST", "/api/lluvias", { fecha: "2026-12-03", mm: "0.2" });
    const r = await pedir("POST", "/api/lluvias/revisar", { fecha: "2026-12-03", mm: "1" });
    expect(r.cuerpo.avisos).toEqual(["Ojo: ese día ya hay 0,3 mm cargados."]);
  });

  it("una fecha que no existe (2026-02-30) se rechaza con 422 en fecha", async () => {
    const r = await pedir("POST", "/api/lluvias", { fecha: "2026-02-30", mm: "5" });
    expect(r.status).toBe(422);
  });

  it("un motivo en blanco mandado a mano queda nulo, como en el backend", async () => {
    const l = estadoSimulada().lluvias[0];
    await pedir("POST", `/api/lluvias/${l.id}/anular`, { motivo: "   " });
    expect(l.motivo_anulacion).toBeNull();
  });

  it("mm como número de JSON (12.5) se rechaza: el contrato pide texto", async () => {
    const r = await pedir("POST", "/api/lluvias/revisar", { fecha: "2026-12-03", mm: 12.5 });
    expect(r.status).toBe(422);
  });

  it("GET con desde vacío: o 422 o el período por defecto, nunca toda la historia", async () => {
    estadoSimulada().lluvias.push({
      id: "muy-vieja", fecha: "2020-01-01", decimos: 100, origen: "panel", creado_por: "u-dueno",
      creado_en: "2020-01-01T10:00:00-03:00", anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    const r = await pedir("GET", "/api/lluvias?desde=&hasta=2026-12-03");
    if (r.status === 200) expect(r.cuerpo.lluvias.some((l: { id: string }) => l.id === "muy-vieja")).toBe(false);
    else expect(r.status).toBe(422);
  });

  it("desde posterior a hasta: 422 en desde, como rutas.py", async () => {
    const r = await pedir("GET", "/api/lluvias?desde=2026-12-03&hasta=2026-11-01");
    expect(r.status).toBe(422);
    expect(r.cuerpo).toEqual({ error: "validacion", mensaje: "La fecha desde no puede ser posterior a la fecha hasta.", campo: "desde" });
  });

  it("sin fecha, fecha mal escrita, cuerpo que no es objeto y motivo que no es texto: los textos de rutas.py", async () => {
    expect((await pedir("POST", "/api/lluvias/revisar", { mm: "5" })).cuerpo).toEqual({ error: "validacion", mensaje: "Falta la fecha.", campo: "fecha" });
    expect((await pedir("POST", "/api/lluvias/revisar", { fecha: "3/12/2026", mm: "5" })).cuerpo).toEqual({ error: "validacion", mensaje: "La fecha tiene que ser AAAA-MM-DD.", campo: "fecha" });
    expect((await pedir("POST", "/api/lluvias/revisar", { fecha: "2026-02-30", mm: "5" })).cuerpo).toEqual({ error: "validacion", mensaje: "Esa fecha no existe.", campo: "fecha" });
    expect((await pedir("POST", "/api/lluvias/revisar", [1, 2])).cuerpo).toMatchObject({ error: "validacion", mensaje: "El pedido no es válido." });
    const l = estadoSimulada().lluvias[0];
    expect((await pedir("POST", `/api/lluvias/${l.id}/anular`, { motivo: 5 })).cuerpo).toEqual({ error: "validacion", mensaje: "El motivo tiene que ser un texto.", campo: "motivo" });
    expect(l.anulada_en).toBeNull();
  });
});

describe("propiedad: el total es la suma exacta de las vigentes del período", () => {
  it("con 300 cargas y anulaciones al azar, total_mm = suma de no anuladas, en décimos exactos", async () => {
    let s = 42;
    const azar = () => ((s = (s * 1103515245 + 12345) % 2 ** 31) / 2 ** 31);
    estadoSimulada().lluvias = [];
    for (let i = 0; i < 300; i++) {
      const dias = Math.floor(azar() * 60);
      const fecha = new Date(Date.UTC(2026, 11, 3 - dias)).toISOString().slice(0, 10);
      const mm = `${Math.floor(azar() * 100)},${Math.floor(azar() * 100)}`;
      const r = await pedir("POST", "/api/lluvias", { fecha, mm });
      expect(r.status).toBe(201);
      if (azar() < 0.3) expect((await pedir("POST", `/api/lluvias/${r.cuerpo.id}/anular`, { motivo: null })).status).toBe(204);
    }
    const r = await pedir("GET", "/api/lluvias?desde=2026-11-03&hasta=2026-12-03");
    const esperado = estadoSimulada().lluvias
      .filter((l) => l.anulada_en === null && l.fecha >= "2026-11-03" && l.fecha <= "2026-12-03")
      .reduce((t, l) => t + l.decimos, 0);
    expect(aDecimos(r.cuerpo.total_mm)).toBe(esperado);
    const suma = r.cuerpo.lluvias.reduce((t: number, l: { mm: string }) => t + aDecimos(l.mm)!, 0);
    expect(suma).toBe(esperado);
    // De la más nueva a la más vieja.
    const fechas = r.cuerpo.lluvias.map((l: { fecha: string }) => l.fecha);
    expect([...fechas].sort().reverse()).toEqual(fechas);
  });
});
