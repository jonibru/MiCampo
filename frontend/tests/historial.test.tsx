// Historial (RF-38, RF-43; pedido del 14/12/2026): cargas de los últimos 6 meses agrupadas por día, ampliables, y el
// calendario de lluvias abajo para desplegar.
import { mesesAntes } from "../src/util/fechas";
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

// Estado inicial (hoy jueves 3/12): labores Pulverización con mosquito (ayer, Lote 1, 120 ha, Glifosato 300 l) y Disco;
// lluvias cargadas en los días anteriores.

const cargas = () => screen.getByRole("region", { name: "Cargas" });

describe("lista de cargas", () => {
  it("se abre directo en la lista, agrupada por día y con lo más nuevo arriba", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(within(await screen.findByRole("region", { name: "Últimos trabajos" })).getByRole("link", { name: "Historial" }));
    await screen.findByRole("region", { name: "Cargas" });
    const dias = within(cargas()).getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(dias.length).toBeGreaterThan(1);
    expect(dias[0]).toMatch(/^(Hoy|Ayer) · /);
    // Cada día es su propia lista, y labores y lluvias van mezcladas.
    expect(within(cargas()).getByRole("button", { name: /^Pulverización con mosquito en Lote 1, 120 ha/ })).toBeInTheDocument();
    expect(within(cargas()).getAllByRole("button", { name: /^Lluvia de / }).length).toBeGreaterThan(0);
  });

  it("una labor se amplía al tocarla y muestra lote, insumos, costo y quién la cargó", async () => {
    const { usuario } = abrir("dueno", "/historial");
    const labor = await screen.findByRole("button", { name: /^Pulverización con mosquito/ });
    expect(labor).toHaveAttribute("aria-expanded", "false");
    await usuario.click(labor);
    expect(labor).toHaveAttribute("aria-expanded", "true");
    const detalle = document.getElementById(labor.getAttribute("aria-controls")!)!;
    expect(detalle).toHaveTextContent("Glifosato 66%300 l");
    expect(detalle).toHaveTextContent(/US\$ 2\.700/);
    expect(detalle).toHaveTextContent("Juan Pérez · por WhatsApp");
    expect(within(detalle).getByRole("link", { name: /^Ver la labor/ })).toHaveAttribute("href", "/labores/la-1");
    await usuario.click(labor);
    expect(labor).toHaveAttribute("aria-expanded", "false");
  });

  it("al encargado sin costos no le muestra importes ni al ampliar (RB-18)", async () => {
    const { usuario } = abrir("encargado", "/historial");
    await usuario.click(await screen.findByRole("button", { name: /^Pulverización con mosquito/ }));
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("una lluvia se amplía y se puede anular desde ahí (RN-09)", async () => {
    const { usuario } = abrir("dueno", "/historial");
    const lluvia = (await screen.findAllByRole("button", { name: /^Lluvia de / }))[0];
    await usuario.click(lluvia);
    const detalle = document.getElementById(lluvia.getAttribute("aria-controls")!)!;
    await usuario.click(within(detalle).getByRole("button", { name: "Anular esta lluvia" }));
    const dialogo = screen.getByRole("dialog");
    await usuario.click(within(dialogo).getByRole("button", { name: "Anular" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(estadoSimulada().lluvias.some((l) => l.anulada_en)).toBe(true);
    // La fila desaparece: sin este aviso no se sabe si se anuló (critique F9).
    expect(await screen.findByText(/^Listo: anulaste los .* mm del /)).toBeInTheDocument();
  });

  it("la fila no dice quién cargó: eso queda solo en el detalle", async () => {
    const { usuario } = abrir("dueno", "/historial");
    const labor = await screen.findByRole("button", { name: /^Pulverización con mosquito/ });
    expect(labor).not.toHaveTextContent("Juan Pérez");
    await usuario.click(labor);
    expect(await screen.findByRole("rowheader", { name: "Cargó" })).toHaveTextContent("Cargó");
    expect(screen.getByRole("rowheader", { name: "Cargó" }).closest("tr")).toHaveTextContent("Juan Pérez · por WhatsApp");
  });

  it("sin cargas en los últimos 6 meses lo dice", async () => {
    estadoSimulada().labores = [];
    estadoSimulada().lluvias = [];
    abrir("dueno", "/historial");
    expect(await screen.findByText("Todavía no hay cargas en los últimos 6 meses.")).toBeInTheDocument();
  });

  it("si falla, lo dice y deja reintentar", async () => {
    servidor.use(http.get("*/api/historial", () => HttpResponse.json({ error: "validacion", mensaje: "No anda." }, { status: 422 }), { once: true }));
    const { usuario } = abrir("dueno", "/historial");
    expect(await screen.findByRole("alert")).toHaveTextContent("No anda.");
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("region", { name: "Cargas" })).toBeInTheDocument();
  });
});

describe("calendario de lluvias", () => {
  it("está cerrado abajo de la lista y se despliega al tocarlo", async () => {
    const { usuario } = abrir("dueno", "/historial");
    const boton = await screen.findByRole("button", { name: /Calendario de lluvias/ });
    expect(boton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await usuario.click(boton);
    expect(boton).toHaveAttribute("aria-expanded", "true");
    expect(await screen.findByRole("table", { name: /^Lluvias de diciembre/i })).toBeInTheDocument();
    expect(screen.getByText(/^Total del mes:/)).toBeInTheDocument();
  });
});

describe("un ícono para cada tipo de carga", () => {
  const icono = (boton: HTMLElement) => boton.querySelector("[data-icono]")?.getAttribute("data-icono");

  it("siembra, aplicación (pulverización y fertilización), otra labor, gasoil, lluvia y desmonte se distinguen de un vistazo", async () => {
    const e = estadoSimulada();
    const base = e.labores[0];
    e.labores.push(
      { ...base, id: "la-siembra", tipo: "siembra", insumos: [] },
      { ...base, id: "la-fertilizacion", tipo: "fertilizacion", insumos: [] },
    );
    e.combustible.push({
      id: "g1", tipo: "entrega", proveedor: null, fecha: "2026-12-03", litros: "100.00", moneda: "ARS", precio_litro: "2000.0000", importe_total: "200000.00", tipo_cambio: "1000.0000",
      total_usd: "200.00", precio_litro_usd: "2.0000", origen: "bot", creado_por: "u-dueno", creado_en: "2026-12-03T10:00:00-03:00",
      anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    e.desmontes.push({
      id: "d1", lote_id: "lo-3", fecha: "2026-12-03", ha: "5.00", costo: { importe: "1.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "5.00",
      origen: "bot", creado_por: "u-dueno", creado_en: "2026-12-03T11:00:00-03:00", anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    abrir("dueno", "/historial");
    await screen.findByRole("region", { name: "Cargas" });
    const por = (nombre: RegExp) => within(cargas()).getAllByRole("button", { name: nombre });

    expect(por(/^Siembra/).map(icono)).toEqual(["siembra"]);
    expect(por(/^Pulverización con mosquito/).map(icono)).toEqual(["pulverizacion"]);
    expect(por(/^Fertilización/).map(icono)).toEqual(["pulverizacion"]);
    expect(por(/^Disco/).map(icono)).toEqual(["labor"]);
    expect(por(/^Gasoil que trajeron/).map(icono)).toEqual(["gasoil"]);
    expect(por(/^Desmonte/).map(icono)).toEqual(["desmonte"]);
    expect(new Set(por(/^Lluvia de/).map(icono))).toEqual(new Set(["lluvia"]));
  });
});

describe("de a 15 cargas (pedido del 25/12/2026)", () => {
  const filas = () => within(cargas()).getAllByRole("button", { expanded: false }).filter((b) => b.classList.contains("carga__boton"));

  it("sin filtros se ven 15; «Mostrar más» suma 15 cada vez hasta que no quedan", async () => {
    const e = estadoSimulada();
    Object.assign(e, { labores: [], combustible: [], desmontes: [], compras: [], silobolsas: [] });
    e.lluvias = Array.from({ length: 35 }, (_, i) => ({ ...e.lluvias[0], id: `ll-${String(i).padStart(3, "0")}`, decimos: 10 * (i + 1), fecha: "2026-12-02" }));
    const { usuario } = abrir("dueno", "/historial");
    await screen.findByRole("region", { name: "Cargas" });
    expect(filas()).toHaveLength(15);
    await usuario.click(screen.getByRole("button", { name: "Mostrar más (quedan 20)" }));
    await waitFor(() => expect(filas()).toHaveLength(30));
    await usuario.click(await screen.findByRole("button", { name: "Mostrar más (quedan 5)" }));
    await waitFor(() => expect(filas()).toHaveLength(35));
    expect(screen.queryByRole("button", { name: /^Mostrar más/ })).not.toBeInTheDocument();
    // El calendario de lluvias sigue abajo, como antes.
    expect(screen.getByRole("button", { name: "Calendario de lluvias" })).toBeInTheDocument();
  });

  it("muestra los últimos 6 meses: una siembra de hace un mes y medio se ve sin filtrar", async () => {
    const e = estadoSimulada();
    e.lluvias = [{ ...e.lluvias[0], fecha: "2026-06-03", decimos: 770 }, { ...e.lluvias[0], id: "ll-vieja", fecha: "2026-06-02", decimos: 880 }];
    abrir("dueno", "/historial");
    expect(await screen.findByText("Lo cargado en los últimos 6 meses")).toBeInTheDocument();
    await screen.findByRole("region", { name: "Cargas" });
    expect(within(cargas()).getByRole("button", { name: /77 mm/ })).toBeInTheDocument();
    expect(within(cargas()).queryByRole("button", { name: /88 mm/ })).not.toBeInTheDocument();
  });

  it("cada labor muestra campo, lote y ha, en ese orden", async () => {
    abrir("dueno", "/historial");
    await screen.findByRole("region", { name: "Cargas" });
    const fila = within(cargas()).getAllByRole("button", { name: /^Pulverización con mosquito en Lote 1/ })[0];
    expect(fila.querySelector(".carga__donde")).toHaveTextContent(/^La Loma · Lote 1 · 120 ha$/);
  });
});

it("6 meses antes de un 31 es el último día del mes más corto", () => {
  expect(mesesAntes("2026-08-31", 6)).toBe("2026-02-28");
  expect(mesesAntes("2026-03-15", 6)).toBe("2025-09-15");
});
