// Resumen del panel Lluvias y comparación de las zonas en uso (RF-35).
import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { sumarDias } from "../src/util/fechas";
import { abrir, abrirDiaDeLluvia } from "./abrir";
import { HOY, servidor } from "./preparar";

function medir(id: string, punto_id: string | null, fecha: string, decimos: number) {
  estadoSimulada().lluvias.push({
    id, punto_id, fecha, decimos, origen: "panel", creado_por: "u-dueno",
    creado_en: `${fecha}T20:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
  });
}

it("muestra la última lluvia con su fecha y cuenta 30 y 90 días incluyendo hoy", async () => {
  medir("cero", null, HOY, 0);
  medir("hace-29", null, sumarDias(HOY, -29), 10);
  medir("hace-30", null, sumarDias(HOY, -30), 100);
  medir("hace-89", null, sumarDias(HOY, -89), 200);
  medir("hace-90", null, sumarDias(HOY, -90), 400);
  abrir("encargado", "/lluvias");
  const numeros = await screen.findByLabelText("La lluvia en números");
  expect([...numeros.querySelectorAll("dt")].map((d) => d.firstChild?.textContent))
    .toEqual(["Última lluvia", "Últimos 30 días", "Últimos 90 días"]);
  expect(numeros.querySelector("time")).toHaveAttribute("datetime", "2026-12-02");
  expect([...numeros.querySelectorAll("dd")].map((d) => d.textContent))
    .toEqual(["25 mm", "78,5 mm", "108,5 mm"]);
});

it("si no llovió en el último año, busca la última lluvia anterior", async () => {
  estadoSimulada().lluvias.length = 0;
  medir("vieja", null, "2025-11-02", 200);
  abrir("dueno", "/lluvias");
  const numeros = await screen.findByLabelText("La lluvia en números");
  expect(await within(numeros).findByText("20 mm")).toBeInTheDocument();
  expect(numeros.querySelector("time")).toHaveAttribute("datetime", "2025-11-02");
});

describe("comparar zonas", () => {
  beforeEach(() => {
    estadoSimulada().puntos.push({ id: "pu-1", nombre: "La casa", archivado: false }, { id: "pu-2", nombre: "El Bajo", archivado: false });
  });

  it("incluye la general en el total de cada zona y conserva las fechas sin medición propia", async () => {
    medir("m1", "pu-1", "2026-11-30", 200);
    medir("m2", "pu-2", "2026-11-30", 90);
    medir("m3", "pu-1", HOY, 50);
    abrir("dueno", "/lluvias");
    const zonas = await screen.findByRole("region", { name: "Comparar zonas" });
    expect(within(zonas).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["La casa102,5 mm", "El Bajo86,5 mm"]);
    expect(zonas).toHaveTextContent("16 mm más en La casa que en El Bajo.");
    // Que falte no quiere decir que no llovió: se avisa, no se supone.
    expect(zonas).toHaveTextContent("En El Bajo no hay medición del jue 3/12.");
    expect(zonas).not.toHaveTextContent("Aparte cargaste");
  });

  it("muestra el total por zona del servidor sin sumar la general otra vez", async () => {
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json({
      desde: HOY, hasta: HOY, dias: [{ fecha: HOY, mm: "14.0" }], total_mm: "14.0", lluvias: [],
      comparacion_zonas: {
        general_mm: "8.0",
        zonas: [
          { id: "pu-1", mm: "12.0", total_mm: "20.0", sin_medir: [] },
          { id: "pu-2", mm: null, total_mm: "8.0", sin_medir: [HOY] },
        ],
      },
    })));
    abrir("dueno", "/lluvias");
    const zonas = await screen.findByRole("region", { name: "Comparar zonas" });
    expect(within(zonas).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["La casa20 mm", "El Bajo8 mm"]);
    expect(screen.getByText("Total del mes: 14 mm")).toBeInTheDocument();
  });

  it("sin mediciones lo dice; con una sola zona no aparece", async () => {
    estadoSimulada().lluvias.length = 0;
    const { unmount } = abrir("dueno", "/lluvias");
    expect(await screen.findByText("No hay mediciones por zona en esos días.")).toBeInTheDocument();
    unmount();
    estadoSimulada().puntos.pop();
    abrir("dueno", "/lluvias");
    await screen.findByLabelText("La lluvia en números");
    expect(screen.queryByRole("region", { name: "Comparar zonas" })).not.toBeInTheDocument();
  });

  it("distingue 0 mm medidos de una zona sin registros", async () => {
    estadoSimulada().lluvias.length = 0;
    medir("m1", "pu-1", HOY, 0);
    abrir("dueno", "/lluvias");
    const zonas = await screen.findByRole("region", { name: "Comparar zonas" });
    expect(within(zonas).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["La casa0 mm", "El BajoSin registros"]);
    expect(zonas).not.toHaveTextContent("tienen el mismo total");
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
