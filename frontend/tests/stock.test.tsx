// Stock de insumos (RF-03, RF-48, RN-30, RN-32, RB-18; pedido del 26/12/2026): lo que hay, por tipo, con lo que vale y para
// cuántas ha da; y el precio de referencia, que cambian el dueño y el encargado con costos habilitados.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { ProductoSim } from "../src/api/simulada/estado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, type Como } from "./abrir";
import { servidor } from "./preparar";

// Estado inicial: Glifosato 66% (herbicida, 500 l menos los 300 l de la pulverización cargada = 200 l, US$ 4,2 por litro, a
// 2,5 l/ha la última vez) y Urea granulada (fertilizante, 1.000 kg, sin precio y sin usar).

type Usuario = ReturnType<typeof abrir>["usuario"];
const fila = (nombre: string) => screen.getByText(nombre).closest("li")!;
const grupo = (nombre: string) => screen.getByRole("region", { name: nombre });
const abrirGrupo = (u: Usuario, nombre: string) => u.click(within(grupo(nombre)).getByRole("button", { name: new RegExp(`^${nombre}`) }));
const producto = (nombre: string) => screen.getByRole("button", { name: new RegExp(`^${nombre}.*(Cambiar|Poner) precio$`) });

/** La pantalla con los dos tipos abiertos. */
async function stock(como: Exclude<Como, null> = "dueno") {
  const { usuario } = abrir(como, "/productos");
  await screen.findByRole("region", { name: "Herbicidas" });
  await abrirGrupo(usuario, "Herbicidas");
  await abrirGrupo(usuario, "Fertilizantes");
  return usuario;
}

function sumar(cambios: Partial<ProductoSim>) {
  estadoSimulada().productos.push({ id: "pr-x", catalogo_id: null, nombre: "Cletodim 24%", categoria: "herbicida", unidad: "l", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: "10.0000", stock: "50.000", ...cambios });
}

describe("ver el stock", () => {
  it("se llega desde Más: cada tipo con lo que vale, cerrado, y se abre al tocarlo", async () => {
    const { usuario } = abrir("dueno", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^Stock de insumos/ }));
    expect(await screen.findByRole("heading", { name: "Stock de insumos", level: 1 })).toBeInTheDocument();
    expect(await screen.findByText("US$ 840 a precio de referencia")).toBeInTheDocument();
    expect(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Más" })).toHaveAttribute("aria-current", "page");
    expect(grupo("Herbicidas")).toHaveTextContent("Herbicidas1 productoUS$ 840");
    expect(grupo("Fertilizantes")).toHaveTextContent("Fertilizantes1 producto · 1 sin precio");
    // Sin precio no se sabe cuánto vale: no dice US$ 0.
    expect(grupo("Fertilizantes")).not.toHaveTextContent("US$");
    expect(screen.queryByText("Glifosato 66%")).not.toBeInTheDocument();

    const boton = within(grupo("Herbicidas")).getByRole("button", { name: /^Herbicidas/ });
    expect(boton).toHaveAttribute("aria-expanded", "false");
    await usuario.click(boton);
    expect(boton).toHaveAttribute("aria-expanded", "true");
    expect(fila("Glifosato 66%")).toHaveTextContent(/US\$ 4,2 por litro/);
    expect(fila("Glifosato 66%")).toHaveTextContent(/200\sl/);
    await usuario.click(boton);
    expect(screen.queryByText("Glifosato 66%")).not.toBeInTheDocument();
  });

  it("dice para cuántas ha da con la última dosis; de lo que nunca se usó no dice nada", async () => {
    await stock();
    await waitFor(() => expect(fila("Glifosato 66%")).toHaveTextContent(/para 80\sha, a\s2,5\sl\/ha/));
    expect(fila("Urea granulada")).toHaveTextContent(/1\.000\skg/);
    expect(fila("Urea granulada")).not.toHaveTextContent(/\bha\b/);
    expect(within(fila("Urea granulada")).getByText("Sin precio")).toBeInTheDocument();
  });

  it("lo que está en negativo se marca y vale cero: no resta del total (RN-32)", async () => {
    sumar({ stock: "-20.500" });
    await stock();
    expect(screen.getByText("US$ 840 a precio de referencia")).toBeInTheDocument();
    expect(grupo("Herbicidas")).toHaveTextContent("2 productos · 1 en negativoUS$ 840");
    expect(fila("Cletodim 24%")).toHaveTextContent(/-20,5\slEn negativo: falta cargar una compra/);
    expect(fila("Cletodim 24%")).not.toHaveTextContent(/para .*ha/);
  });

  it("el total suma todos los tipos, redondeado a dólares", async () => {
    sumar({ stock: "0.500", precio: "3.0000" });
    estadoSimulada().productos[1].precio = "0.6000";
    abrir("dueno", "/productos");
    expect(await screen.findByText("US$ 1.442 a precio de referencia")).toBeInTheDocument();
    expect(grupo("Fertilizantes")).toHaveTextContent("US$ 600");
  });

  it("buscar muestra lo encontrado sin tener que abrir nada, con o sin tildes", async () => {
    sumar({ nombre: "Ácido bórico" });
    const { usuario } = abrir("dueno", "/productos");
    const buscar = await screen.findByLabelText("Buscar un producto");
    await usuario.type(buscar, "acido");
    expect(screen.getByText("Ácido bórico")).toBeInTheDocument();
    expect(screen.queryByText("Glifosato 66%")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Fertilizantes" })).not.toBeInTheDocument();
    await usuario.clear(buscar);
    await usuario.type(buscar, "zzz");
    expect(screen.getByText("No hay ningún producto con ese nombre.")).toBeInTheDocument();
  });

  it("el gasoil a favor va en litros, sin hectáreas, y lleva a Gasoil", async () => {
    abrir("dueno", "/productos");
    const gasoil = await screen.findByRole("region", { name: "Gasoil" });
    expect(within(gasoil).getByRole("link")).toHaveAttribute("href", "/gasoil");
    expect(gasoil).toHaveTextContent(/Gasoil (a favor|de más).*\slitros$/);
    expect(gasoil).not.toHaveTextContent(/US\$|\bha\b/);
  });

  it("el encargado sin costos ve cantidades y precios, sin totales ni cambiar el precio (RB-18, HU-08)", async () => {
    await stock("encargado");
    expect(fila("Glifosato 66%")).toHaveTextContent(/200\sl/);
    expect(fila("Glifosato 66%")).toHaveTextContent("US$ 4,2 por litro");
    expect(screen.getByText("Cuánto queda de cada producto")).toBeInTheDocument();
    expect(screen.queryByText(/US\$ 840/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /(Cambiar|Poner) precio/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Tocando un producto/)).not.toBeInTheDocument();
  });

  it("si no se pueden traer las labores, el stock se ve igual", async () => {
    servidor.use(http.get("*/api/labores", () => HttpResponse.json({ error: "validacion", mensaje: "No anda." }, { status: 422 })));
    await stock();
    expect(fila("Glifosato 66%")).toHaveTextContent(/200\sl/);
    expect(fila("Glifosato 66%")).not.toHaveTextContent(/para .*ha/);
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
    expect(await screen.findByRole("region", { name: "Herbicidas" })).toBeInTheDocument();
  });
});

describe("cambiar el precio de referencia", () => {
  it("el dueño cambia el precio: queda el nuevo y lo confirma con el anterior", async () => {
    const usuario = await stock();
    await usuario.click(producto("Glifosato 66%"));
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
    const usuario = await stock();
    await usuario.click(producto("Urea granulada"));
    const precio = screen.getByLabelText("Precio de referencia, en US$ por kilo");
    expect(precio).toHaveValue("");
    await usuario.type(precio, "0,6");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Listo: el precio de referencia de Urea granulada es US$ 0,6 por kilo.")).toBeInTheDocument();
    await waitFor(() => expect(within(fila("Urea granulada")).queryByText("Sin precio")).not.toBeInTheDocument());
  });

  it("el encargado con costos habilitados también lo cambia", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    const usuario = await stock("encargado");
    await usuario.click(producto("Glifosato 66%"));
    const precio = screen.getByLabelText("Precio de referencia, en US$ por litro");
    await usuario.clear(precio);
    await usuario.type(precio, "5");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText(/pasa de US\$ 4,2 a US\$ 5 por litro/)).toBeInTheDocument();
  });

  it("valida antes de mandar: vacío, texto y un punto que podría ser de miles", async () => {
    let pedidos = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.method === "POST") pedidos++; });
    const usuario = await stock();
    await usuario.click(producto("Glifosato 66%"));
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
    const usuario = await stock();
    await usuario.click(producto("Glifosato 66%"));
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
    const usuario = await stock();
    await usuario.click(producto("Glifosato 66%"));
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Solo el dueño o quien ve los costos puede cambiar el precio de un producto.");
  });

  it("Cancelar cierra sin cambiar nada", async () => {
    const usuario = await stock();
    await usuario.click(producto("Glifosato 66%"));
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
