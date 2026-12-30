// No perder una carga a medio hacer (critique del 14/12/2026, F1): salir de una pantalla con algo escrito sin guardar
// pregunta primero, por enlace o con el botón atrás.
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { GuardiaSalida } from "../src/ui/GuardiaSalida";
import { ProveedorCargaEnCurso, useMarcarCarga } from "../src/ui/cargaEnCurso";
import { abrirCarga, abrir } from "./abrir";

const enNav = () => within(screen.getByRole("navigation"));

describe("salir con algo sin guardar", () => {
  it("lluvia a medio cargar: el enlace pregunta y 'Seguir' deja todo como estaba", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "12");
    await usuario.click(enNav().getByRole("link", { name: "Historial" }));
    const dialogo = await screen.findByRole("dialog", { name: "¿Descartar una lluvia sin guardar?" });
    expect(dialogo).toHaveTextContent("Tenés una lluvia a medio cargar. Si salís, se pierde lo escrito.");
    await usuario.click(within(dialogo).getByRole("button", { name: "Seguir con una lluvia" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
    expect(screen.getByLabelText("Milímetros")).toHaveValue("12");
  });

  it("'Descartar y salir' va a donde se pidió", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "12");
    await usuario.click(enNav().getByRole("link", { name: "Historial" }));
    await usuario.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Descartar y salir" }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("sin nada escrito sale directo, sin preguntar", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await usuario.click(enNav().getByRole("link", { name: "Historial" }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("después de guardar sale directo", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    await usuario.click(enNav().getByRole("link", { name: "Historial" }));
    expect(await screen.findByRole("heading", { name: "Historial" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("valores cambiados sin guardar también preguntan, incluso si se borró un valor", async () => {
    const { usuario } = abrir("dueno", "/valores");
    const campo = await screen.findByLabelText("Fertilización");
    await usuario.clear(campo);
    await usuario.click(enNav().getByRole("link", { name: "Inicio" }));
    expect(await screen.findByRole("dialog", { name: "¿Descartar los cambios de los valores sin guardar?" })).toBeInTheDocument();
  });

  it("el botón atrás también pregunta, y 'Seguir' conserva lo escrito", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "12");
    window.history.back();
    const dialogo = await screen.findByRole("dialog", { name: "¿Descartar una lluvia sin guardar?" });
    await usuario.click(within(dialogo).getByRole("button", { name: "Seguir con una lluvia" }));
    expect(screen.getByLabelText("Milímetros")).toHaveValue("12");
    // Se repone la protección: un segundo atrás vuelve a preguntar.
    window.history.back();
    await waitFor(() => expect(screen.getByRole("dialog")).toBeInTheDocument());
  });

  it("si la pantalla cambia con la pregunta abierta (atrás dos veces), la pregunta se cierra", async () => {
    // Banco chico: un formulario con algo escrito y un cambio de pantalla que no pasa por un enlace.
    function Formulario() {
      useMarcarCarga("lluvia", true);
      const navegar = useNavigate();
      return (
        <>
          <Link to="/otra">Ir por enlace</Link>
          <button type="button" onClick={() => navegar("/otra")}>Cambiar sin enlace</button>
        </>
      );
    }
    const usuario = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/form"]}>
        <ProveedorCargaEnCurso>
          <Routes>
            <Route path="/form" element={<Formulario />} />
            <Route path="/otra" element={<h1>Otra</h1>} />
          </Routes>
          <GuardiaSalida />
        </ProveedorCargaEnCurso>
      </MemoryRouter>,
    );
    await usuario.click(screen.getByRole("link", { name: "Ir por enlace" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cambiar sin enlace" }));
    expect(await screen.findByRole("heading", { name: "Otra" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
