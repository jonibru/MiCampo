// Silobolsas, repuestos y otros al comprar (RF-03, RF-04, RF-19, RN-14, RN-36): se agregan en una compra con la unidad
// que corresponde, se vuelven a encontrar para comprar, y lo que va por unidad no aparece como insumo de una labor.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { stockDe } from "../src/api/simulada/productos";
import type { ProductoSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

type Usuario = ReturnType<typeof abrir>["usuario"];

function compras() {
  const cuerpos: { items: { nuevo?: Record<string, unknown>; cantidad: string }[] }[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === "POST" && new URL(request.url).pathname === "/api/compras") cuerpos.push(await request.clone().json());
  });
  return cuerpos;
}

async function pedir(metodo: string, ruta: string, cuerpo?: unknown) {
  const r = await fetch(`http://localhost${ruta}`, {
    method: metodo,
    headers: { Authorization: "Bearer sim-dueno", "Content-Type": "application/json" },
    body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
  });
  return { status: r.status, cuerpo: await r.json() };
}

const producto = (p: Partial<ProductoSim> & { id: string; nombre: string }): ProductoSim => ({
  catalogo_id: null, categoria: "silobolsa", unidad: "unidad", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null,
  precio: "150.0000", stock: "4.000", ...p,
});

async function nuevoEnLaCompra(usuario: Usuario, nombre: string, categoria: string) {
  await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
  await usuario.type(screen.getByLabelText("Buscar producto"), nombre);
  await usuario.click(await screen.findByRole("button", { name: `No está: agregar «${nombre}»` }));
  await usuario.selectOptions(screen.getByLabelText("Categoría"), categoria);
}

const alta = () => within(screen.getByRole("group", { name: "Producto nuevo" }));
const agregarProducto = (usuario: Usuario) => usuario.click(alta().getByRole("button", { name: "Agregar producto" }));
const opciones = (etiqueta: string) => within(screen.getByLabelText(etiqueta)).getAllByRole("option").map((o) => o.textContent);

async function guardar(usuario: Usuario) {
  await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
  await usuario.click(await screen.findByRole("button", { name: "Guardar compra" }));
  await screen.findByText(/Listo: compra del /);
}

describe("comprar lo que no es un agroquímico", () => {
  it("silobolsas: van por unidad, sin elegirla", async () => {
    const enviadas = compras();
    const { usuario } = abrir("dueno", "/compras/nueva");
    await nuevoEnLaCompra(usuario, "Silobolsa 9x75", "Silobolsas");
    expect(screen.getByLabelText("Unidad")).toBeDisabled();
    expect(screen.getByLabelText("Unidad")).toHaveValue("unidad");
    await agregarProducto(usuario);
    await usuario.type(within(screen.getByRole("group", { name: "Silobolsa 9x75" })).getByLabelText(/^Cantidad/), "20");
    await guardar(usuario);
    expect(enviadas[0].items[0].nuevo).toEqual({ nombre: "Silobolsa 9x75", categoria: "silobolsa", unidad: "unidad" });
    const e = estadoSimulada();
    const nuevo = e.productos.find((p) => p.nombre === "Silobolsa 9x75")!;
    expect(stockDe(e, nuevo)).toBe(20_000n);
  });

  it("repuestos: pide tipo y modelo, y el rodado en las cubiertas", async () => {
    const enviadas = compras();
    const { usuario } = abrir("dueno", "/compras/nueva");
    await nuevoEnLaCompra(usuario, "Cubierta trasera", "Repuestos");
    await agregarProducto(usuario);
    expect(screen.getByText("Elegí el tipo de repuesto.")).toBeInTheDocument();
    expect(screen.getByText("Escribí el modelo o para qué máquina es.")).toBeInTheDocument();
    await usuario.selectOptions(screen.getByLabelText("Tipo de repuesto"), "Cubierta");
    await usuario.type(screen.getByLabelText("Modelo o máquina"), "John Deere 5075");
    await agregarProducto(usuario);
    expect(screen.getByText("Escribí el rodado.")).toBeInTheDocument();
    await usuario.type(screen.getByLabelText("Rodado"), "18.4-34");
    await agregarProducto(usuario);
    const nombre = "Cubierta trasera (John Deere 5075, 18.4-34)";
    await usuario.type(within(screen.getByRole("group", { name: nombre })).getByLabelText(/^Cantidad/), "2");
    await guardar(usuario);
    expect(enviadas[0].items[0].nuevo).toMatchObject({
      categoria: "repuesto", unidad: "unidad", tipo_repuesto: "cubierta", modelo: "John Deere 5075", rodado: "18.4-34",
    });
  });

  it("otros: cualquier nombre en litros, kilos, unidades o metros", async () => {
    const enviadas = compras();
    const { usuario } = abrir("dueno", "/compras/nueva");
    await nuevoEnLaCompra(usuario, "Paragolpes Hilux", "Otros");
    expect(opciones("Unidad")).toEqual(["Elegí…", "Litros", "Kilos", "Unidades", "Metros"]);
    await usuario.selectOptions(screen.getByLabelText("Unidad"), "Unidades");
    await agregarProducto(usuario);
    await usuario.type(within(screen.getByRole("group", { name: "Paragolpes Hilux" })).getByLabelText(/^Cantidad/), "1");
    await nuevoEnLaCompra(usuario, "Arena", "Otros");
    await usuario.selectOptions(screen.getByLabelText("Unidad"), "Kilos");
    await agregarProducto(usuario);
    await usuario.type(within(screen.getByRole("group", { name: "Arena" })).getByLabelText(/^Cantidad/), "500");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText("1 unidad de Paragolpes Hilux")).toBeInTheDocument();
    expect(screen.getByText("Stock después: 1 unidad")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar compra" }));
    await screen.findByText(/Listo: compra del /);
    expect(enviadas[0].items.map((i) => i.nuevo)).toEqual([
      { nombre: "Paragolpes Hilux", categoria: "otro", unidad: "unidad" },
      { nombre: "Arena", categoria: "otro", unidad: "kg" },
    ]);
  });

  it("las semillas siguen en bolsas y los agroquímicos en litros o kilos", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await nuevoEnLaCompra(usuario, "Curasemilla X", "Herbicida");
    expect(opciones("Unidad")).toEqual(["Elegí…", "Litros", "Kilos"]);
    await usuario.selectOptions(screen.getByLabelText("Categoría"), "Semilla");
    expect(screen.getByLabelText("Unidad")).toHaveValue("bolsa");
    // Al volver de una categoría de una sola unidad, la que no sirve no queda puesta.
    await usuario.selectOptions(screen.getByLabelText("Categoría"), "Fertilizante");
    expect(screen.getByLabelText("Unidad")).toHaveValue("");
  });

  it("una silobolsa que ya está se encuentra al comprar, buscando y en la lista", async () => {
    estadoSimulada().productos.push(producto({ id: "pr-sb", nombre: "Silobolsa 9x75" }));
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
    await usuario.click(screen.getByRole("button", { name: "Elegir de la lista" }));
    await usuario.click(await screen.findByRole("button", { name: "Silobolsas" }));
    await usuario.click(within(screen.getByRole("list", { name: "Silobolsas" })).getByRole("button", { name: /^Silobolsa 9x75/ }));
    expect(screen.getByRole("group", { name: "Silobolsa 9x75" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "silobolsa");
    expect(await screen.findByRole("button", { name: /^Silobolsa 9x75/ })).toBeInTheDocument();
  });

  it("en Stock van en su grupo", async () => {
    estadoSimulada().productos.push(producto({ id: "pr-sb", nombre: "Silobolsa 9x75" }));
    const { usuario } = abrir("dueno", "/productos");
    await usuario.click(await screen.findByRole("button", { name: /^Silobolsas/ }));
    expect(within(screen.getByRole("list", { name: "Silobolsas" })).getByText("Silobolsa 9x75")).toBeInTheDocument();
  });
});

describe("la simulada responde como el backend", () => {
  it("sin para=compra, lo que va por unidad no se ofrece (RN-36)", async () => {
    estadoSimulada().productos.push(producto({ id: "pr-sb", nombre: "Silobolsa 9x75" }));
    expect((await pedir("GET", "/api/productos/buscar?texto=silobolsa")).cuerpo.resultados).toEqual([]);
    expect((await pedir("GET", "/api/productos/buscar?texto=silobolsa&para=compra")).cuerpo.resultados).toHaveLength(1);
    const deLabor = (await pedir("GET", "/api/productos/para-elegir")).cuerpo.productos as { nombre: string }[];
    expect(deLabor.map((p) => p.nombre)).not.toContain("Silobolsa 9x75");
  });

  it("y una labor la rechaza", async () => {
    estadoSimulada().productos.push(producto({ id: "pr-sb", nombre: "Silobolsa 9x75" }));
    const r = await pedir("POST", "/api/labores/revisar", {
      fecha: "2026-12-03", tipo: "pulverizacion_dron", lote_id: "lo-1", ha: "10", contratista: false,
      insumos: [{ producto_id: "pr-sb", dosis_ha: "1", unidad: "unidad" }],
    });
    expect(r.cuerpo).toMatchObject({ mensaje: "Silobolsa 9x75 se cuenta por unidad: no es un insumo de una labor.", campo: "insumos.0.producto_id" });
  });

  it.each([
    [{ categoria: "silobolsa", unidad: "kg" }, "Las silobolsas se cuentan por unidad.", "unidad"],
    [{ categoria: "herbicida", unidad: "unidad" }, "Por unidad se cuentan solo los repuestos, las silobolsas y los otros.", "unidad"],
    [{ categoria: "otro", unidad: "bolsa" }, "Solo las semillas se cuentan en bolsas.", "unidad"],
    [{ categoria: "repuesto", unidad: "unidad" }, "Falta el tipo de repuesto.", "tipo_repuesto"],
  ])("alta %j: 422 '%s'", async (datos, mensaje, campo) => {
    const r = await pedir("POST", "/api/productos", { nombre: "Cosa", ...datos });
    expect(r.cuerpo).toMatchObject({ mensaje, campo });
  });
});
