// Pantalla de labores (RF-08 a RF-10, RF-27, RF-03, RF-34, RN-02, RN-10, RN-11, RN-13, RN-17, RN-32, RN-34 a RN-36,
// RB-18, HU-08): cargar con revisión previa, ver, anular y cerrar lote, con las mismas reglas y avisos que el bot.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { stockDe } from "../src/api/simulada/productos";
import { abrir, revisarYGuardar } from "./abrir";
import { servidor } from "./preparar";

// Estado inicial de la simulada (estado.ts), con hoy = 3/12/2026:
//   Lote 1 (La Loma): 120 ha limpias, ciclo Soja 2026/27 abierto · Lote 2: 80 ha, ciclo en preparación, Maíz 2025/26 cerrado el 10/4
//   Lote 3 (El Bajo): 50 ha, sin ciclo
//   Labores: ayer, pulverización con mosquito en Lote 1 (120 ha, Glifosato 66% 2,5 l/ha = 300 l, US$ 2.700, por WhatsApp, Juan)
//            hace 2 días, disco en Lote 1 (60 ha, costo incompleto: no hay precio de referencia, en el panel, Pedro)
//   Productos: Glifosato 66% (500 l, queda 200), Urea granulada (sin precio). Catálogo: 2,4-D, Soja DM 46i20, Maíz DK 7210
//   Valores: siembra 45, mosquito 12, fertilización 15,5, pago por hora 4,5, 8 horas por día; disco y dron sin cargar

/** Desde "Listo", vuelve al Historial (el enlace del encabezado) y abre la carga más nueva. */
async function irALaUltima(usuario: ReturnType<typeof abrir>["usuario"], nombre: RegExp) {
  await usuario.click(within(screen.getByRole("banner")).getByRole("link", { name: "Historial" }));
  const cargas = await screen.findByRole("region", { name: "Cargas" });
  await usuario.click(await within(cargas).findByRole("button", { name: nombre }));
  return cargas;
}

async function abrirFormulario(como: "dueno" | "encargado" = "dueno") {
  const a = abrir(como, "/labores/nueva");
  await screen.findByRole("form", { name: "Cargar labor" });
  return a;
}

type Usuario = ReturnType<typeof abrir>["usuario"];

async function llenar(usuario: Usuario, lote: string, labor: string) {
  await screen.findByRole("button", { name: lote });
  await usuario.click(screen.getByRole("button", { name: lote }));
  await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), labor);
}

async function agregarInsumo(usuario: Usuario, buscar: string, nombre: RegExp) {
  await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
  await usuario.type(screen.getByLabelText("Buscar producto"), buscar);
  await usuario.click(await screen.findByRole("button", { name: nombre }));
}

const guardar = revisarYGuardar;
const laborNueva = () => estadoSimulada().labores.at(-1)!;

describe("ver labores", () => {
  // Labores es el Historial filtrado por tipo (decisión del 18/12/2026): /labores sigue andando y lleva ahí.
  it("el dueño ve las labores con lote, ha, insumos, costo total y por ha, quién la cargó y por dónde", async () => {
    const { usuario } = abrir("dueno", "/labores");
    const cargas = await screen.findByRole("region", { name: "Cargas" });
    const botones = within(cargas).getAllByRole("button");
    expect(botones.map((b) => b.getAttribute("aria-label"))).toEqual(["Pulverización con mosquito en Lote 1, 120 ha", "Disco desencontrado en Lote 1, 60 ha"]);
    for (const b of botones) await usuario.click(b);
    const items = within(cargas).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("La Loma · Lote 1 · 120 ha");
    expect(items[0]).toHaveTextContent("Glifosato 66%300 l");
    expect(items[0]).toHaveTextContent("US$ 22,50 por ha · US$ 2.700 en total");
    expect(items[0]).toHaveTextContent("Juan Pérez · por WhatsApp");
    expect(items[1]).toHaveTextContent("Costo incompleto");
    expect(items[1]).toHaveTextContent("Pedro Gómez · en el panel");
  });

  it("el encargado sin costos habilitados ve cantidades, nunca costos (RB-18, HU-08)", async () => {
    const { usuario } = abrir("encargado", "/labores");
    const cargas = await screen.findByRole("region", { name: "Cargas" });
    for (const b of within(cargas).getAllByRole("button")) await usuario.click(b);
    expect(cargas).toHaveTextContent("Glifosato 66%300 l");
    expect(cargas).not.toHaveTextContent("US$");
    expect(cargas).not.toHaveTextContent("Costo incompleto");
  });

  it("solo ofrece anular lo que la persona puede anular: el dueño todo, el encargado lo suyo", async () => {
    for (const [como, id, puede] of [["dueno", "la-1", true], ["dueno", "la-2", true], ["encargado", "la-1", false], ["encargado", "la-2", true]] as const) {
      const v = abrir(como, `/labores/${id}`);
      await screen.findByRole("region", { name: "Datos de la labor" });
      if (puede) expect(screen.getByRole("button", { name: "Anular labor" })).toBeInTheDocument();
      else expect(screen.queryByRole("button", { name: "Anular labor" })).not.toBeInTheDocument();
      v.unmount();
    }
  });

  it("una labor no se anula desde la lista: lleva a su detalle", async () => {
    const { usuario } = abrir("dueno", "/labores");
    await usuario.click(await screen.findByRole("button", { name: /^Disco/ }));
    expect(screen.queryByRole("button", { name: /Anular/ })).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Ver la labor" }));
    expect(await screen.findByRole("heading", { name: "Disco desencontrado" })).toBeInTheDocument();
  });
});

describe("cargar una labor", () => {
  it("sin avisos se confirma en la revisión: la ha sale del lote, el costo con el precio de referencia (RF-10, RN-10)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    expect(screen.getByLabelText("Hectáreas trabajadas")).toHaveValue("80");
    await guardar(usuario);
    expect(await screen.findByText("Listo: fertilización en Lote 2, 80 ha.")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Cargar labor" })).not.toBeInTheDocument();
    expect(laborNueva()).toMatchObject({ tipo: "fertilizacion", ha: "80.00", origen: "panel", costos: { costo_servicio_usd: "1240.00", costo_incompleto: false } });
    expect(await irALaUltima(usuario, /^Fertilización/)).toHaveTextContent(/Hoy · .*Fertilización/);
  });

  it("pide lo que falta antes de pedir nada al backend", async () => {
    const { usuario } = await abrirFormulario();
    await guardar(usuario);
    expect(await screen.findByText("Elegí el lote.")).toBeInTheDocument();
    expect(screen.getByText("Elegí qué labor fue.")).toBeInTheDocument();
    expect(screen.getByText("Escribí las ha, por ejemplo 120 o 12,5.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("un insumo sin stock suficiente deja el stock negativo con aviso, y la persona elige 'Guardar igual' (RN-32)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await agregarInsumo(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "2");
    await guardar(usuario);
    expect(await screen.findByText("Ojo: el stock de Glifosato 66% queda en -40 l.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2); // todavía nada guardado
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    expect(await screen.findByText("Listo: pulverización con mosquito en Lote 1, 120 ha.")).toBeInTheDocument();
    const l = laborNueva();
    expect(l.insumos[0]).toMatchObject({ producto_id: "pr-1", cantidad_producto: "240.000", costo: "1008.00" });
    expect(l.costos).toMatchObject({ costo_servicio_usd: "1440.00", costo_total_usd: "2448.00", costo_incompleto: false });
    expect(stockDe(estadoSimulada(), estadoSimulada().productos[0])).toBe(-40_000n);
  });

  it("si el stock queda negativo entre la revisión y el guardado, el aviso se muestra al guardar (RN-32)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await agregarInsumo(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "1");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    const revision = await screen.findByRole("region", { name: "Revisá antes de guardar" });
    expect(within(revision).queryByText(/stock/)).not.toBeInTheDocument();
    estadoSimulada().productos.find((p) => p.id === "pr-1")!.stock = "310.000"; // otra carga se llevó casi todo: quedan 10 l
    await usuario.click(within(revision).getByRole("button", { name: "Guardar labor" }));
    const listo = within(await screen.findByRole("region", { name: "Listo" }));
    expect(listo.getByText("Ojo: el stock de Glifosato 66% queda en -110 l.")).toBeInTheDocument();
  });

  it("si la API todavía no manda avisos al guardar, se muestra 'Listo' igual", async () => {
    servidor.use(http.post("*/api/labores", () => HttpResponse.json({ tipo: { nombre: "Fertilización" }, lote: { nombre: "Lote 2" }, ha: "80.00" }, { status: 201 })));
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    await guardar(usuario);
    expect(await screen.findByText("Listo: fertilización en Lote 2, 80 ha.")).toBeInTheDocument();
  });

  it("'Corregir' vuelve al formulario sin guardar nada", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await agregarInsumo(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "2");
    await guardar(usuario);
    await usuario.click(await screen.findByRole("button", { name: "Corregir" }));
    expect(screen.queryByRole("button", { name: "Guardar igual" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Revisar y guardar" })).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("si cambia algo después del aviso, el aviso deja de valer: hay que revisar de nuevo", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await agregarInsumo(usuario, "glifo", /^Glifosato 66%/);
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "2");
    await guardar(usuario);
    // Con avisos se ve el resumen; "Corregir" vuelve al formulario con todo lo escrito.
    const resumen = await screen.findByRole("region", { name: "Revisá antes de guardar" });
    expect(within(resumen).getByText("Glifosato 66%: 2 l/ha, 240 l en total")).toBeInTheDocument();
    await usuario.click(within(resumen).getByRole("button", { name: "Corregir" }));
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "5");
    expect(screen.getByLabelText("Dosis por ha de Glifosato 66%")).toHaveValue("25");
    expect(screen.queryByRole("button", { name: "Guardar igual" })).not.toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("las ha no pueden superar las limpias del ciclo (RN-34): el mensaje queda en el campo", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Disco desencontrado");
    await usuario.clear(screen.getByLabelText("Hectáreas trabajadas"));
    await usuario.type(screen.getByLabelText("Hectáreas trabajadas"), "130");
    await guardar(usuario);
    expect(await screen.findByText("El lote tiene 120 ha limpias en este ciclo y la labor dice 130 ha.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("una pulverización con dron se carga aunque el establecimiento no lo tenga cargado como propio: no se lo castiga (RN-11, decidido el 15/12)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Dron" }));
    expect(screen.queryByRole("button", { name: "Fue contratada" })).not.toBeInTheDocument();
    await guardar(usuario);
    expect(screen.queryByText(/no tiene dron propio/)).not.toBeInTheDocument();
    await screen.findByText(/No hay precio de referencia para Pulverización con dron/);
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    await screen.findByText("Listo: pulverización con dron en Lote 1, 120 ha.");
    expect(laborNueva()).toMatchObject({ tipo: "pulverizacion_dron", costos: { costo_incompleto: true } });
  });

  it("los pasos del formulario van numerados con la pregunta de cada uno", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Fertilización");
    const form = screen.getByRole("form", { name: "Cargar labor" });
    expect(form).toHaveClass("pasos");
    const titulos = Array.from(form.querySelectorAll(".paso")).map((e) => e.textContent);
    expect(titulos).toEqual(["¿En qué lote?", "¿Cuándo?", "¿Qué se hizo?", "Insumos", "¿Cómo se hizo?"]);
  });

  it("si no se pudo guardar, la vista va al error y el campo con problema recibe el foco", async () => {
    const llevar = vi.fn();
    Element.prototype.scrollIntoView = llevar;
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Fertilización");
    await usuario.clear(screen.getByLabelText("Hectáreas trabajadas"));
    await guardar(usuario);
    await screen.findByText(/Escribí las ha/);
    expect(llevar).toHaveBeenCalled();
    expect(screen.getByLabelText("Hectáreas trabajadas")).toHaveFocus();
  });

  it("con servicio y el costo real en pesos: se guarda en US$ al tipo de cambio (RN-01, RF-10)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Servicio contratado" }));
    await usuario.type(screen.getByLabelText(/^Cuánto costó/), "30000");
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    await usuario.click(screen.getByRole("button", { name: "Total" }));
    await guardar(usuario);
    await screen.findByText("Listo: fertilización en Lote 2, 80 ha.");
    expect(laborNueva()).toMatchObject({ contratado: true, costo_real: { importe: "30000", por: "total", moneda: "ARS" }, costos: { costo_servicio_usd: "30.00" } });
  });

  it("en pesos no se pide tipo de cambio: se usa el actual (RN-01, RN-16)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Servicio contratado" }));
    await usuario.type(screen.getByLabelText(/^Cuánto costó/), "30000");
    await usuario.click(screen.getByRole("button", { name: "Total" }));
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    expect(screen.queryByLabelText("Pesos por US$")).not.toBeInTheDocument();
    expect(screen.queryByText(/tipo de cambio/i)).not.toBeInTheDocument();
    await guardar(usuario);
    await screen.findByText("Listo: fertilización en Lote 2, 80 ha.");
    // La simulada usa un tipo de cambio actual fijo de 1000.
    expect(laborNueva()).toMatchObject({ costo_real: { moneda: "ARS", tipo_cambio: "1000.0000" }, costos: { costo_servicio_usd: "30.00" } });
  });

  it("el costo real con máquina propia no se ofrece al cargar; el backend igual lo rechaza", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    expect(screen.queryByLabelText("Costo")).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Servicio contratado" }));
    expect(screen.getByLabelText(/^Cuánto costó/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Servicio propio" }));
    expect(screen.queryByLabelText("Costo")).not.toBeInTheDocument();
  });

  it("una labor en un ciclo cerrado se rechaza: solo el dueño puede reabrirlo (RN-02, HU-20)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Otro día" }));
    fireEvent.change(screen.getByLabelText("Fecha de la labor"), { target: { value: "2026-03-01" } });
    await guardar(usuario);
    expect(await screen.findByText("La labor del 01/03/2026 cae en el ciclo de Maíz 2025/26 del lote, cerrado el 10/04/2026: solo el dueño puede reabrirlo.")).toBeInTheDocument();
  });
});

describe("siembra y semillas (RN-13, RN-36)", () => {
  it("la siembra pide el cultivo; al elegir una semilla del catálogo lo completa, y la semilla se copia al establecimiento (RF-03)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Siembra");
    await guardar(usuario);
    expect(await screen.findByText("Elegí el cultivo que se sembró.")).toBeInTheDocument();

    await agregarInsumo(usuario, "soja", /^Soja DM 46i20/);
    expect(screen.getByLabelText("Cultivo")).toHaveValue("cu-1");
    expect(screen.queryByText("Elegí el cultivo que se sembró.")).not.toBeInTheDocument();
    await usuario.type(screen.getByLabelText("Dosis por ha de Soja DM 46i20"), "60");
    await guardar(usuario);
    // 60 kg/ha × 120 ha ÷ 40 kg por bolsa = 180 bolsas; no hay stock: queda negativo, con aviso.
    expect(await screen.findByText("Ojo: el stock de Soja DM 46i20 queda en -180 bolsas.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    await screen.findByText("Listo: siembra en Lote 1, 120 ha.");
    const e = estadoSimulada();
    expect(laborNueva()).toMatchObject({ tipo: "siembra", costos: { costo_insumos_usd: "9900.00" } });
    expect(laborNueva().insumos[0]).toMatchObject({ dosis_ha: "60.0000", cantidad_producto: "180.000" });
    expect(e.productos.find((p) => p.catalogo_id === "cat-3")).toMatchObject({ nombre: "Soja DM 46i20", precio: "55.0000" });
  });

  it("al tocar el buscador se despliegan los productos que ya se usaron, y se elige uno con un toque", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    expect(screen.queryByRole("list", { name: "Productos que ya usaste" })).not.toBeInTheDocument();
    await usuario.click(screen.getByLabelText("Buscar producto"));
    const usados = await screen.findByRole("list", { name: "Productos que ya usaste" });
    // Glifosato está en una labor cargada; la urea es del establecimiento pero nunca se usó.
    expect(within(usados).getByRole("button", { name: /^Glifosato 66%/ })).toBeInTheDocument();
    expect(within(usados).queryByRole("button", { name: /Urea/ })).not.toBeInTheDocument();
    await usuario.click(within(usados).getByRole("button", { name: /^Glifosato 66%/ }));
    expect(await screen.findByLabelText(/^Dosis por ha de Glifosato 66%/)).toBeInTheDocument();
  });

  it("al escribir, la lista de usados deja lugar a la búsqueda", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.click(screen.getByLabelText("Buscar producto"));
    await screen.findByRole("list", { name: "Productos que ya usaste" });
    await usuario.type(screen.getByLabelText("Buscar producto"), "urea");
    expect(screen.queryByRole("list", { name: "Productos que ya usaste" })).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /^Urea granulada/ })).toBeInTheDocument();
  });

  it("la semilla solo aparece en una siembra y del cultivo elegido", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "soja");
    expect(await screen.findByText("No hay ningún producto con ese nombre.")).toBeInTheDocument();
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Siembra");
    await usuario.selectOptions(await screen.findByLabelText("Cultivo"), "Maíz");
    expect(await screen.findByText("No hay ningún producto con ese nombre.")).toBeInTheDocument();
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "Soja");
    expect(await screen.findByRole("button", { name: /^Soja DM 46i20/ })).toBeInTheDocument();
  });

  it("sembrar otro cultivo con el ciclo abierto ofrece 'Cerrar el lote y seguir' y abre el ciclo nuevo (RN-02)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Siembra");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "Maíz");
    await guardar(usuario);
    expect(await screen.findByText("El lote tiene abierto el ciclo de Soja 2026/27: hay que cerrarlo antes de sembrar Maíz.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cerrar el lote y seguir" }));
    await waitFor(() => expect(screen.queryByText(/hay que cerrarlo antes/)).not.toBeInTheDocument());
    await guardar(usuario);
    await screen.findByText("Listo: siembra en Lote 1, 120 ha.");
    const lote = estadoSimulada().lotes.find((l) => l.id === "lo-1")!;
    expect(lote.cerrados.map((c) => c.nombre)).toEqual(["Soja 2026/27"]);
    expect(lote.ciclo).toMatchObject({ nombre: "Maíz 2026/27", estado: "abierto" });
  });
});

describe("carpida y otras labores (RF-27, RN-17)", () => {
  it("sin costo dicho usa el precio por ha de referencia de la carpida", async () => {
    estadoSimulada().valores["servicio:carpida"] = { valor: "15.0000", vigente_desde: estadoSimulada().hoy };
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Carpida manual");
    expect(screen.queryByRole("button", { name: "Temporales" })).not.toBeInTheDocument();
    await guardar(usuario);
    await screen.findByText("Listo: carpida manual en Lote 1, 120 ha.");
    // Referencia: US$ 15 por ha × 120 ha = US$ 1.800.
    expect(laborNueva()).toMatchObject({ temporales: null, personal_propio: false, costos: { costo_servicio_usd: "1800.00", costo_incompleto: false } });
    expect(await irALaUltima(usuario, /^Carpida manual/)).toHaveTextContent("US$ 15,00 por ha · US$ 1.800 en total");
  });

  it("con el costo dicho, en pesos y por ha: se usa el tipo de cambio actual", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Carpida manual");
    await usuario.type(screen.getByLabelText(/Cuánto costó/), "20000");
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    await guardar(usuario);
    await screen.findByText("Listo: carpida manual en Lote 1, 120 ha.");
    expect(laborNueva()).toMatchObject({
      costo_real: { importe: "20000", por: "ha", moneda: "ARS", tipo_cambio: "1000.0000" },
      costos: { costo_servicio_usd: "2400.00" },
    });
  });

  it("sin precio de referencia ni costo queda con costo incompleto, avisando", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Carpida manual");
    await guardar(usuario);
    expect(await screen.findByText(/No hay precio de referencia para Carpida manual/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    await screen.findByText("Listo: carpida manual en Lote 1, 120 ha.");
    expect(laborNueva()).toMatchObject({ costos: { costo_incompleto: true } });
  });

  it("una labor 'otra' lleva una descripción", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Otra");
    await guardar(usuario);
    expect(await screen.findByText("Contá qué se hizo.")).toBeInTheDocument();
    await usuario.type(screen.getByLabelText("Contá qué se hizo"), "Arreglo de alambrado");
    await usuario.type(screen.getByLabelText(/Cuánto costó/), "300");
    await guardar(usuario);
    await screen.findByText("Listo: otra en Lote 1, 120 ha.");
    expect(laborNueva().descripcion).toBe("Arreglo de alambrado");
  });
});

describe("productos nuevos (RF-03, HU-13, RN-30)", () => {
  it("si el producto no está, se agrega con nombre, categoría y unidad; sin precio queda pendiente para el dueño", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "Coadyuvante X");
    await usuario.click(await screen.findByRole("button", { name: /No está: agregar/ }));
    expect(screen.getByLabelText("Nombre del producto")).toHaveValue("Coadyuvante X");
    await usuario.click(screen.getByRole("button", { name: "Agregar producto" }));
    expect(await screen.findByText("Elegí la categoría.")).toBeInTheDocument();
    await usuario.selectOptions(screen.getByLabelText("Categoría"), "Coadyuvante");
    await usuario.selectOptions(screen.getByLabelText("Unidad"), "Litros");
    await usuario.click(screen.getByRole("button", { name: "Agregar producto" }));
    await usuario.type(await screen.findByLabelText("Dosis por ha de Coadyuvante X"), "0,2");
    await guardar(usuario);
    expect(await screen.findByText(/Coadyuvante X no tiene precio: la labor queda con costo incompleto hasta que el dueño lo cargue/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    await screen.findByText("Listo: pulverización con mosquito en Lote 1, 120 ha.");
    expect(estadoSimulada().productos.find((p) => p.nombre === "Coadyuvante X")).toMatchObject({ categoria: "coadyuvante", unidad: "l", precio: null });
    expect(laborNueva()).toMatchObject({ costos: { costo_incompleto: true } });
  });

  it("el encargado sin costos ve el precio de referencia en la búsqueda pero no puede ponerlo al crear (HU-08, RB-18)", async () => {
    const { usuario } = await abrirFormulario("encargado");
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
    const resultado = await screen.findByRole("button", { name: /^Glifosato 66%/ });
    expect(resultado).toHaveTextContent("US$ 4,2");
    await usuario.click(screen.getByRole("button", { name: /No está: agregar/ }));
    expect(screen.queryByLabelText(/Precio en US\$/)).not.toBeInTheDocument();
  });
});

describe("anular (RN-09, RN-35, HU-03)", () => {
  it("se anula sin borrar: sale de la lista y el stock de los insumos vuelve", async () => {
    const { usuario } = abrir("dueno", "/labores/la-1");
    const e = estadoSimulada();
    expect(stockDe(e, e.productos[0])).toBe(200_000n);
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    await usuario.type(screen.getByLabelText("Motivo (opcional)"), "  Me equivoqué de lote ");
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/^Anulada\. El stock y el costo se revirtieron\./)).toBeInTheDocument();
    // El detalle vuelve al Historial: la anulada ya no está y la otra sí.
    await usuario.click(screen.getByRole("link", { name: "Historial", current: false }));
    const cargas = await screen.findByRole("region", { name: "Cargas" });
    expect(within(cargas).getByText("Disco desencontrado")).toBeInTheDocument();
    expect(within(cargas).queryByText(/Pulverización con mosquito/)).not.toBeInTheDocument();
    const la = e.labores.find((l) => l.id === "la-1")!;
    expect(la.anulada_por).toBe("u-dueno");
    expect(la.motivo_anulacion).toContain("Me equivoqué de lote");
    expect(stockDe(e, e.productos[0])).toBe(500_000n);
  });

  it("un motivo en blanco queda nulo, no vacío", async () => {
    const { usuario } = abrir("dueno", "/labores/la-2");
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    await usuario.type(screen.getByLabelText("Motivo (opcional)"), "   ");
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await waitFor(() => expect(estadoSimulada().labores.find((l) => l.id === "la-2")?.anulada_en).not.toBeNull());
    expect(estadoSimulada().labores.find((l) => l.id === "la-2")?.motivo_anulacion).toBeNull();
  });
});

describe("permisos en el backend (RB-18)", () => {
  async function pedir(token: string, ruta: string, cuerpo?: unknown) {
    const r = await fetch(`http://localhost${ruta}`, {
      method: cuerpo ? "POST" : "GET",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: cuerpo ? JSON.stringify(cuerpo) : undefined,
    });
    return { estado: r.status, cuerpo: await r.json() };
  }
  const datos = { lote_id: "lo-1", fecha: "2026-12-03", tipo: "disco", ha: "10", insumos: [] };

  it("al encargado sin costos el backend no le manda importes: los omite, no los manda en cero", async () => {
    const dueno = await pedir("sim-dueno", "/api/labores/revisar", datos);
    const encargado = await pedir("sim-encargado", "/api/labores/revisar", datos);
    expect(dueno.cuerpo.costos).toBeDefined();
    expect(encargado.cuerpo).not.toHaveProperty("costos");
    const listaEnc = await pedir("sim-encargado", "/api/labores");
    expect(JSON.stringify(listaEnc.cuerpo)).not.toMatch(/costo|precio/);
    // Del producto ve el precio de referencia (HU-08; decisión del 14/12/2026), nunca un costo.
    const buscar = await pedir("sim-encargado", "/api/productos/buscar?texto=glifo");
    expect(buscar.cuerpo.resultados[0].precio_usd).toBe("4.2000");
    expect(JSON.stringify(buscar.cuerpo)).not.toMatch(/costo/);
  });

  it("un encargado no anula la labor de otra persona", async () => {
    const r = await pedir("sim-encargado", "/api/labores/la-1/anular", { motivo: null });
    expect(r.estado).toBe(403);
    expect(r.cuerpo.mensaje).toBe("Solo podés anular las labores que cargaste vos.");
  });

  it("no se carga una labor en un lote que no existe (aislamiento: ni se distingue de otro establecimiento)", async () => {
    const r = await pedir("sim-dueno", "/api/labores", { ...datos, lote_id: "de-otro-establecimiento" });
    expect(r.estado).toBe(422);
    expect(r.cuerpo.mensaje).toBe("El lote no existe.");
  });
});

describe("cerrar lote (RF-34, RN-02)", () => {
  it("el dueño o el encargado avisan que terminó la cosecha: el lote queda sin ciclo y ya no se cargan labores en ese ciclo", async () => {
    const { usuario } = abrir("encargado", "/campos");
    await usuario.click(await screen.findByRole("button", { name: "Cerrar lote Lote 1" }));
    expect(screen.getByRole("dialog", { name: "¿Cerrar el lote Lote 1?" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cerrar lote" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const lote = estadoSimulada().lotes.find((l) => l.id === "lo-1")!;
    expect(lote.ciclo).toBeNull();
    expect(lote.cerrados[0]).toMatchObject({ nombre: "Soja 2026/27", fecha_cierre: "2026-12-03" });
    expect(screen.queryByRole("button", { name: "Cerrar lote Lote 1" })).not.toBeInTheDocument();
  });

  it("la fecha de cierre no puede ser anterior a la última labor del ciclo", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await usuario.click(await screen.findByRole("button", { name: "Cerrar lote Lote 1" }));
    fireEvent.change(screen.getByLabelText("Fecha de cierre"), { target: { value: "2026-12-01" } });
    await usuario.click(screen.getByRole("button", { name: "Cerrar lote" }));
    expect(await screen.findByText("El ciclo de Soja 2026/27 tiene labores hasta el 02/12/2026: no se puede cerrar antes.")).toBeInTheDocument();
    expect(estadoSimulada().lotes.find((l) => l.id === "lo-1")?.ciclo).not.toBeNull();
  });

  it("un lote sin ciclo no ofrece cerrarse", async () => {
    abrir("dueno", "/campos");
    await screen.findByText("Lote 3");
    expect(screen.queryByRole("button", { name: "Cerrar lote Lote 3" })).not.toBeInTheDocument();
  });

  it("no se pueden bajar las ha limpias por debajo de una labor del ciclo (RN-34)", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await usuario.click(await screen.findByRole("button", { name: "Editar lote Lote 1" }));
    const limpias = screen.getByLabelText("Hectáreas limpias");
    await usuario.clear(limpias);
    await usuario.type(limpias, "100");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Hay labores de 120 ha en este ciclo: no podés bajar las ha limpias a 100.")).toBeInTheDocument();
    expect(estadoSimulada().lotes.find((l) => l.id === "lo-1")?.ha_limpias).toBe("120.00");
  });
});
