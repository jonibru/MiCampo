// Lluvias en la compu (30/12/2026): la carga va plegada y "Desde la siembra", abajo de todo. En el celular no cambia.
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { abrir } from "./abrir";
import { enLaCompu, siembra } from "./datos";

afterEach(() => vi.unstubAllGlobals());

const titulo = "¿Querés cargar una lluvia?";

describe("en la compu", () => {
  it("la carga empieza cerrada, se abre al tocarla y al cerrarla no se pierde lo escrito", async () => {
    enLaCompu();
    const { usuario } = abrir("dueno", "/lluvias");
    const boton = await screen.findByRole("button", { name: titulo });
    expect(boton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Guardar lluvia" })).not.toBeInTheDocument();
    await usuario.click(boton);
    await usuario.type(await screen.findByLabelText("Milímetros"), "18");
    await usuario.click(boton);
    expect(screen.queryByRole("button", { name: "Guardar lluvia" })).not.toBeInTheDocument();
    await usuario.click(boton);
    expect(screen.getByLabelText("Milímetros")).toHaveValue("18");
    expect(screen.getByRole("button", { name: "Guardar lluvia" })).toBeInTheDocument();
  });

  it("Desde la siembra va abajo de todo, después del calendario", async () => {
    enLaCompu();
    siembra("lo-1", "2026-11-27", "120.00");
    abrir("dueno", "/lluvias");
    const bloque = await screen.findByRole("region", { name: "Desde la siembra" });
    const calendario = await screen.findByRole("table");
    expect(calendario.compareDocumentPosition(bloque) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(bloque.closest(".dos-columnas")).toBeNull();
  });
});

it("en el celular la carga está a la vista, sin desplegable", async () => {
  abrir("dueno", "/lluvias");
  expect(await screen.findByRole("button", { name: "Guardar lluvia" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: titulo })).not.toBeInTheDocument();
});
