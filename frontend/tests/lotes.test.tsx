// Lotes (RF-44, F4): la lista, el detalle de un lote con lo que se hizo, y el lugar del gasto solo para quien
// ve costos (RB-18). El historial viene de GET /api/lotes/{id}/historial.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { DesmonteSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { sojaEnElLote2 } from "./datos";
import { HOY, servidor } from "./preparar";

// Simulada: La Loma tiene Lote 1 (soja abierta, 120 ha, con las labores la-1 pulverización y la-2 disco) y Lote 2
// (en preparación, 80 ha); El Bajo tiene Lote 3 (sin ciclo, 50 ha). Campo Viejo está archivado. Hay tres lluvias.

function desmonte(d: Partial<DesmonteSim> & { id: string }): DesmonteSim {
  return {
    lote_id: "lo-3", fecha: HOY, ha: "5.00", costo: { importe: "2000.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "10000.00",
    origen: "bot", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...d,
  };
}

/** El "Volver" del encabezado (la barra de abajo también tiene un enlace "Lotes"). */
const volver = () => document.querySelector<HTMLAnchorElement>(".pantalla__volver")!;

/** Los lotes a la vista, por su nombre y en orden. */
const fichas = () => [...document.querySelectorAll<HTMLElement>(".lote-ficha")];
const nombres = () => fichas().map((l) => l.querySelector("strong")!.textContent);
const ficha = (nombre: string) => screen.findByRole("link", { name: new RegExp(`^${nombre}, `) });

/** En la ficha el detalle del gasto está plegado: se abre tocándolo (29/12/2026). */
const verGasto = async (u: ReturnType<typeof abrir>["usuario"]) => u.click(await within(await screen.findByRole("region", { name: "Gasto del lote" })).findByRole("button", { name: /^US\$|^Sin costo/ }));

describe("lista de lotes", () => {
  it("una ficha por lote, por campo, y deja afuera los archivados", async () => {
    abrir("dueno", "/lotes");
    await ficha("Lote 1");
    expect(nombres()).toEqual(["Lote 3", "Lote 1", "Lote 2"]); // El Bajo y La Loma
    expect(screen.getByRole("banner")).not.toHaveTextContent("Campo Viejo");
    expect(screen.getByText("3 lotes · 250 ha limpias")).toBeInTheDocument();
  });

  it("cada uno dice su campo, sus ha, el cultivo o que está en preparación, y nada de la última labor", async () => {
    abrir("dueno", "/lotes");
    expect(await screen.findByRole("link", { name: /^Lote 1, La Loma, 120 ha\. Soja · desde / })).toHaveTextContent("Lote 1120 haSoja");
    expect(await ficha("Lote 1")).not.toHaveTextContent("Pulverización");
    expect(await ficha("Lote 2")).toHaveAccessibleName("Lote 2, La Loma, 80 ha. En preparación");
    // Sin ciclo es lo mismo para quien mira: no está sembrado (pedido del 24/12/2026).
    expect(await ficha("Lote 3")).toHaveAccessibleName("Lote 3, El Bajo, 50 ha. En preparación");
    expect(screen.queryByText(/Sin ciclo/)).not.toBeInTheDocument();
  });

  it("se filtran por Todos, Con cultivo y En preparación, sin una opción aparte para los que no tienen ciclo", async () => {
    const { usuario } = abrir("dueno", "/lotes");
    await ficha("Lote 1");
    const grupo = within(screen.getByRole("group", { name: "Qué lotes ver" }));
    expect(grupo.getAllByRole("button").map((b) => b.textContent)).toEqual(["Todos", "Con cultivo", "En preparación"]);
    await usuario.click(grupo.getByRole("button", { name: "Con cultivo" }));
    expect(nombres()).toEqual(["Lote 1"]);
    await usuario.click(grupo.getByRole("button", { name: "En preparación" }));
    expect(nombres().sort()).toEqual(["Lote 2", "Lote 3"]);
    expect(grupo.getByRole("button", { name: "En preparación" })).toHaveAttribute("aria-pressed", "true");
    await usuario.click(grupo.getByRole("button", { name: "Todos" }));
    expect(nombres()).toHaveLength(3);
  });

  it("si no hay ninguno de los que se piden, lo dice", async () => {
    estadoSimulada().lotes = estadoSimulada().lotes.filter((l) => l.id === "lo-1");
    abrir("dueno", "/lotes?ver=preparacion");
    expect(await screen.findByText("No hay lotes en preparación: están todos sembrados.")).toBeInTheDocument();
  });

  it("el costo por ha lo ve solo quien ve costos (RB-18)", async () => {
    const dueno = abrir("dueno", "/lotes");
    await waitFor(async () => expect(await ficha("Lote 1")).toHaveTextContent("US$ 22,50 por ha"));
    dueno.unmount();
    const vistos: string[] = [];
    servidor.events.on("request:start", ({ request }) => { vistos.push(new URL(request.url).pathname); });
    abrir("encargado", "/lotes");
    expect(await ficha("Lote 1")).toHaveTextContent("120 ha");
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
    expect(vistos.some((p) => p.includes("/gasto"))).toBe(false);
  });

  it("la sección Lotes queda marcada en la barra", async () => {
    abrir("dueno", "/lotes");
    await ficha("Lote 1");
    expect(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Lotes" })).toHaveAttribute("aria-current", "page");
  });

  it("sin campos, lo dice y orienta al dueño", async () => {
    estadoSimulada().campos = [];
    estadoSimulada().lotes = [];
    abrir("dueno", "/lotes");
    expect(await screen.findByText("Todavía no hay campos cargados.")).toBeInTheDocument();
  });

  it("con campos sin lotes, dice dónde se agregan", async () => {
    Object.assign(estadoSimulada(), { lotes: [], labores: [] });
    abrir("dueno", "/lotes");
    expect(await screen.findByText(/Los campos todavía no tienen lotes/)).toBeInTheDocument();
  });

  it("si falla, muestra el error y permite reintentar", async () => {
    servidor.use(http.get("*/api/campos", () => HttpResponse.json({ error: "x", mensaje: "No se pudo cargar." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/lotes");
    await screen.findByRole("alert");
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await ficha("Lote 1")).toBeInTheDocument();
  });
});

describe("cómo se ordenan los lotes (pedido del 24/12/2026)", () => {
  const ordenar = () => screen.findByRole("combobox", { name: "Cómo ordenar los lotes" });
  const opciones = async () => within(await ordenar()).getAllByRole("option").map((o) => o.textContent);

  it("cada campo con sus lotes debajo, todo por nombre y con los números como números", async () => {
    const lo2 = estadoSimulada().lotes.find((l) => l.id === "lo-2")!;
    estadoSimulada().lotes.push({ ...lo2, id: "lo-10", nombre: "Lote 10" }, { ...lo2, id: "lo-a", nombre: "el Ñandú" }, { ...lo2, id: "lo-b", nombre: "Lote 2", campo_id: "ca-2" });
    abrir("dueno", "/lotes");
    await ficha("Lote 1");
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["El Bajo2 lotes · 130 ha limpias", "La Loma4 lotes · 360 ha limpias"]);
    const de = (campo: string) => within(screen.getByRole("region", { name: campo })).getAllByRole("link").map((l) => l.querySelector("strong")!.textContent);
    expect(de("El Bajo")).toEqual(["Lote 2", "Lote 3"]);
    expect(de("La Loma")).toEqual(["el Ñandú", "Lote 1", "Lote 2", "Lote 10"]);
    expect(await ordenar()).toHaveValue("campo");
  });

  it("por actividad, arriba el de la última labor y al final los que no tienen", async () => {
    sojaEnElLote2();
    estadoSimulada().labores.at(-1)!.fecha = HOY;
    const { usuario } = abrir("dueno", "/lotes");
    await usuario.selectOptions(await ordenar(), "Ordenar por actividad");
    await ficha("Lote 1");
    expect(nombres()).toEqual(["Lote 2", "Lote 1", "Lote 3"]);
  });

  it("por costo por ha, arriba el que más lleva gastado por ha, con el total debajo", async () => {
    sojaEnElLote2();
    const { usuario } = abrir("dueno", "/lotes");
    await usuario.selectOptions(await ordenar(), "Ordenar por costo por ha");
    const primero = await ficha("Lote 2");
    expect(nombres()).toEqual(["Lote 2", "Lote 1", "Lote 3"]);
    expect(screen.queryByRole("region", { name: "La Loma" })).not.toBeInTheDocument();
    expect(primero).toHaveTextContent("Lote 280 haLa Loma");
    expect(primero).toHaveTextContent("US$ 45,00 por haTotal US$ 3.600");
    expect(primero).toHaveAccessibleName(/US\$ 45,00 por ha\. US\$ 3\.600 en total$/);
    await usuario.selectOptions(await ordenar(), "Ordenar por campo");
    expect(nombres()).toEqual(["Lote 3", "Lote 1", "Lote 2"]);
    expect(await ficha("Lote 2")).not.toHaveTextContent("US$ 3.600");
  });

  it("lo que ordena es el costo por ha, no el total", async () => {
    sojaEnElLote2();
    estadoSimulada().lotes.find((l) => l.id === "lo-2")!.ciclo!.ha_limpias = "200.00";
    abrir("dueno", "/lotes?orden=costo");
    expect(await ficha("Lote 2")).toHaveTextContent("US$ 18,00 por haTotal US$ 3.600");
    expect(nombres()).toEqual(["Lote 1", "Lote 2", "Lote 3"]);
  });

  it("quien no ve costos no puede ordenar por costo, ni con la dirección (RB-18)", async () => {
    sojaEnElLote2();
    abrir("encargado", "/lotes?orden=costo");
    await ficha("Lote 1");
    expect(await opciones()).toEqual(["Ordenar por campo", "Ordenar por actividad"]);
    expect(nombres()).toEqual(["Lote 3", "Lote 1", "Lote 2"]);
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("el orden sigue al filtrar, al volver a ver todos y al volver de un lote", async () => {
    sojaEnElLote2();
    const { usuario } = abrir("dueno", "/lotes?orden=costo");
    await ficha("Lote 2");
    await usuario.click(screen.getByRole("button", { name: "Con cultivo" }));
    expect(nombres()).toEqual(["Lote 2", "Lote 1"]);
    await usuario.click(await ficha("Lote 2"));
    await screen.findByRole("heading", { level: 1, name: "Lote 2" });
    await usuario.click(volver());
    await ficha("Lote 2");
    expect(nombres()).toEqual(["Lote 2", "Lote 1"]);
    await usuario.click(screen.getByRole("button", { name: "Todos" }));
    expect(nombres()).toEqual(["Lote 2", "Lote 1", "Lote 3"]);
  });

  it("si no llega el dato que los ordena, lo dice y los deja por campo", async () => {
    sojaEnElLote2();
    servidor.use(http.get("*/api/campanas/gasto", () => HttpResponse.json({ error: "validacion", mensaje: "Algo falló." }, { status: 422 })));
    abrir("dueno", "/lotes?orden=costo");
    expect(await screen.findByText("No se pudo cargar el costo: los lotes están por campo.")).toBeInTheDocument();
    expect(nombres()).toEqual(["Lote 3", "Lote 1", "Lote 2"]);
  });

  it("Lotes no lleva a comparar: eso está en Más, en Inicio y en cada lote", async () => {
    sojaEnElLote2();
    abrir("dueno", "/lotes");
    await ficha("Lote 2");
    expect(screen.queryByRole("link", { name: /Comparar/ })).not.toBeInTheDocument();
  });

  it("con un solo lote no hay nada que ordenar", async () => {
    estadoSimulada().lotes = estadoSimulada().lotes.filter((l) => l.id === "lo-1");
    abrir("dueno", "/lotes");
    await ficha("Lote 1");
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
  });
});

describe("detalle de un lote", () => {
  it("tocar un lote abre su detalle con sus datos y lo que se hizo, lo más nuevo arriba, con las lluvias", async () => {
    const { usuario } = abrir("dueno", "/lotes");
    await usuario.click(await screen.findByRole("link", { name: /^Lote 1, La Loma/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Lote 1" })).toBeInTheDocument();
    const datos = screen.getByRole("region", { name: "Datos del lote" });
    expect(datos).toHaveTextContent("120 ha");
    expect(datos).toHaveTextContent("30 ha");
    expect(datos).toHaveTextContent("Soja 2026/27");
    const historial = await screen.findByRole("region", { name: "Historial del lote" });
    const filas = await within(historial).findAllByRole("button", { name: /^(Pulverización|Disco|Lluvia)/ });
    // Ayer: la lluvia primero y después la labor; antes, el disco; más atrás, las lluvias viejas.
    expect(filas.map((f) => f.getAttribute("aria-label")?.split(", ")[0])).toEqual([
      "Lluvia de 25 mm", "Pulverización con mosquito en Lote 1", "Disco desencontrado en Lote 1", "Lluvia de 12,5 mm", "Lluvia de 40 mm",
    ]);
  });

  it("una labor lleva a su detalle y Volver regresa al lote, y de ahí a Lotes", async () => {
    const { usuario } = abrir("dueno", "/lotes");
    await usuario.click(await screen.findByRole("link", { name: /^Lote 1, La Loma/ }));
    await usuario.click(await screen.findByRole("button", { name: /^Pulverización con mosquito/ }));
    await usuario.click(screen.getByRole("link", { name: /^Ver la labor/ }));
    await screen.findByRole("heading", { level: 1, name: /Pulverización con mosquito/ });
    expect(volver()).toHaveTextContent("Lote");
    await usuario.click(volver());
    expect(await screen.findByRole("heading", { level: 1, name: "Lote 1" })).toBeInTheDocument();
    expect(volver()).toHaveTextContent("Lotes");
    await usuario.click(volver());
    expect(await ficha("Lote 1")).toBeInTheDocument();
  });

  it("entrando directo, Volver lleva a Lotes", async () => {
    abrir("dueno", "/lotes/lo-1");
    await screen.findByRole("heading", { level: 1, name: "Lote 1" });
    expect(volver()).toHaveAttribute("href", "/lotes");
  });

  it("muestra el desmonte del lote y no el de otro", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "de-1", lote_id: "lo-3" }), desmonte({ id: "de-2", lote_id: "lo-2", ha: "1.00" }));
    abrir("dueno", "/lotes/lo-3");
    const historial = await screen.findByRole("region", { name: "Historial del lote" });
    expect(await within(historial).findByRole("button", { name: /^Desmonte de 5 ha en Lote 3/ })).toBeInTheDocument();
    expect(within(historial).queryByRole("button", { name: /Lote 2/ })).not.toBeInTheDocument();
  });

  it("no muestra lo anulado", async () => {
    estadoSimulada().labores.find((l) => l.id === "la-2")!.anulada_en = `${HOY}T09:00:00-03:00`;
    abrir("dueno", "/lotes/lo-1");
    const historial = await screen.findByRole("region", { name: "Historial del lote" });
    await within(historial).findByRole("button", { name: /^Pulverización/ });
    expect(within(historial).queryByRole("button", { name: /^Disco/ })).not.toBeInTheDocument();
  });

  it("una lluvia se anula desde el lote y se avisa", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await usuario.click(await screen.findByRole("button", { name: /^Lluvia de 40 mm/ }));
    await usuario.click(screen.getByRole("button", { name: "Anular esta lluvia" }));
    await usuario.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste los 40 mm/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Lluvia de 40 mm/ })).not.toBeInTheDocument());
  });

  it("un lote sin cargas lo dice (las lluvias del establecimiento no cuentan)", async () => {
    estadoSimulada().lluvias = [];
    abrir("dueno", "/lotes/lo-3");
    expect(await screen.findByText("Este lote todavía no tiene cargas en el último año.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Datos del lote" })).toHaveTextContent("En preparación");
  });

  it("un lote que no existe dice que no existe, sin reintentar", async () => {
    abrir("dueno", "/lotes/no-existe");
    expect(await screen.findByText("El lote no existe.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("si falla, permite reintentar", async () => {
    servidor.use(http.get("*/api/lotes/:id/historial", () => HttpResponse.json({ error: "x", mensaje: "Sin conexión." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await screen.findByRole("alert");
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("region", { name: "Historial del lote" })).toBeInTheDocument();
  });
});

describe("gasto del lote", () => {
  it("muestra el total, por ha, servicios e insumos y el gasto por tipo de labor", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    const gasto = await screen.findByRole("region", { name: "Gasto del lote" });
    // Pulverización 2.700 (servicio 1.440 e insumos 1.260) y un disco sin precio: 2.700 sobre 120 ha.
    await within(gasto).findByText("US$ 2.700 en total");
    const grande = gasto.querySelector(".gasto__principal")!;
    expect(grande).toHaveTextContent("US$ 22,50 por ha");
    // Primero lo que cuesta cada hectárea, y el total debajo.
    expect(grande.compareDocumentPosition(within(gasto).getByText("US$ 2.700 en total"))).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(within(gasto).getByText("US$ 2.700 en total")).toHaveClass("gasto__secundario");
    expect(gasto).toHaveTextContent("Soja 2026/27");
    expect(gasto).not.toHaveTextContent("Servicios");
    await verGasto(usuario);
    expect(gasto).toHaveTextContent("Servicios");
    expect(gasto).toHaveTextContent("US$ 1.440");
    expect(gasto).toHaveTextContent("US$ 1.260");
    const porTipo = within(gasto).getByRole("list", { name: "Gasto por tipo de labor" });
    expect(within(porTipo).getAllByRole("listitem").map((l) => l.textContent)).toEqual([
      expect.stringContaining("Pulverización con mosquito"), expect.stringContaining("Disco desencontrado"),
    ]);
    expect(porTipo).toHaveTextContent("Sin costo todavía");
  });

  it("avisa cuántas labores tienen el costo incompleto: el total puede ser mayor", async () => {
    abrir("dueno", "/lotes/lo-1");
    const gasto = await screen.findByRole("region", { name: "Gasto del lote" });
    expect(await within(gasto).findByText("1 labor con costo incompleto")).toBeInTheDocument();
    expect(gasto).toHaveTextContent("El total puede ser mayor.");
  });

  it("una labor anulada no cuenta", async () => {
    estadoSimulada().labores.find((l) => l.id === "la-1")!.anulada_en = `${HOY}T09:00:00-03:00`;
    abrir("dueno", "/lotes/lo-1");
    const gasto = await screen.findByRole("region", { name: "Gasto del lote" });
    // Queda solo el disco, sin valor de referencia: no hay costo para mostrar.
    expect(await within(gasto).findByText("Sin costo todavía", { selector: ".gasto__principal" })).toBeInTheDocument();
    expect(gasto).not.toHaveTextContent("2.700");
  });

  it("el desmonte no suma al lote: va aparte", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "de-1", lote_id: "lo-1", fecha: HOY }));
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    const gasto = await screen.findByRole("region", { name: "Gasto del lote" });
    expect(await within(gasto).findByText("US$ 2.700 en total")).toBeInTheDocument();
    await verGasto(usuario);
    expect(gasto).toHaveTextContent("Aparte, no suma al lote: desmonte de 5 ha por US$ 10.000");
  });

  it("un lote sin labores lo dice en vez de quedar vacío", async () => {
    abrir("dueno", "/lotes/lo-3");
    const gasto = await screen.findByRole("region", { name: "Gasto del lote" });
    expect(await within(gasto).findByText(/Todavía no hay labores en este lote/)).toBeInTheDocument();
  });

  it("si falla, permite reintentar", async () => {
    servidor.use(http.get("*/api/lotes/:id/gasto", () => HttpResponse.json({ error: "x", mensaje: "Sin conexión." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    const gasto = await screen.findByRole("region", { name: "Gasto del lote" });
    await within(gasto).findByRole("alert");
    await usuario.click(within(gasto).getByRole("button", { name: "Reintentar" }));
    expect(await within(gasto).findByText("US$ 2.700 en total")).toBeInTheDocument();
  });

  it("el encargado sin costos no lo pide: el backend lo rechazaría", async () => {
    const vistos: string[] = [];
    servidor.events.on("request:start", ({ request }) => { vistos.push(new URL(request.url).pathname); });
    abrir("encargado", "/lotes/lo-1");
    await screen.findByRole("region", { name: "Historial del lote" });
    expect(vistos.some((p) => p.endsWith("/gasto"))).toBe(false);
  });
});

describe("costo por ha de cada labor y lo que falta cargar", () => {
  it("cada tipo de labor muestra su costo por ha", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await verGasto(usuario);
    const porTipo = await screen.findByRole("list", { name: "Gasto por tipo de labor" });
    // 2.700 sobre las 120 ha del ciclo; el disco no tiene precio: lo dice, no muestra cero.
    expect(porTipo).toHaveTextContent("US$ 22,50 por ha");
    expect(porTipo).toHaveTextContent("Sin costo todavía");
    expect(porTipo).not.toHaveTextContent("US$ 0");
  });

  it("lista las labores con el costo incompleto, qué les falta y a dónde ir a cargarlo", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await verGasto(usuario);
    const falta = await screen.findByRole("region", { name: "Lo que falta cargar" });
    expect(within(falta).getByText(/^Disco desencontrado · Lote 1 · /)).toBeInTheDocument();
    expect(falta).toHaveTextContent("Falta el valor de referencia de Disco desencontrado");
    expect(within(falta).getByRole("link", { name: "Cargar el valor" })).toHaveAttribute("href", "/valores");
  });

  it("si no falta nada, no aparece la lista", async () => {
    estadoSimulada().labores.find((l) => l.id === "la-2")!.anulada_en = `${HOY}T09:00:00-03:00`;
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await verGasto(usuario);
    await screen.findByText("US$ 2.700 en total");
    expect(screen.queryByRole("region", { name: "Lo que falta cargar" })).not.toBeInTheDocument();
  });

  it("falta el precio de un insumo: lleva a los productos", async () => {
    const la1 = estadoSimulada().labores.find((l) => l.id === "la-1")!;
    la1.insumos[0].precio_unitario = null;
    la1.costos.costo_incompleto = true;
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await verGasto(usuario);
    const falta = await screen.findByRole("region", { name: "Lo que falta cargar" });
    expect(falta).toHaveTextContent("Falta el precio de Glifosato 66%");
    expect(within(falta).getByRole("link", { name: "Cargar el precio" })).toHaveAttribute("href", "/productos");
  });
});

describe("por rol (RB-18)", () => {
  it("el dueño ve el lugar del gasto del lote", async () => {
    abrir("dueno", "/lotes/lo-1");
    expect(await screen.findByRole("region", { name: "Gasto del lote" })).toBeInTheDocument();
  });

  it("el encargado con costos también", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    abrir("encargado", "/lotes/lo-1");
    expect(await screen.findByRole("region", { name: "Gasto del lote" })).toBeInTheDocument();
  });

  it("el encargado sin costos no ve el gasto ni ningún importe, tampoco al ampliar una labor", async () => {
    const { usuario } = abrir("encargado", "/lotes/lo-1");
    await usuario.click(await screen.findByRole("button", { name: /^Pulverización con mosquito/ }));
    expect(screen.queryByRole("region", { name: "Gasto del lote" })).not.toBeInTheDocument();
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("el encargado sin costos no ve el costo de un desmonte del lote", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "de-1" }));
    const { usuario } = abrir("encargado", "/lotes/lo-3");
    await usuario.click(await screen.findByRole("button", { name: /^Desmonte de 5 ha/ }));
    expect(screen.queryByText(/US\$|Costo/)).not.toBeInTheDocument();
  });

  it("el dueño ve el costo del desmonte, con su aclaración", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "de-1" }));
    const { usuario } = abrir("dueno", "/lotes/lo-3");
    await usuario.click(await screen.findByRole("button", { name: /^Desmonte de 5 ha/ }));
    expect(screen.getByText("El costo va al establecimiento, no al lote.")).toBeInTheDocument();
  });
});
