// El panel en la compu (rediseño del 24/12/2026): las opciones arriba, en una barra, e Inicio en dos columnas.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { abrir, barra } from "./abrir";
import { enLaCompu, orden } from "./datos";

beforeEach(enLaCompu);
afterEach(() => vi.unstubAllGlobals());

const marcada = () => barra().getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page").map((l) => l.textContent);

describe("la barra de arriba", () => {
  it("tiene todas las secciones y Cargar al final, adentro del encabezado, y es una sola", async () => {
    abrir("dueno", "/inicio");
    const nav = await screen.findByRole("navigation", { name: "Secciones" });
    expect([...nav.children].map((x) => x.textContent)).toEqual(["Inicio", "Lotes", "Historial", "Lluvias", "Cuentas de rendimiento", "Más", "Cargar"]);
    expect(nav.closest(".cabecera")).not.toBeNull();
  });

  it("cada pantalla marca una sola sección", async () => {
    for (const [ruta, seccion] of [
      ["/inicio", "Inicio"], ["/lotes/lo-1", "Lotes"], ["/labores/la-1", "Historial"], ["/lluvias", "Lluvias"], ["/aplicacion", "Lotes"], ["/productos", "Más"],
      ["/analisis", "Más"], ["/gastos", "Más"], ["/cuanto-me-deja/lo-1", "Cuentas de rendimiento"], ["/ordenes", "Más"], ["/campos", "Más"],
    ]) {
      const { unmount } = abrir("dueno", ruta);
      await screen.findByRole("heading", { level: 1 });
      expect(marcada(), ruta).toEqual([seccion]);
      unmount();
    }
  });

  it("Lluvias está en la barra: no lleva un volver a Más, salvo que se venga de otra pantalla", async () => {
    const { usuario } = abrir("dueno", "/lluvias");
    await screen.findByRole("heading", { level: 1, name: "Lluvias" });
    expect(document.querySelector(".pantalla__volver")).toBeNull();
    await usuario.click(barra().getByRole("link", { name: "Inicio" }));
    await usuario.click(await screen.findByRole("link", { name: /^Lluvias.*mm/ }));
    await screen.findByRole("heading", { level: 1, name: "Lluvias" });
    expect(document.querySelector(".pantalla__volver")).toHaveTextContent("Inicio");
  });

  it("Cargar abre el mismo menú que en el celular", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await screen.findByRole("heading", { level: 1 });
    await usuario.click(barra().getByRole("button", { name: "Cargar datos" }));
    expect(screen.getByRole("dialog", { name: "¿Qué querés cargar?" })).toBeInTheDocument();
  });
});

describe("Inicio", () => {
  it("el paisaje va solo en Inicio: las demás pantallas llevan la franja finita (26/12/2026)", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await screen.findByRole("heading", { level: 1, name: "La Esperanza" });
    expect(document.querySelector(".paisaje")).toBeInTheDocument();
    await usuario.click(barra().getByRole("link", { name: "Lotes" }));
    expect((await screen.findByRole("heading", { level: 1, name: "Lotes" })).closest("header")).toHaveTextContent(/^La EsperanzaLotes/);
    expect(document.querySelector(".paisaje")).toBeNull();
  });

  it("quien no ve márgenes no tiene la calculadora en la barra (RB-18)", async () => {
    abrir("encargado", "/inicio");
    await screen.findByRole("link", { name: "3 lotes · 2 campos" });
    expect(barra().queryByRole("link", { name: "Cuentas de rendimiento" })).not.toBeInTheDocument();
  });

  it("dice cuántos lotes y campos hay, cuánto llovió y cuánto se gastó", async () => {
    abrir("dueno", "/inicio");
    expect(await screen.findByRole("link", { name: "3 lotes · 2 campos" })).toBeInTheDocument();
    const lluvia = await screen.findByRole("link", { name: /^Lluvias.*mm/ });
    expect(await within(lluvia).findByText("77,5 mm")).toBeInTheDocument();
    expect(await within(await screen.findByRole("link", { name: /^Gastos/ })).findByText("US$ 2.700")).toBeInTheDocument();
  });

  it("el encargado sin costos no ve el gasto ni un importe, y también marca las órdenes (RB-18)", async () => {
    orden();
    const { usuario } = abrir("encargado", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    expect(await screen.findByText(/Se cargó la labor/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Gastos/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });
});
