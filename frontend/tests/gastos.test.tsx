// Gastos (RN-15, RN-18, RF-39, HU-07, HU-08): el del establecimiento por año agrícola, el de una campaña y el de un período.
// Solo para quien ve costos (RB-18). Estado inicial: Lote 1 (soja 2026/27, 120 ha) con una pulverización de US$ 2.700 y un disco sin precio.
import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { enLaCompu } from "./datos";
import { HOY, servidor } from "./preparar";

const volver = () => document.querySelector<HTMLAnchorElement>(".pantalla__volver")!;

function conGasoilYDesmonte() {
  const e = estadoSimulada();
  e.combustible.push({ id: "co-1", tipo: "compra_entregada", proveedor: null, fecha: HOY, litros: "1000.00", moneda: "USD", precio_litro: "1.0000", importe_total: "1000.0000", tipo_cambio: null, total_usd: "1000.00", precio_litro_usd: "1.0000", origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });
  e.desmontes.push({ id: "de-1", lote_id: "lo-3", fecha: HOY, ha: "5.00", costo: { importe: "100.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "500.00", origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });
}

/** Usos de silobolsas (US$ 400 cada una) y de un repuesto sin precio. */
function conUsos(...usos: { fecha?: string; costo_usd: string | null; anulado?: boolean }[]) {
  const e = estadoSimulada();
  e.productos.push({ id: "pr-sb", catalogo_id: null, nombre: "Silobolsa 9x75", categoria: "silobolsa", unidad: "unidad", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: "400.0000", stock: "10.000" });
  usos.forEach((x, n) => e.usos.push({
    id: `us-${n}`, fecha: x.fecha ?? HOY, producto_id: "pr-sb", cantidad: "1.000", costo_usd: x.costo_usd, origen: "panel", creado_por: "u-dueno",
    creado_en: `${HOY}T10:00:00-03:00`, anulada_en: x.anulado ? `${HOY}T11:00:00-03:00` : null, anulada_por: null, motivo_anulacion: null,
  }));
}

describe("entrada desde Más", () => {
  it("el dueño ve Gastos en Más y entra", async () => {
    const { usuario } = abrir("dueno", "/mas");
    const gastos = await screen.findByRole("link", { name: /^Gastos/ });
    const valores = screen.getByRole("link", { name: /^Valores de referencia/ });
    expect(gastos.querySelector('[data-icono="dolar"]')).toBeInTheDocument();
    expect(valores.querySelector('[data-icono="precio"]')).toBeInTheDocument();
    await usuario.click(gastos);
    expect(await screen.findByRole("heading", { level: 1, name: "Gastos" })).toBeInTheDocument();
    expect(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Más" })).toHaveAttribute("aria-current", "page");
  });

  it("el encargado sin costos no ve Gastos en Más (RB-18)", async () => {
    abrir("encargado", "/mas");
    await screen.findByRole("link", { name: /^Stock de insumos/ });
    expect(screen.queryByRole("link", { name: /^Gastos/ })).not.toBeInTheDocument();
  });

  it("el encargado con costos sí lo ve", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    abrir("encargado", "/mas");
    expect(await screen.findByRole("link", { name: /^Gastos/ })).toBeInTheDocument();
  });
});

describe("gasto del establecimiento", () => {
  it("el costo por ha es solo de los cultivos; lo que está en preparación y el desmonte van aparte, y el gasoil no suma", async () => {
    conGasoilYDesmonte();
    abrir("dueno", "/gastos");
    const g = await screen.findByRole("region", { name: "Gasto 2026/27" });
    expect(g.querySelector(".gasto__principal")).toHaveTextContent("US$ 22,5 por ha");
    expect(within(g).getByText("Total: US$ 2.700")).toHaveClass("gasto__secundario");
    expect(g).toHaveTextContent("Solo los cultivos, sobre 120 ha.");
    const cultivos = within(g).getByRole("list", { name: "Los cultivos" });
    expect(within(cultivos).getAllByRole("listitem")).toHaveLength(1);
    expect(cultivos).toHaveTextContent("Soja 2026/27");
    const aparte = within(g).getByRole("list", { name: "Gastos aparte" });
    expect(aparte).toHaveTextContent("En preparación · Lote 2");
    expect(aparte).toHaveTextContent("Desmonte");
    expect(within(g).getByText("Total del establecimiento").nextElementSibling).toHaveTextContent("US$ 3.200");
    expect(g).not.toHaveTextContent(/gasoil/i);
    expect(g).toHaveTextContent("1 labor con costo incompleto");
  });

  it("lo usado de silobolsas, repuestos y otros tiene su renglón aparte, suma en el total y lleva al Historial (RF-19)", async () => {
    conUsos({ costo_usd: "400.00" }, { costo_usd: "51.00" }, { costo_usd: "400.00", anulado: true }, { costo_usd: "400.00", fecha: "2026-04-30" });
    const { usuario } = abrir("dueno", "/gastos");
    const g = await screen.findByRole("region", { name: "Gasto 2026/27" });
    expect(g.querySelector(".gasto__principal")).toHaveTextContent("US$ 22,5 por ha");
    const fila = within(within(g).getByRole("list", { name: "Gastos aparte" })).getByRole("link", { name: /^Silobolsas, repuestos y otros/ });
    expect(fila).toHaveTextContent("Silobolsas, repuestos y otros2 usosUS$ 451");
    expect(within(g).getByText("Total del establecimiento").nextElementSibling).toHaveTextContent("US$ 3.151");
    await usuario.click(fila);
    expect(await screen.findByRole("heading", { level: 1, name: "Historial" })).toBeInTheDocument();
    expect(await screen.findAllByText(/Silobolsa 9x75/)).toHaveLength(2);
  });

  it("un uso sin precio se dice: el total puede ser mayor", async () => {
    conUsos({ costo_usd: "400.00" }, { costo_usd: null });
    abrir("dueno", "/gastos");
    expect(await screen.findByRole("link", { name: /^Silobolsas, repuestos y otros/ })).toHaveTextContent("2 usos · 1 sin precioUS$ 400");
  });

  it("si ninguno tenía precio, dice \"Sin costo todavía\" y no US$ 0; sin usos no hay renglón", async () => {
    conUsos({ costo_usd: null });
    const { unmount } = abrir("dueno", "/gastos");
    expect(await screen.findByRole("link", { name: /^Silobolsas, repuestos y otros/ })).toHaveTextContent("1 usoSin costo todavía");
    unmount();
    estadoSimulada().usos = [];
    abrir("dueno", "/gastos");
    expect(await screen.findByRole("region", { name: "Gasto 2026/27" })).not.toHaveTextContent("Silobolsas");
  });

  it("el Inicio también lo nombra al decir de qué es el gasto", async () => {
    enLaCompu();
    conUsos({ costo_usd: "400.00" });
    abrir("dueno", "/");
    expect(await screen.findByText(/US\$ 400 de silobolsas, repuestos y otros/)).toHaveTextContent("US$ 2.700 con cultivo");
  });

  it("el IVA de lo usado va aparte, con el de los insumos", async () => {
    estadoSimulada().establecimiento.muestra_iva = true;
    abrir("dueno", "/gastos").unmount();
    conUsos({ costo_usd: "400.00" });
    abrir("dueno", "/gastos");
    const g = await screen.findByRole("region", { name: "Gasto 2026/27" });
    expect(within(g).getByText("Total del establecimiento").nextElementSibling).toHaveTextContent("US$ 3.100");
    expect(g).toHaveTextContent(/IVA/);
  });

  it("sin ningún valor cargado dice \"Sin costo todavía\" en vez de US$ 0; un cero real sigue siendo US$ 0", async () => {
    abrir("dueno", "/lotes/lo-1");
    const tipos = await screen.findByRole("list", { name: "Gasto por tipo de labor" });
    const disco = within(tipos).getByText("Disco desencontrado").closest("li")!;
    expect(disco).toHaveTextContent("Sin costo todavía");
    expect(disco).not.toHaveTextContent("US$ 0");
    expect(within(tipos).getByText("Pulverización con mosquito").closest("li")).toHaveTextContent("US$ 2.700");
  });

  it("si a todas las labores les falta el costo, el total tampoco es US$ 0", async () => {
    estadoSimulada().labores = estadoSimulada().labores.filter((l) => l.costos.costo_incompleto);
    abrir("dueno", "/gastos");
    const g = await screen.findByRole("region", { name: "Gasto 2026/27" });
    expect(g.querySelector(".gasto__principal")).toHaveTextContent(/^Sin costo todavía$/);
    expect(within(g).getByRole("link", { name: /Soja 2026\/27/ })).toHaveTextContent("Sin costo todavía");
    expect(within(g).getByRole("link", { name: /En preparación/ })).toHaveTextContent("US$ 0");
  });

  it("lista lo que falta cargar y lleva a donde se carga", async () => {
    abrir("dueno", "/gastos");
    const falta = await screen.findByRole("region", { name: "Lo que falta cargar" });
    expect(falta).toHaveTextContent("Falta el valor de referencia de Disco");
    expect(within(falta).getByRole("link", { name: "Cargar el valor" })).toHaveAttribute("href", "/valores");
  });

  it("tocar un grano abre su campaña, y Volver regresa a Gastos", async () => {
    const { usuario } = abrir("dueno", "/gastos");
    await usuario.click(await screen.findByRole("link", { name: /Soja 2026\/27/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Soja 2026/27" })).toBeInTheDocument();
    expect(volver()).toHaveTextContent("Gastos");
    await usuario.click(volver());
    expect(await screen.findByRole("heading", { level: 1, name: "Gastos" })).toBeInTheDocument();
  });

  it("cambia de año agrícola: la anterior solo tiene el maíz cerrado, sin gasto, y no se pasa de la actual", async () => {
    const { usuario } = abrir("dueno", "/gastos");
    await screen.findByRole("region", { name: "Gasto 2026/27" });
    expect(screen.getByRole("button", { name: "Campaña siguiente" })).toBeDisabled();
    await usuario.click(screen.getByRole("button", { name: "Campaña anterior" }));
    const g = await screen.findByRole("region", { name: "Gasto 2025/26" });
    expect(g).toHaveTextContent("Maíz 2025/26");
    expect(g).toHaveTextContent("Total: US$ 0");
    expect(screen.getByRole("button", { name: "Campaña siguiente" })).toBeEnabled();
  });

  it("lleva al gasto por período", async () => {
    const { usuario } = abrir("dueno", "/gastos");
    await usuario.click(await screen.findByRole("link", { name: "Gasto por período" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Gasto por período" })).toBeInTheDocument();
  });

  it("si falla, ofrece reintentar", async () => {
    servidor.use(http.get("*/api/establecimiento/gasto", () => HttpResponse.json({ error: "x", mensaje: "Sin conexión." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/gastos");
    await screen.findByRole("alert");
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("region", { name: "Gasto 2026/27" })).toBeInTheDocument();
  });

  it("el encargado sin costos no ve nada y no se le pide al backend (RB-18)", async () => {
    const vistos: string[] = [];
    servidor.events.on("request:start", ({ request }) => { vistos.push(new URL(request.url).pathname); });
    abrir("encargado", "/gastos");
    expect(await screen.findByText("No tenés permiso para ver costos. Pedile al dueño que te los habilite.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /^Gasto / })).not.toBeInTheDocument();
    expect(vistos.some((p) => p.includes("gasto"))).toBe(false);
  });
});

describe("gasto de una campaña", () => {
  it("muestra el total, los lotes, el gasto por tipo y lo que falta", async () => {
    abrir("dueno", "/gastos/campana/cu-1/2026");
    const g = await screen.findByRole("region", { name: "Gasto Soja 2026/27" });
    expect(g.querySelector(".gasto__principal")).toHaveTextContent("US$ 22,5 por ha");
    expect(within(g).getByText("Total: US$ 2.700")).toBeInTheDocument();
    expect(within(within(g).getByRole("list", { name: "Gasto por lote" })).getByRole("link", { name: /La Loma · Lote 1/ })).toHaveAttribute("href", "/lotes/lo-1");
    expect(within(g).getByRole("list", { name: "Gasto por tipo de labor" })).toHaveTextContent("Pulverización con mosquito");
    expect(within(g).getByRole("region", { name: "Lo que falta cargar" })).toBeInTheDocument();
  });

  it("una campaña sin ciclos del grano lo dice y no muestra pendientes", async () => {
    abrir("dueno", "/gastos/campana/cu-4/2026");
    expect(await screen.findByText(/No hay ciclos de Girasol en la campaña 2026\/27\./)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Lo que falta cargar" })).not.toBeInTheDocument();
  });

  it("un año mal escrito en la dirección no se pide: dice cómo es", async () => {
    abrir("dueno", "/gastos/campana/cu-1/26");
    expect(await screen.findByText("La campaña es el año en que empieza, por ejemplo 2026 para la 2026/27.")).toBeInTheDocument();
  });

  it("el encargado sin costos no la ve (RB-18)", async () => {
    abrir("encargado", "/gastos/campana/cu-1/2026");
    expect(await screen.findByText("No tenés permiso para ver costos. Pedile al dueño que te los habilite.")).toBeInTheDocument();
  });
});

describe("gasto de un período", () => {
  it("arranca desde el 1.º del mes y muestra todo el establecimiento, sin el gasoil", async () => {
    conGasoilYDesmonte();
    abrir("dueno", "/gastos/periodo");
    const g = await screen.findByRole("region", { name: "Gasto del período" });
    expect(screen.getByLabelText("Desde")).toHaveValue(`${HOY.slice(0, 8)}01`);
    expect(await within(g).findByText("Total: US$ 3.200")).toBeInTheDocument();
    expect(g).toHaveTextContent("todo el establecimiento");
    expect(g).not.toHaveTextContent("Gasoil");
  });

  it("lo usado suma en todo el establecimiento y no en un lote (RF-19)", async () => {
    conUsos({ costo_usd: "400.00" }, { costo_usd: null });
    const { usuario } = abrir("dueno", "/gastos/periodo");
    const g = await screen.findByRole("region", { name: "Gasto del período" });
    expect(await within(g).findByText("Total: US$ 3.100")).toBeInTheDocument();
    expect(within(g).getByText("Silobolsas, repuestos y otros").nextElementSibling).toHaveTextContent("US$ 400 (1 sin precio)");
    await screen.findByRole("option", { name: "La Loma · Lote 1" });
    await usuario.selectOptions(screen.getByLabelText("Lote"), "lo-1");
    expect(await screen.findByText("Total: US$ 2.700")).toBeInTheDocument();
    expect(screen.queryByText("Silobolsas, repuestos y otros")).not.toBeInTheDocument();
  });

  it("sin desmontes no los nombra", async () => {
    abrir("dueno", "/gastos/periodo");
    const g = await screen.findByRole("region", { name: "Gasto del período" });
    await within(g).findByText("Total: US$ 2.700");
    expect(g).not.toHaveTextContent("esmonte");
  });

  it("con un lote, el desmonte va aparte y no suma", async () => {
    estadoSimulada().desmontes.push({ id: "de-1", lote_id: "lo-1", fecha: HOY, ha: "5.00", costo: { importe: "100.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "500.00", origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null });
    const { usuario } = abrir("dueno", "/gastos/periodo");
    await screen.findByRole("option", { name: "La Loma · Lote 1" });
    await usuario.selectOptions(screen.getByLabelText("Lote"), "lo-1");
    const g = await screen.findByRole("region", { name: "Gasto del período" });
    expect(await within(g).findByText("Total: US$ 2.700")).toBeInTheDocument();
    expect(g).toHaveTextContent("La Loma · Lote 1");
    expect(g).toHaveTextContent("Aparte, no suma al lote: 1 desmonte por US$ 500");
    expect(g).not.toHaveTextContent("Gasoil");
  });

  it("un período invertido muestra el error del backend en el campo", async () => {
    const { usuario } = abrir("dueno", "/gastos/periodo");
    const hasta = await screen.findByLabelText("Hasta (vacío: hoy)");
    await usuario.type(hasta, "2026-11-01");
    const desde = screen.getByLabelText("Desde");
    await usuario.clear(desde);
    await usuario.type(desde, "2026-12-02");
    expect(await screen.findByText("La fecha desde no puede ser posterior a la fecha hasta.")).toBeInTheDocument();
    expect(desde).toHaveAttribute("aria-invalid", "true");
  });

  it("un período de más de tres años dice que el máximo es tres", async () => {
    const { usuario } = abrir("dueno", "/gastos/periodo");
    const desde = await screen.findByLabelText("Desde");
    await usuario.clear(desde);
    await usuario.type(desde, "2020-01-01");
    expect(await screen.findByText("El período puede ser de hasta tres años.")).toBeInTheDocument();
    expect(screen.getByLabelText("Hasta (vacío: hoy)")).toHaveAttribute("aria-invalid", "true");
  });

  it("sin gastos en el período lo dice, y sin lista de pendientes", async () => {
    const { usuario } = abrir("dueno", "/gastos/periodo");
    const desde = await screen.findByLabelText("Desde");
    await usuario.clear(desde);
    await usuario.type(desde, "2025-01-01");
    await usuario.type(screen.getByLabelText("Hasta (vacío: hoy)"), "2025-01-31");
    expect(await screen.findByText("No hay gastos en ese período.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Lo que falta cargar" })).not.toBeInTheDocument();
  });

  it("el encargado sin costos no la ve y no se pide (RB-18)", async () => {
    const vistos: string[] = [];
    servidor.events.on("request:start", ({ request }) => { vistos.push(new URL(request.url).pathname); });
    abrir("encargado", "/gastos/periodo");
    expect(await screen.findByText("No tenés permiso para ver costos. Pedile al dueño que te los habilite.")).toBeInTheDocument();
    expect(vistos.some((p) => p === "/api/gasto")).toBe(false);
  });
});
