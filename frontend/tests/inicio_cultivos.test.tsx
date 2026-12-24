// Inicio, "Estado productivo": cada cultivo con sus ha y su color, y "En preparación" lo que no está sembrado (24/12/2026).
import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";

const seccion = () => screen.findByRole("region", { name: "Estado productivo" });

describe("estado productivo en Inicio", () => {
  beforeEach(() => {
    estadoSimulada().lotes.push({
      id: "lo-9", campo_id: "ca-2", nombre: "Lote 9", ha_limpias: "60.00", ha_monte: "0.00", cerrados: [],
      ciclo: { id: "ci-9", estado: "abierto", nombre: "Maíz 2026/27", cultivo: { id: "cu-2", nombre: "Maíz" }, fecha_inicio: "2026-11-20", ha_limpias: "55.50" },
    });
  });

  it("de más a menos ha, y al final lo que está en preparación (también lo que no tiene ciclo)", async () => {
    abrir("dueno", "/inicio");
    const s = await seccion();
    await within(s).findByText("120 ha");
    // Las ha son las del ciclo, que pueden no ser las del lote.
    expect(within(s).getAllByRole("listitem").map((x) => x.querySelector(".fila__textos b")!.textContent + " " + x.querySelector(".fila__dato")!.textContent))
      .toEqual(["Soja 120 ha", "Maíz 55,5 ha", "En preparación 130 ha"]);
    expect(s).not.toHaveTextContent("Sin ciclo");
  });

  it("el color va siempre con el nombre al lado, y es decorativo", async () => {
    abrir("dueno", "/inicio");
    const s = await seccion();
    await within(s).findByText("120 ha");
    for (const [nombre, color] of [["Soja", "soja"], ["Maíz", "maiz"], ["En preparación", "preparacion"]]) {
      const punto = within(s).getByRole("link", { name: new RegExp(`^${nombre}`) }).querySelector(".punto")!;
      expect(punto).toHaveClass(`surco--${color}`);
      expect(punto).toHaveAttribute("aria-hidden", "true");
    }
  });

  it("tocar un cultivo abre sus lotes; lo que está en preparación, los que están en preparación", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await within(await seccion()).findByRole("link", { name: /^Maíz/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Lotes" })).toBeInTheDocument();
    const nombres = () => within(screen.getByRole("list", { name: "Lotes" })).getAllByRole("link").map((l) => l.querySelector("strong")!.textContent);
    expect(nombres()).toEqual(["Lote 9"]);
    await usuario.click(screen.getByRole("button", { name: /Ver todos/ }));
    expect(nombres()).toHaveLength(4);
    await usuario.click(screen.getByRole("button", { name: "En preparación" }));
    expect(nombres().sort()).toEqual(["Lote 2", "Lote 3"]);
  });
});
