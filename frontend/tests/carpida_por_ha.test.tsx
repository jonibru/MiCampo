// Carpida manual sin temporales (decisión del 17/12/2026, docs/api-panel.md: "Decidido (17/12/2026): sin temporales"):
// la carpida se costea con su precio por ha de referencia o con el costo que se dice; "otra", solo con el costo.
// Temporales y personal propio ya no se cargan; en las labores viejas se siguen viendo, solo para leer.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, revisarYGuardar } from "./abrir";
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
const otra = () => ({ lote_id: "lo-1", fecha: hoyS(), tipo: "otra", ha: "10", descripcion: "Arreglo de alambrado", insumos: [] as unknown[] });
const claves = (o: unknown, acc: string[] = []): string[] => {
  if (Array.isArray(o)) o.forEach((x) => claves(x, acc));
  else if (o && typeof o === "object") for (const [k, v] of Object.entries(o)) { acc.push(k); claves(v, acc); }
  return acc;
};
let n = 0;
const guardar = (token: string, cuerpo: unknown) => pedir(token, "/api/labores", cuerpo, { "Idempotency-Key": `cpha-${++n}` });
const poner = (valor: string) => pedir(D, "/api/valores-referencia", { valores: [{ concepto: "servicio_labor", tipo_labor: "carpida", valor }] });

describe("catálogo y valores de referencia", () => {
  it("la carpida se costea por ha y 'otra' con el costo dicho; ya no hay temporales", async () => {
    const r = await pedir(D, "/api/configuracion");
    const tipos = r.cuerpo.tipos_labor as { codigo: string; costeo: string }[];
    expect(tipos.find((t) => t.codigo === "carpida")?.costeo).toBe("por_ha");
    expect(tipos.find((t) => t.codigo === "otra")?.costeo).toBe("costo_dicho");
    expect(tipos.some((t) => t.costeo === "temporales")).toBe(false);
  });

  it("la carpida es un servicio más en los valores, y no viene el pago por día", async () => {
    const r = await pedir(D, "/api/valores-referencia");
    expect(r.cuerpo.servicios.map((s: { tipo_labor: { codigo: string } }) => s.tipo_labor.codigo)).toContain("carpida");
    expect(r.cuerpo.servicios.map((s: { tipo_labor: { codigo: string } }) => s.tipo_labor.codigo)).not.toContain("otra");
    expect(claves(r.cuerpo)).not.toContain("pago_dia_temporal");
  });

  it("se puede cargar el precio por ha de la carpida, en US$", async () => {
    const r = await poner("15");
    expect(r.estado).toBe(200);
    expect(r.cuerpo.servicios.find((s: { tipo_labor: { codigo: string } }) => s.tipo_labor.codigo === "carpida").valor).toBe("15.0000");
  });

  it("el pago por día de temporales ya no se carga, ni con moneda", async () => {
    const v = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "pago_dia_temporal", valor: "100" }] });
    expect(v).toMatchObject({ estado: 422, cuerpo: { campo: "valores.0.concepto" } });
    const ars = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "servicio_labor", tipo_labor: "carpida", valor: "5", moneda: "ARS" }] });
    expect(ars).toMatchObject({ estado: 422, cuerpo: { campo: "valores.0.moneda", mensaje: "Este valor va en US$." } });
    const otraTipo = await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "servicio_labor", tipo_labor: "otra", valor: "5" }] });
    expect(otraTipo).toMatchObject({ estado: 422, cuerpo: { mensaje: "Ese tipo de labor no tiene precio por ha." } });
  });
});

describe("costo de la carpida manual", () => {
  it("sin costo dicho usa el precio por ha de referencia vigente: ha × precio", async () => {
    await poner("15");
    const rev = await pedir(D, "/api/labores/revisar", carpida());
    expect(rev.cuerpo.costos).toMatchObject({ precio_servicio_ha_usd: "15.0000", costo_servicio_usd: "150.00" });
    const r = await guardar(D, carpida());
    expect(r.estado).toBe(201);
    expect(r.cuerpo.costos).toMatchObject({ costo_servicio_usd: "150.00", costo_incompleto: false });
    expect(r.cuerpo.temporales).toBeNull();
    expect(r.cuerpo.personal_propio).toBe(false);
  });

  it("sin referencia ni costo queda con costo incompleto, con el aviso de las labores por ha, y se completa solo al cargar el precio (RN-10)", async () => {
    const rev = await pedir(D, "/api/labores/revisar", carpida());
    expect(rev.cuerpo.avisos).toEqual([expect.stringContaining("No hay precio de referencia para Carpida manual")]);
    const g = await guardar(D, carpida());
    expect(g.cuerpo.costos.costo_incompleto).toBe(true);
    const gastos = await pedir(D, `/api/gasto?desde=${hoyS()}&hasta=${hoyS()}`);
    expect(JSON.stringify(gastos.cuerpo)).toContain("el valor de referencia de Carpida manual");
  });

  it("con el costo dicho, por ha o en total, sin 'contraté el servicio'", async () => {
    const porHa = await guardar(D, { ...carpida(), costo_real: { importe: "12", por: "ha", moneda: "USD" } });
    expect(porHa).toMatchObject({ estado: 201, cuerpo: { costos: { costo_servicio_usd: "120.00", costo_incompleto: false } } });
    const total = await guardar(D, { ...carpida(), costo_real: { importe: "500000", por: "total", moneda: "ARS" } });
    expect(total).toMatchObject({ estado: 201, cuerpo: { costos: { costo_servicio_usd: "500.00" }, costo_real: { moneda: "ARS", tipo_cambio: "1000.0000" } } });
  });

  it("el costo dicho gana al precio de referencia", async () => {
    await poner("15");
    const r = await guardar(D, { ...carpida(), costo_real: { importe: "20", por: "ha", moneda: "USD" } });
    expect(r.cuerpo.costos.costo_servicio_usd).toBe("200.00");
  });

  it("temporales con valor y personal propio dan 422; null y false se aceptan", async () => {
    const t = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: { personas: 2, dias: "1", pago_dia: "100", moneda: "ARS" } });
    expect(t).toMatchObject({ estado: 422, cuerpo: { campo: "temporales", mensaje: "Los temporales ya no se cargan: la carpida manual va con el costo o con su precio por ha de referencia." } });
    const p = await pedir(D, "/api/labores/revisar", { ...carpida(), personal_propio: true });
    expect(p).toMatchObject({ estado: 422, cuerpo: { campo: "personal_propio", mensaje: "El personal propio ya no se carga: la carpida manual va con el costo o con su precio por ha de referencia." } });
    const ok = await pedir(D, "/api/labores/revisar", { ...carpida(), temporales: null, personal_propio: false });
    expect(ok.estado).toBe(200);
  });

  it("una labor que no es carpida sigue pidiendo 'contraté' para aceptar un costo", async () => {
    const r = await pedir(D, "/api/labores/revisar", { ...carpida(), tipo: "siembra", cultivo_id: "cu-1", costo_real: { importe: "1", por: "ha", moneda: "USD" } });
    expect(r).toMatchObject({ estado: 422, cuerpo: { campo: "costo_real" } });
  });
});

describe("costo de 'otra'", () => {
  it("con costo dicho se costea; sin costo avisa que queda incompleto", async () => {
    const con = await guardar(D, { ...otra(), costo_real: { importe: "300", por: "total", moneda: "USD" } });
    expect(con.cuerpo.costos).toMatchObject({ costo_servicio_usd: "300.00", costo_incompleto: false });
    const rev = await pedir(D, "/api/labores/revisar", otra());
    expect(rev.cuerpo.avisos).toEqual(["La labor queda con costo incompleto: falta el costo de lo que se hizo."]);
    const sin = await guardar(D, otra());
    expect(sin.cuerpo.costos.costo_incompleto).toBe(true);
  });

  it("'otra' no acepta temporales ni personal propio", async () => {
    const t = await pedir(D, "/api/labores/revisar", { ...otra(), temporales: { personas: 1, dias: "1" } });
    expect(t.estado).toBe(422);
    const p = await pedir(D, "/api/labores/revisar", { ...otra(), personal_propio: true });
    expect(p.estado).toBe(422);
  });
});

describe("RB-18: encargado sin costos", () => {
  it("carga una carpida con costo, pero ni la respuesta ni la lista traen importes", async () => {
    const g = await guardar(E, { ...carpida(), costo_real: { importe: "20000", por: "total", moneda: "ARS" } });
    expect(g.estado).toBe(201);
    const li = await pedir(E, `/api/labores?desde=${hoyS()}&hasta=${hoyS()}`);
    for (const r of [g, li]) {
      const k = claves(r.cuerpo);
      for (const prohibida of ["moneda", "tipo_cambio", "costo_usd", "costos", "costo_real", "importe"]) expect(k).not.toContain(prohibida);
    }
  });
});

describe("labores viejas con temporales: solo para leer (RN-10)", () => {
  it("la lista las sigue trayendo con su detalle, y al encargado sin costos sin el pago", async () => {
    await guardar(D, carpida());
    const vieja = estadoSimulada().labores.at(-1)!;
    vieja.temporales = { personas: 3, dias: "2.00", pago_dia: "30000.0000", moneda: "ARS", tipo_cambio: "1200.0000", costo_usd: "150.00" };
    const d = await pedir(D, `/api/labores?desde=${hoyS()}&hasta=${hoyS()}`);
    expect(d.cuerpo.labores?.[0]?.temporales ?? d.cuerpo[0]?.temporales).toMatchObject({ personas: 3, dias: "2.00", pago_dia: "30000.0000", costo_usd: "150.00" });
    const e = await pedir(E, `/api/labores?desde=${hoyS()}&hasta=${hoyS()}`);
    expect(claves(e.cuerpo)).not.toContain("pago_dia");
    expect(JSON.stringify(e.cuerpo)).toContain('"personas":3');
  });
});

describe("el panel", () => {
  function espiar() {
    const cuerpos: { ruta: string; cuerpo: unknown }[] = [];
    servidor.events.on("request:start", async ({ request }) => {
      if (request.method !== "POST") return;
      const t = await request.clone().text();
      cuerpos.push({ ruta: new URL(request.url).pathname, cuerpo: t ? JSON.parse(t) : null });
    });
    return cuerpos;
  }

  async function elegirCarpida(como: "dueno" | "encargado", tipo = "Carpida manual") {
    const { usuario } = abrir(como, "/labores/nueva");
    await screen.findByRole("form", { name: "Cargar labor" });
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), tipo);
    return usuario;
  }

  it("la carpida ya no ofrece temporales, personal propio ni 'contraté el servicio': solo el costo, opcional", async () => {
    await elegirCarpida("dueno");
    expect(screen.queryByRole("button", { name: "Temporales" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Personal propio" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Personas")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Servicio contratado" })).not.toBeInTheDocument();
    expect(screen.getByLabelText(/Cuánto costó/)).toBeInTheDocument();
    expect(screen.getByText(/precio por ha de referencia de la carpida/)).toBeInTheDocument();
  });

  it("sin escribir costo se guarda con el precio de referencia, sin mandar temporales ni tipo de cambio", async () => {
    await poner("15");
    const cuerpos = espiar();
    const usuario = await elegirCarpida("dueno");
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: carpida manual/);
    const guardada = estadoSimulada().labores.at(-1)!;
    expect(guardada.costos.costo_servicio_usd).toBe(String((Number(guardada.ha) * 15).toFixed(2)));
    const posts = cuerpos.filter((c) => c.ruta.startsWith("/api/labores"));
    expect(posts.length).toBeGreaterThan(0);
    for (const c of posts) {
      expect(claves(c.cuerpo)).not.toContain("tipo_cambio");
      expect(claves(c.cuerpo)).not.toContain("temporales");
      expect(claves(c.cuerpo)).not.toContain("personal_propio");
    }
  });

  it("con el costo escrito (en pesos, por ha) lo manda como costo_real, sin 'contratado'", async () => {
    const cuerpos = espiar();
    const usuario = await elegirCarpida("dueno");
    await usuario.type(screen.getByLabelText(/Cuánto costó/), "20000");
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: carpida manual/);
    const posts = cuerpos.filter((c) => c.ruta.startsWith("/api/labores"));
    expect(posts.at(-1)!.cuerpo).toMatchObject({ tipo: "carpida", contratado: false, costo_real: { importe: "20000", por: "ha", moneda: "ARS" } });
    expect(claves(posts.at(-1)!.cuerpo)).not.toContain("tipo_cambio");
    const l = estadoSimulada().labores.at(-1)!;
    expect(l.costos.costo_servicio_usd).toBe((Number(l.ha) * 20).toFixed(2));
  });

  it("'otra' pide el costo, opcional, y avisa que sin él queda incompleto", async () => {
    const usuario = await elegirCarpida("dueno", "Otra");
    expect(screen.queryByRole("button", { name: "Temporales" })).not.toBeInTheDocument();
    expect(screen.getByText(/queda con costo incompleto hasta que se cargue/)).toBeInTheDocument();
    await usuario.type(screen.getByLabelText("Contá qué se hizo"), "Arreglo de alambrado");
    await usuario.type(screen.getByLabelText(/Cuánto costó/), "300");
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: /);
    const l = estadoSimulada().labores.at(-1)!;
    expect(l.costos.costo_servicio_usd).toBe((Number(l.ha) * 300).toFixed(2));
  });

  it("un encargado sin costos también puede cargar el costo de la carpida", async () => {
    const usuario = await elegirCarpida("encargado");
    await usuario.type(screen.getByLabelText(/Cuánto costó/), "8");
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: carpida manual/);
    expect(estadoSimulada().labores.at(-1)!.costo_real).toMatchObject({ importe: "8", por: "ha", moneda: "USD" });
  });

  it("Valores muestra el precio de la carpida manual y no el pago por día de temporales", async () => {
    abrir("dueno", "/valores");
    await screen.findByLabelText("Siembra");
    expect(screen.getByLabelText("Carpida manual")).toBeInTheDocument();
    expect(screen.queryByLabelText(/temporales/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("group", { name: /moneda/i })).not.toBeInTheDocument();
  });
});
