// Casos borde de la navegación del rediseño (RF-43): Cargar datos, barra de abajo, Más y permisos (RB-18).
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useNavigate, type NavigateFunction } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "../src/App";
import { crearClienteConsultas } from "../src/api/consultas";
import { CUENTAS_PRUEBA } from "../src/api/simulada/estado";
import { autenticacionSimulada } from "../src/auth/autenticacion";
import { ProveedorSesion } from "../src/sesion";
import { abrirCarga, abrir, barra } from "./abrir";

/** El "Volver" del encabezado. */
const volver = () => document.querySelector<HTMLAnchorElement>(".pantalla__volver")!;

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
    await screen.findByRole("button", { name: "Sacar el filtro Labor" });
    await elegir(usuario, /^Labor/);
    expect(await screen.findByRole("form", { name: "Cargar labor" }, { timeout: 500 })).toBeInTheDocument();
  });

  it("al volver con Atrás a la lista de Labores, no abre el formulario", async () => {
    const { usuario, atras } = abrirConHistoria("dueno", "/labores");
    await screen.findByRole("button", { name: "Sacar el filtro Labor" });
    await elegir(usuario, /^Labor/);
    await screen.findByRole("form", { name: "Cargar labor" });
    await usuario.click(volver());
    expect(screen.queryByRole("form", { name: "Cargar labor" })).not.toBeInTheDocument();
    await usuario.click(barra().getByRole("link", { name: "Inicio" }));
    await screen.findByRole("heading", { name: "La Esperanza" });
    atras();
    await screen.findByRole("button", { name: "Sacar el filtro Labor" });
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
  it("unos milímetros sin guardar preguntan antes de ir a Labor; sin nada escrito no pregunta", async () => {
    const { usuario } = abrir("encargado", "/lluvias");
    await abrirCarga(usuario);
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
    await abrirCarga(usuario);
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
    await screen.findByRole("button", { name: "Sacar el filtro Labor" });
    expect(barra().getByRole("link", { name: "Historial" })).toHaveAttribute("aria-current", "page");
  });

  it("una sola sección marcada en cada pantalla", async () => {
    for (const ruta of ["/inicio", "/historial", "/mas", "/lotes", "/productos", "/labores", "/lluvias", "/campos", "/valores"]) {
      const { unmount } = abrir("dueno", ruta);
      await screen.findByRole("navigation", { name: "Secciones" });
      expect(barra().getAllByRole("link").filter((l) => l.getAttribute("aria-current") === "page")).toHaveLength(1);
      unmount();
    }
  });
});

describe("permisos (RB-18)", () => {
  it("el encargado ve en Más Stock (sin los totales), Compras y gasoil, Granos, Órdenes, Análisis sin Gastos, Valores y Campos, sin importes", async () => {
    abrir("encargado", "/mas");
    await screen.findByText("Pedro Gómez");
    const opciones = screen.getAllByRole("link").filter((l) => l.classList.contains("menu__opcion")).map((l) => l.getAttribute("href"));
    expect(opciones).toEqual(["/aplicacion", "/analisis", "/lluvias", "/ordenes", "/productos", "/granos", "/compras", "/campos", "/valores", "/puntos-lluvia"]);
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("Equipos queda para después (decisión del 17/12): /equipos no es una pantalla y lleva a Inicio", async () => {
    abrir("dueno", "/equipos");
    await waitFor(() => expect(barra().getByRole("link", { name: "Inicio" })).toHaveAttribute("aria-current", "page"));
    expect(screen.queryByRole("heading", { name: "Equipos" })).not.toBeInTheDocument();
  });

  it("el encargado sigue viendo Valores sin poder cambiarlos", async () => {
    const { usuario } = abrir("encargado", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^Valores de referencia/ }));
    await screen.findByRole("heading", { name: "Valores de referencia" });
    expect(await screen.findByText("Los cambia el dueño.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar cambios" })).not.toBeInTheDocument();
  });

  it("el encargado no ve botones de dueño en Campos al entrar desde Más", async () => {
    const { usuario } = abrir("encargado", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^Campos y lotes/ }));
    await screen.findByRole("heading", { name: "Campos y lotes" });
    expect(screen.queryByRole("button", { name: /Agregar|Nuevo/i })).not.toBeInTheDocument();
  });

  it("Inicio e Historial no muestran montos al encargado", async () => {
    for (const ruta of ["/inicio", "/historial"]) {
      const { unmount } = abrir("encargado", ruta);
      await screen.findByRole(ruta === "/inicio" ? "link" : "button", { name: ruta === "/inicio" ? /Pulverización con mosquito/ : /^Pulverización con mosquito/ });
      expect(screen.queryByText(/US\$|\$/)).not.toBeInTheDocument();
      unmount();
    }
  });
});
