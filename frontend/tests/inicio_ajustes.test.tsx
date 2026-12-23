// Inicio: título "{establecimiento} HOY", "Composición" y "Para revisar" que abre una pestaña flotante; Valores con
// sin Temporales en Valores; el calendario de lluvias del Historial lleva solo el título.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";

describe("Inicio", () => {
  it("el título dice HOY y la sección del gráfico se llama Composición", async () => {
    abrir("dueno", "/inicio");
    const titulo = await screen.findByRole("heading", { level: 1, name: "La Esperanza HOY" });
    // El nombre y "HOY" van aparte, para que el nombre se destaque (pedido del 17/12).
    expect(titulo.querySelector(".inicio__establecimiento")).toHaveTextContent(/^La Esperanza$/);
    expect(titulo.querySelector(".inicio__hoy")).toHaveTextContent(/^HOY$/);
    const seccion = (await screen.findByRole("heading", { name: "Composición" })).closest("section")!;
    expect(within(seccion).getByText(/ha en total/)).toBeInTheDocument();
  });

  it("Para revisar dice cuántas cosas hay (pedido del 23/12); al tocarlo abre una pestaña con el detalle y un botón para volver", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    const caja = await screen.findByRole("button", { name: "Para revisar (2)" });
    expect(caja).toHaveTextContent(/^Para revisar \(2\)$/);
    expect(screen.queryByText(/sin precio/)).not.toBeInTheDocument();
    await usuario.click(caja);
    const pestana = within(screen.getByRole("dialog", { name: "Para revisar" }));
    expect(pestana.getByRole("link", { name: /producto sin precio/ })).toHaveAttribute("href", "/productos?ver=sin-precio");
    await usuario.click(pestana.getByRole("button", { name: "Volver" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("Para revisar cuenta cada producto y cada labor, no los renglones del detalle", async () => {
    estadoSimulada().productos.find((p) => p.id === "pr-1")!.precio = null;
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Para revisar (3)" }));
    const pestana = within(screen.getByRole("dialog", { name: "Para revisar" }));
    expect(pestana.getByRole("link", { name: /2 productos sin precio/ })).toBeInTheDocument();
    expect(pestana.getByRole("link", { name: /1 labor con costo incompleto/ })).toBeInTheDocument();
  });
});

describe("detalles", () => {
  it("el detalle de una labor en el Historial es una tabla: nombre y valor en el mismo renglón", async () => {
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: /^Pulverización con mosquito en Lote 1/ }));
    const tabla = await screen.findByRole("table");
    const fila = (nombre: string) => within(tabla).getByRole("rowheader", { name: nombre }).closest("tr")!;
    expect(fila("Lote")).toHaveTextContent("La Loma · Lote 1");
    expect(fila("Hectáreas")).toHaveTextContent("120 ha");
    expect(fila("Glifosato 66%")).toHaveTextContent("300 l");
    expect(fila("Cuándo")).toBeInTheDocument();
  });

  it("cada ítem de Para revisar lleva una flecha que indica que se toca para ir al detalle", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: /^Para revisar/ }));
    const enlace = within(screen.getByRole("dialog")).getByRole("link", { name: /producto sin precio/ });
    expect(enlace.querySelector("svg")).not.toBeNull();
  });
});

describe("Valores de referencia", () => {
  it("no tiene la sección de Temporales: solo los servicios", async () => {
    abrir("dueno", "/valores");
    await screen.findByRole("region", { name: "Servicios" });
    expect(screen.queryByRole("region", { name: "Temporales" })).not.toBeInTheDocument();
    expect(screen.queryByText(/temporales/i)).not.toBeInTheDocument();
  });
});

describe("Historial", () => {
  it("el calendario de lluvias lleva solo el título, sin descripción", async () => {
    abrir("dueno", "/historial");
    const boton = await screen.findByRole("button", { name: /Calendario de lluvias/ });
    expect(boton).toHaveTextContent(/^Calendario de lluvias$/);
  });
});
