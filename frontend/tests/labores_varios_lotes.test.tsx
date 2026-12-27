// "Agregar laboreo" desde el lote y la misma labor en varios lotes (RF-08, RF-44, RB-18, RNF-01).
// Simulada: Lote 1 (lo-1) 120 ha con soja; Lote 2 (lo-2) 80 ha en preparación; Glifosato 66% (pr-1) 500 l a US$ 4,2.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

type Usuario = ReturnType<typeof abrir>["usuario"];

const LOTE_1 = "La Loma · Lote 1";
const LOTE_2 = "La Loma · Lote 2";
const revision = () => within(screen.getByRole("region", { name: "Revisá antes de guardar" }));
const nuevas = () => estadoSimulada().labores.slice(2);
const opcion = (nombre: string) => screen.findByRole("button", { name: nombre });

async function elegirVarios(usuario: Usuario, ...nombres: string[]) {
  await opcion(nombres[0]);
  await usuario.click(screen.getByLabelText("Cargar en varios lotes"));
  for (const n of nombres) await usuario.click(await opcion(n));
}

async function pulverizarConGlifosato(usuario: Usuario, modo: "Por ha" | "Total", valor: string) {
  await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Pulverización");
  await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
  await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
  await usuario.click(await screen.findByRole("button", { name: /Glifosato 66%/ }));
  const grupo = within(screen.getByRole("group", { name: "Insumo Glifosato 66%" }));
  await usuario.click(grupo.getByRole("button", { name: modo }));
  await usuario.type(grupo.getByRole("textbox"), valor);
}

async function revisar(usuario: Usuario) {
  await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
  await screen.findByRole("region", { name: "Revisá antes de guardar" });
}

describe("agregar laboreo desde el lote", () => {
  it("el botón está arriba de lo que se hizo, abre la carga con el lote elegido y vuelve al lote", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    const hecho = within(await screen.findByRole("region", { name: "Historial del lote" }));
    const boton = hecho.getByRole("link", { name: "Agregar laboreo" });
    expect(boton.compareDocumentPosition(hecho.getAllByRole("list")[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await usuario.click(boton);
    expect(await opcion(LOTE_1)).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText("Hectáreas trabajadas")).toHaveValue("120");
    // Sin tocar nada no hay nada a medio cargar: se vuelve sin preguntar.
    await usuario.click(screen.getByRole("link", { name: "Lote" }));
    expect(await screen.findByRole("region", { name: "Historial del lote" })).toBeInTheDocument();
  });

  it("también lo tiene el encargado", async () => {
    abrir("encargado", "/lotes/lo-2");
    expect(await screen.findByRole("link", { name: "Agregar laboreo" })).toBeInTheDocument();
  });

  it("no aparece en un lote de un campo archivado", async () => {
    abrir("dueno", "/lotes/lo-4");
    await screen.findByRole("region", { name: "Historial del lote" });
    await screen.findByRole("region", { name: "Datos del lote" });
    await waitFor(() => expect(screen.queryByRole("link", { name: "Agregar laboreo" })).not.toBeInTheDocument());
  });

  it("un lote que no está en la lista no queda elegido a escondidas", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva?lote=lo-4");
    await opcion(LOTE_1);
    expect(screen.queryAllByRole("button", { pressed: true }).filter((b) => b.classList.contains("lote-opcion"))).toHaveLength(0);
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(screen.getByText("Elegí el lote.")).toBeInTheDocument();
  });
});

describe("la misma labor en varios lotes", () => {
  it("sin pedirlo, tocar otro lote cambia el elegido, como siempre", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await opcion(LOTE_1));
    await usuario.click(await opcion(LOTE_2));
    expect(await opcion(LOTE_1)).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByLabelText("Hectáreas trabajadas")).toHaveValue("80");
  });

  it("un total se reparte según las ha, se muestra antes y descuenta el stock una sola vez", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_1, LOTE_2);
    expect(screen.getByLabelText("Ha en La Loma · Lote 1")).toHaveValue("120");
    expect(screen.getByLabelText("Ha en La Loma · Lote 2")).toHaveValue("80");
    expect(screen.getByText("En total: 200 ha.")).toBeInTheDocument();
    await pulverizarConGlifosato(usuario, "Total", "100");
    expect(screen.getByText(/se reparte según las ha de cada lote/)).toBeInTheDocument();
    await revisar(usuario);
    expect(estadoSimulada().labores).toHaveLength(2);
    const lotes = revision().getAllByRole("listitem");
    expect(lotes[0]).toHaveTextContent("Lote 1");
    expect(lotes[0]).toHaveTextContent("60 l en total");
    expect(lotes[1]).toHaveTextContent("Lote 2");
    expect(lotes[1]).toHaveTextContent("40 l en total");
    expect(revision().getByText("En total: Glifosato 66% 100 l.")).toBeInTheDocument();
    await usuario.click(revision().getByRole("button", { name: /^Guardar/ }));
    await screen.findByText("Listo: pulverización con mosquito en 2 lotes, 200 ha: Lote 1, Lote 2.");
    expect(nuevas().map((l) => [l.lote_id, l.ha, l.insumos[0].cantidad_producto])).toEqual([["lo-1", "120.00", "60.000"], ["lo-2", "80.00", "40.000"]]);
    await usuario.click(screen.getByRole("button", { name: "Cargar otra labor" }));
    expect(await opcion(LOTE_1)).toHaveAttribute("aria-pressed", "false");
  });

  it("la dosis por ha va igual en cada lote", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_1, LOTE_2);
    await pulverizarConGlifosato(usuario, "Por ha", "2");
    expect(screen.getByText(/400 l en total/)).toBeInTheDocument();
    await revisar(usuario);
    await usuario.click(revision().getByRole("button", { name: /^Guardar/ }));
    await screen.findByText(/en 2 lotes/);
    expect(nuevas().map((l) => l.insumos[0].cantidad_producto)).toEqual(["240.000", "160.000"]);
  });

  it("si un lote está mal no se guarda ninguno y dice cuál", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_1, LOTE_2);
    const haDos = screen.getByLabelText("Ha en La Loma · Lote 2");
    await usuario.clear(haDos);
    await usuario.type(haDos, "90");
    await pulverizarConGlifosato(usuario, "Por ha", "2");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByText(/^Lote 2 \(La Loma\): El lote tiene 80 ha limpias/)).toBeInTheDocument();
    expect(screen.getByLabelText("Ha en La Loma · Lote 2")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Ha en La Loma · Lote 1")).toHaveAttribute("aria-invalid", "false");
    expect(estadoSimulada().labores).toHaveLength(2);
    expect(estadoSimulada().productos.find((p) => p.id === "pr-1")!.stock).toBe("500.000");
  });

  it("una siembra sobre un lote con otro cultivo ofrece cerrar ese lote", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_2, LOTE_1);
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Siembra");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "Maíz");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    expect(await screen.findByRole("button", { name: "Cerrar Lote 1 y seguir" })).toBeInTheDocument();
  });

  it("apagar varios lotes deja uno solo elegido", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_2, LOTE_1);
    await usuario.click(screen.getByLabelText("Cargar en varios lotes"));
    expect(await opcion(LOTE_2)).toHaveAttribute("aria-pressed", "true");
    expect(await opcion(LOTE_1)).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByLabelText("Hectáreas trabajadas")).toHaveValue("80");
  });

  it("reintentar después de un corte no carga dos veces (RNF-01)", async () => {
    const claves: (string | null)[] = [];
    let cortar = true;
    servidor.events.on("request:start", ({ request }) => {
      if (request.method === "POST" && request.url.endsWith("/api/labores/varias")) claves.push(request.headers.get("Idempotency-Key"));
    });
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_1, LOTE_2);
    await pulverizarConGlifosato(usuario, "Total", "100");
    await revisar(usuario);
    servidor.use(http.post("*/api/labores/varias", () => {
      if (!cortar) return; // sigue al de la simulada
      cortar = false;
      return HttpResponse.error();
    }));
    await usuario.click(revision().getByRole("button", { name: /^Guardar/ }));
    expect(await screen.findByText(/No sabemos si se guardó/)).toBeInTheDocument();
    await revisar(usuario);
    await usuario.click(revision().getByRole("button", { name: /^Guardar/ }));
    await screen.findByText(/en 2 lotes/);
    expect(claves).toHaveLength(2);
    expect(claves[0]).toBe(claves[1]);
    expect(nuevas()).toHaveLength(2);
  });

  it("el dueño ve cómo se reparte el costo total", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_1, LOTE_2);
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Carpida manual");
    await usuario.type(screen.getByLabelText("Cuánto costó (opcional)"), "1000");
    await usuario.click(screen.getByRole("button", { name: "Total" }));
    expect(screen.getByText("Se reparte entre los lotes según sus hectáreas.")).toBeInTheDocument();
    await revisar(usuario);
    const lotes = revision().getAllByRole("listitem");
    expect(lotes[0]).toHaveTextContent("Costo: US$ 600");
    expect(lotes[1]).toHaveTextContent("Costo: US$ 400");
    expect(revision().getByText("Costo: US$ 1.000 en total, repartido según las ha")).toBeInTheDocument();
  });

  it.each([
    ["en un lote", [LOTE_1], ["180 bolsas"]],
    ["en varios lotes", [LOTE_1, LOTE_2], ["180 bolsas", "120 bolsas"]],
  ])("%s, la dosis se muestra en la unidad en que se cargó y el total en la del producto (RN-13)", async (_, lotes, totales) => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    if (lotes.length > 1) await elegirVarios(usuario, ...lotes);
    else await usuario.click(await opcion(lotes[0]));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Siembra");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "soja");
    await usuario.click(await screen.findByRole("button", { name: /^Soja DM 46i20/ }));
    await usuario.type(screen.getByLabelText("Dosis por ha de Soja DM 46i20"), "60");
    await revisar(usuario);
    const lineas = revision().getAllByRole("listitem").filter((li) => li.textContent!.includes("en total")); // los avisos también son ítems
    expect(lineas).toHaveLength(totales.length);
    totales.forEach((total, n) => expect(lineas[n]).toHaveTextContent(`Soja DM 46i20: 60 kg/ha, ${total} en total`));
  });

  it("si el stock queda negativo entre la revisión y el guardado, el aviso se muestra al guardar (RN-32)", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await elegirVarios(usuario, LOTE_1, LOTE_2);
    await pulverizarConGlifosato(usuario, "Total", "100");
    await revisar(usuario);
    expect(revision().queryByText(/stock/)).not.toBeInTheDocument();
    estadoSimulada().productos.find((p) => p.id === "pr-1")!.stock = "310.000"; // otra carga se llevó casi todo: quedan 10 l
    await usuario.click(revision().getByRole("button", { name: "Guardar labor" }));
    const listo = within(await screen.findByRole("region", { name: "Listo" }));
    expect(listo.getByText("Ojo: el stock de Glifosato 66% queda en -90 l.")).toBeInTheDocument();
    await usuario.click(listo.getByRole("button", { name: "Cargar otra labor" }));
    expect(screen.queryByText(/el stock de Glifosato 66%/)).not.toBeInTheDocument();
  });

  it("el encargado carga en varios lotes sin ver nada calculado (RB-18)", async () => {
    const { usuario } = abrir("encargado", "/labores/nueva");
    await elegirVarios(usuario, LOTE_1, LOTE_2);
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Carpida manual");
    await usuario.type(screen.getByLabelText("Cuánto costó (opcional)"), "1000");
    await usuario.click(screen.getByRole("button", { name: "Total" }));
    await revisar(usuario);
    expect(revision().getByText("Costo: US$ 1.000 en total, repartido según las ha")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Revisá antes de guardar" }).textContent).not.toMatch(/600|400/);
    await usuario.click(revision().getByRole("button", { name: /^Guardar/ }));
    await screen.findByText(/en 2 lotes/);
    expect(nuevas().map((l) => [l.creado_por, l.costos.costo_servicio_usd])).toEqual([["u-encargado", "600.00"], ["u-encargado", "400.00"]]);
  });
});
