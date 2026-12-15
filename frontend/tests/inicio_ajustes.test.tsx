// Inicio: título "{establecimiento} HOY", "Composición" y "Para revisar" que abre una pestaña flotante; Valores con
// Temporales en su propia hoja; el calendario de lluvias del Historial lleva solo el título.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

describe("Inicio", () => {
  it("el título dice HOY y la sección del gráfico se llama Composición", async () => {
    abrir("dueno", "/inicio");
    expect(await screen.findByRole("heading", { level: 1, name: "La Esperanza HOY" })).toBeInTheDocument();
    const seccion = (await screen.findByRole("heading", { name: "Composición" })).closest("section")!;
    expect(within(seccion).getByText(/ha en total/)).toBeInTheDocument();
  });

  it("Para revisar muestra solo el título; al tocarlo abre una pestaña con el detalle y un botón para volver", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    const caja = await screen.findByRole("button", { name: "Para revisar" });
    expect(caja).toHaveTextContent(/^Para revisar$/);
    expect(screen.queryByText(/sin precio/)).not.toBeInTheDocument();
    await usuario.click(caja);
    const pestana = within(screen.getByRole("dialog", { name: "Para revisar" }));
    expect(pestana.getByRole("link", { name: /producto sin precio/ })).toHaveAttribute("href", "/productos");
    await usuario.click(pestana.getByRole("button", { name: "Volver" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("Valores de referencia", () => {
  it("Temporales va en su propia hoja, aparte de Servicios", async () => {
    abrir("dueno", "/valores");
    const temporales = await screen.findByRole("region", { name: "Temporales" });
    const servicios = screen.getByRole("region", { name: "Servicios" });
    expect(temporales).not.toBe(servicios);
    expect(within(temporales).getByLabelText(/Pago por día/)).toBeInTheDocument();
    expect(within(servicios).queryByLabelText(/Pago por día/)).not.toBeInTheDocument();
  });
});

describe("Historial", () => {
  it("el calendario de lluvias lleva solo el título, sin descripción", async () => {
    abrir("dueno", "/historial");
    const boton = await screen.findByRole("button", { name: /Calendario de lluvias/ });
    expect(boton).toHaveTextContent(/^Calendario de lluvias$/);
  });
});
