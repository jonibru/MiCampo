import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { App } from "../src/App";
import { autenticacionSimulada } from "../src/auth/autenticacion";
import { crearClienteConsultas } from "../src/api/consultas";
import { CUENTAS_PRUEBA } from "../src/api/simulada/estado";
import { ProveedorSesion } from "../src/sesion";

export type Como = "dueno" | "encargado" | "baja" | null;

const TOKENS: Record<Exclude<Como, null>, string> = { dueno: "sim-dueno", encargado: "sim-encargado", baja: "sim-baja" };

/** Abre el panel como lo vería esa persona (o sin sesión), en la ruta dada. */
export function abrir(como: Como, ruta = "/lluvias") {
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

/** Sale como lo hace la persona: Configurar → Mi cuenta → Salir (RF-43). */
export async function salir(usuario: Usuario) {
  await usuario.click(screen.getByRole("link", { name: "Configurar" }));
  await usuario.click(await screen.findByRole("button", { name: "Salir" }));
}

