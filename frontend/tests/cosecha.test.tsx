// Cosecha y granos (RF-14, RF-16, RF-30, RN-20; pedido del 28/12/2026): cargar lo que salió de un lote a uno o varios
// lugares, ver el grano que hay, sacarlo, ponerle precio y ver cómo le fue al lote. Los precios y el margen, solo para quien
// ve todo (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { DatosCosecha, DatosSalida, ResultadoLote } from "../src/api/tipos";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

type Usuario = ReturnType<typeof abrir>["usuario"];

function pedidos<T>(ruta: RegExp) {
  const vistos: { cuerpo: T; clave: string | null }[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === "POST" && ruta.test(new URL(request.url).pathname)) {
      vistos.push({ cuerpo: await request.clone().json().catch(() => null), clave: request.headers.get("Idempotency-Key") });
    }
  });
  return vistos;
}

/** El Lote 1 (soja, 120 ha) elegido y el formulario listo. */
async function formulario(rol: "dueno" | "encargado" = "dueno") {
  const { usuario } = abrir(rol, "/cosecha/nueva?lote=lo-1");
  await screen.findByLabelText("Cuánto salió", {}, { timeout: 5000 });
  return usuario;
}
const parte = (n: number) => within(screen.getByRole("group", { name: `Parte ${n}` }));
const guardar = (u: Usuario) => u.click(screen.getByRole("button", { name: "Guardar cosecha" }));

/** Una cosecha ya cargada: 60 t del Lote 1 a la Casa-01. */
function embolsada(toneladas = "60") {
  const e = estadoSimulada();
  const comun = { fecha: HOY, origen: "bot" as const, creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null };
  e.silobolsas.push({ id: "bo-1", nombre: "Casa-01", lote_id: null, cultivo_id: "cu-1", toneladas: "0", variedad: null, humedad: null, lote_origen_id: null, ...comun });
  e.movimientos.push({
    id: "mo-1", tipo: "cosecha", cultivo_id: "cu-1", lote_id: "lo-1", ciclo_id: "ci-1", toneladas, silobolsa_id: "bo-1", acopio_id: null, campo_id: null,
    vendido: false, precio: null, condicion: null, comprador: null, humedad: null, ...comun,
  });
  return e;
}

describe("cargar una cosecha", () => {
  it("a una silobolsa nueva: propone el nombre que sigue y dice el rinde", async () => {
    const mandadas = pedidos<DatosCosecha>(/^\/api\/cosechas$/);
    const u = await formulario();
    expect(screen.getByText(/Soja 2026\/27, 120 ha\. Todavía sin cosecha cargada\./)).toBeInTheDocument();
    await u.type(screen.getByLabelText("Cuánto salió"), "300");
    expect(screen.getByRole("status")).toHaveTextContent("Con esto el lote lleva 300 t: 2.500 kg por ha.");
    await u.click(screen.getByRole("button", { name: "Silobolsa" }));
    await u.selectOptions(screen.getByLabelText("En qué silobolsa"), "Una nueva, en la casa");
    expect(screen.getByLabelText("Nombre de la silobolsa")).toHaveValue("Casa-01");
    await guardar(u);
    expect(await screen.findByText("Cosecha de 300 t de soja a la Silobolsa Casa-01.")).toBeInTheDocument();
    expect(screen.getByText("2.500 kg por ha")).toBeInTheDocument();
    expect(mandadas[0].cuerpo).toEqual({ fecha: HOY, lote_id: "lo-1", ciclo_id: "ci-1", humedad: null, partes: [{ destino: "bolson", toneladas: "300", silobolsa: "Casa-01", lote_silobolsa_id: null, vacia_id: null }] });
    expect(mandadas[0].clave).toBeTruthy();
  });

  it("repartida entre dos silobolsas nuevas, un acopio y una venta, todo junto", async () => {
    const mandadas = pedidos<DatosCosecha>(/^\/api\/cosechas$/);
    const u = await formulario();
    const otra = () => u.click(screen.getByRole("button", { name: "Otra parte fue a otro lado" }));
    await otra(); await otra(); await otra();
    for (const n of [1, 2]) {
      await u.type(parte(n).getByLabelText("Cuánto salió"), "100");
      await u.click(parte(n).getByRole("button", { name: "Silobolsa" }));
      await u.selectOptions(parte(n).getByLabelText("En qué silobolsa"), "Una nueva, en el lote");
    }
    expect(parte(1).getByLabelText("Nombre de la silobolsa")).toHaveValue("La Loma-01");
    expect(parte(2).getByLabelText("Nombre de la silobolsa")).toHaveValue("La Loma-02");
    await u.type(parte(3).getByLabelText("Cuánto salió"), "36,5");
    await u.click(parte(3).getByRole("button", { name: "Acopio" }));
    await u.type(parte(3).getByLabelText("A qué acopio"), "Unión Agrícola");
    await u.type(parte(4).getByLabelText("Cuánto salió"), "30");
    await u.click(parte(4).getByRole("button", { name: "Ya vendido" }));
    await u.type(parte(4).getByLabelText("A quién (opcional)"), "Molino");
    await u.type(parte(4).getByLabelText("Precio (opcional)"), "350");
    await guardar(u);
    await screen.findByText("Cosecha de 36,5 t de soja a Unión Agrícola.");
    expect(mandadas[0].cuerpo.partes).toEqual([
      { destino: "bolson", toneladas: "100", silobolsa: "La Loma-01", lote_silobolsa_id: "lo-1", vacia_id: null },
      { destino: "bolson", toneladas: "100", silobolsa: "La Loma-02", lote_silobolsa_id: "lo-1", vacia_id: null },
      { destino: "acopio", toneladas: "36.5", acopio: "Unión Agrícola" },
      { destino: "directa", toneladas: "30", precio_t: "350", condicion: 1, comprador: "Molino" },
    ]);
  });

  it("suma a una silobolsa que ya está", async () => {
    embolsada();
    const mandadas = pedidos<DatosCosecha>(/^\/api\/cosechas$/);
    const u = await formulario();
    expect(screen.getByText(/Ya lleva 60 t cosechadas \(500 kg por ha\)\./)).toBeInTheDocument();
    await u.type(screen.getByLabelText("Cuánto salió"), "20");
    await u.click(screen.getByRole("button", { name: "Silobolsa" }));
    await u.selectOptions(screen.getByLabelText("En qué silobolsa"), "Casa-01 · tiene 60 t");
    await guardar(u);
    expect(await screen.findByText(/^Lote 1 lleva 80 t/)).toBeInTheDocument();
    expect(mandadas[0].cuerpo.partes).toEqual([{ destino: "bolson", toneladas: "20", silobolsa_id: "bo-1" }]);
  });

  it("dice qué falta y no manda nada", async () => {
    const mandadas = pedidos(/^\/api\/cosechas$/);
    const u = await formulario();
    await guardar(u);
    expect(screen.getByText("Escribí las toneladas, por ejemplo 60.")).toBeInTheDocument();
    expect(screen.getByText("Elegí a dónde fue.")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Acopio" }));
    await guardar(u);
    expect(screen.getByText("Decí a qué acopio fue.")).toBeInTheDocument();
    expect(mandadas).toHaveLength(0);
  });

  it("un error del backend queda en la parte que falló", async () => {
    const u = await formulario();
    await u.type(screen.getByLabelText("Cuánto salió"), "10");
    await u.click(screen.getByRole("button", { name: "Silobolsa" }));
    await u.selectOptions(screen.getByLabelText("En qué silobolsa"), "Una nueva, en la casa");
    servidor.use(http.post("*/api/cosechas", () => HttpResponse.json({ error: "validacion", mensaje: "Ya hay una silobolsa con ese nombre.", campo: "partes.0.silobolsa" }, { status: 422 })));
    await guardar(u);
    expect(await screen.findByText("Ya hay una silobolsa con ese nombre.")).toBeInTheDocument();
    expect(screen.getByLabelText("Nombre de la silobolsa")).toHaveAttribute("aria-invalid", "true");
  });

  it("si esos kilos ya estaban en la silobolsa, pregunta y los une", async () => {
    embolsada();
    const mandadas = pedidos<DatosCosecha>(/^\/api\/cosechas$/);
    const u = await formulario();
    await u.type(screen.getByLabelText("Cuánto salió"), "60");
    await u.click(screen.getByRole("button", { name: "Silobolsa" }));
    await u.selectOptions(screen.getByLabelText("En qué silobolsa"), "Casa-01 · tiene 60 t");
    const repetida = (codigo: string) => servidor.use(http.post("*/api/cosechas", () => HttpResponse.json(
      { error: "validacion", mensaje: "Ya hay 60 t en la Silobolsa Casa-01, del jueves 3/12/2026. ¿Es la misma o es otra?", campo: "partes.0.repetida", codigo }, { status: 422 }), { once: true }));
    // Otra cosecha igual: no hay nada para unir.
    repetida("cosecha_repetida");
    await guardar(u);
    expect(within(await screen.findByRole("group", { name: "Kilos ya cargados" })).queryByRole("button", { name: "Es la misma" })).not.toBeInTheDocument();
    // Al cambiar un dato deja de valer.
    await u.type(screen.getByLabelText("Cuánto salió"), "0");
    expect(screen.queryByRole("group", { name: "Kilos ya cargados" })).not.toBeInTheDocument();
    repetida("silobolsa_ya_cargada");
    await guardar(u);
    await u.click(await screen.findByRole("button", { name: "Es la misma" }));
    await screen.findByLabelText("Listo");
    expect(mandadas.map((m) => m.cuerpo.partes[0].repetida)).toEqual([undefined, undefined, "misma"]);
    expect(new Set(mandadas.map((m) => m.clave)).size).toBe(3);
  });

  it("vendida en pesos, con su dólar", async () => {
    const mandadas = pedidos<DatosCosecha>(/^\/api\/cosechas$/);
    const u = await formulario();
    await u.type(screen.getByLabelText("Cuánto salió"), "30");
    await u.click(screen.getByRole("button", { name: "Ya vendido" }));
    await u.click(screen.getByRole("button", { name: "Pesos" }));
    await u.type(screen.getByLabelText("Precio (opcional)"), "450000");
    await u.type(screen.getByLabelText("A cuánto el dólar (opcional)"), "1500");
    await guardar(u);
    await screen.findByLabelText("Listo");
    expect(mandadas[0].cuerpo.partes[0]).toEqual({ destino: "directa", toneladas: "30", precio_t: "450000", moneda: "ARS", tipo_cambio: "1500", condicion: 1, comprador: null });
  });

  it("un lote sin siembra manda a cargarla", async () => {
    abrir("dueno", "/cosecha/nueva?lote=lo-3");
    expect(await screen.findByRole("link", { name: "Cargar la siembra" }, { timeout: 5000 })).toHaveAttribute("href", "/labores/nueva?lote=lo-3");
    expect(screen.queryByRole("button", { name: "Guardar cosecha" })).not.toBeInTheDocument();
  });

  it("el encargado carga lo vendido sin ver el precio", async () => {
    const u = await formulario("encargado");
    await u.click(screen.getByRole("button", { name: "Ya vendido" }));
    expect(screen.getByLabelText("A quién (opcional)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Precio (opcional)")).not.toBeInTheDocument();
  });
});

describe("los granos", () => {
  it("muestra cuánto hay por grano y de qué lotes es cada silobolsa", async () => {
    const e = embolsada();
    e.movimientos.push({ ...e.movimientos[0], id: "mo-2", lote_id: "lo-2", ciclo_id: "ci-2", toneladas: "40" });
    const lote = (id: string) => e.lotes.find((l) => l.id === id)!;
    lote("lo-2").ciclo = { ...lote("lo-1").ciclo!, id: "ci-2" };
    abrir("encargado", "/granos");
    const hay = within(await screen.findByRole("group", { name: "Cuánto hay de cada grano" }, { timeout: 5000 }));
    expect(hay.getByText("Soja 2026/27")).toBeInTheDocument();
    expect(hay.getByText("100 t")).toBeInTheDocument();
    const bolsa = within(screen.getByRole("region", { name: "Silobolsas" }));
    expect(bolsa.getByText("Lote 1 (La Loma): 60 t")).toBeInTheDocument();
    expect(bolsa.getByText("Lote 2 (La Loma): 40 t")).toBeInTheDocument();
  });

  it("no suma dos campañas del mismo grano", async () => {
    const e = embolsada();
    const lote = (id: string) => e.lotes.find((l) => l.id === id)!;
    lote("lo-2").ciclo = { ...lote("lo-1").ciclo!, id: "ci-2", nombre: "Soja 2025/26" };
    e.silobolsas.push({ ...e.silobolsas[0], id: "bo-2", nombre: "Casa-02" });
    e.movimientos.push({ ...e.movimientos[0], id: "mo-2", lote_id: "lo-2", ciclo_id: "ci-2", silobolsa_id: "bo-2", toneladas: "40" });
    abrir("dueno", "/granos");
    const hay = within(await screen.findByRole("group", { name: "Cuánto hay de cada grano" }, { timeout: 5000 }));
    expect(hay.getByText("Soja 2026/27").parentElement).toHaveTextContent("60 t");
    expect(hay.getByText("Soja 2025/26").parentElement).toHaveTextContent("40 t");
    expect(within(screen.getByRole("region", { name: "Silobolsas" })).getByText(/^Soja 2025\/26 · /)).toBeInTheDocument();
  });

  it("lo vendido sin precio se completa después", async () => {
    const e = embolsada();
    e.movimientos.push({ ...e.movimientos[0], id: "mo-3", tipo: "venta", lote_id: null, ciclo_id: null, toneladas: "30", vendido: true, condicion: 1, comprador: "Molino" });
    const { usuario } = abrir("dueno", "/granos");
    await usuario.click(await screen.findByRole("button", { name: "Poner precio a 30 t de soja" }, { timeout: 5000 }));
    await usuario.type(screen.getByLabelText("Precio"), "350");
    await usuario.click(screen.getByRole("button", { name: "Guardar precio" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Vendido sin precio" })).not.toBeInTheDocument());
    expect(e.movimientos.at(-1)!.precio).toBe("350");
  });

  it("el encargado ve lo vendido, sin poder ponerle precio", async () => {
    const e = embolsada();
    e.movimientos.push({ ...e.movimientos[0], id: "mo-3", tipo: "venta", lote_id: null, ciclo_id: null, toneladas: "30", vendido: true, condicion: 1, comprador: "Molino" });
    abrir("encargado", "/granos");
    expect(await screen.findByRole("region", { name: "Vendido sin precio" }, { timeout: 5000 })).toHaveTextContent("30 t de soja");
    expect(screen.queryByText(/Molino/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Poner precio/ })).not.toBeInTheDocument();
  });

  it("sin nada guardado, lo dice", async () => {
    abrir("dueno", "/granos");
    expect(await screen.findByText(/No hay grano guardado/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Sacar grano" })).not.toBeInTheDocument();
  });
});

describe("sacar grano", () => {
  async function salida() {
    embolsada();
    const { usuario } = abrir("dueno", "/granos/sacar?silobolsa=bo-1");
    expect(await screen.findByLabelText("De dónde salió", {}, { timeout: 5000 })).toHaveDisplayValue("Casa-01 · 60 t de soja");
    return usuario;
  }
  const listo = (u: Usuario) => u.click(screen.getByRole("button", { name: "Guardar" }));

  it("una venta en condición 2, y avisa si salió más de lo que había", async () => {
    const mandadas = pedidos<DatosSalida>(/^\/api\/granos\/salidas$/);
    const u = await salida();
    await u.click(screen.getByRole("button", { name: "Se vendió" }));
    await u.type(screen.getByLabelText("Cuánto salió"), "65");
    await u.click(screen.getByLabelText("Condición 2"));
    await listo(u);
    expect(await screen.findByText(/Salieron 5 t más de las que había cargadas/)).toBeInTheDocument();
    expect(mandadas[0].cuerpo).toEqual({ tipo: "venta", fecha: HOY, silobolsa_id: "bo-1", toneladas: "65", precio_t: null, condicion: 2, comprador: null });
  });

  it("un consumo, con lo que pasó", async () => {
    const mandadas = pedidos<DatosSalida>(/^\/api\/granos\/salidas$/);
    const u = await salida();
    await u.click(screen.getByRole("button", { name: "Consumo o pérdida" }));
    await u.type(screen.getByLabelText("Cuánto salió"), "3");
    await u.type(screen.getByLabelText("Qué pasó (opcional)"), "Para los animales");
    await listo(u);
    expect(await screen.findByText(/sin venta: Para los animales\. Quedan 57 t\./)).toBeInTheDocument();
    expect(mandadas[0].cuerpo).toEqual({ tipo: "ajuste", fecha: HOY, silobolsa_id: "bo-1", toneladas: "3", motivo: "Para los animales" });
  });

  it("los datos del camión van aparte y son opcionales", async () => {
    const mandadas = pedidos<DatosSalida>(/^\/api\/granos\/salidas$/);
    const u = await salida();
    await u.click(screen.getByRole("button", { name: "Se vendió" }));
    await u.type(screen.getByLabelText("Cuánto salió"), "30");
    expect(screen.queryByLabelText("Patente (opcional)")).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Agregar datos del camión" }));
    await u.type(screen.getByLabelText("Humedad (opcional)"), "10,5");
    await u.type(screen.getByLabelText("Carta de porte (opcional)"), "0001-1");
    await u.type(screen.getByLabelText("Kilos brutos (opcional)"), "45000");
    await listo(u);
    await screen.findByLabelText("Listo");
    expect(mandadas[0].cuerpo).toMatchObject({ humedad: "10.5", carta_porte: "0001-1", kg_brutos: "45000" });
    expect(mandadas[0].cuerpo).not.toHaveProperty("patente");
  });

  it("al acopio, al dueño del campo y vacía", async () => {
    const mandadas = pedidos<DatosSalida>(/^\/api\/granos\/salidas$/);
    const u = await salida();
    await u.click(screen.getByRole("button", { name: "Fue a un acopio" }));
    await u.type(screen.getByLabelText("Cuánto salió"), "30");
    await u.type(screen.getByLabelText("A qué acopio"), "Unión Agrícola");
    await listo(u);
    expect(await screen.findByText(/Quedan 30 t\./)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Cargar otra salida" }));
    await u.click(screen.getByRole("button", { name: "Pagó un alquiler" }));
    await u.type(screen.getByLabelText("Cuánto salió"), "20");
    await listo(u);
    expect(screen.getByText("Elegí el campo que se paga.")).toBeInTheDocument();
    await waitFor(() => expect(within(screen.getByLabelText("Qué campo se paga")).getByRole("option", { name: "El Bajo" })).toBeInTheDocument());
    await u.selectOptions(screen.getByLabelText("Qué campo se paga"), "El Bajo");
    await listo(u);
    expect(await screen.findByText(/Quedan 10 t\./)).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Cargar otra salida" }));
    await u.click(screen.getByRole("button", { name: "Quedó vacía" }));
    expect(screen.queryByLabelText("Cuánto salió")).not.toBeInTheDocument();
    await listo(u);
    await screen.findByText(/vacía: salieron del stock 10 t/);
    expect(mandadas.map((m) => m.cuerpo)).toEqual([
      { tipo: "envio", fecha: HOY, silobolsa_id: "bo-1", toneladas: "30", acopio_destino: "Unión Agrícola" },
      { tipo: "alquiler", fecha: HOY, silobolsa_id: "bo-1", toneladas: "20", campo_id: "ca-2" },
      { tipo: "vaciado", fecha: HOY, silobolsa_id: "bo-1" },
    ]);
  });
});

describe("en el lote y en el historial", () => {
  const RESULTADO: ResultadoLote = {
    ciclo: { id: "ci-1", nombre: "Soja 2026/27" }, ha: "120.00", cosechado: "300", rinde: "2500", vendido: "100", vendido_sin_precio: "40", alquiler: "0", guardado: "200",
    precio_promedio_t: "340.00", precio_referencia_t: "320",
    margen: { entra: "100000.00", flete: "10000.00", alquiler: "20000.00", gastos: "30000.00", cosecha: "5000.00", queda: "35000.00", queda_ha: "291.67", estimado: true }, faltan: [],
  };
  const conResultado = (r: ResultadoLote) => servidor.use(http.get("*/api/lotes/:id/cosecha", () => HttpResponse.json({ resultado: r })));

  it("el rinde y lo que se lleva cada cosa, en % de lo que entra", async () => {
    conResultado(RESULTADO);
    abrir("dueno", "/lotes/lo-1");
    const caja = within(await screen.findByRole("region", { name: "Cosecha" }, { timeout: 5000 }));
    expect(caja.getByText(/^2\.500/)).toBeInTheDocument();
    expect(caja.getByText("40 t sin precio todavía")).toBeInTheDocument();
    const margen = within(await caja.findByRole("group", { name: "Cuánto dejó" }));
    expect(margen.getByText("Cuánto dejaría")).toBeInTheDocument();
    expect(margen.getByText("Alquiler").parentElement).toHaveTextContent("Alquiler− US$ 20.000 · 20%");
    expect(margen.getByText("Queda").parentElement).toHaveTextContent("QuedaUS$ 35.000 · 35%");
    expect(margen.getByText(/US\$ 291,67 por ha/)).toBeInTheDocument();
  });

  it("dice qué falta para el margen", async () => {
    conResultado({ ...RESULTADO, margen: null, faltan: ["precio", "flete", "alquiler"] });
    abrir("dueno", "/lotes/lo-1");
    expect(await screen.findByText(/falta el precio del grano, el flete y si el campo es propio o alquilado\./, {}, { timeout: 5000 })).toBeInTheDocument();
  });

  it("si pierde, lo dice", async () => {
    conResultado({ ...RESULTADO, margen: { ...RESULTADO.margen!, queda: "-6000.00", queda_ha: "-50.00" } });
    abrir("dueno", "/lotes/lo-1");
    expect((await screen.findByText("Pierde", {}, { timeout: 5000 })).parentElement).toHaveTextContent("PierdeUS$ 6.000 · 6%");
  });

  it("el encargado ve el rinde, sin importes", async () => {
    conResultado({ ...RESULTADO, margen: null, precio_promedio_t: null, precio_referencia_t: null });
    abrir("encargado", "/lotes/lo-1");
    const caja = within(await screen.findByRole("region", { name: "Cosecha" }, { timeout: 5000 }));
    expect(caja.getByText("300 t")).toBeInTheDocument();
    expect(caja.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("la cosecha está en el historial y se anula", async () => {
    const e = embolsada();
    const { usuario } = abrir("dueno", "/historial?tipo=grano");
    await usuario.click(await screen.findByRole("button", { name: "Cosecha de 60 t de soja a la Silobolsa Casa-01" }, { timeout: 5000 }));
    await usuario.click(screen.getByRole("button", { name: "Anular esta carga" }));
    await usuario.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste cosecha de 60 t/)).toBeInTheDocument();
    expect(e.movimientos[0].anulada_en).not.toBeNull();
  });
});
