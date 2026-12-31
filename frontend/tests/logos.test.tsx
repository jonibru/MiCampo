// Logos (17/12/2026): "MiC" es el ícono cuadrado (pestaña del navegador, app instalada, iPhone) y "Mi Campo" el logo
// del panel: en Entrar, en la espera inicial y en la cabecera del panel en pantallas anchas.
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, render, screen, within } from "@testing-library/react";
import { delay, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { Chimango } from "../src/ui/Chimango";
import { Cargando } from "../src/ui/comunes";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

const raiz = resolve(__dirname, "..");
const publico = (archivo: string) => resolve(raiz, "public", archivo.replace(/^\//, ""));

describe("logo Mi Campo", () => {
  it("en la bienvenida, como título de la pantalla", async () => {
    abrir(null, "/");
    const titulo = await screen.findByRole("heading", { level: 1 });
    expect(within(titulo).getByRole("img", { name: "Mi Campo" })).toBeInTheDocument();
  });

  it("acompaña la espera de sesión y de cuenta, incluso si se demora", async () => {
    servidor.use(http.get("*/api/yo", async () => { await delay(6000); }));
    vi.useFakeTimers();
    abrir("dueno", "/inicio");
    const comprobarEspera = () => {
      expect(screen.getByRole("img", { name: "Mi Campo" })).toBeInTheDocument();
      expect(within(screen.getByRole("main")).getByRole("status")).toHaveTextContent("Cargando…");
      expect(screen.queryByRole("navigation")).toBeNull();
    };
    comprobarEspera();
    await act(() => vi.advanceTimersByTimeAsync(0));
    await act(() => vi.advanceTimersByTimeAsync(4999));
    comprobarEspera();
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(screen.getByRole("status")).toHaveTextContent("Conectando con el sistema…");
    expect(screen.getByRole("img", { name: "Mi Campo" })).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(1100));
    expect(screen.getByRole("navigation", { name: "Secciones" })).toBeInTheDocument();
  });

  it("dos esperas de sección no agregan banners, y el chimango queda para la apertura", () => {
    const { container } = render(<><Cargando /><Cargando /></>);
    expect(screen.getAllByRole("status")).toHaveLength(2);
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByRole("main")).toBeNull();
    expect(container.querySelector("svg")).toBeNull();
  });

  it("dos chimangos a la vez no comparten el recorte de la tolva", () => {
    const { container } = render(<><Chimango /><Chimango /></>);
    expect(new Set(Array.from(container.querySelectorAll("clipPath"), (p) => p.id)).size).toBe(2);
  });

  it("en la barra de arriba del panel", async () => {
    abrir("dueno", "/inicio");
    await screen.findByRole("navigation", { name: "Secciones" });
    const logo = screen.getByRole("img", { name: "Mi Campo" });
    expect(logo.closest(".cabecera")).not.toBeNull();
  });
});

describe("ícono MiC", () => {
  it("la pestaña y el iPhone usan íconos que existen", () => {
    const html = readFileSync(resolve(raiz, "index.html"), "utf8");
    const enlaces = [...html.matchAll(/<link rel="(icon|apple-touch-icon)" href="([^"]+)"/g)].map((m) => m[2]);
    expect(enlaces).toEqual(["/favicon-48.png", "/apple-touch-icon.png"]);
    for (const e of enlaces) expect(existsSync(publico(e)), e).toBe(true);
  });

  it("la app instalada tiene sus íconos, uno con margen para recortarlo en círculo, y no queda el ícono viejo", () => {
    const config = readFileSync(resolve(raiz, "vite.config.ts"), "utf8");
    const iconos = [...config.matchAll(/src: "([^"]+\.png)"/g)].map((m) => m[1]);
    expect(iconos).toEqual(["icono-192.png", "icono-512.png", "icono-maskable-512.png"]);
    for (const i of iconos) expect(existsSync(publico(i)), i).toBe(true);
    expect(config).toMatch(/purpose: "maskable"/);
    expect(existsSync(publico("icono.svg"))).toBe(false);
  });
});
