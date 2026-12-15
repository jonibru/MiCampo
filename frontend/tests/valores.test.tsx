// Pantalla de valores de referencia (RF-37, RN-29): los ve cualquiera; los cambia el dueño y rigen desde hoy.
import { screen, waitFor } from "@testing-library/react";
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
    expect(screen.queryByLabelText(/temporales/i)).not.toBeInTheDocument(); // se sacó del panel (16/12/2026)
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
    const pago = screen.getByLabelText("Fertilización");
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
      body: JSON.stringify({ valores: [{ concepto: "pago_dia_temporal", valor: "5" }] }),
    });
    expect(r.status).toBe(403);
    await waitFor(() => expect(estadoSimulada().valores.pago_dia_temporal.valor).toBe("30.0000"));
  });
});

describe("API simulada de valores: el pago por día de temporales sigue en el backend (RN-17), pero ya no está en el panel", () => {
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
