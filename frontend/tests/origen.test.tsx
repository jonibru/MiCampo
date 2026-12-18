// "Volver" lleva a la pantalla de donde se vino (critique del 14/12/2026, F7).
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

// El enlace de volver está en el encabezado de la pantalla (no en la barra de abajo).
const volver = () => within(screen.getByRole("banner")).getByRole("link");

describe("volver", () => {
  it("desde Inicio, Lluvias vuelve a Inicio", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("link", { name: /^Lluvias/ }));
    await screen.findByRole("heading", { name: "Lluvias" });
    expect(volver()).toHaveTextContent("Inicio");
    await usuario.click(volver());
    expect(await screen.findByRole("link", { name: /^Labores/ })).toBeInTheDocument();
  });

  it("sin origen (entrando directo) vuelve a la sección por defecto", async () => {
    abrir("dueno", "/lluvias");
    await screen.findByRole("heading", { name: "Lluvias" });
    expect(volver()).toHaveTextContent("Historial");
  });

  it("Inicio → labores del Historial → detalle → volver a las labores, y de ahí todavía a Inicio", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("link", { name: /^Labores/ }));
    await usuario.click(await screen.findByRole("button", { name: /^Pulverización con mosquito/ }));
    await usuario.click(screen.getByRole("link", { name: "Ver la labor" }));
    await screen.findByRole("button", { name: "Anular labor" });
    expect(volver()).toHaveTextContent("Historial");
    await usuario.click(volver());
    expect(await screen.findByRole("button", { name: "Sacar el filtro Labor" })).toBeInTheDocument();
    expect(volver()).toHaveTextContent("Inicio");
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
