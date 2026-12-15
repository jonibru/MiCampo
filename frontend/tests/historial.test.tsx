// Historial (RF-38, RF-43; pedido del 14/12/2026): cargas de los últimos 30 días agrupadas por día, ampliables, y el
// calendario de lluvias abajo para desplegar.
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
    await usuario.click(await screen.findByRole("link", { name: "Historial" }));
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
    expect(within(detalle).getByRole("link", { name: /^Ver la labor completa/ })).toHaveAttribute("href", "/labores/la-1");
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

  it("la fila de una labor dice quién la cargó sin tener que ampliarla (critique F13)", async () => {
    abrir("dueno", "/historial");
    const labor = await screen.findByRole("button", { name: /^Pulverización con mosquito/ });
    expect(labor).toHaveTextContent("Juan Pérez · por WhatsApp");
  });

  it("sin cargas en los últimos 30 días lo dice", async () => {
    estadoSimulada().labores = [];
    estadoSimulada().lluvias = [];
    abrir("dueno", "/historial");
    expect(await screen.findByText("Todavía no hay cargas en los últimos 30 días.")).toBeInTheDocument();
  });

  it("si falla, lo dice y deja reintentar", async () => {
    servidor.use(http.get("*/api/labores", () => HttpResponse.json({ error: "validacion", mensaje: "No anda." }, { status: 422 }), { once: true }));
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
