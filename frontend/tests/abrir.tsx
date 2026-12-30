import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BrowserRouter, MemoryRouter } from "react-router-dom";
import { expect, vi } from "vitest";
import { App } from "../src/App";
import { autenticacionSimulada } from "../src/auth/autenticacion";
import { crearClienteConsultas } from "../src/api/consultas";
import { CUENTAS_PRUEBA } from "../src/api/simulada/estado";
import { ProveedorSesion } from "../src/sesion";

export type Como = "dueno" | "encargado" | "baja" | "varios" | null;

const TOKENS: Record<Exclude<Como, null>, string> = {
  dueno: "sim-dueno", encargado: "sim-encargado", baja: "sim-baja", varios: "sim-varios",
};

/** Abre el panel como lo vería esa persona (o sin sesión), en la ruta dada. */
/** `ruta` puede llevar estado del router: por ejemplo, el origen de "Volver" (`{ pathname, state: { de } }`). */
export function abrir(como: Como, ruta: string | { pathname: string; search?: string; state?: unknown } = "/lluvias") {
  const auth = autenticacionSimulada(CUENTAS_PRUEBA, como ? TOKENS[como] : null);
  const consultas = crearClienteConsultas();
  const usuario = userEvent.setup();
  const vista = render(
    <ProveedorSesion auth={auth} consultas={consultas}>
      <MemoryRouter initialEntries={[ruta]}>
        <App />
      </MemoryRouter>
    </ProveedorSesion>,
  );
  return { ...vista, auth, consultas, usuario };
}

/** Elige el lote en la orden para el plaguero. */
export async function elegirLote(usuario: ReturnType<typeof abrir>["usuario"], id: string) {
  await waitFor(() => expect(screen.getByLabelText("Lote").querySelector(`option[value="${id}"]`)).not.toBeNull(), { timeout: 5000 });
  await usuario.selectOptions(screen.getByLabelText("Lote"), id);
}

/** Suma un producto del establecimiento a la orden o a la cuenta; con `dosis`, en vez de la de la última vez. */
export async function ponerProducto(usuario: ReturnType<typeof abrir>["usuario"], id: string, dosis?: string) {
  const lista = await screen.findByLabelText(/^(Elegí un producto|Agregar otro producto)$/);
  await usuario.selectOptions(lista, id);
  if (dosis === undefined) return;
  const casillero = screen.getAllByLabelText(/^Dosis por ha de /).at(-1)!;
  await usuario.clear(casillero);
  await usuario.type(casillero, dosis);
}

/**
 * Como `abrir`, pero con el historial de la ventana, para probar el botón atrás. En un navegador, React vuelve a dibujar
 * entre un oyente y el siguiente del mismo "atrás", y el que se dio de baja en el medio no lo recibe. jsdom los llama a
 * todos de corrido y esconde ese caso (23/12/2026): acá el evento se reparte de a uno. Necesita `vi.restoreAllMocks()`.
 */
export function abrirEnNavegador(como: Exclude<Como, null>, ruta: string) {
  let oyentes: { f: EventListener; una: boolean }[] = [];
  const repartir = async (e: Event) => {
    for (const o of [...oyentes]) {
      if (!oyentes.includes(o)) continue;
      if (o.una) oyentes = oyentes.filter((x) => x !== o);
      o.f(e);
      await new Promise((r) => setTimeout(r, 20));
    }
  };
  // En los tests hay dos objetos para la misma ventana: el global, que usa el panel, y el del documento, que usa el router.
  for (const w of new Set([window, document.defaultView!])) {
    const agregar = w.addEventListener.bind(w) as Window["addEventListener"];
    const sacar = w.removeEventListener.bind(w) as Window["removeEventListener"];
    if (w === window) agregar("popstate", (e) => void repartir(e));
    vi.spyOn(w, "addEventListener").mockImplementation((tipo: string, f: unknown, opciones?: unknown) => {
      if (tipo === "popstate") oyentes.push({ f: f as EventListener, una: !!(opciones as AddEventListenerOptions | undefined)?.once });
      else agregar(tipo, f as EventListener, opciones as AddEventListenerOptions);
    });
    vi.spyOn(w, "removeEventListener").mockImplementation((tipo: string, f: unknown, opciones?: unknown) => {
      if (tipo === "popstate") oyentes = oyentes.filter((o) => o.f !== f);
      else sacar(tipo, f as EventListener, opciones as EventListenerOptions);
    });
  }
  window.history.pushState(null, "", ruta);
  const usuario = userEvent.setup();
  const vista = render(
    <ProveedorSesion auth={autenticacionSimulada(CUENTAS_PRUEBA, TOKENS[como])} consultas={crearClienteConsultas()}>
      <BrowserRouter><App /></BrowserRouter>
    </ProveedorSesion>,
  );
  return { ...vista, usuario };
}

type Usuario = ReturnType<typeof userEvent.setup>;

export async function abrirDiaDeLluvia(usuario: Usuario, fecha: string) {
  await usuario.click(await screen.findByRole("button", { name: `Ver detalle del ${fecha}` }));
  return within(screen.getByRole("dialog", { name: `Lluvias del ${fecha}` }));
}

/** La barra de secciones: abajo en el celular, arriba en la compu. */
export const barra = () => within(screen.getByRole("navigation", { name: "Secciones" }));

/** Sale como lo hace la persona: Más → Mi cuenta → Salir (RF-43). */
export async function salir(usuario: Usuario) {
  await usuario.click(barra().getByRole("link", { name: "Más" }));
  await usuario.click(await screen.findByRole("button", { name: "Salir" }));
}


/**
 * "Revisar y guardar" del formulario de labor. Siempre aparece la revisión: sin avisos se confirma con "Guardar
 * labor"; con avisos queda en la revisión para que el test vea los avisos y toque "Guardar igual" o "Corregir".
 * Si el backend rechaza algo, queda el error a la vista.
 */
export async function revisarYGuardar(usuario: Usuario) {
  await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
  await waitFor(() => {
    if (!screen.queryByRole("region", { name: "Revisá antes de guardar" }) && screen.queryAllByRole("alert").length === 0) {
      throw new Error("Todavía no volvió la revisión");
    }
  });
  const guardar = screen.queryByRole("button", { name: "Guardar labor" });
  if (guardar) await usuario.click(guardar);
}

/** La carga de Lluvias empieza plegada: la abre, si no lo está (30/12/2026). */
export async function abrirCarga(usuario: ReturnType<typeof userEvent.setup>) {
  const boton = await screen.findByRole("button", { name: "¿Querés cargar una lluvia?" });
  if (boton.getAttribute("aria-expanded") === "false") await usuario.click(boton);
}
