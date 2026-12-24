// Rediseño del 24/12/2026: la dirección de la flecha dice qué hace el toque, y la barra de Inicio guarda la proporción
// entre cultivos.
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { abrir } from "./abrir";

describe("flechas", () => {
  it("un lote lleva a otra pantalla: su flecha no es la de desplegar", async () => {
    abrir("dueno", "/lotes");
    const fila = await screen.findByRole("link", { name: /Lote 1/ });
    expect(fila.querySelector(".flecha")).not.toBeNull();
    expect(fila.querySelector(".plegable__flecha")).toBeNull();
  });

  it("una carga del Historial se despliega: lleva la flecha de desplegar", async () => {
    abrir("dueno", "/historial");
    const carga = await screen.findByRole("button", { name: /^Pulverización con mosquito en Lote 1/ });
    expect(carga).toHaveAttribute("aria-expanded", "false");
    expect(carga.querySelector(".plegable__flecha")).not.toBeNull();
  });
});

describe("estado productivo", () => {
  it("la barra se reparte según las ha de cada cultivo", async () => {
    abrir("dueno", "/inicio");
    const seccion = await screen.findByRole("region", { name: "Estado productivo" });
    await within(seccion).findByText("120 ha");
    const parte = (color: string) => seccion.querySelector<HTMLElement>(`.reparto .surco--${color}`)!.style.getPropertyValue("--parte");
    expect(parte("soja")).toBe("120");
    expect(parte("preparacion")).toBe("130"); // el Lote 2 (80) y el Lote 3 (50), que no tiene ciclo
  });
});

describe("estilos.css", () => {
  const css = readFileSync(resolve(__dirname, "../src/estilos.css"), "utf8");

  it("toda variable que se usa está definida", () => {
    const definidas = new Set([...css.matchAll(/(--[\w-]+)\s*:/g)].map((m) => m[1]));
    definidas.add("--parte"); // la pone cada barra
    const sinDefinir = [...css.matchAll(/var\((--[\w-]+)/g)].map((m) => m[1]).filter((v) => !definidas.has(v));
    expect([...new Set(sinDefinir)]).toEqual([]);
  });

  it("todas las fuentes que declara están en el repo", () => {
    const fuentes = [...css.matchAll(/url\("\.\/fuentes\/([^"]+)"\)/g)].map((m) => m[1]);
    expect(fuentes.length).toBeGreaterThan(0);
    for (const f of fuentes) expect(existsSync(resolve(__dirname, "../src/fuentes", f)), f).toBe(true);
  });

  it("el ancho de lectura de la compu no recorta el fondo de un diálogo", () => {
    expect(css).toContain(".pantalla-entra > :not(.fondo-dialogo)");
  });
});
