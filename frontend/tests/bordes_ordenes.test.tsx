// Bordes de la orden para el plaguero en el panel (mejoras de diciembre, punto B): la pestaña del insumo, salir con la
// pestaña abierta, sin conexión y marcarla cuando cambió por otro lado.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, abrirEnNavegador } from "./abrir";
import { HOY, servidor } from "./preparar";

type Usuario = ReturnType<typeof abrir>["usuario"];

const pestana = () => within(screen.getByRole("dialog", { name: /insumo$/ }));
const abrirInsumo = (u: Usuario) => u.click(screen.getByRole("button", { name: /^Cargar (otro )?insumo$/ }));
const confirmar = (u: Usuario) => u.click(pestana().getByRole("button", { name: "Confirmar insumo" }));
const dosis = () => pestana().getByLabelText(/^Dosis por ha/);
const cargados = () => within(screen.getByRole("region", { name: "Insumos" })).queryAllByRole("listitem").map((i) => i.querySelector("p")!.textContent);

async function formulario(rol: "dueno" | "encargado" = "dueno") {
  const { usuario } = abrir(rol, "/ordenes/nueva");
  await screen.findByRole("button", { name: "La Loma · Lote 2" }, { timeout: 5000 });
  return usuario;
}

async function elegir(u: Usuario, nombre: string) {
  await abrirInsumo(u);
  await u.type(pestana().getByLabelText("Buscar producto"), nombre);
  await u.click(await pestana().findByRole("button", { name: new RegExp(`^${nombre}`) }));
}

async function agregar(u: Usuario, nombre: string, d: string) {
  await elegir(u, nombre);
  await u.type(dosis(), d);
  await confirmar(u);
}

describe("la pestaña del insumo", () => {
  it("cambiar y salir sin confirmar (Cancelar, Escape o el fondo) no pierde el original", async () => {
    const u = await formulario();
    await agregar(u, "Glifosato 66%", "2,5");
    const salidas = [
      async () => u.click(pestana().getByRole("button", { name: "Cancelar" })),
      async () => u.keyboard("{Escape}"),
      async () => u.click(screen.getByRole("dialog").parentElement!),
    ];
    for (const salir of salidas) {
      await u.click(screen.getByRole("button", { name: "Cambiar Glifosato 66%" }));
      await u.click(pestana().getByRole("button", { name: "Elegir otro" }));
      await salir();
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(cargados()).toEqual(["Glifosato 66%2,5 l/ha"]);
    }
  });

  it("confirmar dos veces seguidas no lo agrega dos veces", async () => {
    const u = await formulario();
    await elegir(u, "Glifosato 66%");
    await u.type(dosis(), "2");
    await u.dblClick(pestana().getByRole("button", { name: "Confirmar insumo" }));
    expect(cargados()).toEqual(["Glifosato 66%2 l/ha"]);
  });

  it("al cambiar uno no se ofrece otro que ya está en la orden", async () => {
    const u = await formulario();
    await agregar(u, "Glifosato 66%", "2");
    await agregar(u, "Urea granulada", "80");
    await u.click(screen.getByRole("button", { name: "Cambiar Urea granulada" }));
    await u.click(pestana().getByRole("button", { name: "Elegir otro" }));
    await u.type(pestana().getByLabelText("Buscar producto"), "Glifosato");
    expect(await pestana().findByText("Glifosato 66% ya está en la orden.")).toBeInTheDocument();
    expect(pestana().queryByText("No hay ningún producto con ese nombre.")).not.toBeInTheDocument();
    expect(pestana().queryByRole("button", { name: /^Glifosato 66%/ })).not.toBeInTheDocument();
  });

  it("Volver del alta de un producto nuevo deja la búsqueda, sin crear nada ni confirmar", async () => {
    const u = await formulario();
    const antes = estadoSimulada().productos.length;
    await abrirInsumo(u);
    await u.type(pestana().getByLabelText("Buscar producto"), "Inventado");
    await u.click(await pestana().findByRole("button", { name: "No está: agregar «Inventado»" }));
    await u.click(pestana().getByRole("button", { name: "Volver" }));
    expect(pestana().getByLabelText("Buscar producto")).toBeInTheDocument();
    expect(pestana().queryByRole("alert")).not.toBeInTheDocument();
    expect(pestana().getByRole("button", { name: "Confirmar insumo" })).toBeInTheDocument();
    expect(estadoSimulada().productos).toHaveLength(antes);
  });

  it.each(["0", "0,00", "1.500", "1,5,5", "abc", "1e3", "   ", "-2", "0,00001"])("la dosis %j no se confirma", async (d) => {
    const u = await formulario();
    await elegir(u, "Glifosato 66%");
    await u.type(dosis(), d);
    await confirmar(u);
    expect(pestana().getByRole("alert")).toBeInTheDocument();
    expect(cargados()).toEqual([]);
  });

  it("quitar todos vuelve a Cargar insumo y sin insumos no guarda", async () => {
    const u = await formulario();
    await agregar(u, "Glifosato 66%", "2");
    await agregar(u, "Urea granulada", "80");
    await u.click(screen.getByRole("button", { name: "Quitar Glifosato 66%" }));
    await u.click(screen.getByRole("button", { name: "Quitar Urea granulada" }));
    expect(screen.getByRole("button", { name: "Cargar insumo" })).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Guardar orden" }));
    expect(screen.getByText("Cargá al menos un insumo.")).toBeInTheDocument();
    expect(estadoSimulada().ordenes).toHaveLength(0);
  });

  it("con 12 insumos no se puede cargar otro, y lo dice", async () => {
    for (let n = 10; n < 23; n++) {
      estadoSimulada().productos.push({ id: `pr-x${n}`, catalogo_id: null, categoria: "herbicida", unidad: "l", cultivo_id: null, kg_por_bolsa: null,
        semillas_por_bolsa: null, precio: "5.0000", nombre: `Zeta ${n}`, stock: "0.000" });
    }
    const u = await formulario();
    for (let n = 10; n < 22; n++) {
      await abrirInsumo(u);
      await u.click(pestana().getByRole("button", { name: "Elegir de la lista" }));
      await u.click(await pestana().findByRole("button", { name: "Herbicidas" }));
      await u.click(pestana().getByRole("button", { name: new RegExp(`^Zeta ${n}`) }));
      fireEvent.change(dosis(), { target: { value: "1" } });
      await confirmar(u);
    }
    expect(cargados()).toHaveLength(12);
    expect(screen.getByText("Una orden lleva hasta 12 insumos.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Cargar (otro )?insumo$/ })).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Quitar Zeta 10" }));
    expect(screen.getByRole("button", { name: "Cargar otro insumo" })).toBeInTheDocument();
  }, 30_000);

  it("el error del backend sobre un insumo no pasa a otro cuando se quita uno", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    servidor.use(http.post("*/api/ordenes", () => HttpResponse.json(
      { error: "validacion", mensaje: "La dosis por ha es demasiado grande.", campo: "insumos.1.dosis_ha" }, { status: 422 }), { once: true }));
    const u = await formulario();
    await u.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await agregar(u, "Glifosato 66%", "2");
    await agregar(u, "Urea granulada", "80");
    await u.click(screen.getByRole("button", { name: "Guardar orden" }));
    const error = await screen.findByText("La dosis por ha es demasiado grande.");
    expect(error.closest("li")).toHaveTextContent("Urea granulada");
    await u.click(screen.getByRole("button", { name: "Quitar Glifosato 66%" }));
    expect(screen.queryByText("La dosis por ha es demasiado grande.")).not.toBeInTheDocument();
  });

  it("el encargado da de alta un insumo sin que se le pida el precio", async () => {
    const u = await formulario("encargado");
    await abrirInsumo(u);
    await u.type(pestana().getByLabelText("Buscar producto"), "Aceite del galpón");
    await u.click(await pestana().findByRole("button", { name: "No está: agregar «Aceite del galpón»" }));
    expect(pestana().queryByLabelText(/^Precio/)).not.toBeInTheDocument();
    await u.selectOptions(pestana().getByLabelText("Categoría"), "Coadyuvante");
    await u.selectOptions(pestana().getByLabelText("Unidad"), "Litros");
    await u.click(pestana().getByRole("button", { name: "Agregar producto" }));
    expect(await pestana().findByLabelText("Dosis por ha en litros")).toBeInTheDocument();
  });

  it("sin conexión, la búsqueda no dice que el producto no existe ni ofrece darlo de alta", async () => {
    const u = await formulario();
    let haySenal = false;
    servidor.use(http.get("*/api/productos/buscar", () => (haySenal ? undefined : HttpResponse.error())));
    await abrirInsumo(u);
    await u.type(pestana().getByLabelText("Buscar producto"), "Glifosato");
    expect(await pestana().findByText("No se pudo buscar. Fijate si tenés señal.", {}, { timeout: 8000 })).toBeInTheDocument();
    expect(pestana().queryByText("No hay ningún producto con ese nombre.")).not.toBeInTheDocument();
    expect(pestana().queryByRole("button", { name: /^No está: agregar/ })).not.toBeInTheDocument();
    haySenal = true;
    await u.click(pestana().getByRole("button", { name: "Reintentar" }));
    expect(await pestana().findByRole("button", { name: /^Glifosato 66%/ })).toBeInTheDocument();
  }, 15_000);
});

describe("salir con la pestaña del insumo abierta", () => {
  afterEach(() => vi.restoreAllMocks());

  async function entrar() {
    const { usuario } = abrirEnNavegador("dueno", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^Órdenes/ }));
    await usuario.click(await screen.findByRole("link", { name: "Nueva orden" }));
    await screen.findByRole("button", { name: "La Loma · Lote 2" });
    return usuario;
  }
  const PREGUNTA = "¿Descartar una orden sin guardar?";

  it("con algo en la orden, atrás pregunta; seguir deja la pestaña con lo escrito", async () => {
    const u = await entrar();
    await u.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await elegir(u, "Glifosato 66%");
    await u.type(dosis(), "2,5");
    window.history.back();
    const pregunta = await screen.findByRole("dialog", { name: PREGUNTA });
    await u.click(within(pregunta).getByRole("button", { name: "Seguir con una orden" }));
    expect(dosis()).toHaveValue("2,5");
  });

  it("Escape en la pregunta de salida no cierra además la pestaña del insumo", async () => {
    const u = await entrar();
    await u.click(screen.getByRole("button", { name: "La Loma · Lote 2" }));
    await elegir(u, "Glifosato 66%");
    await u.type(dosis(), "2,5");
    window.history.back();
    await screen.findByRole("dialog", { name: PREGUNTA });
    await u.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: PREGUNTA })).not.toBeInTheDocument();
    expect(dosis()).toHaveValue("2,5");
  });

  it("con la pestaña recién abierta y nada elegido, atrás sale sin preguntar", async () => {
    const u = await entrar();
    await abrirInsumo(u);
    window.history.back();
    expect(await screen.findByRole("heading", { level: 1, name: "Órdenes" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("cancelar el primer insumo deja de contar como algo sin guardar", async () => {
    const u = await entrar();
    await elegir(u, "Glifosato 66%");
    await u.click(pestana().getByRole("button", { name: "Cancelar" }));
    await u.click(screen.getByRole("link", { name: "Lotes" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Lotes" })).toBeInTheDocument();
  });

  it("con el primer insumo a medio cargar (sin lote todavía), atrás pregunta antes de perderlo", async () => {
    const u = await entrar();
    await elegir(u, "Glifosato 66%");
    await u.type(dosis(), "2,5");
    window.history.back();
    expect(await screen.findByRole("dialog", { name: PREGUNTA }, { timeout: 1000 })).toBeInTheDocument();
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
