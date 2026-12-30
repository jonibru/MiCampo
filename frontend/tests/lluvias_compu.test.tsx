// Lluvias en la compu (30/12/2026): la carga va plegada y, debajo de la lluvia por mes, las zonas y "Desde la siembra".
// En el celular no cambia.
import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { abrir } from "./abrir";
import { enLaCompu, siembra } from "./datos";
import { estadoSimulada } from "../src/api/simulada/handlers";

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

  it("en una columna y en orden: lluvia por mes, comparar zonas y desde la siembra", async () => {
    enLaCompu();
    siembra("lo-1", "2026-11-27", "120.00");
    estadoSimulada().puntos.push({ id: "pu-1", nombre: "La Loma", archivado: false }, { id: "pu-2", nombre: "El Bajo", archivado: false });
    abrir("dueno", "/lluvias");
    const bloque = await screen.findByRole("region", { name: "Desde la siembra" });
    const zonas = await screen.findByRole("region", { name: "Comparar zonas" });
    expect(zonas.previousElementSibling).toBe(screen.getByRole("region", { name: "Lluvia por mes" }));
    expect(zonas.nextElementSibling).toBe(bloque);
  });
});

it("en el celular la carga está a la vista, sin desplegable", async () => {
  abrir("dueno", "/lluvias");
  expect(await screen.findByRole("button", { name: "Guardar lluvia" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: titulo })).not.toBeInTheDocument();
});
