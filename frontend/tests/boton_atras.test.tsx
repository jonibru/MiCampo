// El botón atrás con el historial de un navegador (abrirEnNavegador): la guardia de salida deja una entrada de más mientras
// hay algo escrito. Tiene que preguntar antes de perderlo, y al guardar no puede quedar un formulario viejo detrás.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { abrirEnNavegador } from "./abrir";

const titulo = () => screen.queryByRole("heading", { level: 1 })?.textContent;
/** El "atrás" del navegador llega un rato después: se le da tiempo antes de mirar cómo quedó. */
const asentar = () => new Promise((r) => setTimeout(r, 150));

describe("el botón atrás", () => {
  afterEach(() => vi.restoreAllMocks());

  /** Se entra como la persona, desde "+ Cargar": la falla del 23/12/2026 solo aparecía llegando con un enlace de la app. */
  async function cargarLluvia() {
    const { usuario } = abrirEnNavegador("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    await usuario.click(await within(screen.getByRole("dialog")).findByText("Lluvia"));
    await screen.findByText(/Total del mes:/);
    return usuario;
  }

  it("con una lluvia a medio cargar pregunta, y seguir conserva lo escrito", async () => {
    const usuario = await cargarLluvia();
    await usuario.type(screen.getByLabelText("Milímetros"), "12");
    window.history.back();
    const dialogo = await screen.findByRole("dialog", { name: "¿Descartar una lluvia sin guardar?" });
    await usuario.click(within(dialogo).getByRole("button", { name: "Seguir con una lluvia" }));
    expect(screen.getByLabelText("Milímetros")).toHaveValue("12");
  });

  it("después de guardar una, vuelve a preguntar por la que sigue", async () => {
    const usuario = await cargarLluvia();
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    await asentar();
    await usuario.type(screen.getByLabelText("Milímetros"), "7");
    window.history.back();
    expect(await screen.findByRole("dialog", { name: "¿Descartar una lluvia sin guardar?" })).toBeInTheDocument();
  });

  it("al guardar una orden queda la orden a la vista, y atrás va a donde se estaba", async () => {
    const { usuario } = abrirEnNavegador("dueno", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^Órdenes/ }));
    for (const orden of ["Orden 001", "Orden 002"]) {
      await usuario.click(await screen.findByRole("link", { name: "Nueva orden" }));
      await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
      if (orden === "Orden 001") {
        await usuario.type(screen.getByLabelText("Tanque en litros"), "3000");
        await usuario.type(screen.getByLabelText("Caldo en litros por ha"), "100");
      }
      await usuario.click(screen.getByRole("button", { name: "Cargar insumo" }));
      await usuario.type(screen.getByLabelText("Buscar producto"), "Glifosato");
      await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
      await usuario.type(screen.getByLabelText(/^Dosis por ha/), "2,5");
      await usuario.click(screen.getByRole("button", { name: "Confirmar insumo" }));
      await usuario.click(screen.getByRole("button", { name: "Guardar orden" }));
      await screen.findByRole("heading", { level: 1, name: orden });
      await asentar();
      expect(titulo()).toBe(orden);
      window.history.back();
      await waitFor(() => expect(titulo()).toBe("Órdenes"));
    }
  }, 20_000);
});
