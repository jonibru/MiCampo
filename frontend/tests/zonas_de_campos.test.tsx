// La zona de lluvia de cada campo, con excepción por lote (RF-35, RF-38; pedido del 29/12/2026).
import { screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { LluviaSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { HOY } from "./preparar";

// Simulada: La Loma (ca-1) tiene Lote 1 (soja) y Lote 2; El Bajo (ca-2), Lote 3.

function llover(punto_id: string | null, decimos: number, fecha = HOY) {
  const l: LluviaSim = {
    id: `ll-${punto_id}-${fecha}`, fecha, decimos, punto_id, origen: "panel", creado_por: "u-dueno", creado_en: `${fecha}T10:00:00-03:00`,
    anulada_en: null, anulada_por: null, motivo_anulacion: null,
  };
  estadoSimulada().lluvias.push(l);
}
const campo = (id: string) => estadoSimulada().campos.find((c) => c.id === id)!;
const lote = (id: string) => estadoSimulada().lotes.find((l) => l.id === id)!;

beforeEach(() => {
  estadoSimulada().lluvias.length = 0;
  estadoSimulada().puntos.push(...["Casa", "Rivas"].map((nombre) => ({ id: `p-${nombre}`, nombre, archivado: false })));
});

describe("elegir los campos de cada zona", () => {
  it("se marcan en la zona y se ven en la lista", async () => {
    const { usuario } = abrir("dueno", "/puntos-lluvia");
    await waitFor(() => expect(screen.getAllByText("Sin campos elegidos")).toHaveLength(2));
    await usuario.click(screen.getByRole("button", { name: "Editar Casa" }));
    const dialogo = within(screen.getByRole("dialog"));
    expect(dialogo.queryByRole("button", { name: "Campo Viejo" })).toBeNull(); // archivado
    await usuario.click(dialogo.getByRole("button", { name: "La Loma" }));
    await usuario.click(dialogo.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByText("La Loma")).toBeInTheDocument();
    expect(campo("ca-1").zonas).toEqual(["p-Casa"]);
  });

  it("un campo que ya tiene otra queda entre las dos, y se avisa antes de guardar", async () => {
    campo("ca-1").zonas = ["p-Casa"];
    const { usuario } = abrir("dueno", "/puntos-lluvia");
    await screen.findByText("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Editar Rivas" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "La Loma" }));
    expect(screen.getByText("La Loma también tiene Casa: vale el promedio de las dos.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(campo("ca-1").zonas).toEqual(["p-Casa", "p-Rivas"]));
  });

  it("una zona nueva con campos: si falla elegirlos, reintentar no la crea dos veces", async () => {
    estadoSimulada().puntos.push({ id: "p-Molino", nombre: "Molino", archivado: false });
    campo("ca-1").zonas = ["p-Casa", "p-Rivas"];
    const { usuario } = abrir("dueno", "/puntos-lluvia");
    await screen.findAllByText("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Nueva zona" }));
    const dialogo = within(screen.getByRole("dialog"));
    await usuario.type(dialogo.getByLabelText("Nombre de la zona"), "Tajamar");
    await usuario.click(dialogo.getByRole("button", { name: "La Loma" }));
    await usuario.click(dialogo.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("La Loma ya tiene dos zonas: Casa y Rivas. Sacale una primero.")).toBeInTheDocument();
    await usuario.click(dialogo.getByRole("button", { name: "La Loma" }));
    await usuario.click(dialogo.getByRole("button", { name: "El Bajo" }));
    await usuario.click(dialogo.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const [nueva, ...otras] = estadoSimulada().puntos.filter((p) => p.nombre === "Tajamar");
    expect(otras).toHaveLength(0);
    expect(campo("ca-2").zonas).toEqual([nueva.id]);
  });

  it("el encargado ve los campos pero no los cambia", async () => {
    campo("ca-1").zonas = ["p-Casa"];
    const { usuario } = abrir("encargado", "/puntos-lluvia");
    expect(await screen.findByText("La Loma")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Editar Casa" })).toBeNull();
    await usuario.click(screen.getByRole("button", { name: "Nueva zona" }));
    expect(screen.queryByText("¿Qué campos cuentan esta lluvia?")).toBeNull();
    expect(screen.queryByLabelText("Ubicación (opcional)")).toBeNull();
  });

  it("el dueño carga la ubicación en la zona y el campo la hereda sin copiarla", async () => {
    campo("ca-1").zonas = ["p-Casa"];
    const zonas = abrir("dueno", "/puntos-lluvia");
    await zonas.usuario.click(await screen.findByRole("button", { name: "Editar Casa" }));
    await zonas.usuario.type(screen.getByLabelText("Ubicación (opcional)"), "-27.56853, -61.13742");
    await zonas.usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Con ubicación para el pronóstico")).toBeInTheDocument();
    expect(estadoSimulada().puntos.find((p) => p.id === "p-Casa")?.ubicacion).toEqual({
      latitud: "-27.56853", longitud: "-61.13742",
    });
    zonas.unmount();

    const campos = abrir("dueno", "/campos");
    expect(await screen.findByText("Ubicación heredada de Casa")).toBeInTheDocument();
    await campos.usuario.click(screen.getByRole("button", { name: "Editar campo La Loma" }));
    const entrada = screen.getByLabelText("Ubicación (opcional)");
    expect(entrada).toHaveValue("");
    await campos.usuario.type(entrada, "-27.6, -61.2");
    await campos.usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Ubicación propia")).toBeInTheDocument();
  });
});

describe("la excepción de un lote", () => {
  it("se elige al editarlo, también entre dos zonas, y se puede volver a la del campo", async () => {
    campo("ca-1").zonas = ["p-Casa"];
    const { usuario } = abrir("dueno", "/campos");
    const editar = async () => usuario.click(await screen.findByRole("button", { name: "Editar lote Lote 2" }));
    const guardar = async () => {
      await usuario.click(screen.getByRole("button", { name: "Guardar" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    };
    await editar();
    expect(await screen.findByRole("option", { name: "La del campo (Casa)" })).toBeInTheDocument();
    await usuario.selectOptions(screen.getByLabelText("Zona de lluvia"), "Rivas");
    await guardar();
    expect(lote("lo-2").zonas).toEqual(["p-Rivas"]);
    await waitFor(async () => { await editar(); expect(screen.getByLabelText("Zona de lluvia")).toHaveValue("p-Rivas"); });
    await usuario.selectOptions(screen.getByLabelText("¿Está entre dos zonas?"), "Sí, también Casa");
    await guardar();
    expect(lote("lo-2").zonas).toEqual(["p-Rivas", "p-Casa"]);
    await waitFor(async () => { await editar(); expect(screen.getByLabelText("¿Está entre dos zonas?")).toHaveValue("p-Casa"); });
    await usuario.selectOptions(screen.getByLabelText("Zona de lluvia"), "La del campo (Casa)");
    await guardar();
    expect(lote("lo-2").zonas).toEqual([]);
  });

  it("sin zonas cargadas no se pregunta", async () => {
    estadoSimulada().puntos.length = 0;
    const { usuario } = abrir("dueno", "/campos");
    await usuario.click(await screen.findByRole("button", { name: "Editar lote Lote 2" }));
    expect(screen.queryByLabelText("Zona de lluvia")).toBeNull();
  });
});

describe("la lluvia del lote", () => {
  it("cuenta solo la de su zona, en los números y en lo que se hizo", async () => {
    campo("ca-1").zonas = ["p-Casa"];
    llover("p-Casa", 200);
    llover("p-Rivas", 400);
    abrir("dueno", "/lotes/lo-1");
    const numeros = await screen.findByRole("group", { name: "El lote en números" });
    expect(await within(numeros).findByText("20 mm")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Datos del lote" })).getByText("Casa")).toBeInTheDocument();
    const hecho = screen.getByRole("region", { name: "Historial del lote" });
    expect(within(hecho).getByText(/20 mm en Casa/)).toBeInTheDocument();
    expect(within(hecho).queryByText(/40 mm/)).toBeNull();
  });

  it("entre dos zonas es el promedio, y sin zona el de todas", async () => {
    campo("ca-1").zonas = ["p-Casa", "p-Rivas"];
    estadoSimulada().puntos.push({ id: "p-Molino", nombre: "Molino", archivado: false });
    llover("p-Casa", 200);
    llover("p-Rivas", 400);
    const vista = abrir("dueno", "/lotes/lo-1");
    expect(await within(await screen.findByRole("group", { name: "El lote en números" })).findByText("30 mm")).toBeInTheDocument();
    expect(screen.getByText("Promedio de Casa y Rivas")).toBeInTheDocument();
    vista.unmount();
    abrir("dueno", "/lotes/lo-3");
    expect(await within(await screen.findByRole("group", { name: "El lote en números" })).findByText("20 mm")).toBeInTheDocument();
    expect(screen.queryByText("Zona de lluvia")).toBeNull();
  });
});
