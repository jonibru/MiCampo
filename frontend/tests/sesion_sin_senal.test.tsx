// F1: el panel volvía a pedir el login en el celular. Al abrirlo después de más de una hora (Android congela la
// pestaña y el token de acceso dura 1 h), supabase-js renueva la sesión; si en ese momento no hay señal, getSession()
// devuelve "sin sesión" aunque la sesión sigue guardada, y el panel mostraba Entrar. Se usa la librería real de
// Supabase: solo se finge el servidor (decisión del 3/12: el login se pide una sola vez por aparato, RNF-19).
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { App } from "../src/App";
import { autenticacionSupabase } from "../src/auth/autenticacion";
import { crearClienteConsultas } from "../src/api/consultas";
import { ProveedorSesion } from "../src/sesion";
import { AHORA, servidor } from "./preparar";

const URL_SUPABASE = "https://x.supabase.co";
// Donde supabase-js guarda la sesión: sb-<primera parte del dominio>-auth-token.
const CLAVE_GUARDADA = "sb-x-auth-token";
const ID_USUARIO = "11111111-1111-4111-8111-111111111111";

/** Una sesión que venció hace una hora: el celular estuvo dormido. */
function guardarSesionVencida() {
  const vencio = Math.floor(AHORA.getTime() / 1000) - 3600;
  localStorage.setItem(
    CLAVE_GUARDADA,
    JSON.stringify({
      access_token: "token-vencido",
      refresh_token: "renovar-1",
      token_type: "bearer",
      expires_in: 3600,
      expires_at: vencio,
      user: { id: ID_USUARIO, aud: "authenticated", role: "authenticated", email: "dueno@micampo.test", app_metadata: {}, user_metadata: {}, created_at: "2026-12-01T00:00:00Z" },
    }),
  );
}

let haySenal = false;

beforeEach(() => {
  localStorage.clear();
  guardarSesionVencida();
  haySenal = false;
  servidor.use(
    http.post(`${URL_SUPABASE}/auth/v1/token`, () =>
      haySenal
        ? HttpResponse.json({
            access_token: "sim-dueno",
            refresh_token: "renovar-2",
            token_type: "bearer",
            expires_in: 3600,
            expires_at: Math.floor(AHORA.getTime() / 1000) + 3600,
            user: { id: ID_USUARIO, aud: "authenticated", role: "authenticated", email: "dueno@micampo.test", app_metadata: {}, user_metadata: {}, created_at: "2026-12-01T00:00:00Z" },
          })
        : // supabase-js reintenta sin señal hasta 30 s según el reloj: cada intento lo adelanta 10 s.
          (vi.setSystemTime(Date.now() + 10_000), HttpResponse.error()),
    ),
  );
});
afterEach(() => localStorage.clear());

describe("abrir el panel sin señal con el token vencido", () => {
  it("la sesión guardada sigue siendo de la persona: no se la da por perdida", async () => {
    const auth = autenticacionSupabase(URL_SUPABASE, "clave");
    expect(await auth.usuario()).toBe(ID_USUARIO);
  });

  it("no muestra Entrar: avisa la falta de conexión, y al volver la señal entra sin pedir la contraseña", { timeout: 15_000 }, async () => {
    const auth = autenticacionSupabase(URL_SUPABASE, "clave");
    const usuario = userEvent.setup();
    render(
      <ProveedorSesion auth={auth} consultas={crearClienteConsultas()}>
        <MemoryRouter initialEntries={["/inicio"]}>
          <App />
        </MemoryRouter>
      </ProveedorSesion>,
    );
    // Sin señal, la cuenta se pide tres veces (a 1 y 2 s) antes de avisar, como cualquier lectura.
    expect(await screen.findByText(/No hay conexión/, undefined, { timeout: 6000 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Entrar" })).not.toBeInTheDocument();
    // La sesión sigue guardada: no se borró.
    expect(localStorage.getItem(CLAVE_GUARDADA)).not.toBeNull();

    // Vuelve la señal. Tras una renovación fallida, supabase-js no reintenta con el mismo token durante 60 s.
    haySenal = true;
    vi.setSystemTime(Date.now() + 61_000);
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("link", { name: "Más" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Entrar" })).not.toBeInTheDocument();
  });
});

describe("abrir el panel con la sesión revocada o vencida en Supabase", () => {
  it("pide entrar de nuevo: eso sí es perder la sesión", async () => {
    servidor.use(
      http.post(`${URL_SUPABASE}/auth/v1/token`, () =>
        HttpResponse.json(
          { code: "refresh_token_not_found", error_code: "refresh_token_not_found", msg: "Invalid Refresh Token: Refresh Token Not Found" },
          { status: 400 },
        ),
      ),
    );
    const auth = autenticacionSupabase(URL_SUPABASE, "clave");
    expect(await auth.usuario()).toBeNull();
    render(
      <ProveedorSesion auth={auth} consultas={crearClienteConsultas()}>
        <MemoryRouter initialEntries={["/inicio"]}>
          <App />
        </MemoryRouter>
      </ProveedorSesion>,
    );
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
  });
});
