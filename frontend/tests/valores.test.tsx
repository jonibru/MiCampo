// Pantalla de valores de referencia (RF-37, RN-29): los ve cualquiera; los cambia el dueño y rigen desde hoy.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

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

  it("lo que falta va primero, y arriba lo que deja labores sin costo", async () => {
    abrir("dueno", "/valores");
    const faltan = await screen.findByRole("group", { name: /^Sin cargar/ });
    await within(faltan).findByText("1 labor de esta campaña sin costo por esto");
    expect(within(faltan).getAllByRole("textbox")[0]).toBe(screen.getByLabelText("Disco desencontrado"));
    const cargados = screen.getByRole("group", { name: "Ya cargados" });
    expect(within(cargados).getByLabelText("Siembra")).toBeInTheDocument();
    expect(faltan.compareDocumentPosition(cargados) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("el encargado sin costos no se entera de cuántas labores esperan cada valor (RB-18)", async () => {
    abrir("encargado", "/valores");
    await screen.findByRole("group", { name: /^Sin cargar/ });
    expect(document.body).not.toHaveTextContent("sin costo por esto");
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
      body: JSON.stringify({ valores: [{ concepto: "servicio_labor", tipo_labor: "siembra", valor: "5" }] }),
    });
    expect(r.status).toBe(403);
    await waitFor(() => expect(estadoSimulada().valores["servicio:siembra"].valor).toBe("45.0000"));
  });
});

describe("tanque y caldo de cada equipo (mejoras de diciembre, punto B)", () => {
  const campo = (etiqueta: string) => screen.getByLabelText(etiqueta);

  it("el dueño los carga para las órdenes del plaguero, sin tocar los precios", async () => {
    const { usuario } = abrir("dueno", "/valores");
    expect(await screen.findByLabelText("Tanque del mosquito")).toHaveValue("");
    expect(campo("Tanque del mosquito")).toHaveAttribute("placeholder", "Ej.: 3000");
    expect(campo("Caldo del dron contratado")).toHaveAttribute("placeholder", "Ej.: 10");
    await usuario.type(campo("Tanque del mosquito"), "3000");
    await usuario.type(campo("Caldo del mosquito"), "92,5");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("Listo: los valores nuevos rigen desde hoy.")).toBeInTheDocument();
    expect(estadoSimulada().equipos).toEqual({ mosquito: { tanque: "3000", caldo: "92.5" } });
    expect(estadoSimulada().valores["servicio:siembra"].vigente_desde).not.toBe(HOY);
    expect(await screen.findByLabelText("Caldo del mosquito")).toHaveValue("92,5");
  });

  it("cambiar uno solo manda los dos; el que falta se pide", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    const { usuario } = abrir("dueno", "/valores");
    await waitFor(() => expect(campo("Tanque del mosquito")).toHaveValue("3000"));
    await usuario.clear(campo("Caldo del mosquito"));
    await usuario.type(campo("Caldo del mosquito"), "80");
    await usuario.type(campo("Tanque del dron contratado"), "40");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(campo("Caldo del dron contratado")).toHaveAccessibleDescription(/Escribí el caldo, por ejemplo 10\./);
    expect(estadoSimulada().equipos.mosquito).toEqual({ tanque: "3000", caldo: "100" });
    await usuario.type(campo("Caldo del dron contratado"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("Listo: los valores nuevos rigen desde hoy.")).toBeInTheDocument();
    expect(estadoSimulada().equipos).toEqual({ mosquito: { tanque: "3000", caldo: "80" }, dron: { tanque: "40", caldo: "10" } });
  });

  it("un valor que no sirve queda marcado y no se guarda nada (todo o nada)", async () => {
    const { usuario } = abrir("dueno", "/valores");
    await usuario.type(await screen.findByLabelText("Tanque del mosquito"), "0");
    await usuario.type(campo("Caldo del mosquito"), "100");
    await usuario.type(campo("Pulverización con dron"), "20");
    await usuario.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("El tanque tiene que ser más que cero.")).toBeInTheDocument();
    expect(campo("Tanque del mosquito")).toBeInvalid();
    expect(estadoSimulada().valores["servicio:pulverizacion_dron"]).toBeUndefined();
  });

  it("el encargado los ve y no los cambia", async () => {
    estadoSimulada().equipos.mosquito = { tanque: "3000", caldo: "100" };
    abrir("encargado", "/valores");
    const hoja = within(await screen.findByRole("region", { name: "Tanque y caldo" }));
    expect(hoja.getByText("3.000")).toBeInTheDocument();
    expect(hoja.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("con lo guardado en el celular de antes, sin los equipos, la pantalla abre igual", async () => {
    servidor.use(http.get("*/api/valores-referencia", () => HttpResponse.json({ servicios: [] })));
    abrir("dueno", "/valores");
    expect(await screen.findByRole("button", { name: "Guardar cambios" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Tanque y caldo" })).not.toBeInTheDocument();
  });
});

describe("API simulada de valores: sin pago por día de temporales (17/12/2026)", () => {
  it("la API rechaza moneda que no sea US$, el pago por día de temporales y un valor que no existe", async () => {
    const pedir = (valores: unknown) => fetch("http://localhost/api/valores-referencia", {
      method: "POST", headers: { Authorization: "Bearer sim-dueno", "Content-Type": "application/json" }, body: JSON.stringify({ valores }),
    }).then(async (r) => ({ estado: r.status, cuerpo: await r.json() }));
    expect(await pedir([{ concepto: "servicio_labor", tipo_labor: "siembra", valor: "5", moneda: "ARS" }]))
      .toMatchObject({ estado: 422, cuerpo: { mensaje: "Este valor va en US$.", campo: "valores.0.moneda" } });
    expect(await pedir([{ concepto: "pago_dia_temporal", valor: "5" }]))
      .toMatchObject({ estado: 422, cuerpo: { campo: "valores.0.concepto" } });
    expect(await pedir([{ concepto: "pago_hora_temporal", valor: "5" }]))
      .toMatchObject({ estado: 422, cuerpo: { mensaje: "Ese valor de referencia no existe." } });
  });
});
