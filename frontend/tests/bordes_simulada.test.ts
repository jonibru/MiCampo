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

describe("combustible: la simulada contra el contrato (docs/api-panel.md, \"Combustible\")", () => {
  const ok = { tipo: "compra", fecha: "2026-12-03", litros: "5000", precio_litro: "2050", moneda: "ARS" };

  it.each([
    [{ ...ok, importe_total: "100" }, "Va el precio por litro o el total, no los dos.", "precio_litro"],
    [{ ...ok, precio_litro: "0" }, "El precio por litro tiene que ser más que cero.", "precio_litro"],
    [{ ...ok, precio_litro: undefined, importe_total: "0" }, "El total tiene que ser más que cero.", "importe_total"],
    [{ ...ok, litros: "" }, "Faltan los litros.", "litros"],
    [{ ...ok, litros: "0" }, "Los litros tienen que ser más que cero.", "litros"],
    [{ ...ok, litros: "mucho" }, "Los litros tienen que ser un número.", "litros"],
    [{ ...ok, moneda: "EUR" }, "Elegí la moneda del precio.", "moneda"],
    [{ ...ok, fecha: "2026-12-04" }, "La fecha de la carga no puede ser futura.", "fecha"],
    [{ ...ok, fecha: undefined }, "Falta la fecha.", "fecha"],
    [{ ...ok, tipo: undefined }, "Decí si compraste el gasoil o si te lo trajeron.", "tipo"],
    [{ ...ok, tipo: "carga" }, "Decí si compraste el gasoil o si te lo trajeron.", "tipo"],
    [{ ...ok, proveedor: 3 }, "El proveedor tiene que ser un texto.", "proveedor"],
    [{ ...ok, tipo: "entrega" }, "El precio va en la compra, no en lo que trajeron.", "precio_litro"],
    [{ ...ok, tipo: "entrega", precio_litro: undefined, importe_total: "100" }, "El precio va en la compra, no en lo que trajeron.", "precio_litro"],
    [{ ...ok, tipo_cambio: "1500" }, "El tipo de cambio no se carga: se usa el actual.", "tipo_cambio"],
  ])("revisar %j: 422 '%s'", async (cuerpo, mensaje, campo) => {
    const r = await pedir("POST", "/api/combustible/revisar", cuerpo);
    expect(r.status).toBe(422);
    expect(r.cuerpo).toMatchObject({ error: "validacion", mensaje, campo });
  });

  it("sin precio se guarda, con los importes nulos (21/12/2026)", async () => {
    const r = await pedir("POST", "/api/combustible", { tipo: "compra", fecha: "2026-12-03", litros: "15000", proveedor: " " });
    expect(r.status).toBe(201);
    expect(r.cuerpo).toMatchObject({ tipo: "compra", proveedor: null, saldo: "15000.00", litros: "15000.00", precio_litro: null, importe_total: null, tipo_cambio: null, total_usd: null, precio_litro_usd: null });
    expect((await pedir("GET", "/api/combustible")).cuerpo).toMatchObject({ comprado: "15000.00", traido: "0.00", total_usd: "0.00" });
  });

  it("el saldo es de siempre aunque el período sea corto, y cada carga dice lo que quedaba (23/12/2026)", async () => {
    const cargar = (tipo: string, fecha: string, litros: string) => pedir("POST", "/api/combustible", { tipo, fecha, litros });
    await cargar("compra", "2026-09-01", "60000");
    await cargar("entrega", "2026-12-02", "15000");
    const anulada = await cargar("entrega", "2026-12-03", "999");
    await pedir("POST", `/api/combustible/${anulada.cuerpo.id}/anular`, { motivo: null });
    await cargar("compra_entregada", "2026-12-03", "0.5");
    const r = (await pedir("GET", "/api/combustible")).cuerpo;
    expect(r.saldo).toEqual({ a_favor: "45000.00", comprado: "60000.50", traido: "15000.50", tope: "60000.00", nivel: 75 });
    expect(r).toMatchObject({ comprado: "0.50", traido: "15000.50" });
    expect(r.cargas.map((c: { tipo: string; saldo: string }) => [c.tipo, c.saldo])).toEqual([["compra_entregada", "45000.00"], ["entrega", "45000.00"]]);
    expect((await pedir("GET", "/api/historial?anuladas=solo&tipo=gasoil")).cuerpo.cargas.map((c: { gasoil: unknown }) => c.gasoil)).toMatchObject([{ litros: "999.00", saldo: null }]);
  });

  it("la moneda es ARS por defecto, y guardar devuelve el precio por litro y el total, el dicho y el calculado", async () => {
    const r = await pedir("POST", "/api/combustible", { tipo: "compra_entregada", fecha: "2026-12-03", litros: "5000", importe_total: "10250000" });
    expect(r.status).toBe(201);
    expect(r.cuerpo).toMatchObject({ moneda: "ARS", litros: "5000.00", precio_litro: "2050.0000", importe_total: "10250000.00", tipo_cambio: "1000.0000", total_usd: "10250.00", precio_litro_usd: "2.0500" });
  });

  it("al encargado sin costos no le manda ningún importe (RB-18)", async () => {
    const r = await pedir("POST", "/api/combustible", ok, "sim-encargado");
    expect(r.status).toBe(201);
    for (const campo of ["moneda", "precio_litro", "importe_total", "tipo_cambio", "total_usd", "precio_litro_usd"]) expect(r.cuerpo).not.toHaveProperty(campo);
    const lista = await pedir("GET", "/api/combustible", undefined, "sim-encargado");
    expect(lista.cuerpo).not.toHaveProperty("total_usd");
    expect(lista.cuerpo.comprado).toBe("5000.00");
    expect(lista.cuerpo.saldo.a_favor).toBe("5000.00");
  });

  it("la misma clave contra duplicados no carga dos veces", async () => {
    const enviar = () => fetch("http://localhost/api/combustible", {
      method: "POST", headers: { Authorization: "Bearer sim-dueno", "Content-Type": "application/json", "Idempotency-Key": "k-1" }, body: JSON.stringify(ok),
    });
    const a = await (await enviar()).json();
    const b = await (await enviar()).json();
    expect(b.id).toBe(a.id);
    expect(estadoSimulada().combustible).toHaveLength(1);
  });
});

describe("desmontes: la simulada contra el contrato (docs/api-panel.md, \"Desmonte\")", () => {
  const ok = { lote_id: "lo-3", fecha: "2026-12-03", ha: "5", costo: { importe: "2000", por: "ha", moneda: "USD" } };

  it.each([
    [{ ...ok, lote_id: undefined }, 422, "Falta el lote.", "lote_id"],
    [{ ...ok, lote_id: "lo-1" }, 422, "El lote ya está sembrado: el desmonte se carga antes de la siembra.", "lote_id"],
    [{ ...ok, ha: "0" }, 422, "Las ha tienen que ser más que cero.", "ha"],
    [{ ...ok, ha: "x" }, 422, "Las ha tienen que ser un número.", "ha"],
    [{ ...ok, ha: "11" }, 422, "El lote tiene 10 ha de monte: no se pueden desmontar 11.", "ha"],
    [{ ...ok, costo: undefined }, 422, "Falta el costo.", "costo.importe"],
    [{ ...ok, costo: { ...ok.costo, importe: "-1" } }, 422, "El importe no puede ser negativo.", "costo.importe"],
    [{ ...ok, costo: { ...ok.costo, por: "mes" } }, 422, "Elegí si el costo es por ha o total.", "costo.por"],
    [{ ...ok, costo: { ...ok.costo, moneda: "EUR" } }, 422, "Elegí la moneda del costo.", "costo.moneda"],
    [{ ...ok, costo: { ...ok.costo, tipo_cambio: "1500" } }, 422, "El tipo de cambio no se carga: se usa el actual.", "costo.tipo_cambio"],
    [{ ...ok, fecha: "2026-12-04" }, 422, "La fecha del desmonte no puede ser futura.", "fecha"],
    [{ ...ok, lote_id: "no-existe" }, 404, "El lote no existe.", undefined],
  ])("revisar %j: %i '%s'", async (cuerpo, estado, mensaje, campo) => {
    const r = await pedir("POST", "/api/desmontes/revisar", cuerpo);
    expect(r.status).toBe(estado);
    expect(r.cuerpo).toMatchObject({ mensaje, ...(campo ? { campo } : {}) });
  });

  it("el costo por ha se multiplica por las ha, y en pesos se pasa a dólares con el tipo de cambio actual", async () => {
    const r = await pedir("POST", "/api/desmontes", { ...ok, costo: { importe: "2000000", por: "ha", moneda: "ARS" } });
    expect(r.status).toBe(201);
    expect(r.cuerpo).toMatchObject({ ha: "5.00", costo_usd: "10000.00", costo: { moneda: "ARS", tipo_cambio: "1000.0000" } });
  });

  it("con el ciclo en preparación, las ha nuevas pasan también al ciclo", async () => {
    const e = estadoSimulada();
    const l = e.lotes.find((x) => x.id === "lo-2")!;
    l.ha_monte = "10.00";
    const r = await pedir("POST", "/api/desmontes", { ...ok, lote_id: "lo-2", ha: "4" });
    expect(r.status).toBe(201);
    expect(l.ha_limpias).toBe("84.00");
    expect(l.ciclo?.ha_limpias).toBe("84.00");
  });

  it("al encargado sin costos no le manda costos (RB-18)", async () => {
    const r = await pedir("POST", "/api/desmontes", ok, "sim-encargado");
    expect(r.status).toBe(201);
    expect(r.cuerpo).not.toHaveProperty("costo");
    expect(r.cuerpo).not.toHaveProperty("costo_usd");
    const lista = await pedir("GET", "/api/desmontes", undefined, "sim-encargado");
    expect(lista.cuerpo).not.toHaveProperty("costo_usd");
    expect(lista.cuerpo.ha).toBe("5.00");
  });

  it("anular y la misma clave contra duplicados", async () => {
    const enviar = () => fetch("http://localhost/api/desmontes", {
      method: "POST", headers: { Authorization: "Bearer sim-dueno", "Content-Type": "application/json", "Idempotency-Key": "k-2" }, body: JSON.stringify(ok),
    });
    const a = await (await enviar()).json();
    expect((await (await enviar()).json()).id).toBe(a.id);
    expect(estadoSimulada().desmontes).toHaveLength(1);
    expect((await pedir("POST", `/api/desmontes/${a.id}/anular`, { motivo: "  " })).status).toBe(204);
    expect(estadoSimulada().desmontes[0].motivo_anulacion).toBeNull();
    expect(estadoSimulada().lotes.find((l) => l.id === "lo-3")).toMatchObject({ ha_limpias: "50.00", ha_monte: "10.00" });
    expect((await pedir("POST", `/api/desmontes/${a.id}/anular`, {})).status).toBe(404);
  });
});

describe("historial del lote (GET /api/lotes/{id}/historial)", () => {
  it("devuelve labores, lluvias y desmonte del lote, lo más nuevo primero, con el lote adentro", async () => {
    const r = await pedir("GET", "/api/lotes/lo-1/historial");
    expect(r.status).toBe(200);
    expect(r.cuerpo.lote).toMatchObject({ id: "lo-1", campo: "La Loma", nombre: "Lote 1", ha_totales: "150.00" });
    const fechas = r.cuerpo.cargas.map((c: { fecha: string }) => c.fecha);
    expect(fechas).toEqual([...fechas].sort().reverse());
    // El mismo día: primero la lluvia y después la labor.
    expect(r.cuerpo.cargas.slice(0, 2).map((c: { tipo: string }) => c.tipo)).toEqual(["lluvia", "labor"]);
    expect(r.cuerpo.hasta).toBe(estadoSimulada().hoy);
  });

  it("tipo_labor deja solo esas labores, sin lluvias ni desmontes", async () => {
    const r = await pedir("GET", "/api/lotes/lo-1/historial?tipo_labor=pulverizacion");
    expect(r.cuerpo.cargas.map((c: { tipo: string }) => c.tipo)).toEqual(["labor"]);
  });

  it("el encargado sin costos recibe las labores sin costos (RB-18)", async () => {
    const r = await pedir("GET", "/api/lotes/lo-1/historial", undefined, "sim-encargado");
    const labor = r.cuerpo.cargas.find((c: { tipo: string }) => c.tipo === "labor").labor;
    expect(labor.costos).toBeUndefined();
    expect(JSON.stringify(r.cuerpo)).not.toMatch(/costo_usd|precio_unitario/);
  });

  it.each([
    ["/api/lotes/no-existe/historial", 404, "El lote no existe."],
    ["/api/lotes/lo-1/historial?tipo_labor=nada", 422, "Ese tipo de labor no existe."],
    ["/api/lotes/lo-1/historial?desde=2026-12-02&hasta=2026-12-01", 422, "La fecha desde no puede ser posterior a la fecha hasta."],
    ["/api/lotes/lo-1/historial?desde=ayer", 422, "La fecha tiene que ser AAAA-MM-DD."],
  ])("%s → %i", async (ruta, status, mensaje) => {
    const r = await pedir("GET", ruta);
    expect(r.status).toBe(status);
    expect(JSON.stringify(r.cuerpo)).toContain(mensaje);
  });
});

describe("gasto del lote (GET /api/lotes/{id}/gasto)", () => {
  it("suma servicio e insumos de las labores vigentes del ciclo, en US$", async () => {
    const r = await pedir("GET", "/api/lotes/lo-1/gasto");
    expect(r.status).toBe(200);
    expect(r.cuerpo.ciclos).toHaveLength(1);
    expect(r.cuerpo.ciclos[0]).toMatchObject({ servicios_usd: "1440.00", insumos_usd: "1260.00", total_usd: "2700.00", total_ha_usd: "22.50", labores: 2, incompletas: 1, embolsado_usd: "0" });
    expect(r.cuerpo.ciclos[0].por_labor[0]).toMatchObject({ tipo_labor: "pulverizacion_mosquito", total_usd: "2700.00" });
  });

  it("un lote sin ciclo ni cerrados no tiene ciclos", async () => {
    const r = await pedir("GET", "/api/lotes/lo-3/gasto");
    expect(r.cuerpo.ciclos).toEqual([]);
  });

  it("el encargado sin costos recibe 403 con el texto del bot (RB-18)", async () => {
    const r = await pedir("GET", "/api/lotes/lo-1/gasto", undefined, "sim-encargado");
    expect(r.status).toBe(403);
    expect(JSON.stringify(r.cuerpo)).toContain("No tenés permiso para ver costos. Pedile al dueño que te los habilite.");
  });

  it("un lote que no existe da 404", async () => {
    expect((await pedir("GET", "/api/lotes/no-existe/gasto")).status).toBe(404);
  });
});

describe("gasto de campaña, establecimiento y período", () => {
  it("el gasto del lote trae el costo por ha de cada labor y lo que falta", async () => {
    const c = (await pedir("GET", "/api/lotes/lo-1/gasto")).cuerpo.ciclos[0];
    expect(c.por_labor[0]).toMatchObject({ tipo_labor: "pulverizacion_mosquito", total_usd: "2700.00", total_ha_usd: "22.50" });
    expect(c.por_labor[1]).toMatchObject({ tipo_labor: "disco", total_usd: "0", total_ha_usd: "0.00", incompletas: 1 });
    expect(c.pendientes).toEqual([expect.objectContaining({ labor_id: "la-2", tipo_labor: "Disco desencontrado", lote: { id: "lo-1", nombre: "Lote 1" }, falta: ["el valor de referencia de Disco desencontrado"] })]);
  });

  it("campaña: todos los ciclos de un grano en el año, con el total y por labor", async () => {
    const r = await pedir("GET", "/api/campanas/gasto?cultivo_id=cu-1&campana=2026");
    expect(r.status).toBe(200);
    expect(r.cuerpo).toMatchObject({ cultivo: { id: "cu-1", nombre: "Soja" }, campana: 2026, nombre: "Soja 2026/27", total_usd: "2700.00", ha_limpias: "120.00", labores: 2, incompletas: 1 });
    expect(r.cuerpo.ciclos).toHaveLength(1);
  });

  it("campaña sin ciclos: 200 con ciclos vacíos y totales en cero", async () => {
    const r = await pedir("GET", "/api/campanas/gasto?cultivo_id=cu-4&campana=2026");
    expect(r.status).toBe(200);
    expect(r.cuerpo).toMatchObject({ ciclos: [], total_usd: "0", labores: 0 });
  });

  it.each([
    ["/api/campanas/gasto?campana=2026", "Falta el cultivo."],
    ["/api/campanas/gasto?cultivo_id=nada&campana=2026", "Ese cultivo no existe."],
    ["/api/campanas/gasto?cultivo_id=cu-1", "Falta la campaña."],
    ["/api/campanas/gasto?cultivo_id=cu-1&campana=26", "La campaña es el año en que empieza"],
    ["/api/establecimiento/gasto?campana=abc", "La campaña es el año en que empieza"],
  ])("%s → 422", async (ruta, mensaje) => {
    const r = await pedir("GET", ruta);
    expect(r.status).toBe(422);
    expect(JSON.stringify(r.cuerpo)).toContain(mensaje);
  });

  it("establecimiento: los desmontes suman y el gasoil no (21/12/2026); el costo por ha es sobre las ha con cultivo", async () => {
    const e = estadoSimulada();
    e.combustible.push({ id: "co-1", tipo: "compra_entregada", proveedor: null, fecha: e.hoy, litros: "1000.00", moneda: "USD", precio_litro: "1.0000", importe_total: "1000.0000", tipo_cambio: null, total_usd: "1000.00", precio_litro_usd: "1.0000", origen: "panel", creado_por: "u-dueno", creado_en: `${e.hoy}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });
    e.desmontes.push({ id: "de-1", lote_id: "lo-3", fecha: e.hoy, ha: "5.00", costo: { importe: "100.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "500.00", origen: "panel", creado_por: "u-dueno", creado_en: `${e.hoy}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });
    const r = await pedir("GET", "/api/establecimiento/gasto");
    expect(r.cuerpo).toMatchObject({
      campana: 2026, nombre: "2026/27", desde: "2026-05-01", hasta: "2027-04-30", produccion_usd: "2700.00",
      desmontes_usd: "500.00", desmontes_ha: "5.00", total_usd: "3200.00", ha: "120.00", total_ha_usd: "26.67", incompletas: 1,
    });
    expect(r.cuerpo.campanas).toHaveLength(1);
    expect(r.cuerpo.campanas[0].ciclos).toBeUndefined();
    expect(r.cuerpo.en_preparacion.map((c: { id: string }) => c.id)).toEqual(["ci-2"]);
    expect(r.cuerpo.pendientes).toHaveLength(1);
  });

  it("período sin lote: todo el establecimiento; con lote, los desmontes vienen aparte y no suman", async () => {
    const e = estadoSimulada();
    e.desmontes.push({ id: "de-1", lote_id: "lo-1", fecha: e.hoy, ha: "5.00", costo: { importe: "100.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "500.00", origen: "panel", creado_por: "u-dueno", creado_en: `${e.hoy}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });
    const todo = await pedir("GET", `/api/gasto?desde=${e.hoy.slice(0, 4)}-11-01`);
    expect(todo.cuerpo).toMatchObject({ lote: null, labores_usd: "2700.00", desmontes_usd: "500.00", total_usd: "3200.00", labores: 2, incompletas: 1 });
    const lote = await pedir("GET", `/api/gasto?desde=${e.hoy.slice(0, 4)}-11-01&lote_id=lo-1`);
    expect(lote.cuerpo).toMatchObject({ lote: { id: "lo-1", nombre: "Lote 1", campo: "La Loma" }, desmontes_usd: "0", total_usd: "2700.00", ha: "120.00", total_ha_usd: "22.50" });
    expect(lote.cuerpo.desmontes).toEqual([{ id: "de-1", fecha: e.hoy, ha: "5.00", costo_usd: "500.00" }]);
  });

  it.each([
    ["/api/gasto", "Falta la fecha desde.", "desde"],
    ["/api/gasto?desde=ayer", "La fecha tiene que ser AAAA-MM-DD.", "desde"],
    ["/api/gasto?desde=2026-02-30", "Esa fecha no existe.", "desde"],
    ["/api/gasto?desde=2026-12-02&hasta=2026-12-01", "La fecha desde no puede ser posterior a la fecha hasta.", "desde"],
    ["/api/gasto?desde=2020-01-01", "El período puede ser de hasta tres años.", "hasta"],
    ["/api/gasto?desde=2026-11-01&hasta=2026-1-1", "La fecha tiene que ser AAAA-MM-DD.", "hasta"],
    ["/api/gasto?desde=2026-11-01&lote_id=nada", "Ese lote no existe.", "lote_id"],
  ])("%s → 422 en %s", async (ruta, mensaje, campo) => {
    const r = await pedir("GET", ruta);
    expect(r.status).toBe(422);
    expect(JSON.stringify(r.cuerpo)).toContain(mensaje);
    expect(JSON.stringify(r.cuerpo)).toContain(campo);
  });

  it.each(["/api/campanas/gasto?cultivo_id=cu-1&campana=2026", "/api/establecimiento/gasto", "/api/gasto?desde=2026-11-01", "/api/lotes/lo-1/gasto"])(
    "el encargado sin costos recibe 403 en %s (RB-18)", async (ruta) => {
      const r = await pedir("GET", ruta, undefined, "sim-encargado");
      expect(r.status).toBe(403);
      expect(JSON.stringify(r.cuerpo)).toContain("No tenés permiso para ver costos.");
    });
});
