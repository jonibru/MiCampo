// Lluvias en la compu y en el celular: la carga va plegada y el calendario tiene la lista mensual.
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

  it("el resumen por zona va arriba de la carga; las secciones retiradas no aparecen aunque haya siembra", async () => {
    enLaCompu();
    siembra("lo-1", "2026-11-27", "120.00");
    estadoSimulada().puntos.push({ id: "pu-1", nombre: "La Loma", archivado: false }, { id: "pu-2", nombre: "El Bajo", archivado: false });
    abrir("dueno", "/lluvias");
    const zonas = await screen.findByRole("region", { name: "Lluvia por zona" });
    expect(zonas.nextElementSibling).toContainElement(screen.getByRole("button", { name: titulo }));
    expect(screen.queryByRole("region", { name: "Lluvia por mes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Desde la siembra" })).not.toBeInTheDocument();
  });
});

describe("en el celular", () => {
  it("la carga es un botón que se toca para abrirla", async () => {
    const { usuario } = abrir("dueno", "/lluvias");
    const boton = await screen.findByRole("button", { name: titulo });
    expect(boton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Guardar lluvia" })).not.toBeInTheDocument();
    await usuario.click(boton);
    expect(await screen.findByRole("button", { name: "Guardar lluvia" })).toBeInTheDocument();
  });

  it("el resumen va arriba de la carga, y la carga de la tabla y el calendario; la lista sigue al total mensual", async () => {
    siembra("lo-1", "2026-11-27", "120.00");
    estadoSimulada().puntos.push({ id: "pu-1", nombre: "La Loma", archivado: false }, { id: "pu-2", nombre: "El Bajo", archivado: false });
    abrir("dueno", "/lluvias");
    const zonas = await screen.findByRole("region", { name: "Lluvia por zona" });
    const calendario = screen.getByRole("button", { name: "Mes anterior" });
    const orden = [screen.getByRole("heading", { name: /^Pronóstico/ }), screen.getByRole("button", { name: "Última lluvia" }), zonas, screen.getByRole("button", { name: titulo }), screen.getByRole("region", { name: "Últimas mediciones" }), calendario];
    orden.slice(1).forEach((e, i) => expect(orden[i].compareDocumentPosition(e)).toBe(Node.DOCUMENT_POSITION_FOLLOWING));
    const total = await screen.findByText(/Total del mes/);
    expect(total.nextElementSibling).toBe(screen.getByRole("list", { name: "Días con lluvia registrada" }));
    expect(screen.queryByRole("region", { name: "Lluvia por mes" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Desde la siembra" })).not.toBeInTheDocument();
  });
});
