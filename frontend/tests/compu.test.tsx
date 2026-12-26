// El panel en la compu (rediseño del 24/12/2026): las opciones arriba, en una barra, e Inicio en dos columnas.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { abrir, barra } from "./abrir";
import { enLaCompu, orden, sojaEnElLote2 } from "./datos";

beforeEach(enLaCompu);
afterEach(() => vi.unstubAllGlobals());

const marcada = () => barra().getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page").map((l) => l.textContent);

describe("la barra de arriba", () => {
  it("tiene todas las secciones y Cargar al final, adentro del encabezado, y es una sola", async () => {
    abrir("dueno", "/inicio");
    const nav = await screen.findByRole("navigation", { name: "Secciones" });
    expect([...nav.children].map((x) => x.textContent)).toEqual(["Inicio", "Lotes", "Historial", "Lluvias", "Calculadora", "Más", "Cargar"]);
    expect(nav.closest(".cabecera")).not.toBeNull();
  });

  it("cada pantalla marca una sola sección", async () => {
    for (const [ruta, seccion] of [
      ["/inicio", "Inicio"], ["/lotes/lo-1", "Lotes"], ["/labores/la-1", "Historial"], ["/lluvias", "Lluvias"], ["/aplicacion", "Lotes"], ["/productos", "Más"],
      ["/analisis", "Más"], ["/gastos", "Más"], ["/cuanto-me-deja/lo-1", "Calculadora"], ["/ordenes", "Más"], ["/campos", "Más"],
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
    await usuario.click(await screen.findByRole("link", { name: "Ver por fecha y zona" }));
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
    expect((await screen.findByRole("heading", { level: 1, name: "Lotes" })).closest("header")).toHaveTextContent("La Esperanza · 2026/27");
    expect(document.querySelector(".paisaje")).toBeNull();
  });

  it("quien no ve márgenes no tiene la calculadora en la barra (RB-18)", async () => {
    abrir("encargado", "/inicio");
    await screen.findByText("3 lotes en 2 campos · 250 ha limpias");
    expect(barra().queryByRole("link", { name: "Calculadora" })).not.toBeInTheDocument();
  });

  it("el dueño ve la gestión de la campaña: el total y lo que va por ha de cada cultivo", async () => {
    sojaEnElLote2();
    const { usuario } = abrir("dueno", "/inicio");
    const gestion = await screen.findByRole("region", { name: "Gestión de campaña" });
    expect(await within(gestion).findByText("US$ 6.300")).toBeInTheDocument();
    const soja = within(gestion).getByRole("link", { name: /^Soja/ });
    expect(soja).toHaveTextContent("Comparar los 2 lotes");
    expect(soja).toHaveTextContent("US$ 31,5/ha");
    await usuario.click(soja);
    expect(await screen.findByRole("heading", { level: 1, name: "Comparar lotes" })).toBeInTheDocument();
  });

  it("dice cuántos lotes y campos hay, y cuánto llovió", async () => {
    abrir("dueno", "/inicio");
    expect(await screen.findByText("3 lotes en 2 campos · 250 ha limpias")).toBeInTheDocument();
    const lluvia = screen.getByRole("region", { name: "Lluvia registrada" });
    expect(await within(lluvia).findByText("77,5 mm")).toBeInTheDocument();
    expect(lluvia).toHaveTextContent("La última, de 25 mm: ayer.");
  });

  it("el encargado sin costos no ve la gestión de campaña ni un importe, y también marca las órdenes (RB-18)", async () => {
    orden();
    const { usuario } = abrir("encargado", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    expect(await screen.findByText(/Se cargó la labor/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Gestión de campaña" })).not.toBeInTheDocument();
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });
});
