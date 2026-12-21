// Gasoil (RF-45): cargar los litros, con precio opcional por litro o total, en pesos o dólares; ver la lista y anular con motivo (RN-09).
// Sin importes para el encargado sin costos (RB-18). Mismas validaciones que el bot.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { CombustibleSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

// La simulada en los tests usa tipo de cambio 1000 (estado.ts, TC_SIM).

function pedidos(metodo: string, ruta: RegExp) {
  const vistos: { cuerpo: unknown; clave: string | null }[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) {
      vistos.push({ cuerpo: await request.clone().json().catch(() => null), clave: request.headers.get("Idempotency-Key") });
    }
  });
  return vistos;
}

function carga(c: Partial<CombustibleSim> & { id: string }): CombustibleSim {
  return {
    fecha: HOY, litros: "5000.00", moneda: "ARS", precio_litro: "2050.0000", importe_total: "10250000.00", tipo_cambio: "1000.0000",
    total_usd: "10250.00", precio_litro_usd: "2.0500", origen: "bot", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`,
    anulada_en: null, anulada_por: null, motivo_anulacion: null, ...c,
  };
}

async function llenar(usuario: ReturnType<typeof abrir>["usuario"], litros: string, precio: string) {
  await usuario.type(await screen.findByLabelText("Litros"), litros);
  await usuario.type(screen.getByLabelText(/^(Precio por litro|Total de la factura)$/), precio);
}

describe("cargar gasoil", () => {
  it("guarda con el precio por litro en pesos, de hoy, y dice cómo quedó", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await llenar(usuario, "5000", "2050");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));

    expect(await screen.findByText(/Listo: 5\.000 l el /)).toHaveTextContent("$ 2.050 por litro · total $ 10.250.000");
    expect(guardados).toHaveLength(1);
    expect(guardados[0].cuerpo).toEqual({ fecha: HOY, litros: "5000.00", moneda: "ARS", precio_litro: "2050.0000", importe_total: null });
    expect(guardados[0].clave).toBeTruthy();
    expect(estadoSimulada().combustible).toHaveLength(1);
    expect(estadoSimulada().combustible[0]).toMatchObject({ origen: "panel", total_usd: "10250.00" });
  });

  it("sin precio guarda solo los litros: es opcional y no suma a los costos (21/12/2026)", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await usuario.type(await screen.findByLabelText("Litros"), "15000");
    expect(screen.getByRole("group", { name: "Precio (opcional)" })).toBeInTheDocument();
    expect(screen.getByLabelText("Precio por litro")).toHaveAccessibleDescription("Es solo para tenerlo anotado: no suma a los costos.");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    expect(await screen.findByText(/Listo: 15\.000 l el /)).not.toHaveTextContent("$");
    expect(guardados[0].cuerpo).toEqual({ fecha: HOY, litros: "15000.00", moneda: "ARS", precio_litro: null, importe_total: null });
    await usuario.click(screen.getByRole("link", { name: "Ver el gasoil cargado" }));
    expect(await screen.findByText("Últimos 30 días: 15.000 l")).toBeInTheDocument();
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("con el total de la factura manda el total y no el precio por litro", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await usuario.click(await screen.findByRole("button", { name: "Total de la factura" }));
    await llenar(usuario, "4000", "8000000");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    expect(await screen.findByText(/Listo: 4\.000 l/)).toHaveTextContent("$ 2.000 por litro · total $ 8.000.000");
    expect(guardados[0].cuerpo).toMatchObject({ precio_litro: null, importe_total: "8000000.00" });
  });

  it("en dólares guarda sin tipo de cambio", async () => {
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await usuario.click(await screen.findByRole("button", { name: "Dólares" }));
    await llenar(usuario, "1000", "1,25");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    expect(await screen.findByText(/Listo: 1\.000 l/)).toHaveTextContent("US$ 1,25 por litro · total US$ 1.250");
    expect(estadoSimulada().combustible[0]).toMatchObject({ moneda: "USD", tipo_cambio: null, total_usd: "1250.00" });
  });

  it("Hoy y Ayer eligen la fecha, y Ayer se guarda como ayer", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    expect(await screen.findByRole("button", { name: "Hoy" })).toHaveAttribute("aria-pressed", "true");
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    expect(screen.getByRole("button", { name: "Ayer" })).toHaveAttribute("aria-pressed", "true");
    await llenar(usuario, "100", "2000");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    await screen.findByText(/Listo:/);
    expect((guardados[0].cuerpo as { fecha: string }).fecha).toBe("2026-12-02");
  });

  it("sin litros o con un número ambiguo, lo dice en su campo y no pide nada al backend", async () => {
    const pedidosBackend = pedidos("POST", /^\/api\/combustible/);
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await usuario.click(await screen.findByRole("button", { name: "Guardar gasoil" }));
    expect(screen.getByText("Escribí los litros, por ejemplo 5000.")).toBeInTheDocument();
    expect(screen.getByLabelText("Litros")).toBeInvalid();

    await usuario.type(screen.getByLabelText("Litros"), "5000");
    await usuario.type(screen.getByLabelText("Precio por litro"), "caro");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    expect(screen.getByText("Escribí el precio por litro, por ejemplo 2050.")).toBeInTheDocument();

    await usuario.clear(screen.getByLabelText("Precio por litro"));
    await usuario.type(screen.getByLabelText("Precio por litro"), "2.050");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    expect(screen.getByText(/¿2\.050 son miles\?/)).toBeInTheDocument();
    expect(pedidosBackend).toHaveLength(0);
  });

  it("un error del backend se muestra en el campo que corresponde y no guarda", async () => {
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await llenar(usuario, "0", "2050");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    expect(await screen.findByText("Los litros tienen que ser más que cero.")).toBeInTheDocument();
    expect(screen.getByLabelText("Litros")).toBeInvalid();
    expect(estadoSimulada().combustible).toHaveLength(0);
  });

  it("un corte al guardar avisa que no sabe si se guardó, y al reintentar usa la misma clave contra duplicados", async () => {
    const guardados = pedidos("POST", /^\/api\/combustible$/);
    servidor.use(http.post("*/api/combustible", () => HttpResponse.error(), { once: true }));
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await llenar(usuario, "5000", "2050");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    expect(await screen.findByText(/No sabemos si se guardó/)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    await screen.findByText(/Listo: 5\.000 l/);
    expect(guardados).toHaveLength(2);
    expect(guardados[0].clave).toBe(guardados[1].clave);
    expect(estadoSimulada().combustible).toHaveLength(1);
  });

  it("después de guardar se puede cargar otro con el formulario vacío, o ir a la lista", async () => {
    const { usuario } = abrir("dueno", "/gasoil/nuevo");
    await llenar(usuario, "5000", "2050");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    await screen.findByText(/Listo:/);
    expect(screen.getByRole("link", { name: "Ver el gasoil cargado" })).toHaveAttribute("href", "/gasoil");
    await usuario.click(screen.getByRole("button", { name: "Cargar otro" }));
    expect(screen.getByLabelText("Litros")).toHaveValue("");
  });
});

describe("ver el gasoil cargado", () => {
  it("lista lo de los últimos 30 días, lo más nuevo primero, con el total en litros y en dólares", async () => {
    const e = estadoSimulada();
    e.combustible.push(
      carga({ id: "g1", fecha: "2026-11-20", litros: "3000.00", importe_total: "6000000.00", precio_litro: "2000.0000", total_usd: "6000.00" }),
      carga({ id: "g2", fecha: HOY }),
      carga({ id: "viejo", fecha: "2026-09-01" }),
    );
    abrir("dueno", "/gasoil");
    const lista = await screen.findByRole("list", { name: "Gasoil cargado" });
    const items = within(lista).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("5.000 l · hoy");
    expect(items[0]).toHaveTextContent("$ 2.050 por litro · total $ 10.250.000");
    expect(items[0]).toHaveTextContent("Juan Pérez · por WhatsApp");
    expect(items[1]).toHaveTextContent("3.000 l");
    expect(screen.getByText(/Últimos 30 días: 8\.000 l · US\$ 16\.250 anotados, no suman a los costos/)).toBeInTheDocument();
  });

  it("sin cargas, lo dice, y ofrece cargar", async () => {
    abrir("dueno", "/gasoil");
    expect(await screen.findByText("No hay gasoil cargado en los últimos 30 días.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cargar gasoil" })).toHaveAttribute("href", "/gasoil/nuevo");
  });

  it("si falla, lo dice y deja reintentar", async () => {
    // Un 403 no se reintenta solo: el error queda a la vista de entrada.
    servidor.use(http.get("*/api/combustible", () => HttpResponse.json({ error: "sin_permiso", mensaje: "No pudimos cargar el gasoil." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/gasoil");
    expect(await screen.findByText(/No pudimos cargar el gasoil\./)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("No hay gasoil cargado en los últimos 30 días.")).toBeInTheDocument();
  });
});

describe("anular gasoil", () => {
  it("el dueño anula con motivo: la fila desaparece y avisa que se anuló", async () => {
    estadoSimulada().combustible.push(carga({ id: "g1" }));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/gasoil");
    await usuario.click(await screen.findByRole("button", { name: /^Anular 5\.000 l/ }));
    const dialogo = within(screen.getByRole("dialog"));
    await usuario.type(dialogo.getByLabelText("Motivo (opcional)"), "estaba repetida");
    await usuario.click(dialogo.getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste los 5\.000 l del /)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Gasoil cargado" })).not.toBeInTheDocument();
    expect(anulaciones[0].cuerpo).toEqual({ motivo: "estaba repetida" });
    expect(estadoSimulada().combustible[0]).toMatchObject({ anulada_por: "u-dueno", motivo_anulacion: "estaba repetida" });
  });

  it("sin motivo manda nulo, nunca vacío", async () => {
    estadoSimulada().combustible.push(carga({ id: "g1" }));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/gasoil");
    await usuario.click(await screen.findByRole("button", { name: /^Anular/ }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText(/Listo: anulaste/);
    expect(anulaciones[0].cuerpo).toEqual({ motivo: null });
  });

  it("el encargado solo puede anular lo que cargó él", async () => {
    estadoSimulada().combustible.push(carga({ id: "ajena" }), carga({ id: "propia", litros: "800.00", creado_por: "u-encargado", origen: "panel" }));
    abrir("encargado", "/gasoil");
    await screen.findByRole("list", { name: "Gasoil cargado" });
    expect(screen.getAllByRole("button", { name: /^Anular/ })).toHaveLength(1);
    expect(screen.getByRole("button", { name: /^Anular 800 l/ })).toBeInTheDocument();
  });

  it("si otra persona ya la anuló, lo dice en el diálogo", async () => {
    estadoSimulada().combustible.push(carga({ id: "g1" }));
    const { usuario } = abrir("dueno", "/gasoil");
    await usuario.click(await screen.findByRole("button", { name: /^Anular/ }));
    estadoSimulada().combustible[0].anulada_en = "ya";
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText("La carga de combustible no existe o ya está anulada.")).toBeInTheDocument();
  });
});

describe("gasoil por rol (RB-18)", () => {
  it("el encargado sin costos ve los litros y no ve ningún importe, ni en la lista ni en el Historial", async () => {
    estadoSimulada().combustible.push(carga({ id: "g1" }));
    const { usuario } = abrir("encargado", "/gasoil");
    const lista = await screen.findByRole("list", { name: "Gasoil cargado" });
    expect(lista).toHaveTextContent("5.000 l · hoy");
    expect(screen.getByText("Últimos 30 días: 5.000 l")).toBeInTheDocument();
    expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();

    await usuario.click(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Historial" }));
    await usuario.click(await screen.findByRole("button", { name: "Gasoil, 5.000 l" }));
    expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();
    expect(screen.queryByText("Precio por litro")).not.toBeInTheDocument();
  });

  it("el encargado sin costos carga igual: el panel le pide el precio, pero lo guardado no se lo muestra", async () => {
    const { usuario } = abrir("encargado", "/gasoil/nuevo");
    await llenar(usuario, "5000", "2050");
    await usuario.click(screen.getByRole("button", { name: "Guardar gasoil" }));
    const listo = await screen.findByText(/Listo: 5\.000 l/);
    expect(listo).not.toHaveTextContent("$");
    expect(estadoSimulada().combustible[0]).toMatchObject({ precio_litro: "2050.0000", creado_por: "u-encargado" });
  });

  it("el encargado con costos habilitados ve los importes", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    estadoSimulada().combustible.push(carga({ id: "g1" }));
    abrir("encargado", "/gasoil");
    const lista = await screen.findByRole("list", { name: "Gasoil cargado" });
    expect(lista).toHaveTextContent("$ 2.050 por litro · total $ 10.250.000");
    expect(screen.getByText(/Últimos 30 días: 5\.000 l · US\$ 10\.250/)).toBeInTheDocument();
  });

  it("aunque el backend mandara importes, el encargado sin costos no los ve", async () => {
    servidor.use(http.get("*/api/combustible", () => HttpResponse.json({
      desde: "2026-11-03", hasta: HOY, litros: "5000.00", total_usd: "10250.00",
      cargas: [{ id: "g1", fecha: HOY, litros: "5000.00", moneda: "ARS", precio_litro: "2050.0000", importe_total: "10250000.00", total_usd: "10250.00",
        origen: "bot", creado_por: { id: "u-dueno", nombre: "Juan Pérez" }, creado_en: `${HOY}T10:00:00-03:00`, puede_anular: false }],
    })));
    abrir("encargado", "/gasoil");
    await screen.findByRole("list", { name: "Gasoil cargado" });
    expect(screen.queryByText(/\$|US\$/)).not.toBeInTheDocument();
  });
});

describe("gasoil en el Historial", () => {
  it("aparece con su ícono propio, se amplía y se anula desde ahí", async () => {
    estadoSimulada().combustible.push(carga({ id: "g1" }));
    const { usuario } = abrir("dueno", "/historial");
    const fila = await screen.findByRole("button", { name: "Gasoil, 5.000 l" });
    expect(fila.querySelector("[data-icono]")).toHaveAttribute("data-icono", "gasoil");
    await usuario.click(fila);
    expect(screen.getByText("Precio por litro").nextSibling).toHaveTextContent("$ 2.050");
    expect(screen.getByRole("link", { name: "Ver todo el gasoil" })).toHaveAttribute("href", "/gasoil");
    await usuario.click(screen.getByRole("button", { name: "Anular esta carga" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/Listo: anulaste los 5\.000 l de gasoil/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: "Gasoil, 5.000 l" })).not.toBeInTheDocument());
  });
});
