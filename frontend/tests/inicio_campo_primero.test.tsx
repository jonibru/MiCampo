// Inicio "el campo primero" (RF-43, pedido del 27/12/2026): hectáreas con sus cultivos, lluvias y gastos, órdenes, stock,
// últimos trabajos y "Para revisar" al final. Datos inventados.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { enLaCompu, orden } from "./datos";
import { servidor } from "./preparar";

afterEach(() => vi.unstubAllGlobals());

const superficie = () => screen.findByRole("region", { name: "Estado productivo" });
const lluvias = () => screen.findByRole("link", { name: /^Lluvias/ });
const gastos = () => screen.findByRole("link", { name: /^Gastos/ });
const stock = () => screen.findByRole("region", { name: "Stock de insumos" });

/** La respuesta de lluvias con un día por cada [fecha, mm]. */
function conLluvias(dias: [string, string][]) {
  servidor.use(http.get("*/api/lluvias", () => HttpResponse.json({
    lluvias: [], dias: dias.map(([fecha, mm]) => ({ fecha, mm, puntos: 1 })), total_mm: String(dias.reduce((s, d) => s + Number(d[1]), 0)),
  })));
}

const gastado = (servicios_usd: string, insumos_usd: string, embolsado_usd = "0") => ({ servicios_usd, insumos_usd, embolsado_usd });

/** El gasto de la campaña, con lo que se diga. */
function conGasto(cambios: Record<string, unknown>) {
  servidor.use(http.get("*/api/establecimiento/gasto", () => HttpResponse.json({
    campana: 2026, nombre: "2026/27", desde: "2026-05-01", hasta: "2027-04-30", produccion_usd: "1000.00", desmontes_usd: "0", desmontes_ha: "0",
    usos_usd: "0", usos: 0, usos_sin_precio: 0,
    total_usd: "1000.00", ha: "100", total_ha_usd: "8.00", incompletas: 0, pendientes: [],
    campanas: [gastado("500.00", "300.00")], en_preparacion: [gastado("200.00", "0")], ...cambios,
  })));
}

describe("orden y lo que se sacó", () => {
  it("hectáreas, lluvias, gastos, órdenes, stock, trabajos y al final Para revisar", async () => {
    orden();
    abrir("dueno", "/inicio");
    const revisar = await screen.findByRole("button", { name: /^Para revisar/ });
    const enPantalla = [
      await superficie(), await lluvias(), await gastos(), screen.getByRole("region", { name: "Órdenes pendientes" }),
      await stock(), screen.getByRole("region", { name: "Últimos trabajos" }), revisar,
    ];
    enPantalla.slice(1).forEach((x, n) => expect(enPantalla[n].compareDocumentPosition(x) & Node.DOCUMENT_POSITION_FOLLOWING, `bloque ${n + 1}`).toBeTruthy());
  });

  it("la tarjeta de las ha no lleva título y conserva total, cultivo, % y lotes y campos", async () => {
    abrir("dueno", "/inicio");
    const s = await superficie();
    expect(await within(s).findByRole("link", { name: "3 lotes · 2 campos" })).toHaveAttribute("href", "/lotes");
    expect(within(s).queryByRole("heading")).not.toBeInTheDocument();
    expect(s).toHaveTextContent("250 ha limpias");
    expect(s).toHaveTextContent("120 ha con cultivo · 48% del total");
    expect(within(s).getByRole("link", { name: /^Soja/ })).toHaveTextContent("1 lote120 ha");
  });

  it("el encabezado lleva solo el establecimiento y la fecha, también en la compu", async () => {
    enLaCompu();
    abrir("dueno", "/inicio");
    const titulo = await screen.findByRole("heading", { level: 1, name: "La Esperanza" });
    await superficie();
    expect(titulo.closest("header")).toHaveTextContent(/^Jue 3\/12La Esperanza$/);
  });

  it("no hay bloque de último registro, ni costo por ha", async () => {
    abrir("dueno", "/inicio");
    expect(await lluvias()).not.toHaveTextContent(/último registro|la última/i);
    const g = await gastos();
    await within(g).findByText("US$ 2.700");
    expect(g).not.toHaveTextContent(/\/ha|solo cultivos|solo sobre/i);
  });
});

describe("lluvias", () => {
  it("hasta cuatro fechas, de la más vieja a la más nueva, y aclara que son las últimas", async () => {
    conLluvias([["2026-12-01", "30"], ["2026-11-10", "5"], ["2026-11-12", "0"], ["2026-11-20", "12.5"], ["2026-12-02", "25"]]);
    abrir("dueno", "/inicio");
    const l = await lluvias();
    const columnas = await within(l).findAllByRole("listitem");
    expect(columnas.map((c) => c.textContent)).toEqual(["0 mm12/11", "12,5 mm20/11", "30 mm1/12", "25 mm2/12"]);
    expect(l).toHaveTextContent("72,5 mm");
    expect(l).toHaveTextContent("Últimos 30 días");
    expect(l).toHaveTextContent("Últimos 4 registros");
    expect(l).toHaveAttribute("href", "/lluvias?periodo=30");
  });

  it("en el celular, si son todas del mismo mes, va el día solo y el mes una vez", async () => {
    conLluvias([["2026-12-01", "30"], ["2026-12-02", "25"]]);
    abrir("dueno", "/inicio");
    const l = await lluvias();
    expect((await within(l).findAllByRole("listitem")).map((c) => c.textContent)).toEqual(["30 mm1", "25 mm2"]);
    expect(l).toHaveTextContent("Días de diciembre");
    expect(l).not.toHaveTextContent("registros");
  });

  it("sin cargas lo dice, sin mostrar un 0 como si hubiera medido", async () => {
    conLluvias([]);
    abrir("dueno", "/inicio");
    const l = await lluvias();
    expect(await within(l).findByText("Sin cargas en 30 días")).toBeInTheDocument();
    expect(l).not.toHaveTextContent("0 mm");
  });
});

describe("gastos", () => {
  it("total, campaña y el reparto entre servicios e insumos, también de lo que está en preparación", async () => {
    conGasto({});
    abrir("dueno", "/inicio");
    const g = await gastos();
    await within(g).findByText("US$ 1.000");
    expect(g).toHaveTextContent("Campaña 2026/27");
    expect(within(g).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["Servicios70%", "Insumos30%"]);
    expect(g).toHaveAttribute("href", "/gastos");
  });

  it("en la compu cada parte dice también su importe", async () => {
    enLaCompu();
    conGasto({});
    abrir("dueno", "/inicio");
    const g = await gastos();
    expect((await within(g).findAllByRole("listitem"))[0]).toHaveTextContent("ServiciosUS$ 700 · 70%");
  });

  it("el desmonte y el embolsado van en Otros y los % suman 100", async () => {
    conGasto({ total_usd: "300.00", campanas: [gastado("100.00", "100.00", "40.00")], en_preparacion: [], desmontes_usd: "60.00" });
    abrir("dueno", "/inicio");
    const g = await gastos();
    expect((await within(g).findAllByRole("listitem")).map((x) => x.textContent)).toEqual(["Servicios33%", "Insumos33%", "Otros34%"]);
  });

  it("lo usado de silobolsas, repuestos y otros va en Otros (RF-19)", async () => {
    conGasto({ total_usd: "1250.00", usos_usd: "250.00", usos: 2 });
    abrir("dueno", "/inicio");
    const g = await gastos();
    expect((await within(g).findAllByRole("listitem")).map((x) => x.textContent)).toEqual(["Servicios56%", "Insumos24%", "Otros20%"]);
    expect(g).not.toHaveTextContent("Parcial");
  });

  it("si a algo usado le falta el precio, el total es parcial (RN-10)", async () => {
    conGasto({ usos: 1, usos_sin_precio: 1 });
    const { unmount } = abrir("dueno", "/inicio");
    expect(await within(await gastos()).findByText("Parcial: faltan costos")).toBeInTheDocument();
    unmount();
    conGasto({ total_usd: "0", campanas: [], en_preparacion: [], usos: 1, usos_sin_precio: 1 });
    abrir("dueno", "/inicio");
    expect(await within(await gastos()).findByText("Sin costo todavía")).toBeInTheDocument();
  });

  it("si las partes no cierran con el total, no muestra porcentajes", async () => {
    conGasto({ total_usd: "1500.00" });
    abrir("dueno", "/inicio");
    const g = await gastos();
    await within(g).findByText("US$ 1.500");
    expect(g).not.toHaveTextContent("%");
    expect(within(g).queryByRole("listitem")).not.toBeInTheDocument();
  });

  it("todo de una sola parte se dice en palabras", async () => {
    conGasto({ en_preparacion: [], campanas: [gastado("1000.00", "0")] });
    abrir("dueno", "/inicio");
    expect(await within(await gastos()).findByText("Todo en servicios")).toBeInTheDocument();
  });

  it("sin gastos, y con costos que faltan (RN-10)", async () => {
    conGasto({ total_usd: "0", campanas: [], en_preparacion: [] });
    const { unmount } = abrir("dueno", "/inicio");
    expect(await within(await gastos()).findByText("Sin gastos cargados")).toBeInTheDocument();
    unmount();
    conGasto({ total_usd: "0", campanas: [], en_preparacion: [], incompletas: 2 });
    const otra = abrir("dueno", "/inicio");
    expect(await within(await gastos()).findByText("Sin costo todavía")).toBeInTheDocument();
    otra.unmount();
    conGasto({ incompletas: 2 });
    abrir("dueno", "/inicio");
    expect(await within(await gastos()).findByText("Parcial: faltan costos")).toBeInTheDocument();
  });

  it("el encargado sin costos no lo pide ni lo ve, y Lluvias ocupa el ancho (RB-18)", async () => {
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => pedidos.push(new URL(request.url).pathname));
    abrir("encargado", "/inicio");
    const l = await lluvias();
    await within(l).findAllByRole("listitem");
    expect(screen.queryByRole("link", { name: /^Gastos/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
    expect(pedidos).not.toContain("/api/establecimiento/gasto");
    expect(l.closest(".inicio__tablero")).toHaveClass("inicio__tablero--sin-gastos");
  });
});

describe("las ha sin datos o con muchos", () => {
  const vaciar = () => { Object.assign(estadoSimulada(), { lotes: [], labores: [] }); };

  it("sin lotes, el dueño tiene por dónde empezar", async () => {
    vaciar();
    abrir("dueno", "/inicio");
    const s = await superficie();
    expect(await within(s).findByRole("link", { name: "Empezá por tu primer campo" })).toHaveAttribute("href", "/campos");
    expect(s).not.toHaveTextContent("%");
  });

  it("sin lotes, al encargado le dice que los pida", async () => {
    vaciar();
    abrir("encargado", "/inicio");
    expect(await within(await superficie()).findByText("Pedile al dueño que agregue los lotes.")).toBeInTheDocument();
  });

  it("con muchos cultivos quedan los dos de más ha, el resto junto y lo que está en preparación", async () => {
    const nombres = ["Trigo", "Sorgo", "Algodón", "Girasol"];
    nombres.forEach((nombre, n) => estadoSimulada().lotes.push({
      id: `lo-m${n}`, campo_id: "ca-1", nombre: `Lote ${10 + n}`, ha_limpias: "10.00", ha_monte: "0.00", cerrados: [],
      ciclo: { id: `ci-m${n}`, estado: "abierto", nombre: `${nombre} 2026/27`, cultivo: { id: `cu-m${n}`, nombre }, fecha_inicio: "2026-11-20", ha_limpias: `${40 - n}.00` },
    }));
    abrir("dueno", "/inicio");
    const s = await superficie();
    await within(s).findByRole("link", { name: /^Soja/ });
    expect(within(s).getAllByRole("listitem").map((x) => x.textContent)).toEqual([
      "Soja1 lote120 ha", "Trigo1 lote40 ha", "Ver 3 cultivos más3 lotes114 ha", "En preparación2 lotes130 ha",
    ]);
    expect(within(s).getByRole("link", { name: /^Ver 3 cultivos más/ })).toHaveAttribute("href", "/lotes?ver=con-cultivo");
  });
});

describe("stock y trabajos", () => {
  it("cuenta lo que está en negativo por tipo y lleva a revisarlo", async () => {
    const { productos } = estadoSimulada();
    const base = productos.find((p) => p.id === "pr-1")!;
    [["herbicida", -1], ["herbicida", -2], ["insecticida", -3], ["semilla", -4]].forEach(([categoria, stock], n) =>
      productos.push({ ...base, id: `n${n}`, catalogo_id: null, nombre: `Producto ${n}`, categoria: categoria as "semilla", stock: `${stock}.000` }));
    abrir("dueno", "/inicio");
    const s = await stock();
    expect(await within(s).findByText("4 insumos en negativo")).toBeInTheDocument();
    expect(s).toHaveTextContent("1 semilla, 2 herbicidas y 1 insecticida");
    expect(within(s).getByRole("link", { name: /Revisar/ })).toHaveAttribute("href", "/productos?ver=negativos");
  });

  it("con uno solo, dice cuál y cuánto", async () => {
    const p = estadoSimulada().productos.find((x) => x.id === "pr-1")!;
    p.stock = "-40.000";
    abrir("dueno", "/inicio");
    const s = await stock();
    expect(await within(s).findByText("1 insumo en negativo")).toBeInTheDocument();
    expect(s).toHaveTextContent(new RegExp(`${p.nombre}: -\\d+ l`));
  });

  it("cada trabajo dice fecha, lote y ha, y el enlace va al Historial", async () => {
    abrir("dueno", "/inicio");
    const t = await screen.findByRole("region", { name: "Últimos trabajos" });
    await waitFor(() => expect(within(t).getAllByRole("listitem").length).toBeGreaterThan(0));
    expect(within(t).getAllByRole("listitem")[0].querySelector("small")!.textContent).toMatch(/ · .+ · [\d,.]+ ha$/);
    expect(within(t).getByRole("link", { name: "Historial" })).toHaveAttribute("href", "/historial");
  });
});
