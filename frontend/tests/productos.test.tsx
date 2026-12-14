// Productos (RF-03, RN-30, RN-32, RB-18; decisión del 13/12/2026): stock de cada producto y precio de referencia,
// que cambian el dueño y el encargado con costos habilitados.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

// Estado inicial: Glifosato 66% (herbicida, 500 l menos 300 l de la pulverización cargada = 200 l, US$ 4,2 por litro) y Urea granulada (fertilizante, 1.000 kg, sin precio).

const fila = (nombre: string) => screen.getByText(nombre).closest("li")!;

describe("ver productos", () => {
  it("se llega desde Configurar y muestra cada producto por categoría con su stock y su precio", async () => {
    const { usuario } = abrir("dueno", "/configurar");
    await usuario.click(await screen.findByRole("link", { name: /Productos/ }));
    expect(await screen.findByRole("heading", { name: "Productos", level: 1 })).toBeInTheDocument();
    const barra = screen.getByRole("navigation", { name: "Secciones" });
    expect(within(barra).getByRole("link", { name: "Configurar" })).toHaveAttribute("aria-current", "page");

    const herbicidas = screen.getByRole("list", { name: "Herbicidas" });
    expect(within(herbicidas).getByText("Glifosato 66%")).toBeInTheDocument();
    expect(fila("Glifosato 66%")).toHaveTextContent("200 l en stock");
    expect(fila("Glifosato 66%")).toHaveTextContent("US$ 4,2 por litro");

    expect(within(screen.getByRole("list", { name: "Fertilizantes" })).getByText("Urea granulada")).toBeInTheDocument();
    expect(fila("Urea granulada")).toHaveTextContent("1.000 kg en stock");
    expect(within(fila("Urea granulada")).getByText("Precio pendiente")).toBeInTheDocument();
  });

  it("un stock negativo se muestra y queda marcado para revisar (RN-32)", async () => {
    estadoSimulada().productos[1].stock = "-25.500";
    abrir("dueno", "/productos");
    await screen.findByText("Urea granulada");
    expect(fila("Urea granulada")).toHaveTextContent("-25,5 kg en stock");
    expect(within(fila("Urea granulada")).getByText("Stock negativo: revisar")).toBeInTheDocument();
    expect(within(fila("Glifosato 66%")).queryByText("Stock negativo: revisar")).not.toBeInTheDocument();
  });

  it("el encargado sin costos ve el stock pero ningún precio ni botón para cambiarlo (RB-18)", async () => {
    abrir("encargado", "/productos");
    await screen.findByText("Glifosato 66%");
    expect(fila("Glifosato 66%")).toHaveTextContent("200 l en stock");
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
    expect(screen.queryByText("Precio pendiente")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /precio/i })).not.toBeInTheDocument();
    expect(screen.getByText("Stock de cada producto")).toBeInTheDocument();
  });

  it("sin productos explica cómo se agregan", async () => {
    estadoSimulada().productos = [];
    abrir("dueno", "/productos");
    expect(await screen.findByText("Todavía no hay productos.")).toBeInTheDocument();
  });

  it("si falla la carga, lo dice y deja reintentar", async () => {
    servidor.use(http.get("*/api/productos", () => HttpResponse.json({ error: "validacion", mensaje: "No anda." }, { status: 422 }), { once: true }));
    const { usuario } = abrir("dueno", "/productos");
    expect(await screen.findByRole("alert")).toHaveTextContent("No anda.");
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Glifosato 66%")).toBeInTheDocument();
  });
});

describe("cambiar el precio de referencia", () => {
  it("el dueño cambia el precio: queda el nuevo y lo confirma con el anterior", async () => {
    const { usuario } = abrir("dueno", "/productos");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar precio de Glifosato 66%" }));
    const dialogo = screen.getByRole("dialog", { name: "Precio de Glifosato 66%" });
    const precio = within(dialogo).getByLabelText("Precio de referencia, en US$ por litro");
    expect(precio).toHaveValue("4,2");
    expect(precio).toHaveAccessibleDescription(/Hoy: US\$ 4,2\. Rige desde hoy/);
    await usuario.clear(precio);
    await usuario.type(precio, "4,75");
    await usuario.click(within(dialogo).getByRole("button", { name: "Guardar" }));

    expect(await screen.findByText("Listo: el precio de referencia de Glifosato 66% pasa de US$ 4,2 a US$ 4,75 por litro.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(estadoSimulada().productos[0].precio).toBe("4.7500");
    await waitFor(() => expect(fila("Glifosato 66%")).toHaveTextContent("US$ 4,75 por litro"));
  });

  it("a un producto con precio pendiente se le pone precio", async () => {
    const { usuario } = abrir("dueno", "/productos");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar precio de Urea granulada" }));
    expect(screen.getByRole("button", { name: "Cambiar precio de Urea granulada" })).toHaveTextContent("Poner precio");
    const precio = screen.getByLabelText("Precio de referencia, en US$ por kilo");
    expect(precio).toHaveValue("");
    await usuario.type(precio, "0,6");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Listo: el precio de referencia de Urea granulada es US$ 0,6 por kilo.")).toBeInTheDocument();
    await waitFor(() => expect(within(fila("Urea granulada")).queryByText("Precio pendiente")).not.toBeInTheDocument());
  });

  it("el encargado con costos habilitados también lo cambia", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    const { usuario } = abrir("encargado", "/productos");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar precio de Glifosato 66%" }));
    const precio = screen.getByLabelText("Precio de referencia, en US$ por litro");
    await usuario.clear(precio);
    await usuario.type(precio, "5");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText(/pasa de US\$ 4,2 a US\$ 5 por litro/)).toBeInTheDocument();
  });

  it("valida antes de mandar: vacío, texto y un punto que podría ser de miles", async () => {
    let pedidos = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.method === "POST") pedidos++; });
    const { usuario } = abrir("dueno", "/productos");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar precio de Glifosato 66%" }));
    const precio = screen.getByLabelText("Precio de referencia, en US$ por litro");
    const guardar = screen.getByRole("button", { name: "Guardar" });

    await usuario.clear(precio);
    await usuario.click(guardar);
    expect(screen.getByText("Escribí el precio, por ejemplo 4,5.")).toBeInTheDocument();
    expect(precio).toHaveAttribute("aria-invalid", "true");

    await usuario.type(precio, "mucho");
    await usuario.click(guardar);
    expect(screen.getByText("Escribí el precio, por ejemplo 4,5.")).toBeInTheDocument();

    await usuario.clear(precio);
    await usuario.type(precio, "1.500");
    await usuario.click(guardar);
    expect(screen.getByText(/¿1\.500 son miles\?/)).toBeInTheDocument();
    expect(pedidos).toBe(0);
    expect(estadoSimulada().productos[0].precio).toBe("4.2000");
  });

  it("muestra el error del backend en el campo y no cierra el diálogo", async () => {
    const { usuario } = abrir("dueno", "/productos");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar precio de Glifosato 66%" }));
    const precio = screen.getByLabelText("Precio de referencia, en US$ por litro");
    await usuario.clear(precio);
    await usuario.type(precio, "-3");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("El precio no puede ser negativo.")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(estadoSimulada().productos[0].precio).toBe("4.2000");
  });

  it("un 403 se muestra arriba del diálogo", async () => {
    servidor.use(http.post("*/api/productos/:id/precio", () => HttpResponse.json(
      { error: "sin_permiso", mensaje: "Solo el dueño o quien ve los costos puede cambiar el precio de un producto." }, { status: 403 })));
    const { usuario } = abrir("dueno", "/productos");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar precio de Glifosato 66%" }));
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Solo el dueño o quien ve los costos puede cambiar el precio de un producto.");
  });

  it("Cancelar cierra sin cambiar nada", async () => {
    const { usuario } = abrir("dueno", "/productos");
    await usuario.click(await screen.findByRole("button", { name: "Cambiar precio de Glifosato 66%" }));
    await usuario.type(screen.getByLabelText("Precio de referencia, en US$ por litro"), "9");
    await usuario.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(estadoSimulada().productos[0].precio).toBe("4.2000");
  });
});

describe("API simulada del precio", () => {
  it("el encargado sin costos recibe 403 aunque llame directo", async () => {
    const r = await fetch("http://localhost/api/productos/pr-1/precio", {
      method: "POST", headers: { Authorization: "Bearer sim-encargado", "Content-Type": "application/json" },
      body: JSON.stringify({ precio_usd: "5" }),
    });
    expect(r.status).toBe(403);
    expect(estadoSimulada().productos[0].precio).toBe("4.2000");
  });
});
