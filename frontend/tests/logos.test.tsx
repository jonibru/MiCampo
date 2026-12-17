// Logos (17/12/2026): "MiC" es el ícono cuadrado (pestaña del navegador, app instalada, iPhone) y "Mi Campo" el logo
// del panel: en Entrar y en la barra de arriba, que solo se ve en pantallas anchas.
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

const raiz = resolve(__dirname, "..");
const publico = (archivo: string) => resolve(raiz, "public", archivo.replace(/^\//, ""));

describe("logo Mi Campo", () => {
  it("en Entrar, como título de la pantalla", async () => {
    abrir(null);
    const titulo = await screen.findByRole("heading", { level: 1 });
    expect(within(titulo).getByRole("img", { name: "Mi Campo" })).toBeInTheDocument();
  });

  it("en la barra de arriba del panel", async () => {
    abrir("dueno", "/inicio");
    const logo = await screen.findByRole("img", { name: "Mi Campo" });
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
