// Notas de la siembra (pedido del 21/12/2026, RF-08): texto opcional, solo en la siembra y la resiembra. No cambia costos.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, revisarYGuardar } from "./abrir";

const laborNueva = () => estadoSimulada().labores.at(-1)!;

async function siembra() {
  const { usuario } = abrir("dueno", "/labores/nueva");
  await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }));
  await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Siembra");
  await usuario.selectOptions(screen.getByLabelText("Cultivo"), "Soja");
  return usuario;
}

describe("notas de la siembra", () => {
  it("se ven antes de guardar y en el detalle", async () => {
    const usuario = await siembra();
    await usuario.type(screen.getByLabelText("Notas (opcional)"), " 11 semillas por metro ");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText("Notas: 11 semillas por metro")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar labor" }));
    await screen.findByText(/^Listo: siembra/);
    expect(laborNueva()).toMatchObject({ notas: "11 semillas por metro", costos: { costo_total_usd: "5400.00" } });
    abrir("dueno", `/labores/${laborNueva().id}`);
    expect(await screen.findByText("11 semillas por metro")).toBeInTheDocument();
  });

  it("son opcionales", async () => {
    const usuario = await siembra();
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: siembra/);
    expect(laborNueva().notas).toBeNull();
  });

  it("si se cambia de labor, no se mandan", async () => {
    const usuario = await siembra();
    await usuario.type(screen.getByLabelText("Notas (opcional)"), "algo");
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    expect(screen.queryByLabelText("Notas (opcional)")).not.toBeInTheDocument();
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: fertilización/);
    expect(laborNueva().notas).toBeNull();
  });
});
