// Resumen del panel Lluvias y detalle diario por zona (RF-35).
import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { sumarDias } from "../src/util/fechas";
import { abrir, abrirDiaDeLluvia } from "./abrir";
import { HOY } from "./preparar";

function medir(id: string, punto_id: string | null, fecha: string, decimos: number) {
  estadoSimulada().lluvias.push({
    id, punto_id, fecha, decimos, origen: "panel", creado_por: "u-dueno",
    creado_en: `${fecha}T20:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
  });
}

it("sin zonas: la última lluvia con su fecha, y 30 y 90 días incluyendo hoy", async () => {
  medir("cero", null, HOY, 0);
  medir("hace-29", null, sumarDias(HOY, -29), 10);
  medir("hace-30", null, sumarDias(HOY, -30), 100);
  medir("hace-89", null, sumarDias(HOY, -89), 200);
  medir("hace-90", null, sumarDias(HOY, -90), 400);
  const { usuario } = abrir("encargado", "/lluvias");
  const zonas = within(await screen.findByRole("region", { name: "Lluvia por zona" }));
  expect(await zonas.findByText("25 mm")).toBeInTheDocument();
  expect(zonas.getByText("mié 2/12 · Ayer")).toBeInTheDocument();
  await usuario.click(screen.getByRole("button", { name: "30 días" }));
  expect(zonas.getByText("78,5 mm")).toBeInTheDocument();
  await usuario.click(screen.getByRole("button", { name: "90 días" }));
  expect(zonas.getByText("108,5 mm")).toBeInTheDocument();
});

describe("el detalle de un día", () => {
  beforeEach(() => {
    estadoSimulada().puntos.push({ id: "pu-1", nombre: "La casa", archivado: false }, { id: "pu-2", nombre: "El Bajo", archivado: false });
  });

  it("muestra un solo total de 14 mm y reparte la general en el detalle; anularla descuenta 8 mm una vez", async () => {
    estadoSimulada().lluvias.length = 0;
    medir("m1", "pu-1", HOY, 120);
    medir("g1", null, HOY, 80);
    const { usuario } = abrir("dueno", "/lluvias");
    expect(await screen.findByText("Total del mes: 14 mm")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "jueves 3: 14 mm" })).toBeInTheDocument();
    const fila = within(screen.getByRole("list", { name: "Días con lluvia registrada" })).getByRole("listitem");
    expect(within(fila).getByText("14 mm")).toBeInTheDocument();
    const detalle = await abrirDiaDeLluvia(usuario, "jue 3/12");
    expect(detalle.getByText("La casa · 20 mm")).toBeInTheDocument();
    expect(detalle.getByText("El Bajo · 8 mm")).toBeInTheDocument();
    expect(detalle.getByText("Ya sumada en cada zona")).toBeInTheDocument();
    await usuario.click(detalle.getByRole("button", { name: /Anular 8 mm de lluvia general/ }));
    const confirmar = within(screen.getByRole("dialog", { name: /^¿Anular 8 mm de lluvia general/ }));
    expect(confirmar.getByText(/se restan sus milímetros en todas las zonas/)).toBeInTheDocument();
    await usuario.click(confirmar.getByRole("button", { name: "Anular" }));
    expect(await detalle.findByText("La casa · 12 mm")).toBeInTheDocument();
    expect(detalle.getByText("El Bajo · 0 mm")).toBeInTheDocument();
    expect(await screen.findByText("Total del mes: 6 mm")).toBeInTheDocument();
    expect(estadoSimulada().lluvias.find((l) => l.id === "m1")?.anulada_en).toBeNull();
  });
});
