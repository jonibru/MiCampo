// La pantalla de apertura: el verde del logo y la animación del camión, sin recuadro detrás (26/12/2026). Incluye lo que
// se ve antes de que llegue el JavaScript.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { screen } from "@testing-library/react";
import { delay, http } from "msw";
import { afterEach, describe, expect, it } from "vitest";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

const leer = (archivo: string) => readFileSync(resolve(__dirname, "..", archivo), "utf8");
const MONTE = leer("src/estilos.css").match(/--monte:\s*(#[0-9a-f]{6})/i)![1];

/** Los estilos no se cargan en los tests (vite.config.ts): se ponen a mano para ver qué le toca a cada parte del dibujo. */
function conEstilos(css: string) {
  const estilo = document.createElement("style");
  estilo.textContent = css;
  document.head.append(estilo);
}

afterEach(() => document.head.querySelectorAll("style").forEach((e) => e.remove()));

describe("espera inicial", () => {
  it("el dibujo va directo sobre el verde: ni tarjeta detrás ni tolva rellena de blanco", async () => {
    servidor.use(http.get("*/api/yo", () => delay("infinite")));
    conEstilos(leer("src/estilos.css").replace(/@font-face\s*{[^}]*}/g, ""));
    abrir("dueno", "/inicio");
    const espera = await screen.findByRole("status");
    expect(espera.closest(".espera-inicial")).not.toBeNull();

    // jsdom no resuelve var() en getComputedStyle: se miran las reglas que le tocan a cada parte.
    const reglas = [...document.styleSheets].flatMap((h) => [...h.cssRules]).filter((r) => r instanceof CSSStyleRule);
    const de = (parte: Element) => reglas.filter((r) => parte.matches(r.selectorText));
    const fondos = [espera, espera.querySelector("svg")!].flatMap(de)
      .filter((r) => r.style.background || r.style.backgroundColor).map((r) => r.selectorText);
    expect(fondos).toEqual([]);
    // El relleno que gana en la tolva: la regla de la apertura, más específica y posterior, sobre el blanco general.
    const rellenos = de(espera.querySelector(".cargando__fondo-tolva")!).map((r) => r.style.fill).filter(Boolean);
    expect(rellenos.at(-1)).toBe("none");
  });

  it("antes de que cargue el JavaScript ya es del mismo verde, y deja de serlo cuando el panel dibuja", () => {
    const html = leer("index.html");
    const [, selector, color] = html.match(/<style>\s*([^{]+?)\s*{\s*background:\s*(#[0-9a-f]{6});?\s*}\s*<\/style>/i) ?? [];
    expect(color).toBe(MONTE);
    expect(leer("vite.config.ts")).toContain(`background_color: "${MONTE}"`);

    const pagina = new DOMParser().parseFromString(html, "text/html");
    expect(pagina.documentElement.matches(selector)).toBe(true);
    // Con algo dibujado (una pantalla o el mensaje de que no pudo abrir) vuelve el fondo de siempre.
    pagina.getElementById("raiz")!.textContent = "No se pudo abrir el panel";
    expect(pagina.documentElement.matches(selector)).toBe(false);
  });
});
