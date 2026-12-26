// Bordes de la orden para el plaguero en el panel (mejoras de diciembre, punto B): los productos, salir con la orden a
// medias, sin conexión y marcarla cuando cambió por otro lado.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, abrirEnNavegador, elegirLote, ponerProducto } from "./abrir";
import { HOY, servidor } from "./preparar";

type Usuario = ReturnType<typeof abrir>["usuario"];

const buscador = () => within(screen.getByRole("dialog", { name: "Buscar un producto" }));
const abrirBuscador = async (u: Usuario) => u.selectOptions(await screen.findByLabelText(/^(Elegí un|Agregar otro) producto$/), "buscar");
const crear = (u: Usuario) => u.click(screen.getByRole("button", { name: "Crear orden" }));
const cuantos = () => screen.queryAllByLabelText(/^Dosis por ha de /).length;

async function formulario() {
  const { usuario } = abrir("dueno", "/ordenes/nueva");
  await screen.findByRole("option", { name: /^Lote 2 / }, { timeout: 5000 });
  return usuario;
}

describe("los productos de la orden", () => {
  it("Volver del alta de un producto nuevo deja la búsqueda, sin crear nada", async () => {
    const u = await formulario();
    const antes = estadoSimulada().productos.length;
    await abrirBuscador(u);
    await u.type(buscador().getByLabelText("Buscar producto"), "Inventado");
    await u.click(await buscador().findByRole("button", { name: "No está: agregar «Inventado»" }));
    await u.click(buscador().getByRole("button", { name: "Volver" }));
    expect(buscador().getByLabelText("Buscar producto")).toBeInTheDocument();
    expect(estadoSimulada().productos).toHaveLength(antes);
    await u.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(cuantos()).toBe(0);
  });

  it.each(["0", "0,00", "1.500", "1,5,5", "abc", "1e3", "   ", "-2", "0,00001"])("con la dosis %j no se crea", async (d) => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    const u = await formulario();
    await elegirLote(u, "lo-2");
    await ponerProducto(u, "pr-1", d);
    await crear(u);
    expect(screen.getByLabelText("Dosis por ha de Glifosato 66%")).toBeInvalid();
    expect(estadoSimulada().ordenes).toHaveLength(0);
  });

  it("al sacar todos ya no hay orden para crear", async () => {
    const u = await formulario();
    await ponerProducto(u, "pr-1", "2");
    await ponerProducto(u, "pr-2", "80");
    await u.click(screen.getByRole("button", { name: "Sacar Glifosato 66%" }));
    await u.click(screen.getByRole("button", { name: "Sacar Urea granulada" }));
    expect(screen.getByLabelText("Elegí un producto")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Crear orden" })).not.toBeInTheDocument();
  });

  it("con 12 productos no se puede poner otro, y lo dice", async () => {
    for (let n = 10; n < 23; n++) {
      estadoSimulada().productos.push({ id: `pr-x${n}`, catalogo_id: null, categoria: "herbicida", unidad: "l", cultivo_id: null, kg_por_bolsa: null,
        semillas_por_bolsa: null, precio: "5.0000", nombre: `Zeta ${n}`, stock: "0.000" });
    }
    const u = await formulario();
    for (let n = 10; n < 22; n++) await ponerProducto(u, `pr-x${n}`);
    expect(cuantos()).toBe(12);
    expect(screen.getByText("Una orden lleva hasta 12 productos.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Agregar otro producto")).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Sacar Zeta 10" }));
    expect(screen.getByLabelText("Agregar otro producto")).toBeInTheDocument();
  });

  it("el error del backend sobre un producto va en el suyo, y no pasa a otro cuando se saca uno", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    servidor.use(http.post("*/api/ordenes", () => HttpResponse.json(
      { error: "validacion", mensaje: "La dosis por ha es demasiado grande.", campo: "insumos.1.dosis_ha" }, { status: 422 }), { once: true }));
    const u = await formulario();
    await elegirLote(u, "lo-2");
    await ponerProducto(u, "pr-1", "2");
    await ponerProducto(u, "pr-2", "80");
    await crear(u);
    expect(await screen.findByText("La dosis por ha es demasiado grande.")).toBeInTheDocument();
    expect(screen.getByLabelText("Dosis por ha de Urea granulada")).toHaveAccessibleDescription("La dosis por ha es demasiado grande.");
    await u.click(screen.getByRole("button", { name: "Sacar Glifosato 66%" }));
    expect(screen.queryByText("La dosis por ha es demasiado grande.")).not.toBeInTheDocument();
  });

  it("un error del tanque abre el casillero que estaba resumido", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    servidor.use(http.post("*/api/ordenes", () => HttpResponse.json({ error: "validacion", mensaje: "El tanque es demasiado grande.", campo: "tanque" }, { status: 422 }), { once: true }));
    const u = await formulario();
    await elegirLote(u, "lo-2");
    await ponerProducto(u, "pr-1", "2");
    expect(screen.queryByLabelText("Tanque en litros")).not.toBeInTheDocument();
    await crear(u);
    expect(await screen.findByLabelText("Tanque en litros")).toHaveAccessibleDescription(/El tanque es demasiado grande\./);
  });

  it("sin conexión, la búsqueda no dice que el producto no existe ni ofrece darlo de alta", async () => {
    const u = await formulario();
    let haySenal = false;
    servidor.use(http.get("*/api/productos/buscar", () => (haySenal ? undefined : HttpResponse.error())));
    await abrirBuscador(u);
    await u.type(buscador().getByLabelText("Buscar producto"), "Glifosato");
    expect(await buscador().findByText("No se pudo buscar. Fijate si tenés señal.", {}, { timeout: 8000 })).toBeInTheDocument();
    expect(buscador().queryByText("No hay ningún producto con ese nombre.")).not.toBeInTheDocument();
    expect(buscador().queryByRole("button", { name: /^No está: agregar/ })).not.toBeInTheDocument();
    haySenal = true;
    await u.click(buscador().getByRole("button", { name: "Reintentar" }));
    expect(await buscador().findByRole("button", { name: /^Glifosato 66%/ })).toBeInTheDocument();
  }, 15_000);
});

describe("salir con la orden a medias", () => {
  afterEach(() => vi.restoreAllMocks());

  async function entrar() {
    const { usuario } = abrirEnNavegador("dueno", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^Órdenes/ }));
    await usuario.click(await screen.findByRole("link", { name: "Nueva orden" }));
    await screen.findByRole("option", { name: /^Lote 2 / }, { timeout: 5000 });
    return usuario;
  }
  const PREGUNTA = "¿Descartar una orden sin guardar?";

  it("con algo puesto, aun sin lote, atrás pregunta; seguir deja lo escrito", async () => {
    const u = await entrar();
    await ponerProducto(u, "pr-1", "2,7");
    window.history.back();
    const pregunta = await screen.findByRole("dialog", { name: PREGUNTA });
    await u.click(within(pregunta).getByRole("button", { name: "Seguir con una orden" }));
    expect(screen.getByLabelText("Dosis por ha de Glifosato 66%")).toHaveValue("2,7");
  });

  it("Escape en la pregunta de salida no cierra además la búsqueda", async () => {
    const u = await entrar();
    await elegirLote(u, "lo-2");
    await abrirBuscador(u);
    window.history.back();
    await screen.findByRole("dialog", { name: PREGUNTA });
    await u.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: PREGUNTA })).not.toBeInTheDocument();
    expect(buscador().getByLabelText("Buscar producto")).toBeInTheDocument();
  });

  it("con la búsqueda recién abierta y nada elegido, atrás sale sin preguntar", async () => {
    const u = await entrar();
    await abrirBuscador(u);
    window.history.back();
    expect(await screen.findByRole("heading", { level: 1, name: "Órdenes" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("sacar lo único que se puso deja de contar como algo sin guardar", async () => {
    const u = await entrar();
    await ponerProducto(u, "pr-1");
    await u.click(screen.getByRole("button", { name: "Sacar Glifosato 66%" }));
    await u.click(screen.getByRole("link", { name: "Lotes" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Lotes" })).toBeInTheDocument();
  });
});

describe("marcar como hecha cuando cambió por otro lado", () => {
  function orden() {
    estadoSimulada().ordenes.push({
      id: "or-1", numero: 1, fecha: HOY, lote_id: "lo-2", ha: "80", equipo: "mosquito", tanque: "3000", caldo: "100",
      insumos: [{ producto_id: "pr-1", dosis_ha: "2.5" }], labor_id: null, origen: "panel", creado_por: "u-dueno",
      creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    return estadoSimulada().ordenes[0];
  }

  it("si otra persona la anuló, no carga la labor y lo dice", async () => {
    const o = orden();
    const { usuario } = abrir("dueno", "/ordenes/or-1");
    const boton = await screen.findByRole("button", { name: "Marcar como hecha" });
    const labores = estadoSimulada().labores.length;
    o.anulada_en = `${HOY}T11:00:00-03:00`;
    await usuario.click(boton);
    expect(await screen.findByText("No encontramos esa orden. Puede estar anulada.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(labores);
  });

  it("si se cortó después de guardar, queda como hecha y no se puede volver a tocar", async () => {
    const o = orden();
    const { usuario } = abrir("dueno", "/ordenes/or-1");
    const boton = await screen.findByRole("button", { name: "Marcar como hecha" });
    servidor.use(http.post("*/api/ordenes/:id/hecha", () => {
      estadoSimulada().labores.push({ ...estadoSimulada().labores[0], id: "guardada", lote_id: "lo-2", ciclo_id: "ci-2" });
      o.labor_id = "guardada";
      return HttpResponse.error();
    }, { once: true }));
    await usuario.click(boton);
    expect(await screen.findByText("Hecha")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Marcar como hecha" })).not.toBeInTheDocument());
  });
});
