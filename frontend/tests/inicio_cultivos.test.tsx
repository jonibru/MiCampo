// Inicio: la composición de cultivos lleva un dibujo al lado del nombre y las barras son lisas, del color del cultivo.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { emojiDe } from "../src/pantallas/Inicio";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";

describe("dibujo de cada cultivo", () => {
  it.each([
    ["Soja", "🌱"], ["Maíz", "🌽"], ["maiz", "🌽"], ["Girasol", "🌻"], ["Algodón", "☁️"], ["Trigo", "🌾"], ["Preparación", "🚜"], ["Otro", "🌿"],
  ])("%s → %s", (nombre, emoji) => {
    expect(emojiDe(nombre)).toBe(emoji);
  });
});

describe("composición de cultivos en Inicio", () => {
  it("cada cultivo lleva su dibujo, y la preparación un tractor", async () => {
    abrir("dueno", "/inicio");
    const seccion = (await screen.findByRole("heading", { name: "Composición" })).closest("section")!;
    const nombres = await within(seccion).findAllByText(/Soja|Preparación/);
    expect(nombres.length).toBe(2);
    expect(seccion).toHaveTextContent("🌱Soja");
    expect(seccion).toHaveTextContent("🚜Preparación");
    // El dibujo es decorativo: el nombre accesible sigue siendo solo el del cultivo.
    seccion.querySelectorAll(".barras__emoji").forEach((e) => expect(e).toHaveAttribute("aria-hidden", "true"));
  });

  it("las barras de cultivo llevan su clase de color (lisas)", async () => {
    estadoSimulada().lotes.find((l) => l.id === "lo-3")!.ciclo = {
      id: "ci-9", estado: "abierto", nombre: "Maíz 2026/27", cultivo: { id: "cu-2", nombre: "Maíz" }, fecha_inicio: "2026-11-20", ha_limpias: "50.00",
    };
    abrir("dueno", "/inicio");
    const seccion = (await screen.findByRole("heading", { name: "Composición" })).closest("section")!;
    await within(seccion).findByText(/Maíz/);
    expect(seccion.querySelector(".barras__barra--soja")).not.toBeNull();
    expect(seccion.querySelector(".barras__barra--maiz")).not.toBeNull();
    expect(seccion.querySelector(".barras__barra--preparacion")).not.toBeNull();
    expect(seccion).toHaveTextContent("🌽Maíz");
  });
});
