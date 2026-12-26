// Gasoil (RF-45, decisión del 23/12/2026): lo que se compró, lo que trajeron y lo que queda a favor, con el tanque que se
// vacía. La compra se carga adentro de Cargar compra, con el precio opcional; lo que trajeron, desde "+ Cargar". Anular con
// motivo (RN-09), si trajeron de más se avisa y se guarda igual (RN-32) y sin importes para el encargado sin costos (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { CombustibleSim } from "../src/api/simulada/estado";
import { comoQueda } from "../src/pantallas/gasoil/comunes";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

// La simulada en los tests usa tipo de cambio 1000 (estado.ts, TC_SIM).

type Usuario = ReturnType<typeof abrir>["usuario"];

function pedidos(metodo: string, ruta: RegExp) {
  const vistos: { cuerpo: unknown; clave: string | null }[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) {
      vistos.push({ cuerpo: await request.clone().json().catch(() => null), clave: request.headers.get("Idempotency-Key") });
    }
  });
  return vistos;
}

const COMPRA = "/compras/nueva?que=gasoil";
const TRAJERON = "/gasoil/nuevo";
const SIN_PRECIO = { precio_litro: null, importe_total: null, tipo_cambio: null, total_usd: null, precio_litro_usd: null };

function carga(c: Partial<CombustibleSim> & { id: string }): CombustibleSim {
  return {
    tipo: "compra", proveedor: null, fecha: HOY, litros: "5000.00", moneda: "ARS", precio_litro: "2050.0000", importe_total: "10250000.00", tipo_cambio: "1000.0000",
    total_usd: "10250.00", precio_litro_usd: "2.0500", origen: "bot", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`,
    anulada_en: null, anulada_por: null, motivo_anulacion: null, ...c,
  };
}
const compra = (id: string, litros: string, fecha = HOY) => carga({ id, litros, fecha, ...SIN_PRECIO });
const entrega = (id: string, litros: string, fecha = HOY) => carga({ id, litros, fecha, tipo: "entrega", ...SIN_PRECIO });
const cargadas = (...c: CombustibleSim[]) => estadoSimulada().combustible.push(...c);

async function llenar(usuario: Usuario, litros: string, precio?: string) {
  await usuario.type(await screen.findByLabelText("Litros"), litros);
  if (precio) await usuario.type(screen.getByLabelText(/^(Precio por litro|Total de la factura)$/), precio);
}
const guardar = (usuario: Usuario, nombre = "Guardar compra") => usuario.click(screen.getByRole("button", { name: nombre }));
const historial = () => screen.findByRole("list", { name: "Gasoil comprado y traído" });
const aFavor = async () => within(await screen.findByRole("region", { name: "Gasoil a favor" }));

describe("cargar lo que trajeron", () => {
  it("solo pide fecha y litros, dice cuánto queda y lo descuenta de lo que hay a favor", async () => {
    cargadas(compra("c1", "5000.00", "2026-12-01"));
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", TRAJERON);
    expect(await screen.findByText("Tenés 5.000 litros a favor.")).toBeInTheDocument();
    expect(screen.queryByLabelText(/precio|factura|proveedor/i)).not.toBeInTheDocument();
    await llenar(usuario, "2000");
    expect(screen.getByText("Tenés 5.000 litros a favor. Con esto te quedan 3.000 litros.")).toBeInTheDocument();
    await guardar(usuario, "Guardar");

    expect(await screen.findByText(/^Listo: trajeron 2\.000 litros el /)).toBeInTheDocument();
    expect(guardados).toHaveLength(1);
    expect(guardados[0].cuerpo).toEqual({ tipo: "entrega", fecha: HOY, litros: "2000.00", moneda: "ARS", precio_litro: null, importe_total: null, proveedor: null });
    expect(guardados[0].clave).toBeTruthy();
    await usuario.click(screen.getByRole("link", { name: "Ver el gasoil" }));
    expect((await aFavor()).getByText("3.000 litros")).toBeInTheDocument();
    expect((await aFavor()).getByRole("img", { name: "Tanque lleno al 60 %" })).toBeInTheDocument();
  });

  it("si trajeron más de lo comprado avisa y deja guardar igual (RN-32)", async () => {
    cargadas(compra("c1", "3500.00"));
    const { usuario } = abrir("dueno", TRAJERON);
    await llenar(usuario, "4000");
    expect(await screen.findByText("Tenés 3.500 litros a favor: te trajeron 500 litros de más. Fijate si falta cargar una compra.")).toBeInTheDocument();
    await guardar(usuario, "Guardar igual");
    await usuario.click(await screen.findByRole("link", { name: "Ver el gasoil" }));
    const saldo = await aFavor();
    expect(saldo.getByText("Trajeron de más")).toBeInTheDocument();
    expect(saldo.getByText("500 litros")).toBeInTheDocument();
    expect(saldo.getByRole("img", { name: "Tanque vacío" })).toBeInTheDocument();
    expect(saldo.getByText("Te trajeron más de lo que figura comprado. Fijate si falta cargar una compra.")).toBeInTheDocument();
  });

  it("con un número que no se entiende no calcula nada y lo dice en su campo, sin pedir nada al backend", async () => {
    cargadas(compra("c1", "5000.00"));
    const alBackend = pedidos("POST", /^\/api\/combustible/);
    const { usuario } = abrir("dueno", TRAJERON);
    await screen.findByText("Tenés 5.000 litros a favor.");
    await guardar(usuario, "Guardar");
    expect(screen.getByText("Escribí los litros, por ejemplo 2000.")).toBeInTheDocument();
    await llenar(usuario, "2.000");
    expect(screen.queryByText(/Con esto/)).not.toBeInTheDocument();
    await guardar(usuario, "Guardar");
    expect(screen.getByText(/¿2\.000 son miles\?/)).toBeInTheDocument();
    expect(screen.getByLabelText("Litros")).toBeInvalid();
    expect(alBackend).toHaveLength(0);
  });

  it("si no se pudo leer lo que hay a favor, se carga igual", async () => {
    servidor.use(http.get("*/api/combustible", () => HttpResponse.json({ error: "sin_permiso", mensaje: "No." }, { status: 403 })));
    const { usuario } = abrir("dueno", TRAJERON);
    await llenar(usuario, "2000");
    await guardar(usuario, "Guardar");
    expect(await screen.findByText(/^Listo: trajeron 2\.000 litros/)).toBeInTheDocument();
  });

  it("Cargar otro abre el formulario vacío", async () => {
    const { usuario } = abrir("dueno", TRAJERON);
    await llenar(usuario, "2000");
    await guardar(usuario, "Guardar igual");
    await usuario.click(await screen.findByRole("button", { name: "Cargar otro" }));
    expect(screen.getByLabelText("Litros")).toHaveValue("");
  });
});

describe("cargar la compra, adentro de Cargar compra", () => {
  it("se elige Gasoil arriba, y el proveedor y el precio por litro quedan anotados", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", "/compras/nueva");
    expect(await screen.findByRole("form", { name: "Cargar compra" })).toBeInTheDocument();
    await usuario.click(within(screen.getByRole("group", { name: "¿Qué compraste?" })).getByRole("button", { name: "Gasoil" }));
    expect(screen.queryByRole("form", { name: "Cargar compra" })).not.toBeInTheDocument();
    const form = within(screen.getByRole("form", { name: "Cargar compra de gasoil" }));
    await usuario.type(form.getByLabelText("Proveedor (opcional)"), " YPF Agro ");
    await llenar(usuario, "5000", "2050");
    expect(screen.getByText("Con esta compra tenés 5.000 litros a favor.")).toBeInTheDocument();
    await usuario.click(form.getByRole("button", { name: "Guardar compra" }));

    expect(await screen.findByText(/Listo: compra de 5\.000 litros de gasoil el /)).toHaveTextContent("$ 2.050 por litro · total $ 10.250.000");
    expect(guardados[0].cuerpo).toEqual({ tipo: "compra", fecha: HOY, litros: "5000.00", moneda: "ARS", precio_litro: "2050.0000", importe_total: null, proveedor: "YPF Agro" });
    expect(guardados[0].clave).toBeTruthy();
    expect(estadoSimulada().combustible).toHaveLength(1);
    expect(estadoSimulada().combustible[0]).toMatchObject({ tipo: "compra", origen: "panel", total_usd: "10250.00", proveedor: "YPF Agro" });
  });

  it("cambiar entre Insumos y Gasoil no pierde lo escrito, y guardar uno deja el otro como estaba", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
    await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
    await usuario.click(screen.getByRole("button", { name: "Gasoil" }));
    await llenar(usuario, "1000");
    await usuario.click(screen.getByRole("button", { name: "Insumos" }));
    expect(screen.getByRole("group", { name: "Glifosato 66%" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Gasoil" }));
    expect(screen.getByLabelText("Litros")).toHaveValue("1000");
    await guardar(usuario);
    await usuario.click(await screen.findByRole("button", { name: "Cargar otra" }));
    expect(screen.getByLabelText("Litros")).toHaveValue("");
    await usuario.click(screen.getByRole("button", { name: "Insumos" }));
    expect(screen.getByRole("group", { name: "Glifosato 66%" })).toBeInTheDocument();
  });

  it("mientras se revisa una compra de insumos no se puede cambiar a gasoil", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
    await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
    await usuario.type(screen.getByLabelText(/^Cantidad/), "10");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    await screen.findByRole("region", { name: "Revisá antes de guardar" });
    expect(screen.queryByRole("group", { name: "¿Qué compraste?" })).not.toBeInTheDocument();
    await guardar(usuario);
    await screen.findByText(/Listo: compra del /);
    await usuario.click(screen.getByRole("button", { name: "Cargar otra" }));
    expect(screen.getByRole("group", { name: "¿Qué compraste?" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Glifosato 66%" })).not.toBeInTheDocument();
  });

  it("si ya la trajeron se marca ahí mismo y no cambia lo que hay a favor", async () => {
    cargadas(compra("c1", "3500.00"));
    const { usuario } = abrir("dueno", COMPRA);
    await llenar(usuario, "1000");
    const pregunta = within(screen.getByRole("group", { name: "¿Ya te lo trajeron?" }));
    expect(pregunta.getByRole("button", { name: "Todavía no" })).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByText("Con esta compra tenés 4.500 litros a favor.")).toBeInTheDocument();
    await usuario.click(pregunta.getByRole("button", { name: "Sí, todo" }));
    expect(screen.getByText("Seguís con 3.500 litros a favor.")).toBeInTheDocument();
    await guardar(usuario);
    await screen.findByText(/Listo: compra de 1\.000 litros/);
    expect(estadoSimulada().combustible[1]).toMatchObject({ tipo: "compra_entregada", litros: "1000.00" });
  });

  it("sin precio guarda solo los litros: es opcional y no suma a los costos (21/12/2026)", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", COMPRA);
    await llenar(usuario, "15000");
    expect(screen.getByRole("group", { name: "Precio (opcional)" })).toBeInTheDocument();
    expect(screen.getByLabelText("Precio por litro")).toHaveAccessibleDescription("Es solo para tenerlo anotado: no suma a los costos.");
    await guardar(usuario);
    expect(await screen.findByText(/Listo: compra de 15\.000 litros/)).not.toHaveTextContent("$");
    expect(guardados[0].cuerpo).toEqual({ tipo: "compra", fecha: HOY, litros: "15000.00", moneda: "ARS", precio_litro: null, importe_total: null, proveedor: null });
    await usuario.click(screen.getByRole("link", { name: "Ver el gasoil" }));
    expect((await aFavor()).getByText("15.000 litros")).toBeInTheDocument();
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("con el total de la factura manda el total y no el precio por litro", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", COMPRA);
    await usuario.click(await screen.findByRole("button", { name: "Total de la factura" }));
    await llenar(usuario, "4000", "8000000");
    await guardar(usuario);
    expect(await screen.findByText(/Listo: compra de 4\.000 litros/)).toHaveTextContent("$ 2.000 por litro · total $ 8.000.000");
    expect(guardados[0].cuerpo).toMatchObject({ precio_litro: null, importe_total: "8000000.00" });
  });

  it("en dólares guarda sin tipo de cambio", async () => {
    const { usuario } = abrir("dueno", COMPRA);
    await usuario.click(await screen.findByRole("button", { name: "Dólares" }));
    await llenar(usuario, "1000", "1,25");
    await guardar(usuario);
    expect(await screen.findByText(/Listo: compra de 1\.000 litros/)).toHaveTextContent("US$ 1,25 por litro · total US$ 1.250");
    expect(estadoSimulada().combustible[0]).toMatchObject({ moneda: "USD", tipo_cambio: null, total_usd: "1250.00" });
  });

  it("Hoy y Ayer eligen la fecha, y Ayer se guarda como ayer", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", COMPRA);
    expect(await screen.findByRole("button", { name: "Hoy" })).toHaveAttribute("aria-pressed", "true");
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    expect(screen.getByRole("button", { name: "Ayer" })).toHaveAttribute("aria-pressed", "true");
    await llenar(usuario, "100", "2000");
    await guardar(usuario);
    await screen.findByText(/Listo:/);
    expect((guardados[0].cuerpo as { fecha: string }).fecha).toBe("2026-12-02");
  });

  it("sin litros o con un precio que no se entiende, lo dice en su campo y no pide nada al backend", async () => {
    const alBackend = pedidos("POST", /^\/api\/combustible/);
    const { usuario } = abrir("dueno", COMPRA);
    await usuario.click(await screen.findByRole("button", { name: "Guardar compra" }));
    expect(screen.getByText("Escribí los litros, por ejemplo 5000.")).toBeInTheDocument();
    expect(screen.getByLabelText("Litros")).toBeInvalid();
    expect(screen.getByLabelText("Litros")).toHaveFocus();
    await llenar(usuario, "5000", "caro");
    await guardar(usuario);
    expect(screen.getByText("Escribí el precio por litro, por ejemplo 2050.")).toBeInTheDocument();
    await usuario.clear(screen.getByLabelText("Precio por litro"));
    await usuario.type(screen.getByLabelText("Precio por litro"), "2.050");
    await guardar(usuario);
    expect(screen.getByText(/¿2\.050 son miles\?/)).toBeInTheDocument();
    expect(alBackend).toHaveLength(0);
  });

  it("con un error a la vista en Insumos, el de Gasoil igual recibe el foco", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await usuario.click(await screen.findByRole("button", { name: "Revisar y guardar" }));
    await screen.findByText("Agregá al menos un producto.");
    await usuario.click(screen.getByRole("button", { name: "Gasoil" }));
    await guardar(usuario);
    expect(screen.getByLabelText("Litros")).toHaveFocus();
  });

  it("un error del backend se muestra en el campo que corresponde y no guarda", async () => {
    const { usuario } = abrir("dueno", COMPRA);
    await llenar(usuario, "0", "2050");
    await guardar(usuario);
    expect(await screen.findByText("Los litros tienen que ser más que cero.")).toBeInTheDocument();
    expect(screen.getByLabelText("Litros")).toBeInvalid();
    expect(estadoSimulada().combustible).toHaveLength(0);
  });

  it("un corte al guardar avisa que no sabe si se guardó, y al reintentar usa la misma clave contra duplicados", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    servidor.use(http.post("*/api/combustible", () => HttpResponse.error(), { once: true }));
    const { usuario } = abrir("dueno", COMPRA);
    await llenar(usuario, "5000", "2050");
    await guardar(usuario);
    expect(await screen.findByText(/No sabemos si se guardó/)).toBeInTheDocument();
    await guardar(usuario);
    await screen.findByText(/Listo: compra de 5\.000 litros/);
    expect(guardados).toHaveLength(2);
    expect(guardados[0].clave).toBe(guardados[1].clave);
    expect(estadoSimulada().combustible).toHaveLength(1);
  });
});

describe("cuánto queda a favor", () => {
  it.each([
    ["recién comprado", [compra("c1", "60000.00")], "Tenés a favor", "60.000 litros", "Tanque lleno al 100 %"],
    ["trajeron una parte", [compra("c1", "60000.00", "2026-12-01"), entrega("e1", "15000.00")], "Tenés a favor", "45.000 litros", "Tanque lleno al 75 %"],
    ["queda un resto mínimo: no se ve vacío", [compra("c1", "60000.00", "2026-12-01"), entrega("e1", "59999.00")], "Tenés a favor", "1 litro", "Tanque lleno al 1 %"],
    ["trajeron todo", [compra("c1", "5000.00", "2026-12-01"), entrega("e1", "5000.00")], "Tenés a favor", "0 litros", "Tanque vacío"],
    ["trajeron de más", [compra("c1", "5000.00", "2026-12-01"), entrega("e1", "6500.00")], "Trajeron de más", "1.500 litros", "Tanque vacío"],
    ["se compró de nuevo con un resto: el tanque se llena otra vez", [compra("c1", "5000.00", "2026-11-01"), entrega("e1", "4000.00", "2026-11-10"), compra("c2", "3000.00")], "Tenés a favor", "4.000 litros", "Tanque lleno al 100 %"],
  ])("%s", async (_, cargas, rotulo, litros, tanque) => {
    cargadas(...cargas);
    abrir("dueno", "/gasoil");
    const saldo = await aFavor();
    expect(saldo.getByText(rotulo).nextSibling).toHaveTextContent(new RegExp(`^${litros.replace(".", "\\.")}$`));
    const dibujo = saldo.getByRole("img", { name: tanque });
    const nivel = Number(/(\d+) %/.exec(tanque)?.[1] ?? 0) / 100;
    expect(dibujo.querySelector<HTMLElement>(".tanque__gasoil")!.style.transform).toBe(`scaleX(${nivel && Math.max(0.04, nivel)})`);
  });

  it.each([
    ["10000.00", ["0", "2.500", "5.000", "7.500", "10.000"]],
    ["7301.50", ["0", "1.825", "3.651", "5.476", "7.302"]],
  ])("con %s litros comprados, la escala del tanque va de a un cuarto", async (litros, escala) => {
    cargadas(compra("c1", litros, "2026-12-01"), entrega("e1", "4000.00"));
    abrir("dueno", "/gasoil");
    await aFavor();
    expect([...document.querySelectorAll(".tanque__escala span")].map((x) => x.textContent)).toEqual(escala);
  });

  it("sin ninguna compra no hay escala", async () => {
    abrir("dueno", "/gasoil");
    expect((await aFavor()).getByRole("img", { name: "Tanque vacío" })).toBeInTheDocument();
    expect(document.querySelector(".tanque__escala")).toBeNull();
  });

  it("dice cuánto se compró y cuánto trajeron, que no es lo que hay en el tanque, y ofrece cargar las dos cosas", async () => {
    cargadas(compra("c1", "5000.00", "2026-12-01"), entrega("e1", "2000.00"), carga({ id: "x1", tipo: "compra_entregada", litros: "1000.00", fecha: "2026-11-01" }));
    abrir("dueno", "/gasoil");
    const saldo = await aFavor();
    expect(saldo.getByText("Compraste 6.000 litros y te trajeron 3.000 litros.")).toBeInTheDocument();
    expect(saldo.getByText("Es lo que falta que te traigan, no lo que hay en el tanque del campo.")).toBeInTheDocument();
    expect(saldo.getByRole("link", { name: "Me trajeron gasoil" })).toHaveAttribute("href", "/gasoil/nuevo");
    expect(saldo.getByRole("link", { name: "Cargar una compra" })).toHaveAttribute("href", "/compras/nueva?que=gasoil");
  });

  it("el botón de la compra abre Cargar compra ya en Gasoil y vuelve acá", async () => {
    const { usuario } = abrir("dueno", "/gasoil");
    await usuario.click(await screen.findByRole("link", { name: "Cargar una compra" }));
    expect(await screen.findByRole("form", { name: "Cargar compra de gasoil" })).toBeInTheDocument();
    await usuario.click(within(screen.getByRole("heading", { name: "Cargar compra" }).closest("header")!).getByRole("link", { name: "Gasoil" }));
    expect(await screen.findByRole("heading", { name: "Gasoil" })).toBeInTheDocument();
  });

  it("sin cargas invita a cargar una compra", async () => {
    abrir("dueno", "/gasoil");
    const saldo = await aFavor();
    expect(saldo.getByText("0 litros")).toBeInTheDocument();
    expect(saldo.getByText("Cargá una compra y acá ves cuánto falta que te traigan.")).toBeInTheDocument();
    expect(screen.getByText("No hay gasoil cargado en los últimos 12 meses.")).toBeInTheDocument();
  });

  it("si falla, lo dice y deja reintentar", async () => {
    // Un 403 no se reintenta solo: el error queda a la vista de entrada.
    servidor.use(http.get("*/api/combustible", () => HttpResponse.json({ error: "sin_permiso", mensaje: "No pudimos cargar el gasoil." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/gasoil");
    expect(await screen.findByText(/No pudimos cargar el gasoil\./)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("No hay gasoil cargado en los últimos 12 meses.")).toBeInTheDocument();
  });

  it("está en Más junto con Compras, que dice cuánto hay a favor; se pasa de una a la otra y volver sigue yendo a Más", async () => {
    cargadas(compra("c1", "5000.00", "2026-12-01"));
    const { usuario } = abrir("encargado", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^Compras y gasoil.*5\.000\slitros de gasoil a favor/ }));
    const solapas = () => within(screen.getByRole("navigation", { name: "Compras y gasoil" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Compras" })).toBeInTheDocument();
    expect(solapas().getByRole("link", { name: "Compras" })).toHaveAttribute("aria-current", "page");
    await usuario.click(solapas().getByRole("link", { name: "Gasoil" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Gasoil" })).toBeInTheDocument();
    expect(solapas().getByRole("link", { name: "Gasoil" })).toHaveAttribute("aria-current", "page");
    expect(document.querySelector(".pantalla__volver")).toHaveTextContent("Más");
  });
});

describe("el historial, que se va descontando", () => {
  it("lo más nuevo primero, con lo que sumó o restó cada carga y lo que quedaba después", async () => {
    cargadas(
      compra("c1", "5000.00", "2026-11-20"), entrega("e1", "3000.00", "2026-11-25"), entrega("e2", "2000.00", "2026-11-28"),
      entrega("e3", "500.00", "2026-11-30"), carga({ id: "x1", tipo: "compra_entregada", litros: "1000.00", fecha: "2026-12-01", proveedor: "YPF", ...SIN_PRECIO }),
      compra("c2", "4000.00"), compra("viejo", "0.50", "2025-01-10"), entrega("viejo-2", "0.50", "2025-01-11"),
    );
    abrir("dueno", "/gasoil");
    const filas = within(await historial()).getAllByRole("listitem");
    expect(filas.map((f) => f.querySelector(".lista__principal")!.textContent)).toEqual([
      "Compraste 4.000\u00a0litros", "Compraste y te trajeron 1.000\u00a0litros", "Te trajeron 500\u00a0litros", "Te trajeron 2.000\u00a0litros", "Te trajeron 3.000\u00a0litros", "Compraste 5.000\u00a0litros",
    ]);
    expect(filas.map((f) => f.querySelector(".carga__cambio")!.textContent!.replace("\u00a0", " "))).toEqual(["+4.000 litros", "sin cambio", "−500 litros", "−2.000 litros", "−3.000 litros", "+5.000 litros"]);
    expect(filas.map((f) => f.querySelector(".carga__queda")!.textContent!.replace("\u00a0", " ")))
      .toEqual(["quedan 3.500 litros", "500 litros de más", "500 litros de más", "no queda nada", "quedan 2.000 litros", "quedan 5.000 litros"]);
    expect(filas[0]).toHaveTextContent("hoy");
    expect(filas[1]).toHaveTextContent("YPF");
  });

  it("al tocar una carga se ve quién la cargó y el precio anotado, que no suma a los costos", async () => {
    cargadas(carga({ id: "g1", proveedor: "YPF Agro" }));
    const { usuario } = abrir("dueno", "/gasoil");
    await usuario.click(await screen.findByRole("button", { name: /^Compraste 5\.000\slitros hoy, quedan 5\.000\slitros/ }));
    expect(screen.getByText("Precio por litro").nextSibling).toHaveTextContent("$ 2.050");
    expect(screen.getByText("Total").nextSibling).toHaveTextContent("$ 10.250.000");
    expect(screen.getByText("Proveedor").nextSibling).toHaveTextContent("YPF Agro");
    expect(screen.getByText("Cargó").nextSibling).toHaveTextContent("Juan Pérez · por WhatsApp");
    expect(screen.getByText("El precio es solo informativo: no suma a los costos.")).toBeInTheDocument();
    expect(screen.getByText(/US\$ 10\.250 anotados, no suman a los costos/)).toBeInTheDocument();
  });
});

describe("anular gasoil", () => {
  async function anular(usuario: Usuario, fila: RegExp, motivo?: string) {
    await usuario.click(await screen.findByRole("button", { name: fila }));
    await usuario.click(screen.getByRole("button", { name: "Anular esta carga" }));
    const dialogo = within(screen.getByRole("dialog"));
    if (motivo) await usuario.type(dialogo.getByLabelText("Motivo (opcional)"), motivo);
    await usuario.click(dialogo.getByRole("button", { name: "Anular" }));
  }

  it("el dueño anula una entrega con motivo: la fila desaparece y esos litros vuelven a quedar a favor", async () => {
    cargadas(compra("c1", "5000.00", "2026-12-01"), entrega("e1", "2000.00"));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/gasoil");
    await anular(usuario, /^Te trajeron 2\.000\slitros/, "estaba repetida");
    expect(await screen.findByText(/^Listo: anulaste los 2\.000 litros que trajeron el /)).toBeInTheDocument();
    await waitFor(async () => expect((await aFavor()).getByText("5.000 litros")).toBeInTheDocument());
    expect(within(await historial()).getAllByRole("listitem")).toHaveLength(1);
    expect(anulaciones[0].cuerpo).toEqual({ motivo: "estaba repetida" });
    expect(estadoSimulada().combustible[1]).toMatchObject({ anulada_por: "u-dueno", motivo_anulacion: "estaba repetida" });
  });

  it("sin motivo manda nulo, nunca vacío", async () => {
    cargadas(carga({ id: "g1" }));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/gasoil");
    await anular(usuario, /^Compraste/);
    await screen.findByText(/^Listo: anulaste la compra de 5\.000 litros del /);
    expect(anulaciones[0].cuerpo).toEqual({ motivo: null });
  });

  it("el encargado solo puede anular lo que cargó él", async () => {
    cargadas(compra("ajena", "5000.00"), { ...entrega("propia", "800.00"), creado_por: "u-encargado", origen: "panel" });
    const { usuario } = abrir("encargado", "/gasoil");
    await usuario.click(await screen.findByRole("button", { name: /^Compraste/ }));
    expect(screen.queryByRole("button", { name: "Anular esta carga" })).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: /^Te trajeron 800\slitros/ }));
    expect(screen.getByRole("button", { name: "Anular esta carga" })).toBeInTheDocument();
  });

  it("si otra persona ya la anuló, lo dice en el diálogo", async () => {
    cargadas(carga({ id: "g1" }));
    const { usuario } = abrir("dueno", "/gasoil");
    await screen.findByRole("button", { name: /^Compraste/ });
    estadoSimulada().combustible[0].anulada_en = "ya";
    await anular(usuario, /^Compraste/);
    expect(await screen.findByText("La carga de combustible no existe o ya está anulada.")).toBeInTheDocument();
  });
});

describe("gasoil por rol (RB-18)", () => {
  it("el encargado sin costos ve los litros a favor y no ve ningún importe, ni acá, ni en Compras, ni en el Historial", async () => {
    cargadas(carga({ id: "g1" }));
    const sinImportes = () => {
      expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();
      expect(screen.queryByText("Precio por litro")).not.toBeInTheDocument();
    };
    const primera = abrir("encargado", "/gasoil");
    await primera.usuario.click(await screen.findByRole("button", { name: /^Compraste 5\.000\slitros/ }));
    expect((await aFavor()).getByText("5.000 litros")).toBeInTheDocument();
    sinImportes();
    primera.unmount();
    const segunda = abrir("encargado", "/compras");
    expect(await screen.findByRole("list", { name: "Compras cargadas" })).toHaveTextContent("5.000 litros de gasoil");
    sinImportes();
    segunda.unmount();
    const { usuario } = abrir("encargado", "/historial");
    await usuario.click(await screen.findByRole("button", { name: "Compra de gasoil, 5.000\u00a0litros" }));
    sinImportes();
  });

  it("el encargado sin costos carga la compra igual: puede poner el precio, pero lo guardado no se lo muestra", async () => {
    const { usuario } = abrir("encargado", COMPRA);
    await llenar(usuario, "5000", "2050");
    await guardar(usuario);
    expect(await screen.findByText(/Listo: compra de 5\.000 litros/)).not.toHaveTextContent("$");
    expect(estadoSimulada().combustible[0]).toMatchObject({ precio_litro: "2050.0000", creado_por: "u-encargado" });
  });

  it("el encargado con costos habilitados ve los importes", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    cargadas(carga({ id: "g1" }));
    const { usuario } = abrir("encargado", "/gasoil");
    await usuario.click(await screen.findByRole("button", { name: /^Compraste/ }));
    expect(screen.getByText("Total").nextSibling).toHaveTextContent("$ 10.250.000");
    expect(screen.getByText(/US\$ 10\.250 anotados/)).toBeInTheDocument();
  });

  it("aunque el backend mandara importes, el encargado sin costos no los ve", async () => {
    servidor.use(http.get("*/api/combustible", () => HttpResponse.json({
      desde: "2025-12-04", hasta: HOY, comprado: "5000.00", traido: "0.00", total_usd: "10250.00",
      saldo: { a_favor: "5000.00", comprado: "5000.00", traido: "0.00", tope: "5000.00", nivel: 100 },
      cargas: [{ id: "g1", tipo: "compra", proveedor: null, saldo: "5000.00", fecha: HOY, litros: "5000.00", moneda: "ARS", precio_litro: "2050.0000", importe_total: "10250000.00", total_usd: "10250.00",
        origen: "bot", creado_por: { id: "u-dueno", nombre: "Juan Pérez" }, creado_en: `${HOY}T10:00:00-03:00`, puede_anular: false }],
    })));
    const { usuario } = abrir("encargado", "/gasoil");
    await usuario.click(await screen.findByRole("button", { name: /^Compraste/ }));
    expect(screen.getByText("Cargó")).toBeInTheDocument();
    expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();
  });
});

describe("gasoil en Compras", () => {
  it("la compra de gasoil aparece con las de insumos y se anula ahí; lo que trajeron no, y el total es solo de insumos", async () => {
    cargadas(carga({ id: "g1", proveedor: "YPF Agro" }), entrega("e1", "700.00"));
    estadoSimulada().compras.push({
      id: "c1", fecha: "2026-12-01", moneda: "USD", proveedor: null, tipo_cambio: null, monto_ars: null, total_usd: "840.00",
      items: [{ producto_id: "pr-1", cantidad: "200.000", precio_unitario: "4.2000", precio_unitario_usd: "4.2000", precio_de_referencia: false, referencia_anterior: "4.2000" }],
      origen: "bot", creado_por: "u-dueno", creado_en: "2026-12-01T10:00:00-03:00", anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    const { usuario } = abrir("dueno", "/compras");
    const filas = within(await screen.findByRole("list", { name: "Compras cargadas" })).getAllByRole("listitem");
    expect(filas).toHaveLength(2);
    expect(filas[0]).toHaveTextContent("5.000 litros de gasoil");
    expect(filas[0]).toHaveTextContent("YPF Agro");
    expect(filas[0]).toHaveTextContent("$ 2.050 por litro · total $ 10.250.000");
    expect(filas[1]).toHaveTextContent("200 l de Glifosato 66%");
    expect(screen.getByText("Últimos 30 días: US$ 840 en insumos")).toBeInTheDocument();

    await usuario.click(screen.getByRole("button", { name: /^Anular la compra de 5\.000\slitros/ }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/^Listo: anulaste la compra de 5\.000 litros del /)).toBeInTheDocument();
    expect(estadoSimulada().combustible[0].anulada_por).toBe("u-dueno");
    expect(estadoSimulada().compras[0].anulada_en).toBeNull();
    await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(1));
  });
});

describe("gasoil en el Historial", () => {
  it.each([
    ["compra", "Compra de gasoil"], ["entrega", "Gasoil que trajeron"], ["compra_entregada", "Compra de gasoil, ya traído"],
  ] as const)("%s dice qué es, con su ícono", async (tipo, titulo) => {
    cargadas(carga({ id: "g1", tipo, ...SIN_PRECIO }));
    abrir("dueno", "/historial");
    const fila = await screen.findByRole("button", { name: `${titulo}, 5.000\u00a0litros` });
    expect(fila.querySelector("[data-icono]")).toHaveAttribute("data-icono", "gasoil");
  });

  it("se amplía y se anula desde ahí", async () => {
    cargadas(carga({ id: "g1" }));
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: "Compra de gasoil, 5.000\u00a0litros" }));
    expect(screen.getByText("Precio por litro").nextSibling).toHaveTextContent("$ 2.050");
    expect(screen.getByRole("link", { name: "Ver todo el gasoil" })).toHaveAttribute("href", "/gasoil");
    await usuario.click(screen.getByRole("button", { name: "Anular esta carga" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste la compra de 5\.000 litros del /)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Compra de gasoil, 5.000\u00a0litros" })).not.toBeInTheDocument());
  });
});

// Las mismas cuentas y los mismos casos que el bot (backend/micampo/bot/cargas/combustible.py).
describe("cómo queda el saldo", () => {
  it.each([
    ["compra", "3500.00", "5000", "Con esta compra tenés 8.500 litros a favor.", false],
    ["compra", "-500.00", "500", "Con esta compra no te queda nada a favor: ya te la trajeron toda.", false],
    ["compra", "-900.00", "500", "Aun con esta compra, trajeron 400 litros de más. Fijate si falta cargar otra.", true],
    ["entrega", "3500.00", "2000", "Tenés 3.500 litros a favor. Con esto te quedan 1.500 litros.", false],
    ["entrega", "3500.00", "3500", "Tenés 3.500 litros a favor. Con esto no te queda nada.", false],
    ["entrega", "0.30", "0.1", "Tenés 0,3 litros a favor. Con esto te quedan 0,2 litros.", false],
    ["entrega", "3500.00", "4000", "Tenés 3.500 litros a favor: te trajeron 500 litros de más. Fijate si falta cargar una compra.", true],
    ["entrega", "0.00", "100", "No tenés gasoil a favor. Fijate si falta cargar una compra.", true],
    ["entrega", "-100.00", "100", "Con esto ya son 200 litros que trajeron de más. Fijate si falta cargar una compra.", true],
    ["compra_entregada", "3500.00", "100", "Seguís con 3.500 litros a favor.", false],
  ] as const)("%s con %s a favor y %s l", (tipo, aFavorAntes, cuantos, texto, deMas) => {
    const r = comoQueda(tipo, aFavorAntes, cuantos)!;
    expect(r.texto.replaceAll("\u00a0", " ")).toBe(texto);
    expect(r.deMas).toBe(deMas);
  });

  it("comprado y traído sin nada a favor no dice nada", () => expect(comoQueda("compra_entregada", "0.00", "100")).toBeNull());
});
