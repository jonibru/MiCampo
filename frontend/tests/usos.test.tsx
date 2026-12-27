// Uso de silobolsas, repuestos y otros, y lo que cambia al comprar (RF-19, RN-09, RN-32; decisiones del 26/12/2026):
// cargar un uso descuenta del stock, avisa si queda negativo y se anula desde el historial; comprar lo repetido lo suma.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { stockDe } from "../src/api/simulada/productos";
import type { ProductoSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

const producto = (p: Partial<ProductoSim> & { id: string; nombre: string }): ProductoSim => ({
  catalogo_id: null, categoria: "silobolsa", unidad: "unidad", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null,
  precio: "150.0000", stock: "4.000", ...p,
});

function conCosas() {
  estadoSimulada().productos.push(
    producto({ id: "pr-sb", nombre: "Silobolsa 9x75" }),
    producto({ id: "pr-fi", nombre: "Filtro de aceite", categoria: "repuesto", tipo_repuesto: "filtro", modelo: "John Deere", stock: "2.000" }),
    producto({ id: "pr-ca", nombre: "Caño de riego", categoria: "otro", unidad: "m", stock: "100.000" }),
  );
}

const stockDeId = (id: string) => stockDe(estadoSimulada(), estadoSimulada().productos.find((p) => p.id === id)!);

async function pedir(metodo: string, ruta: string, cuerpo?: unknown, quien = "sim-dueno") {
  const r = await fetch(`http://localhost${ruta}`, {
    method: metodo,
    headers: { Authorization: `Bearer ${quien}`, "Content-Type": "application/json" },
    body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
  });
  return { status: r.status, cuerpo: r.status === 204 ? null : await r.json() };
}

const uso = (producto_id: string, cantidad = "1") => ({ fecha: estadoSimulada().hoy, producto_id, cantidad });

async function elegir(usuario: ReturnType<typeof abrir>["usuario"], id: string, cantidad: string) {
  await usuario.selectOptions(await screen.findByLabelText("Qué usaste"), id);
  await usuario.type(screen.getByLabelText("Cuánto"), cantidad);
}

describe("cargar un uso", () => {
  it("descuenta del stock y dice cuánto queda", async () => {
    conCosas();
    const enviados: unknown[] = [];
    servidor.events.on("request:start", async ({ request }) => {
      if (request.method === "POST" && new URL(request.url).pathname === "/api/usos") enviados.push(await request.clone().json());
    });
    const { usuario } = abrir("encargado", "/usos/nuevo");
    await elegir(usuario, "pr-sb", "1");
    expect(screen.getByText("Van a quedar 3 unidades.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Listo: usaste 1 unidad de Silobolsa 9x75. Quedan 3 unidades.")).toBeInTheDocument();
    expect(enviados).toEqual([uso("pr-sb")]);
    expect(stockDeId("pr-sb")).toBe(3_000n);
  });

  it("los ofrece por grupo, con el modelo del repuesto y lo que queda", async () => {
    conCosas();
    abrir("dueno", "/usos/nuevo");
    const lista = await screen.findByLabelText("Qué usaste");
    expect(within(lista).getAllByRole("group").map((g) => g.getAttribute("label"))).toEqual(["Silobolsas", "Repuestos", "Otros"]);
    expect(within(lista).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Elegí…", "Silobolsa 9x75 · quedan 4 unidades", "Filtro de aceite (John Deere) · quedan 2 unidades", "Caño de riego · quedan 100 m",
    ]);
  });

  it("más de lo que hay: avisa antes, guarda igual y avisa después (RN-32)", async () => {
    conCosas();
    const { usuario } = abrir("dueno", "/usos/nuevo");
    await elegir(usuario, "pr-sb", "9");
    expect(screen.getByText("Ojo: el stock de Silobolsa 9x75 va a quedar en -5 unidades. Se guarda igual.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Ojo: el stock de Silobolsa 9x75 queda en -5 unidades. Revisalo.")).toBeInTheDocument();
    expect(stockDeId("pr-sb")).toBe(-5_000n);
  });

  it("sin producto ni cantidad no guarda", async () => {
    conCosas();
    const { usuario } = abrir("dueno", "/usos/nuevo");
    await usuario.click(await screen.findByRole("button", { name: "Guardar" }));
    expect(screen.getByText("Elegí qué usaste.")).toBeInTheDocument();
    expect(screen.getByText("Escribí cuánto usaste, por ejemplo 1.")).toBeInTheDocument();
    expect(estadoSimulada().usos).toEqual([]);
  });

  it("sin nada para usar, manda a cargar una compra", async () => {
    abrir("dueno", "/usos/nuevo");
    expect(await screen.findByRole("link", { name: "Cargar una compra" })).toBeInTheDocument();
  });
});

describe("el historial", () => {
  it("muestra el uso y al anularlo vuelve el stock (RN-09)", async () => {
    conCosas();
    await pedir("POST", "/api/usos", uso("pr-sb"));
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: /Uso de 1 unidad de Silobolsa 9x75/ }));
    await usuario.click(screen.getByRole("button", { name: "Anular este uso" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(stockDeId("pr-sb")).toBe(4_000n);
  });
});

describe("comprar", () => {
  it("lo que ya está, escrito en plural, se suma a ese y no se crea otro", async () => {
    conCosas();
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "silobolsas 9x75");
    await usuario.click(await screen.findByRole("button", { name: "No está: agregar «silobolsas 9x75»" }));
    await usuario.selectOptions(screen.getByLabelText("Categoría"), "Silobolsas");
    await usuario.click(within(screen.getByRole("group", { name: "Producto nuevo" })).getByRole("button", { name: "Agregar producto" }));
    await usuario.type(within(screen.getByRole("group", { name: "silobolsas 9x75" })).getByLabelText(/^Cantidad/), "20");
    const antes = estadoSimulada().productos.length;
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText(/Ya lo tenías: se suma a ese\./)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar compra" }));
    await screen.findByText(/Listo: compra del /);
    expect(estadoSimulada().productos).toHaveLength(antes);
    expect(stockDeId("pr-sb")).toBe(24_000n);
  });

  it("los otros se pueden comprar por metro", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "Manguera");
    await usuario.click(await screen.findByRole("button", { name: "No está: agregar «Manguera»" }));
    await usuario.selectOptions(screen.getByLabelText("Categoría"), "Otros");
    await usuario.selectOptions(screen.getByLabelText("Unidad"), "Metros");
    await usuario.click(within(screen.getByRole("group", { name: "Producto nuevo" })).getByRole("button", { name: "Agregar producto" }));
    await usuario.type(within(screen.getByRole("group", { name: "Manguera" })).getByLabelText(/^Cantidad/), "50");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText("50 m de Manguera")).toBeInTheDocument();
  });
});

describe("la simulada responde como el backend", () => {
  it("los metros no son insumo de labor ni unidad de otra categoría", async () => {
    conCosas();
    expect((await pedir("GET", "/api/productos/buscar?texto=riego")).cuerpo.resultados).toEqual([]);
    const labor = await pedir("POST", "/api/labores/revisar", {
      fecha: "2026-12-03", tipo: "pulverizacion_dron", lote_id: "lo-1", ha: "10", contratista: false,
      insumos: [{ producto_id: "pr-ca", dosis_ha: "1", unidad: "m" }],
    });
    expect(labor.cuerpo).toMatchObject({ mensaje: "Caño de riego se cuenta por metro: no es un insumo de una labor.", campo: "insumos.0.producto_id" });
    const alta = await pedir("POST", "/api/productos", { nombre: "Cosa", categoria: "silobolsa", unidad: "m" });
    expect(alta.cuerpo).toMatchObject({ mensaje: "Las silobolsas se cuentan por unidad.", campo: "unidad" });
  });

  it("no descuenta dos veces, no usa agroquímicos y el encargado anula solo lo suyo", async () => {
    conCosas();
    estadoSimulada().productos.push(producto({ id: "pr-urea", nombre: "Urea", categoria: "fertilizante", unidad: "kg" }));
    const agro = await pedir("POST", "/api/usos", uso("pr-urea"));
    expect(agro.cuerpo).toMatchObject({ mensaje: "Ese producto se usa en una labor: acá van las silobolsas, los repuestos y los otros.", campo: "producto_id" });
    const del = (await pedir("POST", "/api/usos", uso("pr-sb", "2"))).cuerpo;
    const ajeno = await pedir("POST", `/api/usos/${del.id}/anular`, undefined, "sim-encargado");
    expect([ajeno.status, ajeno.cuerpo.mensaje]).toEqual([403, "Solo podés anular los usos que cargaste vos."]);
    expect((await pedir("GET", "/api/usos")).cuerpo.usos).toHaveLength(1);
    expect((await pedir("GET", "/api/historial?tipo=uso")).cuerpo.total).toBe(1);
    expect(stockDeId("pr-sb")).toBe(2_000n);
  });
});
