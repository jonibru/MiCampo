// Orden para el plaguero (mejoras de diciembre, punto B; 23/12/2026): armarla, copiarla, bajar el PDF, marcarla como hecha
// (que carga la labor) y anularla (RN-09). Sin importes: la arman y la ven el dueño y el encargado (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OrdenSim } from "../src/api/simulada/estado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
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
  const guardar = (u: Usuario) => u.click(screen.getByRole("button", { name: "Guardar orden" }));
  const cuenta = () => within(screen.getByRole("region", { name: "Qué va en cada tachada" }));

  async function formulario(rol: "dueno" | "encargado" = "dueno") {
    const { usuario } = abrir(rol, "/ordenes/nueva");
    await screen.findByRole("button", { name: "La Loma · Lote 2" }, { timeout: 5000 });
    return usuario;
  }
  const pestana = () => within(screen.getByRole("dialog", { name: /insumo$/ }));
  const confirmar = (u: Usuario) => u.click(pestana().getByRole("button", { name: "Confirmar insumo" }));
  const abrirInsumo = (u: Usuario) => u.click(screen.getByRole("button", { name: /^Cargar (otro )?insumo$/ }));
  /** Los insumos ya cargados, como se leen en la hoja: nombre y dosis. */
  const cargados = () => within(screen.getByRole("region", { name: "Insumos" })).queryAllByRole("listitem").map((i) => i.querySelector("p")!.textContent);

  async function buscar(usuario: Usuario, nombre: string) {
    await abrirInsumo(usuario);
    await usuario.type(pestana().getByLabelText("Buscar producto"), nombre);
    await usuario.click(await pestana().findByRole("button", { name: new RegExp(`^${nombre}`) }));
  }
  async function agregar(usuario: Usuario, nombre: string, dosis: string) {
    await buscar(usuario, nombre);
    await usuario.type(pestana().getByLabelText(/^Dosis por ha/), dosis);
    await confirmar(usuario);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  }

  it("calcula mientras se escribe, guarda y abre la orden", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await waitFor(() => expect(campo("Tanque en litros")).toHaveValue("3000"));
    expect(campo("Caldo en litros por ha")).toHaveValue("100");
    expect(screen.getByRole("button", { name: "Mosquito" })).toHaveAttribute("aria-pressed", "true");
    await usuario.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    expect(campo("Hectáreas")).toHaveValue("80");
    expect(screen.getByText("El lote tiene 80 ha limpias.")).toBeInTheDocument();
    expect(cuenta().getByText("Aparece cuando pongas el lote, el tanque, el caldo y los insumos.")).toBeInTheDocument();
    await agregar(usuario, "Glifosato 66%", "2,5");
    await agregar(usuario, "Urea granulada", "3");
    expect(cargados()).toEqual(["Glifosato 66%2,5 l/ha", "Urea granulada3 kg/ha"]);
    expect(cuenta().getByText(/2 tachadas de 30 ha/).closest("p")).toHaveTextContent("2 tachadas de 30 ha y 1 de 20 ha");
    expect(tabla()).toEqual([
      ["Producto", "Llena", "Última", "Total"], ["Glifosato 66%2,5 l/ha", "75 l", "50 l", "200 l"], ["Urea granulada3 kg/ha", "90 kg", "60 kg", "240 kg"],
      ["Agua", "2.925 l", "1.950 l", "7.800 l"],
    ]);
    await guardar(usuario);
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

  it("la primera vez el tanque y el caldo van vacíos, con un ejemplo que nunca se usa; al guardar quedan para las próximas", async () => {
    const usuario = await formulario();
    await usuario.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await agregar(usuario, "Glifosato 66%", "2,5");
    expect(campo("Tanque en litros")).toHaveValue("");
    expect(campo("Tanque en litros")).toHaveAttribute("placeholder", "Ej.: 3000");
    expect(campo("Caldo en litros por ha")).toHaveAttribute("placeholder", "Ej.: 100");
    expect(await screen.findByText("Los ponés una vez: quedan para las próximas órdenes.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await guardar(usuario);
    expect(campo("Tanque en litros")).toHaveAccessibleDescription(/Escribí cuántos litros lleva el tanque\./);
    expect(campo("Caldo en litros por ha")).toHaveAccessibleDescription(/Escribí los litros de caldo por ha\./);
    expect(estadoSimulada().ordenes).toHaveLength(0);
    await usuario.type(campo("Tanque en litros"), "2500");
    await usuario.type(campo("Caldo en litros por ha"), "80");
    await guardar(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(estadoSimulada().equipos).toEqual({ mosquito: { tanque: "2500", caldo: "80" } });
  });

  it("al encargado le dice quién deja cargados el tanque y el caldo", async () => {
    await formulario("encargado");
    expect(await screen.findByText("El dueño puede dejarlos puestos en Valores de referencia.")).toBeInTheDocument();
  });

  it("con el dron van los del dron; lo que se cambia vale solo para esa orden", async () => {
    estadoSimulada().equipos = { mosquito: { tanque: "3000", caldo: "100" }, dron: { tanque: "40", caldo: "12.5" } };
    const usuario = await formulario();
    await waitFor(() => expect(campo("Tanque en litros")).toHaveValue("3000"));
    expect(screen.getByText("Salen de Valores de referencia. Si los cambiás acá, valen solo para esta orden.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Dron contratado" }));
    expect(campo("Tanque en litros")).toHaveValue("40");
    expect(campo("Caldo en litros por ha")).toHaveValue("12,5");
    await usuario.clear(campo("Caldo en litros por ha"));
    await usuario.type(campo("Caldo en litros por ha"), "10");
    await usuario.click(screen.getByRole("button", { name: "El Bajo · Lote 3" }));
    await agregar(usuario, "Glifosato 66%", "1");
    await guardar(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(estadoSimulada().ordenes[0]).toMatchObject({ equipo: "dron", tanque: "40", caldo: "10", ha: "50" });
    expect(estadoSimulada().equipos.dron).toEqual({ tanque: "40", caldo: "12.5" });
  });

  it("dice qué falta, sin mandar nada", async () => {
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await guardar(usuario);
    expect(screen.getByText("Elegí el lote.")).toBeInTheDocument();
    expect(screen.getByText("Cargá al menos un insumo.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.type(campo("Tanque en litros"), "3.000");
    await agregar(usuario, "Glifosato 66%", "2");
    expect(cuenta().getByText("Aparece cuando pongas el lote, el tanque, el caldo y los insumos.")).toBeInTheDocument();
    await guardar(usuario);
    expect(screen.getByText("¿3.000 son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.")).toBeInTheDocument();
    expect(guardadas).toHaveLength(0);
  });

  it("si los productos no entran en el caldo lo dice mientras se escribe y no guarda", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await waitFor(() => expect(campo("Tanque en litros")).toHaveValue("3000"));
    await usuario.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await agregar(usuario, "Glifosato 66%", "250");
    const mensaje = "Los productos suman 250 litros por ha y el caldo es de 100. Revisá las dosis o el caldo.";
    expect(cuenta().getByText(mensaje)).toBeInTheDocument();
    await guardar(usuario);
    expect(campo("Caldo en litros por ha")).toHaveAccessibleDescription(new RegExp(mensaje));
    expect(guardadas).toHaveLength(0);
  });

  it("más ha que las del lote: el error del backend queda junto al dato", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    const usuario = await formulario();
    await waitFor(() => expect(campo("Tanque en litros")).toHaveValue("3000"));
    await usuario.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.clear(campo("Hectáreas"));
    await usuario.type(campo("Hectáreas"), "81");
    await agregar(usuario, "Glifosato 66%", "1");
    await guardar(usuario);
    expect(await screen.findByText("El lote tiene 80 ha limpias.", { selector: ".campo__error" })).toBeInTheDocument();
    expect(campo("Hectáreas")).toBeInvalid();
  });

  it("no ofrece semillas ni lo que va en bolsas, ni el que ya está; Quitar lo saca", async () => {
    const usuario = await formulario();
    await agregar(usuario, "Glifosato 66%", "2");
    await abrirInsumo(usuario);
    await usuario.type(screen.getByLabelText("Buscar producto"), "gli");
    expect(await screen.findByText("Glifosato 66% ya está en la orden.")).toBeInTheDocument();
    await usuario.clear(screen.getByLabelText("Buscar producto"));
    await usuario.type(screen.getByLabelText("Buscar producto"), "soja");
    expect(await screen.findByText(/se cuenta en bolsas: en una orden van productos en litros o en kilos\.$/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cancelar" }));
    await usuario.click(screen.getByRole("button", { name: "Quitar Glifosato 66%" }));
    expect(cargados()).toEqual([]);
    expect(screen.getByRole("button", { name: "Cargar insumo" })).toBeInTheDocument();
  });

  it("Cargar insumo abre su pestaña: se busca o se elige de la lista, y Cancelar o Confirmar la cierran", async () => {
    const usuario = await formulario();
    await usuario.click(screen.getByRole("button", { name: "Cargar insumo" }));
    expect(screen.getByRole("dialog", { name: "Cargar insumo" })).toBeInTheDocument();
    expect(pestana().getByLabelText("Buscar producto")).toBeInTheDocument();
    // De la lista, sin escribir nada.
    await usuario.click(pestana().getByRole("button", { name: "Elegir de la lista" }));
    await usuario.click(await pestana().findByRole("button", { name: "Herbicidas" }));
    await usuario.click(pestana().getByRole("button", { name: /^Glifosato 66%/ }));
    expect(pestana().getByLabelText("Dosis por ha en litros")).toHaveFocus();
    await usuario.type(pestana().getByLabelText("Dosis por ha en litros"), "2,5");
    await usuario.click(pestana().getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(cargados()).toEqual([]);

    await agregar(usuario, "Glifosato 66%", "2,5");
    expect(cargados()).toEqual(["Glifosato 66%2,5 l/ha"]);
    // Lo que sigue: otro insumo, o seguir para abajo.
    expect(screen.getByRole("button", { name: "Cargar otro insumo" })).toHaveFocus();
    expect(screen.queryByRole("button", { name: "Cargar insumo" })).not.toBeInTheDocument();
  });

  it("no confirma sin insumo ni sin dosis, y dice qué falta", async () => {
    const usuario = await formulario();
    await abrirInsumo(usuario);
    await usuario.type(pestana().getByLabelText("Buscar producto"), "glifo");
    await confirmar(usuario);
    expect(pestana().getByRole("alert")).toHaveTextContent("Tocá un insumo de la lista. Si no está, escribí su nombre y agregalo.");
    await usuario.click(await pestana().findByRole("button", { name: /^Glifosato 66%/ }));
    expect(pestana().queryByRole("alert")).not.toBeInTheDocument();
    for (const [dosis, error] of [["", "Escribí la dosis, por ejemplo 2,5."], ["0", "La dosis por ha tiene que ser más que cero."], ["dos", "Escribí la dosis, por ejemplo 2,5."], ["1.500", "¿1.500 son miles?"]]) {
      await usuario.clear(pestana().getByLabelText(/^Dosis por ha/));
      if (dosis) await usuario.type(pestana().getByLabelText(/^Dosis por ha/), dosis);
      await confirmar(usuario);
      expect(pestana().getByRole("alert")).toHaveTextContent(error);
    }
    expect(cargados()).toEqual([]);
  });

  it("Enter en la dosis confirma el insumo y no guarda la orden", async () => {
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    const usuario = await formulario();
    await buscar(usuario, "Glifosato 66%");
    await usuario.type(pestana().getByLabelText(/^Dosis por ha/), "2{Enter}");
    expect(cargados()).toEqual(["Glifosato 66%2 l/ha"]);
    expect(screen.queryByText("Elegí el lote.")).not.toBeInTheDocument();
    expect(guardadas).toHaveLength(0);
  });

  it("Cambiar abre el insumo con su dosis; si se elige otro, la dosis se escribe de nuevo", async () => {
    const usuario = await formulario();
    await agregar(usuario, "Glifosato 66%", "2,5");
    await usuario.click(screen.getByRole("button", { name: "Cambiar Glifosato 66%" }));
    expect(screen.getByRole("dialog", { name: "Cambiar insumo" })).toBeInTheDocument();
    expect(pestana().getByLabelText(/^Dosis por ha/)).toHaveValue("2,5");
    await usuario.clear(pestana().getByLabelText(/^Dosis por ha/));
    await usuario.type(pestana().getByLabelText(/^Dosis por ha/), "3");
    await confirmar(usuario);
    expect(cargados()).toEqual(["Glifosato 66%3 l/ha"]);

    await usuario.click(screen.getByRole("button", { name: "Cambiar Glifosato 66%" }));
    await usuario.click(pestana().getByRole("button", { name: "Elegir otro" }));
    await usuario.type(pestana().getByLabelText("Buscar producto"), "Urea");
    await usuario.click(await pestana().findByRole("button", { name: /^Urea granulada/ }));
    expect(pestana().getByLabelText("Dosis por ha en kilos")).toHaveValue("");
    await usuario.type(pestana().getByLabelText(/^Dosis por ha/), "80");
    await confirmar(usuario);
    expect(cargados()).toEqual(["Urea granulada80 kg/ha"]);
  });

  it("un insumo que no está se da de alta en la misma pestaña y sigue con la dosis", async () => {
    const usuario = await formulario();
    await abrirInsumo(usuario);
    await usuario.type(pestana().getByLabelText("Buscar producto"), "Aceite mío");
    await usuario.click(await pestana().findByRole("button", { name: "No está: agregar «Aceite mío»" }));
    // Mientras se da de alta hay una sola acción para seguir.
    expect(pestana().queryByRole("button", { name: "Confirmar insumo" })).not.toBeInTheDocument();
    await usuario.selectOptions(pestana().getByLabelText("Categoría"), "Coadyuvante");
    await usuario.selectOptions(pestana().getByLabelText("Unidad"), "Litros");
    await usuario.click(pestana().getByRole("button", { name: "Agregar producto" }));
    await usuario.type(await pestana().findByLabelText("Dosis por ha en litros"), "0,5");
    await confirmar(usuario);
    expect(cargados()).toEqual(["Aceite mío0,5 l/ha"]);
  });

  it("un producto nuevo que no va en litros ni en kilos no entra, y lo explica", async () => {
    const usuario = await formulario();
    await abrirInsumo(usuario);
    await usuario.type(screen.getByLabelText("Buscar producto"), "Pastillas");
    await usuario.click(await screen.findByRole("button", { name: "No está: agregar «Pastillas»" }));
    await usuario.selectOptions(screen.getByLabelText("Categoría"), "Insecticida");
    await usuario.selectOptions(screen.getByLabelText("Unidad"), "Unidades");
    await usuario.click(screen.getByRole("button", { name: "Agregar producto" }));
    expect(await pestana().findByText("Pastillas se cuenta en unidades: en una orden van productos en litros o en kilos.")).toBeInTheDocument();
    // Queda para elegir otro.
    expect(pestana().getByLabelText("Buscar producto")).toHaveValue("");
    await usuario.click(pestana().getByRole("button", { name: "Cancelar" }));
    expect(cargados()).toEqual([]);
  });

  it("si se corta al guardar, reintentar manda la misma clave y no la duplica (RNF-01)", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    const guardadas = pedidos("POST", /^\/api\/ordenes$/);
    servidor.use(http.post("*/api/ordenes", () => HttpResponse.error(), { once: true }));
    const usuario = await formulario();
    await waitFor(() => expect(campo("Tanque en litros")).toHaveValue("3000"));
    await usuario.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await agregar(usuario, "Glifosato 66%", "2,5");
    await guardar(usuario);
    expect(await screen.findByText(/No sabemos si se guardó/)).toBeInTheDocument();
    await guardar(usuario);
    await screen.findByRole("heading", { level: 1, name: "Orden 001" });
    expect(guardadas).toHaveLength(2);
    expect(guardadas[0].clave).toBe(guardadas[1].clave);
  });

  it("con algo escrito, salir pregunta antes de perderlo", async () => {
    const usuario = await formulario();
    await usuario.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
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
