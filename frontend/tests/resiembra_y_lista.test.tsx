// Pedidos del 20/12/2026: la resiembra como una siembra marcada, la pulverización selectiva y elegir un producto de
// una lista desplegable por categoría, sin escribirlo.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, revisarYGuardar } from "./abrir";

const laborNueva = () => estadoSimulada().labores.at(-1)!;
const boton = (name: string | RegExp) => screen.getByRole("button", { name });

async function formulario(labor: string, como: "dueno" | "encargado" = "dueno") {
  const { usuario } = abrir(como, "/labores/nueva");
  await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }));
  await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), labor);
  return usuario;
}

describe("resiembra", () => {
  it("pide las ha en vez de proponer todo el lote, y se guarda y se ve como Resiembra", async () => {
    const usuario = await formulario("Resiembra");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "Soja");
    const ha = screen.getByLabelText("Hectáreas trabajadas");
    expect(ha).toHaveValue("");
    await usuario.click(boton("Revisar y guardar"));
    expect(estadoSimulada().labores).toHaveLength(2);
    await usuario.type(ha, "20");
    await revisarYGuardar(usuario);
    expect(await screen.findByText("Listo: resiembra en Lote 1, 20 ha.")).toBeInTheDocument();
    expect(laborNueva()).toMatchObject({ tipo: "siembra", resiembra: true, costos: { costo_servicio_usd: "900.00" } });
  });

  it("una siembra propone todo el lote y no queda marcada", async () => {
    const usuario = await formulario("Siembra");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "Soja");
    expect(screen.getByLabelText("Hectáreas trabajadas")).toHaveValue("120");
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: siembra/);
    expect(laborNueva().resiembra).toBe(false);
  });
});

describe("labores nuevas", () => {
  it("la selectiva es una forma de pulverizar", async () => {
    const usuario = await formulario("Pulverización");
    await usuario.click(boton("Selectiva"));
    await revisarYGuardar(usuario);
    const igual = screen.queryByRole("button", { name: "Guardar igual" });
    if (igual) await usuario.click(igual);
    await screen.findByText(/^Listo: pulverización selectiva/);
    expect(laborNueva().tipo).toBe("pulverizacion_selectiva");
  });

  it("hay un solo disco, el desencontrado, y está el rolo desterronador", async () => {
    await formulario("Rolo desterronador");
    const discos = within(screen.getByLabelText("¿Qué se hizo?")).getAllByRole("option").map((o) => o.textContent).filter((t) => /disco/i.test(t ?? ""));
    expect(discos).toEqual(["Disco desencontrado"]);
  });
});

describe("elegir un producto de la lista", () => {
  it("arranca cerrada; se abre por categoría y al elegir queda como insumo", async () => {
    const usuario = await formulario("Pulverización");
    await usuario.click(boton("Agregar insumo"));
    expect(boton("Elegir de la lista")).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Herbicidas" })).not.toBeInTheDocument();
    await usuario.click(boton("Elegir de la lista"));
    const herbicidas = await screen.findByRole("button", { name: "Herbicidas" });
    expect(herbicidas).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: /^Glifosato 66%/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Insecticidas" })).not.toBeInTheDocument(); // sin productos, no va
    await usuario.click(herbicidas);
    await usuario.click(within(screen.getByRole("list", { name: "Herbicidas" })).getByRole("button", { name: /^Glifosato 66%/ }));
    expect(screen.getByLabelText("Dosis por ha de Glifosato 66%")).toBeInTheDocument();
  });

  it("al escribir se esconde: manda la búsqueda", async () => {
    const usuario = await formulario("Pulverización");
    await usuario.click(boton("Agregar insumo"));
    await usuario.type(screen.getByLabelText("Buscar producto"), "gli");
    expect(screen.queryByRole("button", { name: "Elegir de la lista" })).not.toBeInTheDocument();
  });

  it("las semillas no aparecen en una pulverización (RN-36), también para el encargado", async () => {
    const usuario = await formulario("Pulverización", "encargado");
    await usuario.click(boton("Agregar insumo"));
    await usuario.click(boton("Elegir de la lista"));
    await usuario.click(await screen.findByRole("button", { name: "Herbicidas" }));
    expect(screen.queryByRole("button", { name: "Semillas" })).not.toBeInTheDocument();
  });
});
