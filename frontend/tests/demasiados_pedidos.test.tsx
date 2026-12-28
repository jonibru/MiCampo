// Si la cuenta pasa el tope de pedidos por minuto (429), la app sigue mostrando lo que ya tiene y reintenta sola las
// lecturas. Las cargas nunca se reintentan solas (RNF-01).
import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { crearCliente, ErrorApi } from "../src/api/cliente";
import { crearClienteConsultas, demoraDeReintento, falloSinDatos } from "../src/api/consultas";
import { abrir } from "./abrir";
import { AHORA, servidor } from "./preparar";

const demasiados = (espera = "1") =>
  HttpResponse.json({ error: "demasiados_pedidos", mensaje: "Demasiados pedidos. Esperá un momento.", campo: null }, { status: 429, headers: { "Retry-After": espera } });

beforeEach(() => void vi.spyOn(Math, "random").mockReturnValue(0));
afterEach(() => vi.restoreAllMocks());

describe("demasiados pedidos", () => {
  it("una lectura frenada se reintenta sola y no muestra el error", { timeout: 10_000 }, async () => {
    let veces = 0;
    servidor.use(http.get("*/api/lluvias", () => (++veces === 1 ? demasiados() : undefined)));
    abrir("dueno");
    expect(await screen.findByText("Total del mes: 25 mm", {}, { timeout: 6000 })).toBeInTheDocument();
    expect(veces).toBeGreaterThan(1);
    expect(screen.queryByText(/Demasiados pedidos/)).not.toBeInTheDocument();
  });

  it("si los reintentos no alcanzan, siguen los datos guardados y se avisa de cuándo son", { timeout: 20_000 }, async () => {
    const vista = abrir("dueno");
    expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
    await waitFor(() => expect(localStorage.getItem("micampo:datos:sim-dueno")).toContain("lluvias"));
    vista.unmount();
    vi.setSystemTime(new Date(AHORA.getTime() + 60 * 60_000));
    servidor.use(http.get("*/api/lluvias", () => demasiados()));
    abrir("dueno");
    expect(await screen.findByText("No se pudo actualizar. Datos de hoy 15:00.", {}, { timeout: 12_000 })).toBeInTheDocument();
    expect(screen.getByText("Total del mes: 25 mm")).toBeInTheDocument();
    expect(screen.queryByText(/Demasiados pedidos/)).not.toBeInTheDocument();
  });

  it("espera lo que pide el backend, con un tope de un minuto", async () => {
    servidor.use(http.get("*/api/yo", () => demasiados("7")));
    const api = crearCliente({ obtenerToken: async () => null, renovar: async () => null, originar: () => () => true, alPerderSesion: () => {}, alPerderAcceso: () => {} });
    const error = await api.pedir("GET", "/api/yo").catch((e: unknown) => e);
    expect(error).toMatchObject({ estado: 429, codigo: "demasiados_pedidos", esperar: 7000 });
    expect(demoraDeReintento(0, error)).toBe(7000);
    expect(demoraDeReintento(0, new ErrorApi(429, "demasiados_pedidos", "x", undefined, undefined, 600_000))).toBe(60_000);
    expect(demoraDeReintento(1, new ErrorApi(0, "sin_conexion", "x"))).toBe(2000);
  });

  it("sin nada guardado el error se muestra, y las cargas no se reintentan solas", () => {
    const error = new ErrorApi(429, "demasiados_pedidos", "x");
    expect(falloSinDatos({ isError: true, error, data: undefined })).toBe(true);
    expect(falloSinDatos({ isError: true, error, data: {} })).toBe(false);
    expect(crearClienteConsultas().getDefaultOptions().mutations?.retry).toBe(false);
  });
});
