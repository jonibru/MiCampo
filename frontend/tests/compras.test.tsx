// Compras de insumos (RF-04, RF-05): cargar varios productos, en pesos o dólares (RN-01), con producto nuevo dentro de la
// compra (RB-28) y aviso de precio fuera de lo habitual (RB-29); ver la lista y anular con motivo (RN-09).
// Sin importes para el encargado sin costos (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { stockDe } from "../src/api/simulada/productos";
import type { CompraSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

// La simulada en los tests usa tipo de cambio 1000. Glifosato 66% (pr-1, l, ref. US$ 4,2, stock 500), Urea (pr-2, kg, sin precio, 1000).

function pedidos(metodo: string, ruta: RegExp) {
  const vistos: { cuerpo: unknown; clave: string | null }[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) {
      vistos.push({ cuerpo: await request.clone().json().catch(() => null), clave: request.headers.get("Idempotency-Key") });
    }
  });
  return vistos;
}

function compra(c: Partial<CompraSim> & { id: string }): CompraSim {
  return {
    fecha: HOY, moneda: "USD", proveedor: "Agro Sur", tipo_cambio: null, monto_ars: null, total_usd: "840.00",
    items: [{ producto_id: "pr-1", cantidad: "200.000", precio_unitario: "4.2000", precio_unitario_usd: "4.2000", precio_de_referencia: false, referencia_anterior: "4.2000" }],
    origen: "bot", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...c,
  };
}

type Usuario = ReturnType<typeof abrir>["usuario"];

async function agregar(usuario: Usuario, buscar: string, nombre: RegExp) {
  await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
  await usuario.type(screen.getByLabelText("Buscar producto"), buscar);
  await usuario.click(await screen.findByRole("button", { name: nombre }));
}

const tarjeta = (nombre: string) => within(screen.getByRole("group", { name: nombre }));

describe("cargar compra", () => {
  it("varios productos en dólares: revisa, guarda con clave y suma el stock", async () => {
    const guardados = pedidos("POST", /^\/api\/compras$/);
    const { usuario } = abrir("dueno", "/compras/nueva");
    await agregar(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Cantidad/), "200");
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Precio por litro/), "4,5");
    await agregar(usuario, "urea", /^Urea granulada/);
    await usuario.type(tarjeta("Urea granulada").getByLabelText(/^Cantidad/), "300");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));

    const revision = await screen.findByRole("region", { name: "Revisá antes de guardar" });
    expect(within(revision).getByText(/200 l de Glifosato 66%/)).toBeInTheDocument();
    expect(within(revision).getByText(/300 kg de Urea granulada/)).toBeInTheDocument();
    expect(estadoSimulada().compras).toHaveLength(0); // todavía nada guardado
    await usuario.click(screen.getByRole("button", { name: "Guardar compra" }));

    expect(await screen.findByText(/Listo: compra del /)).toHaveTextContent("2 productos");
    expect(guardados).toHaveLength(1);
    expect(guardados[0].clave).toBeTruthy();
    expect(guardados[0].cuerpo).toMatchObject({ fecha: HOY, moneda: "USD", proveedor: null });
    const items = (guardados[0].cuerpo as { items: unknown[] }).items;
    expect(items).toEqual([
      { producto_id: "pr-1", cantidad: "200", precio_unitario: "4.5" },
      { producto_id: "pr-2", cantidad: "300" },
    ]);
    const e = estadoSimulada();
    expect(e.compras[0]).toMatchObject({ origen: "panel", creado_por: "u-dueno" });
    expect(stockDe(e, e.productos[0])).toBe(400_000n);
    expect(stockDe(e, e.productos[1])).toBe(1_300_000n);
  });

  it("en pesos convierte con el tipo de cambio y guarda el monto original", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Pesos" }));
    await agregar(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Cantidad/), "100");
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Precio por litro/), "4500");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    await usuario.click(await screen.findByRole("button", { name: "Guardar compra" }));
    expect(await screen.findByText(/Listo: compra del /)).toHaveTextContent("$ 450.000 (US$ 450)");
    expect(estadoSimulada().compras[0]).toMatchObject({ moneda: "ARS", monto_ars: "450000.00", total_usd: "450.00", tipo_cambio: "1000.0000" });
  });

  it("un producto nuevo se agrega dentro de la compra y se crea al guardar, sin precio", async () => {
    const guardados = pedidos("POST", /^\/api\/compras$/);
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "Coadyuvante X");
    await usuario.click(await screen.findByRole("button", { name: /No está: agregar/ }));
    await usuario.selectOptions(screen.getByLabelText("Categoría"), "coadyuvante");
    await usuario.selectOptions(screen.getByLabelText("Unidad"), "l");
    expect(screen.queryByLabelText(/^Precio en US\$/)).not.toBeInTheDocument();
    const antes = estadoSimulada().productos.length;
    await usuario.click(screen.getByRole("button", { name: "Agregar producto" }));
    expect(estadoSimulada().productos).toHaveLength(antes); // todavía no se creó
    expect(screen.getByText("Producto nuevo: se agrega con la compra.")).toBeInTheDocument();
    await usuario.type(tarjeta("Coadyuvante X").getByLabelText(/^Cantidad/), "20");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText(/queda sin precio hasta que lo cargue el dueño/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar compra" }));
    await screen.findByText(/Listo: compra del /);
    expect((guardados[0].cuerpo as { items: unknown[] }).items[0]).toMatchObject({ nuevo: { nombre: "Coadyuvante X", categoria: "coadyuvante", unidad: "l" }, cantidad: "20" });
    const creado = estadoSimulada().productos.find((p) => p.nombre === "Coadyuvante X")!;
    expect(creado).toMatchObject({ precio: null });
    expect(stockDe(estadoSimulada(), creado)).toBe(20_000n);
  });

  it("avisa si el precio se aleja mucho del promedio y deja guardar igual", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await agregar(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Cantidad/), "10");
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Precio por litro/), "40");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText("Glifosato 66%: ¿US$ 40,00 por litro? El promedio es US$ 4,20.")).toBeInTheDocument();
    expect(estadoSimulada().compras).toHaveLength(0);
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    await screen.findByText(/Listo: compra del /);
    expect(estadoSimulada().compras).toHaveLength(1);
  });

  it("sin productos o con una cantidad mal escrita no revisa nada y marca el error", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText("Agregá al menos un producto.")).toBeInTheDocument();
    await agregar(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Cantidad/), "1.000");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText(/¿1\.000 son miles\?/)).toBeInTheDocument();
    expect(estadoSimulada().compras).toHaveLength(0);
  });

  it("se puede sacar un producto agregado", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await agregar(usuario, "glifo", /^Glifosato 66%/);
    await usuario.click(screen.getByRole("button", { name: "Sacar Glifosato 66%" }));
    expect(screen.queryByRole("group", { name: "Glifosato 66%" })).not.toBeInTheDocument();
  });
});

describe("ver y anular compras", () => {
  it("el dueño ve lo comprado con su costo y anula con motivo: el stock vuelve", async () => {
    estadoSimulada().compras.push(compra({ id: "c1" }));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/compras");
    const lista = await screen.findByRole("list", { name: "Compras cargadas" });
    expect(within(lista).getByText("200 l de Glifosato 66%")).toBeInTheDocument();
    expect(within(lista).getByText("US$ 840")).toBeInTheDocument();
    expect(screen.getByText(/Agro Sur/)).toBeInTheDocument();

    await usuario.click(screen.getByRole("button", { name: /^Anular la compra del/ }));
    const dialogo = within(screen.getByRole("dialog"));
    await usuario.type(dialogo.getByLabelText("Motivo (opcional)"), "se cargó dos veces");
    await usuario.click(dialogo.getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste la compra del /)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Compras cargadas" })).not.toBeInTheDocument();
    expect(anulaciones[0].cuerpo).toEqual({ motivo: "se cargó dos veces" });
    expect(estadoSimulada().compras[0]).toMatchObject({ anulada_por: "u-dueno", motivo_anulacion: "se cargó dos veces" });
  });

  it("sin motivo manda nulo, nunca vacío", async () => {
    estadoSimulada().compras.push(compra({ id: "c1" }));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/compras");
    await usuario.click(await screen.findByRole("button", { name: /^Anular la compra/ }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText(/Listo: anulaste/);
    expect(anulaciones[0].cuerpo).toEqual({ motivo: null });
  });

  it("sin compras lo dice", async () => {
    abrir("dueno", "/compras");
    expect(await screen.findByText("No hay compras en los últimos 30 días.")).toBeInTheDocument();
  });

  it("el encargado solo puede anular lo que cargó él", async () => {
    estadoSimulada().compras.push(compra({ id: "ajena" }), compra({ id: "propia", creado_por: "u-encargado", origen: "panel", proveedor: "La Rural" }));
    abrir("encargado", "/compras");
    await screen.findByRole("list", { name: "Compras cargadas" });
    expect(screen.getAllByRole("button", { name: /^Anular/ })).toHaveLength(1);
  });
});

describe("compras por rol (RB-18)", () => {
  it("el encargado sin costos ve las cantidades y ningún importe en la lista", async () => {
    estadoSimulada().compras.push(compra({ id: "c1" }));
    abrir("encargado", "/compras");
    const lista = await screen.findByRole("list", { name: "Compras cargadas" });
    expect(within(lista).getByText("200 l de Glifosato 66%")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/US\$|\$ \d/);
  });

  it("el encargado sin costos carga sin moneda ni precios, y la compra no lleva importes", async () => {
    const guardados = pedidos("POST", /^\/api\/compras$/);
    const { usuario } = abrir("encargado", "/compras/nueva");
    await agregar(usuario, "glifo", /^Glifosato 66%/);
    expect(screen.queryByRole("button", { name: "Pesos" })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /^Precio por/ })).not.toBeInTheDocument();
    await usuario.type(tarjeta("Glifosato 66%").getByLabelText(/^Cantidad/), "50");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    await screen.findByRole("region", { name: "Revisá antes de guardar" });
    expect(document.body.textContent).not.toMatch(/US\$|\$ \d|Total:/);
    await usuario.click(screen.getByRole("button", { name: "Guardar compra" }));
    expect(await screen.findByText(/Listo: compra del /)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/US\$|\$ \d/);
    expect(guardados[0].cuerpo).toEqual({ fecha: HOY, proveedor: null, items: [{ producto_id: "pr-1", cantidad: "50" }] });
    expect(estadoSimulada().compras[0]).toMatchObject({ origen: "panel", creado_por: "u-encargado" });
  });

  it("la compra aparece en el menú Cargar", async () => {
    const { usuario } = abrir("encargado", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    await usuario.click(screen.getByRole("button", { name: /^Compra/ }));
    expect(await screen.findByRole("form", { name: "Cargar compra" })).toBeInTheDocument();
  });
});

describe("compras en el Historial (RF-38)", () => {
  it("aparece con su ícono propio, productos y proveedor; se amplía y se anula desde ahí", async () => {
    estadoSimulada().compras.push(compra({ id: "c1" }));
    const { usuario } = abrir("dueno", "/historial");
    const fila = await screen.findByRole("button", { name: "Compra, 200 l de Glifosato 66%" });
    expect(fila.querySelector("[data-icono]")).toHaveAttribute("data-icono", "compra");
    expect(fila).toHaveTextContent("Agro Sur");
    await usuario.click(fila);
    expect(screen.getByText("Glifosato 66%").nextSibling).toHaveTextContent("200 l · US$ 4,2 por litro");
    expect(screen.getByText("Total").nextSibling).toHaveTextContent("US$ 840");
    expect(screen.getByRole("link", { name: "Ver las compras" })).toHaveAttribute("href", "/compras");
    await usuario.click(screen.getByRole("button", { name: "Anular esta compra" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste la compra del /)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Compra,/ })).not.toBeInTheDocument());
  });

  it("con varios productos los nombra uno tras otro", async () => {
    estadoSimulada().compras.push(compra({
      id: "c2", proveedor: null,
      items: [
        { producto_id: "pr-1", cantidad: "200.000", precio_unitario: "4.2000", precio_unitario_usd: "4.2000", precio_de_referencia: false, referencia_anterior: "4.2000" },
        { producto_id: "pr-2", cantidad: "1000.000", precio_unitario: "0.5000", precio_unitario_usd: "0.5000", precio_de_referencia: false, referencia_anterior: null },
      ],
    }));
    abrir("dueno", "/historial");
    expect(await screen.findByRole("button", { name: "Compra, 2 productos: Glifosato 66%, Urea granulada" })).toBeInTheDocument();
  });

  it("el encargado sin costos ve las cantidades y ningún importe (RB-18)", async () => {
    estadoSimulada().compras.push(compra({ id: "c1", original: { monto_ars: "1624000.00", tipo_cambio: "1624.0000", fuente: "factura" } }));
    const { usuario } = abrir("encargado", "/historial");
    await usuario.click(await screen.findByRole("button", { name: "Compra, 200 l de Glifosato 66%" }));
    expect(screen.getByText("Glifosato 66%").nextSibling).toHaveTextContent("200 l");
    expect(screen.queryByText("Total")).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/US\$|\$ \d/);
  });

  const DE_FACTURA = { monto_ars: "1624000.00", tipo_cambio: "1624.0000", fuente: "factura" as const };

  it("una factura en pesos cargada en dólares muestra sus pesos y el cambio (RN-01)", async () => {
    estadoSimulada().compras.push(compra({ id: "c1", original: DE_FACTURA }));
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: "Compra, 200 l de Glifosato 66%" }));
    expect(screen.getByText("Factura").nextSibling).toHaveTextContent("$ 1.624.000 con impuestos · cambio $ 1.624");
    expect(screen.getByText("Total").nextSibling).toHaveTextContent(/^US\$ 840$/); // la compra sigue siendo en dólares
  });

  it("sin ese dato, o sin ver costos, no hay renglón de factura", async () => {
    estadoSimulada().compras.push(compra({ id: "c1" }));
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: "Compra, 200 l de Glifosato 66%" }));
    expect(screen.getByText("Total")).toBeInTheDocument();
    expect(screen.queryByText("Factura")).not.toBeInTheDocument();
  });

  it("una compra anulada no aparece", async () => {
    estadoSimulada().compras.push(compra({ id: "c1", anulada_en: `${HOY}T11:00:00-03:00`, anulada_por: "u-dueno" }));
    abrir("dueno", "/historial");
    await screen.findByRole("heading", { name: "Historial" });
    await waitFor(() => expect(screen.queryByRole("status")).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: /^Compra,/ })).not.toBeInTheDocument();
  });

  it("el ícono de compra es el mismo en Cargar datos y en Más", async () => {
    const { usuario } = abrir("dueno", "/mas");
    const opcion = await screen.findByRole("link", { name: /^Compras/ });
    expect(opcion.querySelector("[data-icono]")).toHaveAttribute("data-icono", "compra");
    await usuario.click(screen.getByRole("link", { name: "Inicio" }));
    await usuario.click(await screen.findByRole("button", { name: "Cargar datos" }));
    expect(screen.getByRole("button", { name: /^Compra/ }).querySelector("[data-icono]")).toHaveAttribute("data-icono", "compra");
  });
});
