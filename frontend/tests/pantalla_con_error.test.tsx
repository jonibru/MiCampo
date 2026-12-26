// Si una pantalla falla al dibujarse, solo esa parte muestra el aviso con "Reintentar" y la barra sigue a la vista
// (pedido del 23/12/2026). Antes quedaba toda la app en blanco: pasó con Gasoil, con un backend de una versión anterior.
import { onlineManager } from "@tanstack/react-query";
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { abrir, barra } from "./abrir";
import { HOY, servidor } from "./preparar";

const TEXTO = /No se pudo mostrar esta pantalla\. Probá de nuevo en un rato\./;

/** El del aviso: sin señal hay otro en la línea "Sin conexión" de arriba. */
const botonReintentar = () => within(screen.getByRole("alert")).getByRole("button", { name: "Reintentar" });

/** El backend anterior al 23/12: la lista de gasoil sin el saldo. Devuelve cómo pasar al de ahora. */
function backendViejo() {
  let viejo = true;
  servidor.use(http.get("*/api/combustible", () =>
    viejo ? HttpResponse.json({ desde: HOY, hasta: HOY, litros: "0.00", total_usd: "0.00", cargas: [] }) : undefined));
  return () => { viejo = false; };
}

// React avisa en la consola cada error que atrapa una pantalla: acá es lo esperado.
beforeEach(() => { vi.spyOn(console, "error").mockImplementation(() => {}); });
afterEach(() => { onlineManager.setOnline(true); vi.restoreAllMocks(); });

it("muestra el aviso y deja la barra para ir a otra sección", async () => {
  backendViejo();
  const { usuario } = abrir("dueno", "/gasoil");
  expect(await screen.findByRole("alert")).toHaveTextContent(TEXTO);
  await usuario.click(barra().getByRole("link", { name: "Más" }));
  expect(await screen.findByRole("heading", { name: "Más" })).toBeInTheDocument();
  expect(screen.queryByText(TEXTO)).not.toBeInTheDocument();
});

it("Reintentar vuelve a pedir los datos y muestra la pantalla", async () => {
  const actualizar = backendViejo();
  const { usuario } = abrir("dueno", "/gasoil");
  await screen.findByRole("alert");
  actualizar();
  await usuario.click(botonReintentar());
  expect(await screen.findByRole("region", { name: "Gasoil a favor" })).toBeInTheDocument();
  expect(screen.queryByText(TEXTO)).not.toBeInTheDocument();
});

it("si sigue fallando, Reintentar vuelve al aviso y no a una pantalla en blanco", async () => {
  backendViejo();
  const { usuario } = abrir("dueno", "/gasoil");
  await screen.findByRole("alert");
  await usuario.click(botonReintentar());
  expect(await screen.findByRole("alert")).toHaveTextContent(TEXTO);
});

it.each([
  ["el celular sabe que no hay señal", () => onlineManager.setOnline(false)],
  // Con la app abierta ya sin señal, o con barras pero sin Internet: solo se nota porque los pedidos fallan.
  ["los pedidos no llegan", () => servidor.use(http.all("*/api/*", () => HttpResponse.error()))],
])("si %s, Reintentar no borra lo guardado de las otras pantallas", { timeout: 20_000 }, async (_caso, cortar) => {
  backendViejo();
  const { usuario, consultas } = abrir("dueno", "/lluvias");
  await screen.findByText("Total del mes: 25 mm");
  await usuario.click(barra().getByRole("link", { name: "Más" }));
  await usuario.click(await screen.findByRole("link", { name: /^Compras y gasoil/ }));
  await usuario.click(await screen.findByRole("link", { name: "Gasoil" }));
  await screen.findByRole("alert");
  cortar();
  await usuario.click(botonReintentar());
  // Mientras pregunta, el botón no se puede tocar de nuevo; después vuelve el aviso, listo para otro intento.
  await waitFor(() => expect(botonReintentar()).toBeEnabled(), { timeout: 10_000 });
  expect(screen.getByRole("alert")).toHaveTextContent(TEXTO);
  expect(consultas.getQueriesData({ queryKey: ["lluvias"] }).some(([, datos]) => datos !== undefined)).toBe(true);
});
