// De quién y de qué ingreso es cada token (RB-18, RNF-16): no alcanza con mirar la sesión guardada antes o después de
// leerlo, ni con que sea la misma persona. Con la librería real de Supabase: solo se finge su servidor.
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { abrirCarga } from "./abrir";
import { App } from "../src/App";
import { crearClienteConsultas } from "../src/api/consultas";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { autenticacionSupabase } from "../src/auth/autenticacion";
import { ProveedorSesion } from "../src/sesion";
import { AHORA, servidor } from "./preparar";

const URL_SUPABASE = "https://x.supabase.co";
const CLAVE_GUARDADA = "sb-x-auth-token";
const SIN_SESION = { error: "sin_sesion", mensaje: "Tu sesión venció. Volvé a entrar." };
const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));
type Persona = "encargado" | "dueno";

const base64url = (x: unknown) => btoa(JSON.stringify(x)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/** Una sesión como las de Supabase. `ingreso` cambia al volver a entrar; `vuelta`, al renovar el token. */
function sesion(persona: Persona, ingreso = 1, vuelta = 1) {
  const id = `u-${persona}`;
  const access_token = `${base64url({ alg: "HS256" })}.${base64url({ sub: id, session_id: `${persona}-${ingreso}`, vuelta })}.firma`;
  estadoSimulada().tokens[access_token] = id;
  return {
    access_token,
    refresh_token: `${persona}.${ingreso}.${vuelta}`,
    token_type: "bearer",
    expires_in: 3600,
    expires_at: Math.floor(AHORA.getTime() / 1000) + 3600,
    user: { id, aud: "authenticated", role: "authenticated", email: `${persona}@prueba.com`, app_metadata: {}, user_metadata: {}, created_at: "2026-12-01T00:00:00Z" },
  };
}

const guardarSesion = (s: ReturnType<typeof sesion>) => localStorage.setItem(CLAVE_GUARDADA, JSON.stringify(s));
const sesionGuardada = () => localStorage.getItem(CLAVE_GUARDADA);

beforeEach(() => {
  servidor.use(
    http.post(`${URL_SUPABASE}/auth/v1/token`, async ({ request }) => {
      // Entrar con la contraseña abre otro ingreso; renovar sigue en el mismo, con un token nuevo.
      if (new URL(request.url).searchParams.get("grant_type") === "password") return HttpResponse.json(sesion("encargado", 2));
      const [persona, ingreso, vuelta] = ((await request.json()) as { refresh_token: string }).refresh_token.split(".");
      return HttpResponse.json(sesion(persona as Persona, Number(ingreso), Number(vuelta) + 1));
    }),
    http.post(`${URL_SUPABASE}/auth/v1/logout`, () => new HttpResponse(null, { status: 204 })),
  );
});

async function abrirConEncargado() {
  guardarSesion(sesion("encargado"));
  const auth = autenticacionSupabase(URL_SUPABASE, "clave");
  // Para los casos en que el aviso de Supabase todavía no llegó al panel.
  const avisos = { demorados: false };
  const escuchar = auth.escuchar.bind(auth);
  vi.spyOn(auth, "escuchar").mockImplementation((alCambiar) => escuchar((u) => !avisos.demorados && alCambiar(u)));
  const usuario = userEvent.setup();
  render(
    <ProveedorSesion auth={auth} consultas={crearClienteConsultas()}>
      <MemoryRouter initialEntries={["/lluvias"]}>
        <App />
      </MemoryRouter>
    </ProveedorSesion>,
  );
  await screen.findByText(/Total del mes:/);
  await abrirCarga(usuario);
  await usuario.type(screen.getByLabelText("Milímetros"), "10");
  const guardar = () => usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
  return { auth, guardar, avisos };
}

/** Con qué token salió cada guardado de lluvia. `responder` decide según el número de intento (el primero es 1). */
function guardados(responder: (intento: number) => Response | undefined | Promise<Response | undefined> = () => undefined) {
  const tokens: string[] = [];
  servidor.use(http.post("*/api/lluvias", async ({ request }) => {
    tokens.push(request.headers.get("Authorization")!.replace("Bearer ", ""));
    return responder(tokens.length);
  }));
  return tokens;
}

function freno() {
  let soltar!: () => void;
  const suelta = new Promise<void>((r) => (soltar = r));
  return { soltar, suelta };
}

const rechazo = () => HttpResponse.json(SIN_SESION, { status: 401 });
const autores = () => estadoSimulada().lluvias.map((l) => l.creado_por);

describe("otra pestaña entra como dueño y sale entre las dos lecturas", () => {
  it("al leer el token para enviar: la carga del encargado no sale con el del dueño", async () => {
    const tokens = guardados();
    const panel = await abrirConEncargado();
    const antes = autores();
    const leer = panel.auth.token.bind(panel.auth);
    // Se arma después de revisar, para que la lectura que se cruza sea la del guardado.
    servidor.use(http.post("*/api/lluvias/revisar", () => {
      vi.spyOn(panel.auth, "token").mockImplementationOnce(async () => {
        guardarSesion(sesion("dueno"));
        const leido = await leer();
        localStorage.removeItem(CLAVE_GUARDADA);
        return leido;
      });
      return undefined;
    }));
    await panel.guardar();
    await esperar(300);
    expect(tokens).toEqual([]);
    expect(autores()).toEqual(antes);
  });

  it("al renovar tras un 401: no se repite con el token del dueño", async () => {
    const tokens = guardados((intento) => (intento === 1 ? rechazo() : undefined));
    const panel = await abrirConEncargado();
    const antes = autores();
    const renovar = panel.auth.renovar.bind(panel.auth);
    vi.spyOn(panel.auth, "renovar").mockImplementationOnce(async () => {
      panel.avisos.demorados = true;
      guardarSesion(sesion("dueno"));
      const renovado = await renovar();
      localStorage.removeItem(CLAVE_GUARDADA);
      return renovado;
    });
    await panel.guardar();
    await esperar(300);
    expect(tokens).toHaveLength(1);
    expect(autores()).toEqual(antes);
  });
});

describe("salir y volver a entrar con la misma cuenta", () => {
  /** El guardado queda en camino, pasa `cambio` y recién ahí vuelve el 401 (y todo lo que se repita, igual). */
  async function conPedidoViejo(cambio: (panel: Awaited<ReturnType<typeof abrirConEncargado>>) => Promise<void> | void) {
    const { soltar, suelta } = freno();
    const tokens = guardados(async (intento) => {
      if (intento === 1) await suelta;
      return rechazo();
    });
    const panel = await abrirConEncargado();
    const salir = vi.spyOn(panel.auth, "salir");
    await panel.guardar();
    await waitFor(() => expect(tokens).toHaveLength(1));
    await cambio(panel);
    salir.mockClear();
    soltar();
    await esperar(300);
    return { tokens, salir };
  }

  it("el 401 viejo no cierra la sesión nueva ni repite la carga", async () => {
    const { tokens, salir } = await conPedidoViejo(async ({ auth }) => {
      await act(() => auth.salir());
      await screen.findByRole("button", { name: "Entrar" });
      await act(() => auth.entrar("encargado@prueba.com", "una-clave-larga"));
      await screen.findByRole("heading", { name: "Lluvias" });
    });
    expect(salir).not.toHaveBeenCalled();
    expect(sesionGuardada()).not.toBeNull();
    expect(screen.getByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
    expect(tokens).toHaveLength(1);
  });

  it("lo mismo si fue en otra pestaña y su aviso todavía no llegó", async () => {
    const { tokens, salir } = await conPedidoViejo(() => guardarSesion(sesion("encargado", 2)));
    expect(salir).not.toHaveBeenCalled();
    expect(sesionGuardada()).toContain("encargado.2.1");
    expect(tokens).toHaveLength(1);
  });

  it("tampoco si se vuelve a entrar con la repetición ya en camino", async () => {
    const { soltar, suelta } = freno();
    const tokens = guardados(async (intento) => {
      if (intento === 2) await suelta;
      return rechazo();
    });
    const panel = await abrirConEncargado();
    const salir = vi.spyOn(panel.auth, "salir");
    await panel.guardar();
    await waitFor(() => expect(tokens).toHaveLength(2));
    guardarSesion(sesion("encargado", 2));
    soltar();
    await esperar(300);
    expect(salir).not.toHaveBeenCalled();
    expect(sesionGuardada()).toContain("encargado.2.1");
  });
});

describe("si el navegador no deja guardar la sesión", () => {
  it("alcanza con lo que vio la pestaña: el 401 viejo no cierra la sesión nueva", async () => {
    const { soltar, suelta } = freno();
    // La repetición es la que queda en camino: no le falta ningún paso que vuelva a pedir una credencial.
    const tokens = guardados(async (intento) => {
      if (intento === 2) await suelta;
      return rechazo();
    });
    const panel = await abrirConEncargado();
    vi.spyOn(panel.auth, "sesionAhora").mockReturnValue(null);
    const salir = vi.spyOn(panel.auth, "salir");
    await panel.guardar();
    await waitFor(() => expect(tokens).toHaveLength(2));
    await act(() => panel.auth.salir());
    await screen.findByRole("button", { name: "Entrar" });
    await act(() => panel.auth.entrar("encargado@prueba.com", "una-clave-larga"));
    await screen.findByRole("heading", { name: "Lluvias" });
    salir.mockClear();
    soltar();
    await esperar(300);
    expect(salir).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
  });
});

describe("renovar el token no es volver a entrar", () => {
  it("con un token nuevo del mismo ingreso, la carga se repite y queda a su nombre", async () => {
    const tokens = guardados((intento) => (intento === 1 ? rechazo() : undefined));
    const panel = await abrirConEncargado();
    await panel.guardar();
    expect(await screen.findByText("Listo: 10 mm el jue 3/12.")).toBeInTheDocument();
    expect(tokens).toHaveLength(2);
    expect(tokens[1]).not.toBe(tokens[0]);
    expect(autores()).toHaveLength(4);
    expect(autores().at(-1)).toBe("u-encargado");
  });

  it("y si el nuevo también se rechaza, esa sesión sí se cierra", async () => {
    guardados(rechazo);
    const panel = await abrirConEncargado();
    await panel.guardar();
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
    expect(sesionGuardada()).toBeNull();
  });
});
