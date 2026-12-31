// Orden para el plaguero (mejoras de diciembre, punto B; 23/12/2026): armarla, copiarla, bajar el PDF, marcarla como hecha
// (que carga la labor) y anularla (RN-09). Sin importes: la arman y la ven el dueño y el encargado (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OrdenSim } from "../src/api/simulada/estado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, elegirLote, ponerProducto } from "./abrir";
import { HOY, servidor } from "./preparar";

const AYER = "2026-12-02";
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

/** El ejemplo del diseño: 80 ha con tanque de 3.000 y caldo de 100, con glifosato, sulfentrazone y aceite. */
function ejemplo(cambios: Partial<OrdenSim> = {}) {
  const e = estadoSimulada();
  const base = { catalogo_id: null, categoria: "herbicida", unidad: "l", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: "5.0000" } as const;
  if (!e.productos.some((p) => p.id === "pr-aceite")) {
    e.productos.push({ ...base, id: "pr-sulf", nombre: "Sulfentrazone", stock: "200.000" }, { ...base, id: "pr-aceite", nombre: "Aceite metilado", stock: "0.000" });
  }
  const orden: OrdenSim = {
    id: "or-1", numero: 1, fecha: HOY, lote_id: "lo-2", ha: "80", equipo: "mosquito", tanque: "3000", caldo: "100",
    insumos: [{ producto_id: "pr-1", dosis_ha: "2.5" }, { producto_id: "pr-sulf", dosis_ha: "1" }, { producto_id: "pr-aceite", dosis_ha: "1" }],
    labor_id: null, origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...cambios,
  };
  e.ordenes.push(orden);
  return orden;
}

/** Lo que muestra la tabla de las tachadas, renglón por renglón. */
const tabla = () => within(screen.getByRole("table", { name: "Qué va en cada tachada" })).getAllByRole("row")
  .map((f) => [...f.children].map((c) => c.textContent));

describe("armar una orden", () => {
  const campo = (etiqueta: string) => screen.getByLabelText(etiqueta);
  const crear = (u: Usuario) => u.click(screen.getByRole("button", { name: "Crear orden" }));
  const equipo = () => within(screen.getByRole("region", { name: "Orden para el plaguero" }));
  const cambiarEquipo = (u: Usuario) => u.click(equipo().getByRole("button", { name: /^Cambiar/ }));
  const buscador = () => within(screen.getByRole("dialog", { name: "Buscar un producto" }));
  const abrirBuscador = async (u: Usuario) => u.selectOptions(await screen.findByLabelText(/^(Elegí un|Agregar otro) producto$/), "buscar");
  /** Los productos puestos, con su dosis. */
  const puestos = () => screen.queryAllByLabelText(/^Dosis por ha de /).map((x) => `${x.closest(".mezcla")!.getAttribute("aria-label")} ${(x as HTMLInputElement).value}`);
  const conTanque = () => { estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" }; };

  async function formulario(rol: "dueno" | "encargado" = "dueno") {
    const { usuario } = abrir(rol, "/ordenes/nueva");
    await screen.findByRole("option", { name: /^Lote 2 / }, { timeout: 5000 });
    return usuario;
  }

  it("se elige el lote y los productos, y se crea ahí mismo: el tanque y el caldo ya están", async () => {
    conTanque();
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    expect(screen.queryByRole("button", { name: "Crear orden" })).not.toBeInTheDocument();
    await elegirLote(usuario, "lo-2");
    expect(screen.getByRole("region", { name: "Dónde" })).toHaveTextContent(/80\shaEl lote entero/);
    await ponerProducto(usuario, "pr-1");
    await ponerProducto(usuario, "pr-2", "3");
    expect(puestos()).toEqual(["Glifosato 66% 2,5", "Urea granulada 3"]);
    expect(equipo().getByText("Mosquito")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Orden para el plaguero" })).toHaveTextContent(/Tanque de 3\.000\slCaldo de 100\sl\/ha/);
    expect(equipo().getByText("Son 2 tachadas de 30 ha y 1 de 20 ha")).toBeInTheDocument();
    await crear(usuario);
    expect(await screen.findByRole("heading", { level: 1, name: "Orden 001" })).toBeInTheDocument();
    expect(screen.getByText("Pendiente")).toBeInTheDocument();
    expect(guardadas).toHaveLength(1);
    expect(guardadas[0].clave).toBeTruthy();
    expect(guardadas[0].cuerpo).toEqual({
      lote_id: "lo-2", ha: "80", equipo: "mosquito", tanque: "3000", caldo: "100",
      insumos: [{ producto_id: "pr-1", catalogo_id: null, dosis_ha: "2.5" }, { producto_id: "pr-2", catalogo_id: null, dosis_ha: "3" }],
    });
    // No mueve stock ni costos: solo la labor lo hace.
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("la primera vez el tanque y el caldo van vacíos, con un ejemplo que nunca se usa; al crearla quedan para las próximas", async () => {
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await ponerProducto(usuario, "pr-1");
    await crear(usuario);
    expect(screen.getByText("Escribí de cuántas ha es cada tachada.")).toBeInTheDocument();
    await usuario.click(await screen.findByRole("button", { name: "Poner tanque y caldo (opcional)" }));
    expect(await screen.findByLabelText("Tanque en litros")).toHaveValue("");
    expect(campo("Tanque en litros")).toHaveAttribute("placeholder", "Ej.: 3000");
    expect(campo("Caldo en litros por ha")).toHaveAttribute("placeholder", "Ej.: 100");
    expect(screen.getByText("Si los ponés, quedan para las próximas órdenes.")).toBeInTheDocument();
    expect(screen.queryByText(/^Son /)).not.toBeInTheDocument();
    await usuario.type(campo("Tanque en litros"), "2500");
    await crear(usuario);
    expect(campo("Caldo en litros por ha")).toHaveAccessibleDescription(/Escribí los litros de caldo por ha\./);
    expect(estadoSimulada().ordenes).toHaveLength(0);
    await usuario.type(campo("Caldo en litros por ha"), "80");
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(estadoSimulada().equipos).toEqual({ mosquito: { tanque: "2500", caldo: "80" } });
  });

  it("al encargado le dice quién deja cargados el tanque y el caldo", async () => {
    const usuario = await formulario("encargado");
    await ponerProducto(usuario, "pr-1");
    await usuario.click(await screen.findByRole("button", { name: "Poner tanque y caldo (opcional)" }));
    expect(await screen.findByText("El dueño puede dejarlos puestos en Valores de referencia.")).toBeInTheDocument();
  });

  it("con el dron van los del dron; lo que se cambia vale solo para esa orden", async () => {
    estadoSimulada().equipos = { mosquito: { tanque: "3000", caldo: "100" }, dron: { tanque: "40", caldo: "12.5" } };
    const usuario = await formulario();
    await elegirLote(usuario, "lo-3");
    await ponerProducto(usuario, "pr-1", "1");
    await cambiarEquipo(usuario);
    expect(campo("Tanque en litros")).toHaveValue("3000");
    expect(screen.getByText("Salen de Valores de referencia. Si los cambiás acá, valen solo para esta orden.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Dron contratado" }));
    expect(campo("Tanque en litros")).toHaveValue("40");
    expect(campo("Caldo en litros por ha")).toHaveValue("12,5");
    await usuario.clear(campo("Caldo en litros por ha"));
    await usuario.type(campo("Caldo en litros por ha"), "10");
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(estadoSimulada().ordenes[0]).toMatchObject({ equipo: "dron", tanque: "40", caldo: "10", ha: "50" });
    expect(estadoSimulada().equipos.dron).toEqual({ tanque: "40", caldo: "12.5" });
  });

  it("dice qué falta, junto a cada dato y sin mandar nada: toda orden lleva un lote", async () => {
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await ponerProducto(usuario, "pr-2");
    await crear(usuario);
    expect(campo("Lote")).toBeInvalid();
    expect(screen.getByText("Elegí el lote.")).toBeInTheDocument();
    expect(campo("Dosis por ha de Urea granulada")).toHaveAccessibleDescription("Escribí la dosis, por ejemplo 2,5.");
    await elegirLote(usuario, "lo-2");
    expect(screen.queryByText("Elegí el lote.")).not.toBeInTheDocument();
    await usuario.click(await screen.findByRole("button", { name: "Poner tanque y caldo (opcional)" }));
    await usuario.type(campo("Tanque en litros"), "3.000");
    expect(screen.getByText("¿3.000 son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.")).toBeInTheDocument();
    await crear(usuario);
    expect(guardadas).toHaveLength(0);
  });

  it("las tachadas se dicen por sus ha, sin hablar de litros: 2 de 30 y una de 20", async () => {
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await ponerProducto(usuario, "pr-1");
    await usuario.type(campo("Cuántas tachadas"), "2");
    await usuario.type(campo("De cuántas ha"), "30");
    expect(equipo().getByText("Las tachadas suman 60 ha y la orden es de 80.")).toBeInTheDocument();
    await crear(usuario);
    expect(guardadas).toHaveLength(0);
    await usuario.click(screen.getByRole("button", { name: "Agregar otra medida" }));
    await usuario.type(campo("Cuántas tachadas, medida 2"), "1");
    await usuario.type(campo("De cuántas ha, medida 2"), "20");
    expect(equipo().getByText("Son 2 tachadas de 30 ha y 1 de 20 ha")).toBeInTheDocument();
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(guardadas[0].cuerpo).toMatchObject({ tanque: null, caldo: null, tachadas: [{ cantidad: "2", ha: "30" }, { cantidad: "1", ha: "20" }] });
    const tabla = within(screen.getByRole("table", { name: "Qué va en cada tachada" }));
    expect(tabla.getAllByRole("columnheader").map((x) => x.textContent)).toEqual(["Producto", "De 30 ha", "De 20 ha", "Total"]);
    expect(tabla.getByRole("row", { name: /Glifosato/ })).toHaveTextContent(/75 l50 l200 l/);
    expect(screen.getByText("Agua: hasta completar cada tachada.")).toBeInTheDocument();
    expect(estadoSimulada().equipos).toEqual({});
  });

  it("de un producto se puede decir cuánto va por tachada, y el total sale de cuántas son", async () => {
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await ponerProducto(usuario, "pr-1");
    await ponerProducto(usuario, "pr-2", "3");
    await usuario.click(within(screen.getByRole("group", { name: "Cómo decís cuánto va de Urea granulada" })).getByRole("button", { name: "Por tachada" }));
    expect(campo("Por tachada de Urea granulada")).toHaveValue("");
    await usuario.type(campo("Por tachada de Urea granulada"), "30");
    await usuario.type(campo("Cuántas tachadas"), "2");
    await usuario.type(campo("De cuántas ha"), "40");
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(guardadas[0].cuerpo).toMatchObject({ insumos: [
      { producto_id: "pr-1", catalogo_id: null, dosis_ha: "2.5" }, { producto_id: "pr-2", catalogo_id: null, dosis_ha: null, por_tachada: "30" }] });
    const tabla = within(screen.getByRole("table", { name: "Qué va en cada tachada" }));
    expect(tabla.getByRole("row", { name: /Urea/ })).toHaveTextContent(/30 kg por tachada\s*30 kg60 kg/);
    expect(estadoSimulada().ordenes[0].insumos[1]).toMatchObject({ dosis_ha: "0.75", por_tachada: "30" });
  });

  it("con el tanque cargado, unas tachadas más grandes bajan el caldo y no lo mandan como dicho", async () => {
    conTanque();
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await ponerProducto(usuario, "pr-1");
    await usuario.type(campo("De cuántas ha"), "40");
    expect(equipo().getByText("Son 2 tachadas de 40 ha")).toBeInTheDocument();
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(guardadas[0].cuerpo).toMatchObject({ tanque: null, caldo: null, tachadas: [{ cantidad: null, ha: "40" }] });
    expect(screen.getByText("75 l/ha")).toBeInTheDocument();
  });

  it("si los productos no entran en el caldo lo dice mientras se escribe y no la crea", async () => {
    conTanque();
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await ponerProducto(usuario, "pr-1", "250");
    expect(await equipo().findByText("Los productos suman 250 litros por ha y el caldo es de 100. Revisá las dosis o el caldo.")).toBeInTheDocument();
    await crear(usuario);
    expect(guardadas).toHaveLength(0);
  });

  it("para hacer una parte se escriben las ha; más que las del lote, el error del backend queda junto al dato", async () => {
    conTanque();
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await usuario.click(screen.getByRole("button", { name: "Hacer una parte" }));
    expect(campo("Hectáreas a hacer")).toHaveFocus();
    await usuario.clear(campo("Hectáreas a hacer"));
    await usuario.type(campo("Hectáreas a hacer"), "81");
    await ponerProducto(usuario, "pr-1", "1");
    await crear(usuario);
    expect(await screen.findByText("El lote tiene 80 ha limpias.", { selector: ".campo__error" })).toBeInTheDocument();
    expect(campo("Hectáreas a hacer")).toBeInvalid();
    await usuario.clear(campo("Hectáreas a hacer"));
    await usuario.type(campo("Hectáreas a hacer"), "30");
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(estadoSimulada().ordenes[0].ha).toBe("30");
  });

  it("al cambiar de lote van las ha enteras del otro", async () => {
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await usuario.click(screen.getByRole("button", { name: "Hacer una parte" }));
    await usuario.type(campo("Hectáreas a hacer"), "1");
    await elegirLote(usuario, "lo-1");
    expect(screen.getByRole("region", { name: "Dónde" })).toHaveTextContent(/120\shaEl lote entero/);
  });

  it("la lista no ofrece semillas ni lo que va por unidad, ni el que ya está; Sacar lo devuelve", async () => {
    estadoSimulada().productos.push({ id: "pr-soja", catalogo_id: null, nombre: "Soja DM 46i20", categoria: "semilla", unidad: "bolsa", cultivo_id: "cu-1", kg_por_bolsa: "40.00", semillas_por_bolsa: null, precio: null, stock: "120.000" });
    const usuario = await formulario();
    expect(screen.queryByRole("option", { name: /^Soja DM/ })).not.toBeInTheDocument();
    await ponerProducto(usuario, "pr-1");
    expect(screen.queryByRole("option", { name: /^Glifosato 66%/ })).not.toBeInTheDocument();
    await abrirBuscador(usuario);
    await usuario.type(buscador().getByLabelText("Buscar producto"), "Glifosato 66");
    expect(await buscador().findByText("Glifosato 66% ya está puesto.")).toBeInTheDocument();
    await usuario.clear(buscador().getByLabelText("Buscar producto"));
    await usuario.type(buscador().getByLabelText("Buscar producto"), "soja");
    expect(await buscador().findByText(/se cuenta en bolsas: en una orden van productos en litros o en kilos\.$/)).toBeInTheDocument();
    await usuario.click(buscador().getByRole("button", { name: "Cancelar" }));
    await usuario.click(screen.getByRole("button", { name: "Sacar Glifosato 66%" }));
    expect(puestos()).toEqual([]);
    expect(screen.getByRole("option", { name: /^Glifosato 66%/ })).toBeInTheDocument();
  });

  it("uno del catálogo se busca, entra al tocarlo y se agrega al establecimiento con la orden", async () => {
    conTanque();
    const e = estadoSimulada();
    const c = e.catalogo.find((x) => (x.unidad === "l" || x.unidad === "kg") && !e.productos.some((p) => p.catalogo_id === x.id || p.nombre === x.nombre))!;
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await abrirBuscador(usuario);
    await usuario.type(buscador().getByLabelText("Buscar producto"), c.nombre);
    await usuario.click((await buscador().findByText(c.nombre, { selector: "button span" })).closest("button")!);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await usuario.type(campo(`Dosis por ha de ${c.nombre}`), "1");
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(guardadas[0].cuerpo).toMatchObject({ insumos: [{ producto_id: null, catalogo_id: c.id, dosis_ha: "1" }] });
  });

  it("uno que no está se da de alta ahí mismo y sigue con la dosis; al encargado no se le pide el precio", async () => {
    const usuario = await formulario("encargado");
    await abrirBuscador(usuario);
    await usuario.type(buscador().getByLabelText("Buscar producto"), "Aceite mío");
    await usuario.click(await buscador().findByRole("button", { name: "No está: agregar «Aceite mío»" }));
    expect(buscador().queryByLabelText(/^Precio/)).not.toBeInTheDocument();
    await usuario.selectOptions(buscador().getByLabelText("Categoría"), "Coadyuvante");
    await usuario.selectOptions(buscador().getByLabelText("Unidad"), "Litros");
    await usuario.click(buscador().getByRole("button", { name: "Agregar producto" }));
    await usuario.type(await screen.findByLabelText("Dosis por ha de Aceite mío"), "0,5");
    expect(puestos()).toEqual(["Aceite mío 0,5"]);
    expect(screen.getByRole("group", { name: "Aceite mío" })).toHaveTextContent(/Tenés 0\sl/);
  });

  it("un producto nuevo que no va en litros ni en kilos no entra, y lo explica", async () => {
    const usuario = await formulario();
    await abrirBuscador(usuario);
    await usuario.type(buscador().getByLabelText("Buscar producto"), "Pastillas");
    await usuario.click(await buscador().findByRole("button", { name: "No está: agregar «Pastillas»" }));
    await usuario.selectOptions(buscador().getByLabelText("Categoría"), "Semilla");
    await usuario.selectOptions(await buscador().findByLabelText("Cultivo"), "Soja");
    await usuario.type(buscador().getByLabelText("Kg por bolsa"), "40");
    await usuario.click(buscador().getByRole("button", { name: "Agregar producto" }));
    expect(await buscador().findByText("Pastillas se cuenta en bolsas: en una orden van productos en litros o en kilos.")).toBeInTheDocument();
    expect(buscador().getByLabelText("Buscar producto")).toHaveValue("");
    await usuario.click(buscador().getByRole("button", { name: "Cancelar" }));
    expect(puestos()).toEqual([]);
  });

  it("si se corta al guardar, reintentar manda la misma clave y no la duplica (RNF-01)", async () => {
    conTanque();
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    servidor.use(http.post("*/api/ordenes", () => HttpResponse.error(), { once: true }));
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await ponerProducto(usuario, "pr-1", "2,5");
    await crear(usuario);
    expect(await screen.findByText(/No sabemos si se guardó/)).toBeInTheDocument();
    await crear(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(guardadas).toHaveLength(2);
    expect(guardadas[0].clave).toBe(guardadas[1].clave);
  });

  it("con algo escrito, salir pregunta antes de perderlo", async () => {
    const usuario = await formulario();
    await elegirLote(usuario, "lo-2");
    await usuario.click(screen.getByRole("link", { name: "Lotes" }));
    expect(await screen.findByRole("dialog", { name: "¿Descartar una orden sin guardar?" })).toBeInTheDocument();
  });
});

describe("ver una orden", () => {
  afterEach(() => vi.restoreAllMocks());

  it("muestra los datos y la cuenta del ejemplo del diseño, sin importes, también al encargado", async () => {
    ejemplo();
    abrir("encargado", "/ordenes/or-1");
    expect(await screen.findByRole("heading", { level: 1, name: "Orden 001" })).toBeInTheDocument();
    const datos = within(screen.getByRole("region", { name: "Datos de la orden" }));
    expect(datos.getAllByRole("term").map((t) => `${t.textContent}: ${t.nextElementSibling!.textContent}`))
      .toEqual(["Superficie: 80 ha", "Equipo: Mosquito", "Tanque: 3.000 l", "Caldo: 100 l/ha", "Fecha: Jueves 3 de diciembre"]);
    expect(tabla()).toEqual([
      ["Producto", "Llena", "Última", "Total"], ["Glifosato 66%2,5 l/ha", "75 l", "50 l", "200 l"], ["Sulfentrazone1 l/ha", "30 l", "20 l", "80 l"],
      ["Aceite metilado1 l/ha", "30 l", "20 l", "80 l"], ["Agua", "2.865 l", "1.910 l", "7.640 l"],
    ]);
    expect(document.body.textContent).not.toMatch(/US\$/);
    // No es suya: no la puede anular (RN-09).
    expect(screen.queryByRole("button", { name: "Anular orden" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Marcar como hecha" })).toBeInTheDocument();
  });

  it("sin última o sin llenas, esa columna no va", async () => {
    ejemplo({ ha: "60" });
    const { unmount } = abrir("dueno", "/ordenes/or-1");
    expect(await screen.findByText("2 tachadas de 30 ha")).toBeInTheDocument();
    expect(tabla()[0]).toEqual(["Producto", "Llena", "Total"]);
    unmount();
    estadoSimulada().ordenes[0].ha = "20";
    abrir("dueno", "/ordenes/or-1");
    expect(await screen.findByText("1 tachada de 20 ha")).toBeInTheDocument();
    expect(tabla()[0]).toEqual(["Producto", "Tachada", "Total"]);
  });

  it("copia el texto listo para el plaguero", async () => {
    ejemplo();
    const { usuario } = abrir("dueno", "/ordenes/or-1");
    await usuario.click(await screen.findByRole("button", { name: "Copiar para WhatsApp" }));
    expect(await screen.findByText("Copiado. Pegalo en el chat del plaguero.")).toBeInTheDocument();
    expect(await navigator.clipboard.readText()).toBe([
      "*Orden de pulverización*", "La Loma, Lote 2: 80 ha", "2 tachadas de 30 ha y 1 de 20 ha. Caldo: 100 l/ha", "",
      "*Tachada llena*", "Glifosato 66%: 75 l", "Sulfentrazone: 30 l", "Aceite metilado: 30 l", "Agua: 2.865 l", "",
      "*Última tachada*", "Glifosato 66%: 50 l", "Sulfentrazone: 20 l", "Aceite metilado: 20 l", "Agua: 1.910 l",
    ].join("\n"));
  });

  it("si el celular no deja copiar, muestra el texto para copiarlo a mano", async () => {
    ejemplo();
    const { usuario } = abrir("dueno", "/ordenes/or-1");
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("no"));
    await usuario.click(await screen.findByRole("button", { name: "Copiar para WhatsApp" }));
    expect((await screen.findByLabelText<HTMLTextAreaElement>("No se pudo copiar solo. Copialo de acá:")).value).toMatch(/^\*Orden de pulverización\*/);
  });

  it("baja el PDF con su nombre; si no se puede, lo dice", async () => {
    ejemplo();
    const crear = vi.fn((_: Blob) => "blob:pdf");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: crear, revokeObjectURL: vi.fn() }));
    const bajados: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { bajados.push(`${this.download} ${this.href}`); });
    const { usuario } = abrir("encargado", "/ordenes/or-1");
    await usuario.click(await screen.findByRole("button", { name: "Descargar PDF" }));
    await waitFor(() => expect(bajados).toEqual(["Orden 001.pdf blob:pdf"]));
    expect(crear.mock.calls[0][0].type).toBe("application/pdf");
    servidor.use(http.get("*/api/ordenes/:id/pdf", () => new HttpResponse("<html>", { headers: { "Content-Type": "text/html" } })));
    await usuario.click(screen.getByRole("button", { name: "Descargar PDF" }));
    expect(await screen.findByText("Algo falló del lado del sistema. Probá de nuevo en un rato.")).toBeInTheDocument();
    expect(bajados).toHaveLength(1);
    vi.unstubAllGlobals();
  });

  describe("en el celular, el PDF se comparte", () => {
    const compartir = vi.fn<(d: ShareData) => Promise<void>>();
    const bajar = vi.fn();
    async function abrirEnCelular() {
      ejemplo();
      compartir.mockReset().mockResolvedValue();
      bajar.mockReset();
      vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === "(pointer: coarse)", addEventListener: vi.fn(), removeEventListener: vi.fn() }));
      Object.assign(navigator, { share: compartir, canShare: (d: ShareData) => !!d.files?.length });
      vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(bajar);
      const { usuario } = abrir("dueno", "/ordenes/or-1");
      return { usuario, boton: await screen.findByRole("button", { name: "Compartir PDF" }) };
    }
    afterEach(() => {
      vi.unstubAllGlobals();
      for (const k of ["share", "canShare"]) Reflect.deleteProperty(navigator, k);
    });

    it("abre el menú del celular con el archivo, sin bajarlo", async () => {
      const { usuario, boton } = await abrirEnCelular();
      await usuario.click(boton);
      await waitFor(() => expect(compartir).toHaveBeenCalledTimes(1));
      const [archivo] = compartir.mock.calls[0][0].files!;
      expect([archivo.name, archivo.type]).toEqual(["Orden 001.pdf", "application/pdf"]);
      expect(bajar).not.toHaveBeenCalled();
    });

    it("cerrar el menú sin mandarlo no es un error", async () => {
      const { usuario, boton } = await abrirEnCelular();
      compartir.mockRejectedValue(new DOMException("", "AbortError"));
      await usuario.click(boton);
      await waitFor(() => expect(boton).toBeEnabled());
      expect(compartir).toHaveBeenCalledTimes(1);
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      expect(bajar).not.toHaveBeenCalled();
    });

    it("si tardó en llegar y el celular pide otro toque, lo dice y no lo vuelve a pedir", async () => {
      const pdfs = pedidos("GET", /\/pdf$/);
      const { usuario, boton } = await abrirEnCelular();
      compartir.mockRejectedValueOnce(new DOMException("", "NotAllowedError"));
      await usuario.click(boton);
      expect(await screen.findByText("El PDF está listo. Tocá de nuevo para compartirlo.")).toBeInTheDocument();
      await usuario.click(boton);
      await waitFor(() => expect(compartir).toHaveBeenCalledTimes(2));
      await waitFor(() => expect(screen.queryByText(/^El PDF está listo/)).not.toBeInTheDocument());
      expect(pdfs).toHaveLength(1);
    });
  });

  it("se anula con motivo y deja de estar en la lista", async () => {
    ejemplo();
    const { usuario } = abrir("dueno", "/ordenes/or-1");
    await usuario.click(await screen.findByRole("button", { name: "Anular orden" }));
    const dialogo = within(screen.getByRole("dialog", { name: "¿Anular la Orden 001?" }));
    await usuario.type(dialogo.getByLabelText("Motivo (opcional)"), "era otro lote");
    await usuario.click(dialogo.getByRole("button", { name: "Anular" }));
    expect(await screen.findByText("Listo: anulaste la Orden 001.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Marcar como hecha" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Copiar para WhatsApp" })).not.toBeInTheDocument();
    expect(estadoSimulada().ordenes[0]).toMatchObject({ motivo_anulacion: "era otro lote", anulada_por: "u-dueno" });
    await usuario.click(screen.getByRole("link", { name: "Órdenes" }));
    expect(await screen.findByText("No hay órdenes cargadas.")).toBeInTheDocument();
  });

  it("una que no existe o ya se anuló lo dice", async () => {
    abrir("dueno", "/ordenes/otra");
    expect(await screen.findByText("No encontramos esa orden. Puede estar anulada.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver las órdenes" })).toHaveAttribute("href", "/ordenes");
  });
});

describe("marcar como hecha", () => {
  const marcar = (u: Usuario) => u.click(screen.getByRole("button", { name: "Marcar como hecha" }));
  async function abrirla(rol: "dueno" | "encargado" = "dueno") {
    const { usuario } = abrir(rol, "/ordenes/or-1");
    await screen.findByRole("button", { name: "Marcar como hecha" });
    return usuario;
  }

  it("un toque carga la labor con lo que dice la orden, con fecha de hoy, y avisa el stock en negativo", async () => {
    ejemplo();
    const hechas = pedidos("POST", /^\/api\/ordenes\/or-1\/hecha$/);
    const usuario = await abrirla();
    expect(screen.getByText("Se carga la labor en Lote 2 con fecha de hoy y se descuentan los productos.")).toBeInTheDocument();
    await marcar(usuario);
    expect(await screen.findByText("Listo: se cargó la labor y se descontaron los productos.")).toBeInTheDocument();
    expect(screen.getByText("Hecha")).toBeInTheDocument();
    expect(screen.getByText("Ojo: el stock de Aceite metilado queda en -80 l.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Marcar como hecha" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anular orden" })).not.toBeInTheDocument();
    expect(hechas).toHaveLength(1);
    expect(hechas[0]).toMatchObject({ cuerpo: {}, clave: expect.any(String) });
    expect(estadoSimulada().labores.at(-1)).toMatchObject({
      lote_id: "lo-2", tipo: "pulverizacion_mosquito", ha: "80.00", fecha: HOY,
      insumos: [{ producto_id: "pr-1", cantidad_producto: "200.000" }, { producto_id: "pr-sulf", cantidad_producto: "80.000" }, { producto_id: "pr-aceite", cantidad_producto: "80.000" }],
    });
  });

  it("si la labor se anula, la orden vuelve a pendiente y se puede marcar de nuevo", async () => {
    ejemplo();
    const hechas = pedidos("POST", /^\/api\/ordenes\/or-1\/hecha$/);
    const usuario = await abrirla();
    await marcar(usuario);
    await usuario.click(await screen.findByRole("link", { name: "Ver la labor" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Pulverización con mosquito" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Anular labor" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText(/^Anulada\./);
    await usuario.click(screen.getByRole("link", { name: "Orden 001" }));
    expect(await screen.findByText("Pendiente")).toBeInTheDocument();
    await marcar(usuario);
    expect(await screen.findByText("Hecha")).toBeInTheDocument();
    expect(hechas).toHaveLength(2);
    expect(hechas[0].clave).not.toBe(hechas[1].clave);
  });

  it("mientras carga lo dice, y tocar dos veces no la carga dos veces", async () => {
    ejemplo();
    const hechas = pedidos("POST", /^\/api\/ordenes\/or-1\/hecha$/);
    let soltar = () => {};
    const espera = new Promise<void>((r) => { soltar = r; });
    servidor.use(http.post("*/api/ordenes/:id/hecha", async () => { await espera; }));
    const usuario = await abrirla("encargado");
    await usuario.dblClick(screen.getByRole("button", { name: "Marcar como hecha" }));
    expect(await screen.findByRole("button", { name: "Cargando la labor…" })).toBeDisabled();
    soltar();
    expect(await screen.findByText("Hecha")).toBeInTheDocument();
    expect(hechas).toHaveLength(1);
  });

  it("si se corta la conexión lo dice al lado del botón, y reintentar manda la misma clave (RNF-01)", async () => {
    ejemplo();
    const hechas = pedidos("POST", /^\/api\/ordenes\/or-1\/hecha$/);
    servidor.use(http.post("*/api/ordenes/:id/hecha", () => HttpResponse.error(), { once: true }));
    const usuario = await abrirla();
    await marcar(usuario);
    const seccion = within(screen.getByRole("region", { name: "Cuando el plaguero termine" }));
    expect(await seccion.findByRole("alert")).toHaveTextContent("No sabemos si se guardó: se cortó la conexión.");
    await marcar(usuario);
    expect(await screen.findByText("Hecha")).toBeInTheDocument();
    expect(hechas).toHaveLength(2);
    expect(hechas[0].clave).toBe(hechas[1].clave);
  });

  it("sin conexión lo dice enseguida, sin esperar a que se vuelvan a pedir los datos", async () => {
    ejemplo();
    const usuario = await abrirla();
    servidor.use(http.all("*/api/*", () => HttpResponse.error()), http.all("*/api/*/*", () => HttpResponse.error()), http.all("*/api/ordenes/:id/hecha", () => HttpResponse.error()));
    await marcar(usuario);
    expect(await screen.findByRole("alert", {}, { timeout: 800 })).toHaveTextContent("se cortó la conexión");
    expect(screen.getByRole("button", { name: "Marcar como hecha" })).toBeEnabled();
  });

  it("la del dron va como contratada, con el precio de referencia", async () => {
    ejemplo({ equipo: "dron", tanque: "40", caldo: "10" });
    const usuario = await abrirla();
    await marcar(usuario);
    expect(await screen.findByText("Hecha")).toBeInTheDocument();
    expect(estadoSimulada().labores.at(-1)).toMatchObject({ tipo: "pulverizacion_dron", contratado: true, costo_real: null });
  });

  it("si el lote ya no tiene esas ha, dice por qué no se cargó y la orden sigue pendiente", async () => {
    ejemplo();
    const usuario = await abrirla();
    estadoSimulada().lotes.find((l) => l.id === "lo-2")!.ciclo!.ha_limpias = "70.00";
    await marcar(usuario);
    expect(await screen.findByRole("alert")).toHaveTextContent("El lote tiene 70 ha limpias en este ciclo y la labor dice 80 ha.");
    expect(screen.getByText("Pendiente")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("si otra persona ya la marcó, queda como hecha y no carga otra labor", async () => {
    const o = ejemplo();
    const usuario = await abrirla();
    estadoSimulada().labores.push({ ...estadoSimulada().labores[0], id: "la-otra", lote_id: "lo-2", ciclo_id: "ci-2" });
    o.labor_id = "la-otra";
    await marcar(usuario);
    expect(await screen.findByText("Hecha")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(3);
  });
});

describe("Más › Órdenes", () => {
  it("primero las pendientes y después las hechas, de la más nueva a la más vieja", async () => {
    ejemplo({ id: "or-1", numero: 1, labor_id: "la-2" });
    ejemplo({ id: "or-2", numero: 2, lote_id: "lo-3", ha: "50", equipo: "dron", tanque: "40", caldo: "10", fecha: AYER });
    ejemplo({ id: "or-3", numero: 3 });
    const { usuario } = abrir("encargado", "/ordenes");
    const pendientes = within(await screen.findByRole("list", { name: "Pendientes" }));
    expect(pendientes.getAllByRole("listitem").map((x) => x.textContent)).toEqual([
      "Orden 003 · PendienteLote 2 · 80 haMosquito · 3 tachadas · hoy", "Orden 002 · PendienteLote 3 · 50 haDron contratado · 13 tachadas · ayer"]);
    const hechas = within(screen.getByRole("list", { name: "Hechas" }));
    expect(hechas.getAllByRole("listitem").map((x) => x.textContent)).toEqual(["Lote 2 · 80 haMosquito · Mar 1/12001"]);
    await usuario.click(pendientes.getByRole("link", { name: /Lote 3/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Orden 002" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Órdenes" }));
    expect(await screen.findByRole("link", { name: "Nueva orden" })).toHaveAttribute("href", "/ordenes/nueva");
  });

  it("sin ninguna lo dice, y no muestra los títulos vacíos", async () => {
    abrir("dueno", "/ordenes");
    expect(await screen.findByText("No hay órdenes cargadas.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Pendientes" })).not.toBeInTheDocument();
  });
});
