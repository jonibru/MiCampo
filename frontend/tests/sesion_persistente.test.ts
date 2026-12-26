// La sesión del panel queda abierta en cada celular hasta que esa persona sale o vence en Supabase (decisión del
// 3/12, RNF-19). Salir en un aparato no cierra los demás, y un token recién vencido se renueva antes de echar a nadie.
import { act, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { crearCliente } from "../src/api/cliente";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

const auth = vi.hoisted(() => ({
  signOut: vi.fn(async (_opciones?: { scope?: string }) => ({ error: null })),
  refreshSession: vi.fn(),
  getSession: vi.fn(),
}));
vi.mock("@supabase/supabase-js", async (original) => ({
  ...(await original<typeof import("@supabase/supabase-js")>()),
  createClient: () => ({ auth }),
}));

const { autenticacionSupabase } = await import("../src/auth/autenticacion");
const { AuthRetryableFetchError } = await import("@supabase/supabase-js");

beforeEach(() => {
  auth.signOut.mockClear();
  auth.refreshSession.mockReset();
});

describe("salir", () => {
  it("cierra solo la sesión de este aparato: la del celular sigue abierta", async () => {
    await autenticacionSupabase("https://x.supabase.co", "clave").salir();
    expect(auth.signOut).toHaveBeenCalledWith({ scope: "local" });
  });
});

describe("renovar", () => {
  const a = () => autenticacionSupabase("https://x.supabase.co", "clave");

  it("devuelve el token nuevo", async () => {
    auth.refreshSession.mockResolvedValue({ data: { session: { access_token: "nuevo" } }, error: null });
    expect(await a().renovar()).toBe("nuevo");
  });

  it("con la sesión vencida o revocada en Supabase, null", async () => {
    auth.refreshSession.mockResolvedValue({ data: { session: null }, error: new Error("refresh_token_not_found") });
    expect(await a().renovar()).toBeNull();
  });

  it("sin señal no da la sesión por perdida: falla como error de conexión", async () => {
    auth.refreshSession.mockResolvedValue({ data: { session: null }, error: new AuthRetryableFetchError("Failed to fetch", 0) });
    await expect(a().renovar()).rejects.toThrow();
  });
});

describe("pantalla de carga con el backend dormido", () => {
  it("si la cuenta tarda en llegar, a los 5 segundos dice que puede tardar hasta un minuto", async () => {
    servidor.use(http.get("*/api/yo", () => new Promise<Response>(() => {})));
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"], shouldAdvanceTime: true });
    abrir("dueno");
    await act(() => vi.advanceTimersByTimeAsync(4000));
    expect(screen.getByRole("status")).toHaveTextContent("Cargando…");
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByRole("status")).toHaveTextContent(
      "Conectando con el sistema… Si estuvo un rato sin uso, puede tardar hasta un minuto.",
    );
  });
});

describe("401 del backend", () => {
  const SIN_SESION = { error: "sin_sesion", mensaje: "Tu sesión venció. Volvé a entrar." };

  function cliente(renovar: () => Promise<string | null>) {
    const alPerderSesion = vi.fn();
    const c = crearCliente({ baseUrl: "http://api.test", obtenerToken: async () => "viejo", renovar, cambioDePersona: () => false, alPerderSesion, alPerderAcceso: vi.fn() });
    return { c, alPerderSesion };
  }

  it("un token que venció en el camino (backend despertándose) se renueva y el pedido se repite, sin echar a nadie", async () => {
    const vistos: (string | null)[] = [];
    servidor.use(
      http.get("http://api.test/api/yo", ({ request }) => {
        const t = request.headers.get("authorization");
        vistos.push(t);
        return t === "Bearer nuevo" ? HttpResponse.json({ ok: true }) : HttpResponse.json(SIN_SESION, { status: 401 });
      }),
    );
    const { c, alPerderSesion } = cliente(async () => "nuevo");
    expect(await c.pedir("GET", "/api/yo")).toEqual({ ok: true });
    expect(vistos).toEqual(["Bearer viejo", "Bearer nuevo"]);
    expect(alPerderSesion).not.toHaveBeenCalled();
  });

  it("una carga repetida tras renovar lleva la misma clave contra duplicados", async () => {
    const claves: (string | null)[] = [];
    servidor.use(
      http.post("http://api.test/api/lluvias", ({ request }) => {
        claves.push(request.headers.get("idempotency-key"));
        return request.headers.get("authorization") === "Bearer nuevo"
          ? HttpResponse.json({ id: "1" }, { status: 201 })
          : HttpResponse.json(SIN_SESION, { status: 401 });
      }),
    );
    const { c } = cliente(async () => "nuevo");
    await c.pedir("POST", "/api/lluvias", { mm: 10 }, undefined, { clave: "k-1" });
    expect(claves).toEqual(["k-1", "k-1"]);
  });

  it("si Supabase ya no renueva la sesión, vuelve a Entrar", async () => {
    servidor.use(http.get("http://api.test/api/yo", () => HttpResponse.json(SIN_SESION, { status: 401 })));
    const { c, alPerderSesion } = cliente(async () => null);
    await expect(c.pedir("GET", "/api/yo")).rejects.toMatchObject({ estado: 401, codigo: "sin_sesion" });
    expect(alPerderSesion).toHaveBeenCalledTimes(1);
  });

  it("si con el token renovado vuelve a dar 401, vuelve a Entrar y no reintenta más", async () => {
    let pedidos = 0;
    servidor.use(http.get("http://api.test/api/yo", () => (pedidos++, HttpResponse.json(SIN_SESION, { status: 401 }))));
    const { c, alPerderSesion } = cliente(async () => "nuevo");
    await expect(c.pedir("GET", "/api/yo")).rejects.toMatchObject({ estado: 401 });
    expect(pedidos).toBe(2);
    expect(alPerderSesion).toHaveBeenCalledTimes(1);
  });

  it("sin señal para renovar, avisa la falta de conexión y no cierra la sesión", async () => {
    servidor.use(http.get("http://api.test/api/yo", () => HttpResponse.json(SIN_SESION, { status: 401 })));
    const { c, alPerderSesion } = cliente(async () => {
      throw new Error("sin conexión");
    });
    await expect(c.pedir("GET", "/api/yo")).rejects.toMatchObject({ codigo: "sin_conexion" });
    expect(alPerderSesion).not.toHaveBeenCalled();
  });
});

describe("quién tiene la sesión en este momento", () => {
  const CLAVE = "sb-x-auth-token";
  const a = () => autenticacionSupabase("https://x.supabase.co", "clave");

  it("se lee de lo guardado, sin preguntarle a Supabase (puede quedar esperando la red)", () => {
    auth.getSession.mockClear();
    localStorage.setItem(CLAVE, JSON.stringify({ refresh_token: "r", user: { id: "u-1" } }));
    expect(a().usuarioAhora()).toBe("u-1");
    // Como lo deja otra pestaña al entrar con otra cuenta: se ve al instante.
    localStorage.setItem(CLAVE, JSON.stringify({ refresh_token: "r2", user: { id: "u-2" } }));
    expect(a().usuarioAhora()).toBe("u-2");
    localStorage.removeItem(CLAVE);
    expect(a().usuarioAhora()).toBeNull();
    expect(auth.getSession).not.toHaveBeenCalled();
  });
});
