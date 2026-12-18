import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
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

type Usuario = ReturnType<typeof userEvent.setup>;

/** Sale como lo hace la persona: Más → Mi cuenta → Salir (RF-43). */
export async function salir(usuario: Usuario) {
  await usuario.click(screen.getByRole("link", { name: "Más" }));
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
