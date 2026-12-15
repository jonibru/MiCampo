// Desmonte (RF-02, RN-18): pasar ha de monte a limpias en un lote antes de la siembra, con su costo al establecimiento.
// Cargar, ver la lista y anular con motivo (RN-09); sin costos para el encargado sin costos (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { DesmonteSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

// Lotes de la simulada: Lote 1 (La Loma) sembrado, con 30 ha de monte; Lote 2 sin monte; Lote 3 (El Bajo) sin ciclo,
// 50 ha limpias y 10 de monte. Tipo de cambio 1000 en los tests.

function pedidos(metodo: string, ruta: RegExp) {
  const vistos: { cuerpo: unknown; clave: string | null }[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) {
      vistos.push({ cuerpo: await request.clone().json().catch(() => null), clave: request.headers.get("Idempotency-Key") });
    }
  });
  return vistos;
}

const lote = (id: string) => estadoSimulada().lotes.find((l) => l.id === id)!;

function desmonte(d: Partial<DesmonteSim> & { id: string }): DesmonteSim {
  return {
    lote_id: "lo-3", fecha: HOY, ha: "5.00", costo: { importe: "2000.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "10000.00",
    origen: "bot", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...d,
  };
}

async function llenar(usuario: ReturnType<typeof abrir>["usuario"], ha: string, costo: string, loteId = "lo-3") {
  await usuario.selectOptions(await screen.findByLabelText("Lote"), loteId);
  await usuario.type(screen.getByLabelText("Hectáreas desmontadas"), ha);
  await usuario.type(screen.getByLabelText(/^Costo (por hectárea|total)$/), costo);
}

describe("cargar un desmonte", () => {
  it("ofrece solo los lotes con monte, con cuánto tienen", async () => {
    abrir("dueno", "/desmontes/nuevo");
    const selector = await screen.findByLabelText("Lote");
    await waitFor(() => expect(within(selector).getAllByRole("option").length).toBeGreaterThan(1));
    expect(within(selector).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Elegí el lote…", "El Bajo · Lote 3 (10 ha de monte)", "La Loma · Lote 1 (30 ha de monte)",
    ]);
  });

  it("guarda con el costo por ha en dólares: pasa ha a limpias y dice cómo quedó", async () => {
    const guardados = pedidos("POST", /^\/api\/desmontes$/);
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await llenar(usuario, "5", "2000");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(await screen.findByText(/Listo: 5 ha desmontadas en El Bajo · Lote 3/)).toHaveTextContent("US$ 2.000 por ha · US$ 10.000 en total");
    expect(guardados).toHaveLength(1);
    expect(guardados[0].cuerpo).toEqual({ lote_id: "lo-3", fecha: HOY, ha: "5.00", costo: { importe: "2000.0000", por: "ha", moneda: "USD" } });
    expect(guardados[0].clave).toBeTruthy();
    expect(lote("lo-3")).toMatchObject({ ha_limpias: "55.00", ha_monte: "5.00" });
    expect(estadoSimulada().desmontes[0]).toMatchObject({ origen: "panel", costo_usd: "10000.00" });
  });

  it("con el costo total en pesos, lo pasa a dólares con el tipo de cambio actual", async () => {
    const guardados = pedidos("POST", /^\/api\/desmontes$/);
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await usuario.click(await screen.findByRole("button", { name: "Total" }));
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    await llenar(usuario, "4", "5000000");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(await screen.findByText(/Listo: 4 ha desmontadas/)).toHaveTextContent("$ 5.000.000 · US$ 5.000 en total");
    expect(guardados[0].cuerpo).toMatchObject({ costo: { importe: "5000000.0000", por: "total", moneda: "ARS" } });
  });

  it("el costo puede ser cero", async () => {
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await llenar(usuario, "2", "0");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(await screen.findByText(/Listo: 2 ha desmontadas/)).toBeInTheDocument();
  });

  it("sin lote, sin ha o sin costo, o con un número ambiguo, lo dice en su campo y no pide nada al backend", async () => {
    const backend = pedidos("POST", /^\/api\/desmontes/);
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await usuario.click(await screen.findByRole("button", { name: "Guardar desmonte" }));
    expect(screen.getByText("Elegí el lote.")).toBeInTheDocument();
    expect(screen.getByLabelText("Lote")).toBeInvalid();

    await usuario.selectOptions(screen.getByLabelText("Lote"), "lo-3");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(screen.getByText("Escribí las hectáreas desmontadas, por ejemplo 15 o 12,5.")).toBeInTheDocument();

    await usuario.type(screen.getByLabelText("Hectáreas desmontadas"), "5");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(screen.getByText("Escribí el costo por hectárea, por ejemplo 2000.")).toBeInTheDocument();

    await usuario.type(screen.getByLabelText("Costo por hectárea"), "2.000");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(screen.getByText(/¿2\.000 son miles\?/)).toBeInTheDocument();
    expect(backend).toHaveLength(0);
  });

  it("más ha que las de monte: el backend lo rechaza y lo dice en el campo de ha", async () => {
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await llenar(usuario, "11", "2000");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(await screen.findByText("El lote tiene 10 ha de monte: no se pueden desmontar 11.")).toBeInTheDocument();
    expect(screen.getByLabelText("Hectáreas desmontadas")).toBeInvalid();
    expect(lote("lo-3").ha_monte).toBe("10.00");
  });

  it("un lote ya sembrado no se desmonta: lo explica en el campo del lote", async () => {
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await llenar(usuario, "5", "2000", "lo-1");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(await screen.findByText("El lote ya está sembrado: el desmonte se carga antes de la siembra.")).toBeInTheDocument();
    expect(screen.getByLabelText("Lote")).toBeInvalid();
    expect(estadoSimulada().desmontes).toHaveLength(0);
  });

  it("un corte al guardar avisa que no sabe si se guardó, y al reintentar usa la misma clave contra duplicados", async () => {
    const guardados = pedidos("POST", /^\/api\/desmontes$/);
    servidor.use(http.post("*/api/desmontes", () => HttpResponse.error(), { once: true }));
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await llenar(usuario, "5", "2000");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    expect(await screen.findByText(/No sabemos si se guardó/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    await screen.findByText(/Listo: 5 ha/);
    expect(guardados).toHaveLength(2);
    expect(guardados[0].clave).toBe(guardados[1].clave);
    expect(estadoSimulada().desmontes).toHaveLength(1);
    expect(lote("lo-3").ha_limpias).toBe("55.00");
  });

  it("sin lotes con monte, lo dice y no deja guardar", async () => {
    for (const l of estadoSimulada().lotes) l.ha_monte = "0.00";
    abrir("dueno", "/desmontes/nuevo");
    expect(await screen.findByText("Ningún lote tiene hectáreas de monte para desmontar.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guardar desmonte" })).toBeDisabled();
  });

  it("después de guardar se puede cargar otro con el formulario vacío, o ir a la lista", async () => {
    const { usuario } = abrir("dueno", "/desmontes/nuevo");
    await llenar(usuario, "5", "2000");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    await screen.findByText(/Listo:/);
    expect(screen.getByRole("link", { name: "Ver los desmontes" })).toHaveAttribute("href", "/desmontes");
    await usuario.click(screen.getByRole("button", { name: "Cargar otro" }));
    expect(screen.getByLabelText("Hectáreas desmontadas")).toHaveValue("");
  });
});

describe("ver los desmontes", () => {
  it("lista los del último año, lo más nuevo primero, con el total de ha y de dólares", async () => {
    estadoSimulada().desmontes.push(
      desmonte({ id: "d1", fecha: "2026-06-01", ha: "3.00", lote_id: "lo-1", costo_usd: "6000.00" }),
      desmonte({ id: "d2" }),
      desmonte({ id: "viejo", fecha: "2025-01-01" }),
    );
    abrir("dueno", "/desmontes");
    const items = within(await screen.findByRole("list", { name: "Desmontes cargados" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("5 ha · hoy");
    expect(items[0]).toHaveTextContent("El Bajo · Lote 3");
    expect(items[0]).toHaveTextContent("US$ 2.000 por ha · US$ 10.000 en total");
    expect(items[1]).toHaveTextContent("La Loma · Lote 1");
    expect(screen.getByText(/Último año: 8 ha · US\$ 16\.000/)).toBeInTheDocument();
  });

  it("sin desmontes, lo dice, y ofrece cargar", async () => {
    abrir("dueno", "/desmontes");
    expect(await screen.findByText("No hay desmontes cargados en el último año.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cargar desmonte" })).toHaveAttribute("href", "/desmontes/nuevo");
  });
});

describe("anular un desmonte", () => {
  it("el dueño anula con motivo: las ha vuelven a ser de monte y avisa que se anuló", async () => {
    const e = estadoSimulada();
    lote("lo-3").ha_limpias = "55.00";
    lote("lo-3").ha_monte = "5.00";
    e.desmontes.push(desmonte({ id: "d1" }));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/desmontes");
    await usuario.click(await screen.findByRole("button", { name: /^Anular el desmonte de 5 ha en Lote 3/ }));
    const dialogo = within(screen.getByRole("dialog"));
    expect(dialogo.getByText(/Las ha vuelven a ser de monte\./)).toBeInTheDocument();
    await usuario.type(dialogo.getByLabelText("Motivo (opcional)"), "me equivoqué de lote");
    await usuario.click(dialogo.getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste el desmonte de 5 ha en Lote 3\. Las ha vuelven a ser de monte\./)).toBeInTheDocument();
    expect(anulaciones[0].cuerpo).toEqual({ motivo: "me equivoqué de lote" });
    expect(lote("lo-3")).toMatchObject({ ha_limpias: "50.00", ha_monte: "10.00" });
    expect(e.desmontes[0]).toMatchObject({ anulada_por: "u-dueno", motivo_anulacion: "me equivoqué de lote" });
  });

  it("si el lote ya no tiene esas ha limpias, el backend lo rechaza y lo dice en el diálogo", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "d1", ha: "60.00" }));
    const { usuario } = abrir("dueno", "/desmontes");
    await usuario.click(await screen.findByRole("button", { name: /^Anular el desmonte/ }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText("El lote tiene 50 ha limpias: no se puede deshacer un desmonte de 60 ha.")).toBeInTheDocument();
    expect(estadoSimulada().desmontes[0].anulada_en).toBeNull();
  });

  it("el encargado solo puede anular lo que cargó él", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "ajeno" }), desmonte({ id: "propio", ha: "2.00", creado_por: "u-encargado", origen: "panel" }));
    abrir("encargado", "/desmontes");
    await screen.findByRole("list", { name: "Desmontes cargados" });
    expect(screen.getAllByRole("button", { name: /^Anular/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: /^Anular el desmonte de 2 ha/ })).toBeInTheDocument();
  });
});

describe("desmontes por rol (RB-18)", () => {
  it("el encargado sin costos ve el lote y las ha, y ningún importe, ni en la lista ni en el Historial", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "d1" }));
    const { usuario } = abrir("encargado", "/desmontes");
    const lista = await screen.findByRole("list", { name: "Desmontes cargados" });
    expect(lista).toHaveTextContent("5 ha · hoy");
    expect(lista).toHaveTextContent("El Bajo · Lote 3");
    expect(screen.getByText("Último año: 5 ha")).toBeInTheDocument();
    expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();

    await usuario.click(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Historial" }));
    await usuario.click(await screen.findByRole("button", { name: "Desmonte de 5 ha en Lote 3" }));
    expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();
    expect(screen.queryByText("Costo")).not.toBeInTheDocument();
  });

  it("el encargado sin costos carga igual: el panel le pide el costo, pero lo guardado no se lo muestra", async () => {
    const { usuario } = abrir("encargado", "/desmontes/nuevo");
    await llenar(usuario, "5", "2000");
    await usuario.click(screen.getByRole("button", { name: "Guardar desmonte" }));
    const listo = await screen.findByText(/Listo: 5 ha desmontadas/);
    expect(listo).not.toHaveTextContent("US$");
    expect(estadoSimulada().desmontes[0]).toMatchObject({ costo_usd: "10000.00", creado_por: "u-encargado" });
  });

  it("el encargado con costos habilitados ve los importes", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    estadoSimulada().desmontes.push(desmonte({ id: "d1" }));
    abrir("encargado", "/desmontes");
    expect(await screen.findByRole("list", { name: "Desmontes cargados" })).toHaveTextContent("US$ 2.000 por ha · US$ 10.000 en total");
    expect(screen.getByText(/Último año: 5 ha · US\$ 10\.000/)).toBeInTheDocument();
  });

  it("aunque el backend mandara costos, el encargado sin costos no los ve", async () => {
    servidor.use(http.get("*/api/desmontes", () => HttpResponse.json({
      desde: "2025-12-03", hasta: HOY, ha: "5.00", costo_usd: "10000.00",
      desmontes: [{ id: "d1", lote: { id: "lo-3", nombre: "Lote 3", campo: "El Bajo" }, fecha: HOY, ha: "5.00", origen: "bot",
        creado_por: { id: "u-dueno", nombre: "Juan Pérez" }, creado_en: `${HOY}T10:00:00-03:00`, puede_anular: false,
        costo: { importe: "2000.0000", por: "ha", moneda: "USD", tipo_cambio: null }, costo_usd: "10000.00" }],
    })));
    abrir("encargado", "/desmontes");
    await screen.findByRole("list", { name: "Desmontes cargados" });
    expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();
  });
});

describe("desmontes en el Historial", () => {
  it("aparece con su ícono propio, se amplía y se anula desde ahí", async () => {
    estadoSimulada().desmontes.push(desmonte({ id: "d1" }));
    lote("lo-3").ha_limpias = "55.00";
    lote("lo-3").ha_monte = "5.00";
    const { usuario } = abrir("dueno", "/historial");
    const fila = await screen.findByRole("button", { name: "Desmonte de 5 ha en Lote 3" });
    expect(fila.querySelector("[data-icono]")).toHaveAttribute("data-icono", "desmonte");
    await usuario.click(fila);
    expect(screen.getByText("Costo").nextSibling).toHaveTextContent("US$ 2.000 por ha · US$ 10.000 en total");
    expect(screen.getByText("El costo va al establecimiento, no al lote.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Anular este desmonte" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste el desmonte de 5 ha en Lote 3/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Desmonte de 5 ha en Lote 3" })).not.toBeInTheDocument());
  });
});
