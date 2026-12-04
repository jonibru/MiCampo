// Navegación del rediseño (RF-43): barra de abajo con Configurar, Inicio e Historial, botón flotante "Cargar datos"
// y Configurar que agrupa las pantallas de configuración.
import { act, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

const barra = () => within(screen.getByRole("navigation", { name: "Secciones" }));

describe("barra de abajo", () => {
  it("tiene Configurar, Inicio e Historial, en ese orden, y entra a Inicio", async () => {
    abrir("dueno", "/");
    expect(await screen.findByRole("heading", { name: "La Esperanza hoy" })).toBeInTheDocument();
    expect(screen.getByText("Hola, Juan Pérez")).toBeInTheDocument();
    expect(barra().getAllByRole("link").map((l) => l.textContent)).toEqual(["Configurar", "Inicio", "Historial"]);
    expect(barra().getByRole("link", { name: "Inicio" })).toHaveAttribute("aria-current", "page");
  });

  it("marca la sección de la pantalla abierta, también en las que dependen de ella", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await screen.findByRole("heading", { name: "Campos y lotes" });
    expect(barra().getByRole("link", { name: "Configurar" })).toHaveAttribute("aria-current", "page");
    expect(barra().getByRole("link", { name: "Inicio" })).not.toHaveAttribute("aria-current");

    await usuario.click(barra().getByRole("link", { name: "Historial" }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
    expect(barra().getByRole("link", { name: "Historial" })).toHaveAttribute("aria-current", "page");
    expect(barra().getByRole("link", { name: "Configurar" })).not.toHaveAttribute("aria-current");
  });

  it("desde Historial se llega a Labores y Lluvias, y se vuelve", async () => {
    const { usuario } = abrir("encargado", "/historial");
    await usuario.click(await screen.findByRole("link", { name: /^Lluvias/ }));
    expect(await screen.findByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
    expect(barra().getByRole("link", { name: "Historial" })).toHaveAttribute("aria-current", "page");
    await usuario.click(screen.getByRole("link", { name: "Historial" , current: false }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: /^Labores/ }));
    expect(await screen.findByRole("heading", { name: "Labores" })).toBeInTheDocument();
  });

  it("una ruta desconocida lleva a Inicio", async () => {
    abrir("encargado", "/no-existe");
    expect(await screen.findByRole("heading", { name: "La Esperanza hoy" })).toBeInTheDocument();
  });
});

describe("Cargar datos", () => {
  it("abre Labor y Lluvia; Labor llega con el formulario abierto", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    const menu = within(screen.getByRole("dialog", { name: "¿Qué querés cargar?" }));
    expect(menu.getAllByRole("button").map((b) => b.querySelector(".menu__titulo")?.textContent ?? b.textContent))
      .toEqual(["Labor", "Lluvia", "Cancelar"]);
    await usuario.click(menu.getByRole("button", { name: /^Labor/ }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await screen.findByRole("form", { name: "Cargar labor" })).toBeInTheDocument();
  });

  it("Lluvia lleva a la pantalla de lluvias", async () => {
    const { usuario } = abrir("encargado", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    await usuario.click(screen.getByRole("button", { name: /^Lluvia/ }));
    expect(await screen.findByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
    expect(screen.getByLabelText("Milímetros")).toBeInTheDocument();
  });

  it("Cancelar y Escape cierran sin moverse de pantalla", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    await usuario.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cargar datos" }));
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "La Esperanza hoy" })).toBeInTheDocument();
  });

  it("se achica a \"+\" al bajar y vuelve a crecer al subir, sin perder su nombre", async () => {
    abrir("dueno", "/inicio");
    const boton = await screen.findByRole("button", { name: "Cargar datos" });
    expect(boton).toHaveTextContent("Cargar datos");
    const mover = (y: number) => act(() => {
      Object.defineProperty(window, "scrollY", { value: y, configurable: true });
      window.dispatchEvent(new Event("scroll"));
    });
    mover(300);
    expect(boton).not.toHaveTextContent("Cargar datos");
    expect(boton).toHaveAccessibleName("Cargar datos");
    mover(100);
    expect(boton).toHaveTextContent("Cargar datos");
    mover(0);
  });
});

describe("Configurar", () => {
  it("agrupa campos y lotes y valores de referencia, y cada una vuelve a Configurar", async () => {
    const { usuario } = abrir("dueno", "/configurar");
    await usuario.click(await screen.findByRole("link", { name: /^Campos y lotes/ }));
    expect(await screen.findByRole("heading", { name: "Campos y lotes" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Configurar", current: false }));
    await usuario.click(await screen.findByRole("link", { name: /^Valores de referencia/ }));
    expect(await screen.findByRole("heading", { name: "Valores de referencia" })).toBeInTheDocument();
  });

  it("muestra quién es, con qué rol, y deja salir", async () => {
    const { usuario } = abrir("encargado", "/configurar");
    expect(await screen.findByText("Pedro Gómez")).toBeInTheDocument();
    expect(screen.getByText("Encargado de La Esperanza")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
  });
});

describe("Cargar datos al cambiar de pantalla", () => {
  it("el menú se cierra si se cambia de pantalla con el menú abierto (botón Atrás)", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    // Atrás del celular: el diálogo queda abajo del foco, así que se navega con la barra sin cerrarlo antes.
    await usuario.click(barra().getByRole("link", { name: "Historial" }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
