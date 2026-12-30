// "Volver" lleva a la pantalla de donde se vino (critique del 14/12/2026, F7).
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

// El enlace de volver está en el encabezado de la pantalla (no en la barra de abajo).
const volver = () => document.querySelector<HTMLAnchorElement>(".pantalla__volver")!;

describe("volver", () => {
  it("desde Inicio, Lluvias vuelve a Inicio", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("link", { name: /^Lluvias/ }));
    await screen.findByRole("heading", { name: "Lluvias" });
    expect(volver()).toHaveTextContent("Inicio");
    await usuario.click(volver());
    expect(await screen.findByRole("region", { name: "Últimos trabajos" })).toBeInTheDocument();
  });

  it("desde Inicio, Lotes vuelve a Inicio; desde la barra no hay a dónde volver", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("link", { name: /lotes · \d+ campos?/ }));
    await screen.findByRole("heading", { name: "Lotes" });
    expect(volver()).toHaveTextContent("Inicio");
    await usuario.click(volver());
    await screen.findByRole("region", { name: "Últimos trabajos" });
    await usuario.click(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Lotes" }));
    await screen.findByRole("heading", { name: "Lotes" });
    expect(volver()).toBeNull();
  });

  it("en el celular el botón es solo la flecha: a dónde vuelve queda para el lector de pantalla", async () => {
    abrir("dueno", "/gastos");
    await screen.findByRole("heading", { name: "Gastos" });
    expect(within(screen.getByRole("banner")).getByRole("link", { name: "Más" })).toHaveAttribute("title", "Volver");
    expect(volver().querySelector("span")).toHaveClass("solo-lector");
  });

  it("sin origen (entrando directo) vuelve a la sección por defecto", async () => {
    abrir("dueno", "/lluvias");
    await screen.findByRole("heading", { name: "Lluvias" });
    expect(volver()).toHaveTextContent("Más");
  });

  it("Inicio → un trabajo → detalle → volver a Inicio; y el enlace Historial lleva ahí", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    const trabajos = () => within(screen.getByRole("region", { name: "Últimos trabajos" }));
    await screen.findByRole("region", { name: "Últimos trabajos" });
    await usuario.click(await trabajos().findByRole("link", { name: /Pulverización con mosquito/ }));
    await screen.findByRole("button", { name: "Anular labor" });
    expect(volver()).toHaveTextContent("Inicio");
    await usuario.click(volver());
    await screen.findByRole("region", { name: "Últimos trabajos" });
    await usuario.click(trabajos().getByRole("link", { name: "Historial" }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
  });

  it("desde el Historial, la labor vuelve al Historial", async () => {
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: /^Pulverización con mosquito/ }));
    await usuario.click(screen.getByRole("link", { name: /^Ver la labor/ }));
    await screen.findByRole("button", { name: "Anular labor" });
    expect(volver()).toHaveTextContent("Historial");
  });

  it("cargar una labor desde Historial vuelve a Historial", async () => {
    const { usuario } = abrir("dueno", "/historial");
    await screen.findByRole("heading", { name: "Historial" });
    await usuario.click(screen.getByRole("button", { name: "Cargar datos" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: /labor/i }));
    await screen.findByRole("heading", { name: "Cargar labor" });
    expect(volver()).toHaveTextContent("Historial");
  });
});
