// Órdenes con el historial de un navegador de verdad (BrowserRouter): con algo escrito, la guardia de salida deja una
// entrada de más, y al guardar no tiene que quedar una pantalla vacía ni un formulario viejo detrás (critique, F1).
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BrowserRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "../src/App";
import { crearClienteConsultas } from "../src/api/consultas";
import { CUENTAS_PRUEBA } from "../src/api/simulada/estado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { autenticacionSimulada } from "../src/auth/autenticacion";
import { ProveedorSesion } from "../src/sesion";
import { HOY } from "./preparar";

function abrirEnNavegador(ruta: string) {
  window.history.pushState(null, "", ruta);
  render(
    <ProveedorSesion auth={autenticacionSimulada(CUENTAS_PRUEBA, "sim-dueno")} consultas={crearClienteConsultas()}>
      <BrowserRouter><App /></BrowserRouter>
    </ProveedorSesion>,
  );
  return userEvent.setup();
}
/** El "atrás" del navegador llega un rato después: se le da tiempo antes de mirar cómo quedó. */
const asentar = () => new Promise((r) => setTimeout(r, 150));
const titulo = () => screen.queryByRole("heading", { level: 1 })?.textContent;

function ordenPendiente() {
  estadoSimulada().ordenes.push({
    id: "or-1", numero: 1, fecha: HOY, lote_id: "lo-2", ha: "80", equipo: "mosquito", tanque: "3000", caldo: "100",
    insumos: [{ producto_id: "pr-1", dosis_ha: "2.5" }],
    labor_id: null, origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
  });
}

describe("órdenes y el botón atrás", () => {
  it("al guardar una orden queda la orden a la vista, y atrás va a donde se estaba", async () => {
    const usuario = abrirEnNavegador("/ordenes");
    await usuario.click(await screen.findByRole("link", { name: "Nueva orden" }));
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.type(screen.getByLabelText("Tanque en litros"), "3000");
    await usuario.type(screen.getByLabelText("Caldo en litros por ha"), "100");
    await usuario.click(screen.getByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "Glifosato");
    await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
    await usuario.type(screen.getByRole("textbox", { name: /^Glifosato 66%/ }), "2,5");
    await usuario.click(screen.getByRole("button", { name: "Guardar orden" }));
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    await asentar();
    expect(titulo()).toBe("Orden 001");
    window.history.back();
    await waitFor(() => expect(titulo()).toBe("Órdenes"));
  });

  it("al marcarla como hecha con algo corregido queda la orden a la vista, y atrás no vuelve al formulario", async () => {
    ordenPendiente();
    const usuario = abrirEnNavegador("/ordenes");
    await usuario.click(await screen.findByRole("link", { name: /^Lote 2/ }));
    await usuario.click(await screen.findByRole("link", { name: "Marcar como hecha" }));
    await usuario.click(await screen.findByRole("button", { name: "Ayer" }));
    await usuario.click(screen.getByRole("button", { name: "Cargar la labor" }));
    await screen.findByText("Hecha");
    await asentar();
    expect(titulo()).toBe("Orden 001");
    expect(screen.getByText("Hecha")).toBeInTheDocument();
    window.history.back();
    await waitFor(() => expect(titulo()).toBe("Órdenes"));
  });

  it("si se entró directo a marcarla, también termina en la orden", async () => {
    ordenPendiente();
    const usuario = abrirEnNavegador("/ordenes/or-1/hecha");
    await usuario.click(await screen.findByRole("button", { name: "Ayer" }));
    await usuario.click(screen.getByRole("button", { name: "Cargar la labor" }));
    await screen.findByText("Hecha");
    await asentar();
    expect(titulo()).toBe("Orden 001");
    expect(window.location.pathname).toBe("/ordenes/or-1");
  });
});
