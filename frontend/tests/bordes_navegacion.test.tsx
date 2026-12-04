// Casos borde de la navegación del rediseño (RF-43): Cargar datos, barra de abajo, Configurar y permisos (RB-18).
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useNavigate, type NavigateFunction } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "../src/App";
import { crearClienteConsultas } from "../src/api/consultas";
import { CUENTAS_PRUEBA } from "../src/api/simulada/estado";
import { autenticacionSimulada } from "../src/auth/autenticacion";
import { ProveedorSesion } from "../src/sesion";
import { abrir } from "./abrir";

const barra = () => within(screen.getByRole("navigation", { name: "Secciones" }));

/** Como `abrir`, pero deja a mano el navegar del router para simular el botón Atrás del celular. */
function abrirConHistoria(como: "dueno" | "encargado", ruta: string) {
  const nav: { ir?: NavigateFunction } = {};
  function Espia() {
    nav.ir = useNavigate();
    return null;
  }
  const usuario = userEvent.setup();
  render(
    <ProveedorSesion auth={autenticacionSimulada(CUENTAS_PRUEBA, `sim-${como}`)} consultas={crearClienteConsultas()}>
      <MemoryRouter initialEntries={[ruta]}>
        <Espia />
        <App />
      </MemoryRouter>
    </ProveedorSesion>,
  );
  return { usuario, atras: () => nav.ir!(-1) };
}

async function elegir(usuario: ReturnType<typeof userEvent.setup>, opcion: RegExp) {
  await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
  await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: opcion }));
}

describe("Cargar datos → Labor", () => {
  it("estando ya en Labores (con la lista), abre el formulario", async () => {
    // ERROR: misma ruta, Labores no se vuelve a montar y useState(desdeCargar) ignora el estado nuevo.
    const { usuario } = abrir("dueno", "/labores");
    await screen.findByRole("heading", { name: "Labores" });
    await elegir(usuario, /^Labor/);
    expect(await screen.findByRole("form", { name: "Cargar labor" }, { timeout: 500 })).toBeInTheDocument();
  });

  it("estando en Labores con el formulario abierto, no lo pierde", async () => {
    const { usuario } = abrir("dueno", "/labores");
    await usuario.click(await screen.findByRole("button", { name: "Cargar labor" }));
    await usuario.type(screen.getByLabelText("Hectáreas"), "12");
    await elegir(usuario, /^Labor/);
    expect(screen.getByLabelText("Hectáreas")).toHaveValue("12");
  });

  it("al volver con Atrás a Labores después de cancelar, no reabre el formulario", async () => {
    // ERROR: la entrada del historial conserva state {nueva:true}; al volver, Labores se monta de nuevo y lo reabre.
    const { usuario, atras } = abrirConHistoria("dueno", "/inicio");
    await elegir(usuario, /^Labor/);
    await usuario.click(await screen.findByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("form", { name: "Cargar labor" })).not.toBeInTheDocument();
    await usuario.click(barra().getByRole("link", { name: "Inicio" }));
    await screen.findByRole("heading", { name: "La Esperanza hoy" });
    atras();
    await screen.findByRole("heading", { name: "Labores" });
    expect(screen.queryByRole("form", { name: "Cargar labor" })).not.toBeInTheDocument();
  });

  it("doble toque en Labor abre un solo formulario y cierra el menú", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    await usuario.dblClick(within(screen.getByRole("dialog")).getByRole("button", { name: /^Labor/ }));
    expect(await screen.findAllByRole("form", { name: "Cargar labor" })).toHaveLength(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("pérdida de lo escrito", () => {
  it("una labor a medio cargar pregunta antes de descartarse al elegir Cargar datos → Lluvia", async () => {
    const { usuario } = abrir("dueno", "/labores");
    await usuario.click(await screen.findByRole("button", { name: "Cargar labor" }));
    await usuario.type(screen.getByLabelText("Hectáreas"), "12");
    await elegir(usuario, /^Lluvia/);
    const pregunta = screen.getByRole("dialog", { name: "¿Descartar una labor sin guardar?" });
    await usuario.click(within(pregunta).getByRole("button", { name: "Seguir con una labor" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Hectáreas")).toHaveValue("12");

    await elegir(usuario, /^Lluvia/);
    await usuario.click(screen.getByRole("button", { name: "Descartar y cargar una lluvia" }));
    expect(await screen.findByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
  });

  it("unos milímetros sin guardar preguntan antes de ir a Labor; sin nada escrito no pregunta", async () => {
    const { usuario } = abrir("encargado", "/lluvias");
    await usuario.type(await screen.findByLabelText("Milímetros"), "15");
    await elegir(usuario, /^Labor/);
    expect(screen.getByRole("dialog", { name: "¿Descartar una lluvia sin guardar?" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Seguir con una lluvia" }));
    await usuario.clear(screen.getByLabelText("Milímetros"));
    await elegir(usuario, /^Labor/);
    expect(await screen.findByRole("form", { name: "Cargar labor" })).toBeInTheDocument();
  });

  it("los milímetros escritos siguen si se elige Cargar datos → Lluvia estando en Lluvias", async () => {
    const { usuario } = abrir("encargado", "/lluvias");
    await usuario.type(await screen.findByLabelText("Milímetros"), "15");
    await elegir(usuario, /^Lluvia/);
    expect(screen.getByLabelText("Milímetros")).toHaveValue("15");
  });
});

describe("foco del diálogo Cargar datos", () => {
  it("entra al diálogo, no se escapa con Tab y vuelve al botón al cancelar", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    const boton = await screen.findByRole("button", { name: "Cargar datos" });
    await usuario.click(boton);
    const dialogo = screen.getByRole("dialog", { name: "¿Qué querés cargar?" });
    expect(dialogo).toContainElement(document.activeElement as HTMLElement);
    for (let i = 0; i < 5; i++) {
      await usuario.tab();
      expect(dialogo).toContainElement(document.activeElement as HTMLElement);
    }
    await usuario.keyboard("{Escape}");
    expect(boton).toHaveFocus();
  });
});

describe("barra de abajo: aria-current", () => {
  it("marca Historial también con barra final (/labores/)", async () => {
    // ERROR menor: la ruta coincide (React Router tolera la barra final) pero la comparación es exacta con pathname.
    abrir("dueno", "/labores/");
    await screen.findByRole("heading", { name: "Labores" });
    expect(barra().getByRole("link", { name: "Historial" })).toHaveAttribute("aria-current", "page");
  });

  it("una sola sección marcada en cada pantalla", async () => {
    for (const ruta of ["/inicio", "/historial", "/configurar", "/labores", "/lluvias", "/campos", "/valores"]) {
      const { unmount } = abrir("dueno", ruta);
      await screen.findByRole("navigation", { name: "Secciones" });
      expect(barra().getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page")).toHaveLength(1);
      unmount();
    }
  });
});

describe("permisos (RB-18)", () => {
  it("el encargado ve en Configurar solo lo que ya veía (Campos y Valores), sin gestión nueva", async () => {
    abrir("encargado", "/configurar");
    await screen.findByText("Pedro Gómez");
    const opciones = screen.getAllByRole("link").filter((l) => l.classList.contains("menu__opcion")).map((l) => l.getAttribute("href"));
    expect(opciones).toEqual(["/campos", "/valores"]);
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("el encargado sigue viendo Valores sin poder cambiarlos", async () => {
    const { usuario } = abrir("encargado", "/configurar");
    await usuario.click(await screen.findByRole("link", { name: /^Valores de referencia/ }));
    await screen.findByRole("heading", { name: "Valores de referencia" });
    expect(await screen.findByText("Los cambia el dueño.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar cambios" })).not.toBeInTheDocument();
  });

  it("el encargado no ve botones de dueño en Campos al entrar desde Configurar", async () => {
    const { usuario } = abrir("encargado", "/configurar");
    await usuario.click(await screen.findByRole("link", { name: /^Campos y lotes/ }));
    await screen.findByRole("heading", { name: "Campos y lotes" });
    expect(screen.queryByRole("button", { name: /Agregar|Nuevo/i })).not.toBeInTheDocument();
  });

  it("Inicio e Historial no muestran montos al encargado", async () => {
    for (const ruta of ["/inicio", "/historial"]) {
      const { unmount } = abrir("encargado", ruta);
      await screen.findByRole("link", { name: /^Labores/ });
      expect(screen.queryByText(/US\$|\$/)).not.toBeInTheDocument();
      unmount();
    }
  });
});
