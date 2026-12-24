// Navegación (RF-43): barra inferior o lateral con Inicio, Lotes, Historial y Más, y botón flotante "+ Cargar".
import { act, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

const barra = () => within(screen.getByRole("navigation", { name: "Secciones" }));
const marcadas = () => barra().getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page").map((l) => l.textContent);

describe("barra de secciones", () => {
  it("con teclado recorre una sola barra, conserva el foco y marca únicamente el destino", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    const nav = await screen.findByRole("navigation", { name: "Secciones" });
    const [inicio, lotes, historial, mas] = within(nav).getAllByRole("link");
    inicio.focus();
    await usuario.tab();
    expect(lotes).toHaveFocus();
    await usuario.keyboard("{Enter}");
    await screen.findByRole("heading", { name: "Lotes" });
    expect(lotes).toHaveFocus();
    expect(marcadas()).toEqual(["Lotes"]);
    await usuario.tab();
    expect(historial).toHaveFocus();
    await usuario.tab();
    expect(mas).toHaveFocus();
    await usuario.tab({ shift: true });
    expect(historial).toHaveFocus();
  });

  it("tiene Inicio, Lotes, Historial y Más, en ese orden, y entra a Inicio", async () => {
    abrir("dueno", "/");
    expect(await screen.findByRole("heading", { name: "La Esperanza HOY" })).toBeInTheDocument();
    expect(screen.queryByText(/^Hola/)).not.toBeInTheDocument();
    expect(barra().getAllByRole("link").map((l) => l.textContent)).toEqual(["Inicio", "Lotes", "Historial", "Más"]);
    expect(marcadas()).toEqual(["Inicio"]);
  });

  it("Lotes abre su pantalla y queda marcada", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("link", { name: "Lotes" }));
    expect(await screen.findByRole("heading", { name: "Lotes" })).toBeInTheDocument();
    expect(marcadas()).toEqual(["Lotes"]);
  });

  it("marca Más en las pantallas que cuelgan de ella", async () => {
    for (const [ruta, titulo] of [["/campos", "Campos y lotes"], ["/productos", "Productos"], ["/valores", "Valores de referencia"]]) {
      const { unmount } = abrir("dueno", ruta);
      await screen.findByRole("heading", { name: titulo });
      expect(marcadas()).toEqual(["Más"]);
      unmount();
    }
  });

  it("desde Lluvias se vuelve al Historial, que sigue marcado en la barra", async () => {
    const { usuario } = abrir("encargado", "/lluvias");
    expect(await screen.findByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
    expect(marcadas()).toEqual(["Historial"]);
    await usuario.click(screen.getByRole("link", { name: "Historial", current: false }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
  });

  it("las pantallas de carga no marcan ninguna sección: cargar no es consultar", async () => {
    for (const [ruta, nombre] of [["/labores/nueva", "Cargar labor"], ["/gasoil/nuevo", "Gasoil que trajeron"]]) {
      const { unmount } = abrir("dueno", ruta);
      await screen.findByRole(ruta === "/labores/nueva" ? "form" : "heading", { name: nombre });
      expect(marcadas()).toEqual([]);
      unmount();
    }
  });

  it("la dirección vieja /configurar lleva a Más", async () => {
    abrir("dueno", "/configurar");
    expect(await screen.findByRole("heading", { name: "Más" })).toBeInTheDocument();
    expect(marcadas()).toEqual(["Más"]);
  });

  it("una ruta desconocida lleva a Inicio", async () => {
    abrir("encargado", "/no-existe");
    expect(await screen.findByRole("heading", { name: "La Esperanza HOY" })).toBeInTheDocument();
  });
});

describe("Cargar", () => {
  it("dice \"Cargar\" arriba y al bajar queda como un +, sin perder su nombre", async () => {
    abrir("dueno", "/inicio");
    const boton = await screen.findByRole("button", { name: "Cargar datos" });
    expect(boton).toHaveTextContent("Cargar");
    expect(boton).not.toHaveClass("cargar--compacto");
    act(() => {
      Object.defineProperty(window, "scrollY", { value: 300, configurable: true });
      window.dispatchEvent(new Event("scroll"));
    });
    expect(boton).toHaveClass("cargar--compacto");
    expect(screen.getByRole("button", { name: "Cargar datos" })).toBeInTheDocument();
    act(() => {
      Object.defineProperty(window, "scrollY", { value: 0, configurable: true });
      window.dispatchEvent(new Event("scroll"));
    });
    expect(boton).not.toHaveClass("cargar--compacto");
  });

  it("en Historial y en Lluvias es siempre un +, para no tapar los botones de la derecha", async () => {
    for (const ruta of ["/historial", "/lluvias"]) {
      const { unmount } = abrir("dueno", ruta);
      expect(await screen.findByRole("button", { name: "Cargar datos" })).toHaveClass("cargar--compacto");
      unmount();
    }
  });

  it("no aparece mientras se carga algo, ni en Más y sus pantallas, ni en un detalle", async () => {
    for (const ruta of ["/labores/nueva", "/gasoil/nuevo", "/gasoil", "/mas", "/productos", "/valores", "/campos"]) {
      const { unmount } = abrir("dueno", ruta);
      await screen.findByRole("heading", { level: 1 });
      expect(screen.queryByRole("button", { name: "Cargar datos" }), ruta).not.toBeInTheDocument();
      unmount();
    }
    const { unmount } = abrir("dueno", "/labores/la-1");
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("button", { name: "Cargar datos" })).not.toBeInTheDocument();
    unmount();
  });

  it("sí aparece en Inicio, Historial y las listas", async () => {
    for (const ruta of ["/inicio", "/historial", "/labores", "/lotes"]) {
      const { unmount } = abrir("dueno", ruta);
      expect(await screen.findByRole("button", { name: "Cargar datos" }), ruta).toBeInTheDocument();
      unmount();
    }
  });

  it("ofrece Labor, Orden para el plaguero, Lluvia, Gasoil que trajeron, Compra y Silobolsa (sin desmonte por ahora, 21/12/2026); Labor llega con el formulario abierto", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    const menu = within(screen.getByRole("dialog", { name: "¿Qué querés cargar?" }));
    expect(menu.getAllByRole("button").map((b) => b.querySelector(".menu__titulo")?.textContent ?? b.textContent))
      .toEqual(["Labor", "Orden para el plaguero", "Lluvia", "Gasoil que trajeron", "Compra", "Silobolsa", "Cancelar"]);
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

  it("Orden, Gasoil, Compra y Silobolsa llevan a su formulario, y Volver regresa de donde se vino", async () => {
    const { usuario } = abrir("encargado", "/inicio");
    for (const [opcion, formulario] of [["Orden para el plaguero", "Orden para el plaguero"], ["Gasoil que trajeron", "Gasoil que trajeron"], ["Compra", "Cargar compra"], ["Silobolsa", "Cargar silobolsa"]]) {
      await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
      await usuario.click(screen.getByRole("button", { name: new RegExp(`^${opcion}`) }));
      const encabezado = (await screen.findByRole("heading", { name: formulario })).closest("header")!;
      expect(screen.getByRole("form", { name: formulario })).toBeInTheDocument();
      await usuario.click(within(encabezado).getByRole("link", { name: "Inicio" }));
      expect(await screen.findByRole("heading", { name: "La Esperanza HOY" })).toBeInTheDocument();
    }
  });

  it("Cancelar y Escape cierran sin moverse de pantalla", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    await usuario.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cargar datos" }));
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cargar datos" })).toHaveFocus();
    expect(screen.getByRole("heading", { name: "La Esperanza HOY" })).toBeInTheDocument();
  });
});

describe("Más", () => {
  it("agrupa productos y stock, valores de referencia, gastos y campos y lotes, y cada una vuelve a Más", async () => {
    const { usuario } = abrir("dueno", "/mas");
    expect(await screen.findByRole("heading", { name: "Más" })).toBeInTheDocument();
    const opciones = screen.getAllByRole("link").filter((l) => l.classList.contains("menu__opcion"));
    expect(opciones.map((l) => l.querySelector(".menu__titulo")?.textContent))
      .toEqual(["Productos y stock", "Compras", "Gasoil", "Silobolsas", "Órdenes", "Valores de referencia", "Gastos", "¿Cuánto me deja?", "Campos y lotes", "Zonas de lluvia"]);
    for (const [opcion, titulo] of [["Productos y stock", "Productos"], ["Compras", "Compras"], ["Gasoil", "Gasoil"], ["Silobolsas", "Silobolsas"], ["Órdenes", "Órdenes"], ["Valores de referencia", "Valores de referencia"], ["Gastos", "Gastos"], ["¿Cuánto me deja?", "¿Cuánto me deja?"], ["Campos y lotes", "Campos y lotes"], ["Zonas de lluvia", "Zonas de lluvia"]]) {
      await usuario.click(await screen.findByRole("link", { name: new RegExp(`^${opcion}`) }));
      expect(await screen.findByRole("heading", { name: titulo })).toBeInTheDocument();
      await usuario.click(screen.getByRole("link", { name: "Más", current: false }));
      expect(await screen.findByRole("heading", { name: "Más" })).toBeInTheDocument();
    }
  });

  it("muestra quién es y su establecimiento, sin el rol, y deja salir", async () => {
    const { usuario } = abrir("encargado", "/mas");
    expect(await screen.findByText("Pedro Gómez")).toBeInTheDocument();
    const cuenta = screen.getByRole("region", { name: "Mi cuenta" });
    expect(within(cuenta).getByText("La Esperanza")).toBeInTheDocument();
    expect(within(cuenta).queryByText(/Encargado|Dueño/)).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
  });
});

describe("Cargar al cambiar de pantalla", () => {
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
