// Pantalla de valores de referencia (RF-37, RN-29): los ve cualquiera; los cambia el dueño y rigen desde hoy.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { HOY } from "./preparar";

// Estado inicial: siembra 45, mosquito 12, fertilización 15,5, pago por hora 4,5, 8 horas por día; el resto sin cargar.

describe("ver valores", () => {
  it("el dueño ve cada valor vigente, desde cuándo rige, y 'Sin cargar' lo que falta", async () => {
    abrir("dueno", "/valores");
    expect(await screen.findByLabelText("Siembra")).toHaveValue("45");
    expect(screen.getByLabelText("Fertilización")).toHaveValue("15,5");
    expect(screen.getByLabelText("Pago por día de temporales")).toHaveValue("30000");
    expect(screen.getByLabelText("Pago por día de temporales")).toHaveAccessibleDescription(/^Pesos por día y por persona/);
    expect(screen.queryByLabelText(/hora/i)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Pulverización con dron")).toHaveValue("");
    expect(screen.getByLabelText("Pulverización con dron")).toHaveAttribute("placeholder", "Sin cargar");
    expect(screen.getAllByText(/desde el mar 24\/11/).length).toBeGreaterThan(0);
  });

  it("el encargado los ve sin costos habilitados, pero solo para leer (HU-08)", async () => {
    abrir("encargado", "/valores");
    expect(await screen.findByText("Siembra")).toBeInTheDocument();
    expect(screen.getByText("45")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar cambios" })).not.toBeInTheDocument();
    expect(screen.getByText("Los cambia el dueño.")).toBeInTheDocument();
  });
});

describe("cambiar valores", () => {
  it("guarda solo lo que cambió, como valor nuevo que rige desde hoy", async () => {
    const { usuario } = abrir("dueno", "/valores");
    const siembra = await screen.findByLabelText("Siembra");
    await usuario.clear(siembra);
    await usuario.type(siembra, "48,5");
    await usuario.type(screen.getByLabelText("Pulverización con dron"), "20");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("Listo: los valores nuevos rigen desde hoy.")).toBeInTheDocument();
    const { valores } = estadoSimulada();
    expect(valores["servicio:siembra"]).toMatchObject({ valor: "48.5000", vigente_desde: HOY });
    expect(valores["servicio:pulverizacion_dron"]).toMatchObject({ valor: "20.0000", vigente_desde: HOY });
    expect(valores["servicio:fertilizacion"].vigente_desde).not.toBe(HOY); // no se tocó
    expect(await screen.findByLabelText("Siembra")).toHaveValue("48,5");
  });

  it("si no cambió nada, lo dice y no guarda", async () => {
    const { usuario } = abrir("dueno", "/valores");
    const siembra = await screen.findByLabelText("Siembra");
    await usuario.clear(siembra);
    await usuario.type(siembra, "45,00"); // el mismo valor escrito distinto
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("No cambiaste ningún valor.")).toBeInTheDocument();
    expect(estadoSimulada().valores["servicio:siembra"].vigente_desde).not.toBe(HOY);
  });

  it("marca el valor que no es un número o es ambiguo, y no guarda ninguno", async () => {
    const { usuario } = abrir("dueno", "/valores");
    await usuario.type(await screen.findByLabelText("Pulverización con dron"), "veinte");
    await usuario.type(screen.getByLabelText("Pulverización con avión"), "1.000");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("Escribí el valor, por ejemplo 45 o 12,5.")).toBeInTheDocument();
    expect(screen.getByText(/son miles/)).toBeInTheDocument();
    expect(estadoSimulada().valores["servicio:pulverizacion_dron"]).toBeUndefined();
  });

  it("muestra el error del backend en la fila que corresponde y no guarda nada (todo o nada)", async () => {
    const { usuario } = abrir("dueno", "/valores");
    const siembra = await screen.findByLabelText("Siembra");
    await usuario.clear(siembra);
    await usuario.type(siembra, "50");
    const pago = screen.getByLabelText("Pago por día de temporales");
    await usuario.clear(pago);
    await usuario.type(pago, "-5");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("El valor no puede ser negativo.")).toBeInTheDocument();
    expect(pago).toHaveAccessibleDescription(/negativo/);
    expect(estadoSimulada().valores["servicio:siembra"].valor).toBe("45.0000");
  });

  it("un encargado que fuerza el pedido recibe 403 del backend (solo el dueño)", async () => {
    abrir("encargado", "/valores");
    await screen.findByText("Siembra");
    const r = await fetch("http://localhost/api/valores-referencia", {
      method: "POST",
      headers: { Authorization: "Bearer sim-encargado", "Content-Type": "application/json" },
      body: JSON.stringify({ valores: [{ concepto: "pago_dia_temporal", valor: "5", moneda: "USD" }] }),
    });
    expect(r.status).toBe(403);
    await waitFor(() => expect(estadoSimulada().valores.pago_dia_temporal.valor).toBe("30.0000"));
  });
});

describe("pago por día de temporales (RN-17, decisión del 4/12/2026)", () => {
  it("se ve en la moneda en que se cargó y con lo que se usa en US$; el encargado no elige moneda", async () => {
    abrir("encargado", "/valores");
    expect(await screen.findByText("Pago por día de temporales")).toBeInTheDocument();
    expect(screen.getByText(/Pesos por día y por persona/)).toHaveTextContent("se usa US$ 30 (dólar a $ 1.000 al cargarlo)");
    expect(screen.queryByRole("group", { name: "Moneda del pago por día" })).not.toBeInTheDocument();
  });

  it("en pesos por defecto: lo pasa a US$ con el tipo de cambio actual y no lo pide", async () => {
    const { usuario } = abrir("dueno", "/valores");
    const pago = await screen.findByLabelText("Pago por día de temporales");
    expect(within(screen.getByRole("group", { name: "Moneda del pago por día" })).getByRole("button", { name: "Pesos" }))
      .toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByLabelText(/tipo de cambio|pesos por us\$/i)).not.toBeInTheDocument();
    await usuario.clear(pago);
    await usuario.type(pago, "36000");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await screen.findByText("Listo: los valores nuevos rigen desde hoy.");
    expect(estadoSimulada().valores.pago_dia_temporal).toMatchObject({
      valor: "36.0000", original: { valor: "36000.0000", moneda: "ARS", tipo_cambio: "1000.0000" },
    });
  });

  it("cambiar solo la moneda de un valor de miles guarda el mismo número, sin preguntar si son miles", async () => {
    const { usuario } = abrir("dueno", "/valores");
    expect(await screen.findByLabelText("Pago por día de temporales")).toHaveValue("30000");
    await usuario.click(within(screen.getByRole("group", { name: "Moneda del pago por día" })).getByRole("button", { name: "US$" }));
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await screen.findByText("Listo: los valores nuevos rigen desde hoy.");
    expect(estadoSimulada().valores.pago_dia_temporal).toMatchObject({ valor: "30000.0000", original: { moneda: "USD" } });
  });

  it("escribir otro valor y pasarlo a US$ lo guarda en US$", async () => {
    const { usuario } = abrir("dueno", "/valores");
    await screen.findByLabelText("Pago por día de temporales");
    await usuario.clear(screen.getByLabelText("Pago por día de temporales"));
    await usuario.type(screen.getByLabelText("Pago por día de temporales"), "28");
    await usuario.click(within(screen.getByRole("group", { name: "Moneda del pago por día" })).getByRole("button", { name: "US$" }));
    expect(screen.getByLabelText("Pago por día de temporales")).toHaveAccessibleDescription(/^US\$ por día y por persona/);
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await screen.findByText("Listo: los valores nuevos rigen desde hoy.");
    expect(estadoSimulada().valores.pago_dia_temporal).toMatchObject({ valor: "28.0000", original: { moneda: "USD", tipo_cambio: null } });
  });

  it("la API rechaza moneda en un servicio y una moneda que no existe", async () => {
    const pedir = (valores: unknown) => fetch("http://localhost/api/valores-referencia", {
      method: "POST", headers: { Authorization: "Bearer sim-dueno", "Content-Type": "application/json" }, body: JSON.stringify({ valores }),
    }).then(async (r) => ({ estado: r.status, cuerpo: await r.json() }));
    expect(await pedir([{ concepto: "servicio_labor", tipo_labor: "siembra", valor: "5", moneda: "ARS" }]))
      .toMatchObject({ estado: 422, cuerpo: { mensaje: "Este valor va en US$.", campo: "valores.0.moneda" } });
    expect(await pedir([{ concepto: "pago_dia_temporal", valor: "5", moneda: "EUR" }]))
      .toMatchObject({ estado: 422, cuerpo: { mensaje: "Elegí la moneda del valor.", campo: "valores.0.moneda" } });
    expect(await pedir([{ concepto: "pago_hora_temporal", valor: "5" }]))
      .toMatchObject({ estado: 422, cuerpo: { mensaje: "Ese valor de referencia no existe." } });
  });
});
