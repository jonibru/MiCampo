// Distancia entre surcos en la siembra (pedido del 17/12/2026, RF-08): opcional, en cm, solo en la siembra; botones
// con las más comunes y "Otra"; se ve junto a las hectáreas. No cambia costos ni stock.
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, revisarYGuardar } from "./abrir";

const laborNueva = () => estadoSimulada().labores.at(-1)!;
const boton = (name: string) => screen.getByRole("button", { name });

/** Una siembra de soja en el Lote 1 (ciclo Soja abierto), lista para elegir la distancia. */
async function siembra(labor = "Siembra") {
  const { usuario } = abrir("dueno", "/labores/nueva");
  await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }));
  await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), labor);
  if (labor === "Siembra") await usuario.selectOptions(screen.getByLabelText("Cultivo"), "Soja");
  return usuario;
}

describe("distancia entre surcos en el formulario", () => {
  it("se elige con un toque, se ve junto a las ha en el resumen y en el detalle, y no cambia el costo", async () => {
    const usuario = await siembra();
    await usuario.click(boton("17,5"));
    expect(boton("17,5")).toHaveAttribute("aria-pressed", "true");
    await usuario.click(boton("Revisar y guardar"));
    expect(await screen.findByText(/^Lote 1, 120 ha a 17,5 cm, /)).toBeInTheDocument();
    await usuario.click(boton("Guardar labor"));
    await screen.findByText(/^Listo: siembra/);
    expect(laborNueva()).toMatchObject({ distancia_surcos_cm: "17.5", costos: { costo_total_usd: "5400.00" } });
    abrir("dueno", `/labores/${laborNueva().id}`);
    expect(await screen.findByText("120 ha, a 17,5 cm")).toBeInTheDocument();
  });

  it("es opcional: sin elegirla, o tocando de nuevo la elegida, se guarda sin el dato y no se nombra", async () => {
    const usuario = await siembra();
    await usuario.click(boton("52"));
    await usuario.click(boton("52"));
    expect(boton("52")).toHaveAttribute("aria-pressed", "false");
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: siembra/);
    expect(laborNueva().distancia_surcos_cm).toBeNull();
    abrir("dueno", `/labores/${laborNueva().id}`);
    expect(await screen.findByText("120 ha")).toBeInTheDocument();
  });

  it("'Otra' abre un campo para escribirla, con coma; vacío es sin el dato", async () => {
    const usuario = await siembra();
    expect(screen.queryByLabelText("Otra distancia, en cm")).not.toBeInTheDocument();
    await usuario.click(boton("Otra"));
    await usuario.click(boton("Revisar y guardar"));
    expect(await screen.findByText(/^Lote 1, 120 ha, /)).toBeInTheDocument();
    await usuario.click(boton("Corregir"));
    await usuario.type(screen.getByLabelText("Otra distancia, en cm"), "42,5");
    await usuario.click(boton("Revisar y guardar"));
    expect(await screen.findByText(/^Lote 1, 120 ha a 42,5 cm, /)).toBeInTheDocument();
  });

  it.each([["520", "La distancia entre surcos va de 15 a 100 cm."], ["0,52", "La distancia entre surcos va de 15 a 100 cm."],
    ["ancha", "Escribí los cm, por ejemplo 42 o 52,5."]])("con %s queda el error en el campo y no se guarda", async (escrita, error) => {
    const usuario = await siembra();
    await usuario.click(boton("Otra"));
    await usuario.type(screen.getByLabelText("Otra distancia, en cm"), escrita);
    await usuario.click(boton("Revisar y guardar"));
    expect(await screen.findByText(error)).toBeInTheDocument();
    expect(screen.getByLabelText("Otra distancia, en cm")).toHaveFocus();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("solo está en la siembra: si se cambia de labor, no se manda", async () => {
    const usuario = await siembra();
    await usuario.click(boton("52"));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    expect(screen.queryByText(/Distancia entre surcos/)).not.toBeInTheDocument();
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: fertilización/);
    expect(laborNueva().distancia_surcos_cm).toBeNull();
  });
});

describe("la API simulada responde como el backend", () => {
  const revisar = async (cuerpo: Record<string, unknown>) => {
    const r = await fetch("http://localhost/api/labores/revisar", {
      method: "POST", headers: { Authorization: "Bearer sim-dueno", "Content-Type": "application/json" },
      body: JSON.stringify({ lote_id: "lo-1", fecha: estadoSimulada().hoy, tipo: "siembra", cultivo_id: "cu-1", ha: "10", insumos: [], ...cuerpo }),
    });
    return { estado: r.status, cuerpo: await r.json() };
  };

  it.each([[undefined, null], [null, null], ["52", "52.0"], ["17.5", "17.5"], ["15", "15.0"], ["100", "100.0"]])("acepta %s", async (v, queda) => {
    expect(await revisar({ distancia_surcos_cm: v })).toMatchObject({ estado: 200, cuerpo: { distancia_surcos_cm: queda } });
  });

  it.each([["0", "va de 15 a 100 cm."], ["-52", "va de 15 a 100 cm."], ["14.99", "va de 15 a 100 cm."], ["100.01", "va de 15 a 100 cm."],
    ["mucho", "tiene que ser un número."], [52, 'tiene que ir como texto, por ejemplo "12.5".']])("rechaza %s", async (v, mensaje) => {
    expect(await revisar({ distancia_surcos_cm: v })).toMatchObject({ estado: 422, cuerpo: { campo: "distancia_surcos_cm", mensaje: `La distancia entre surcos ${mensaje}` } });
  });

  it("la rechaza fuera de la siembra", async () => {
    expect(await revisar({ tipo: "fertilizacion", cultivo_id: null, distancia_surcos_cm: "52" }))
      .toMatchObject({ estado: 422, cuerpo: { campo: "distancia_surcos_cm", mensaje: "La distancia entre surcos se indica solo en la siembra." } });
  });
});
