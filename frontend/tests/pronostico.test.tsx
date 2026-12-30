import { act, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { guardar } from "../src/api/guardado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { pronosticoSimulado } from "../src/api/simulada/pronostico";
import { sumarDias } from "../src/util/fechas";
import { abrir } from "./abrir";
import { orden } from "./datos";
import { AHORA, HOY, servidor } from "./preparar";

const PUNTO = { latitud: "-24.8", longitud: "-65.4" };
const pronostico = async () => within(await screen.findByRole("region", { name: "Pronóstico" }));

describe("pronóstico en Lluvias", () => {
  it("trae solo el campo elegido, muestra tres días y guarda únicamente lo demás", async () => {
    estadoSimulada().campos.find((c) => c.id === "ca-1")!.ubicacion = PUNTO;
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/pronostico")) pedidos.push(url.pathname + url.search);
    });
    const { usuario, consultas } = abrir("dueno");
    const bloque = await pronostico();
    const selector = await bloque.findByRole("combobox", { name: "Campo" });
    expect(selector).toHaveValue("ca-2");
    expect(await bloque.findByRole("link", { name: "Cargar la ubicación" })).toHaveAttribute("href", "/campos");
    expect(pedidos).toEqual(["/api/campos/ca-2/pronostico"]);
    await usuario.selectOptions(selector, "ca-1");
    const tabla = within(await bloque.findByRole("table", { name: "Pronóstico por día" }));
    expect(tabla.getAllByRole("columnheader").map((c) => c.textContent)).toEqual(["jue 3/12", "vie 4/12", "sáb 5/12"]);
    expect(tabla.getByRole("row", { name: /Lluvia \(mm\) 12,4 3,2 0/ })).toBeInTheDocument();
    expect(tabla.getByRole("row", { name: /80 % 45 % 5 %/ })).toBeInTheDocument();
    expect(tabla.getByRole("row", { name: /Viento.*22 NE 16 E 12 SE/ })).toBeInTheDocument();
    expect(tabla.getByRole("row", { name: /Ráfagas.*38 27 Sin dato/ })).toBeInTheDocument();
    expect(bloque.getByText("hoy, 15:00")).toBeInTheDocument();
    expect(bloque.getByRole("link", { name: "Powered by WeatherAPI.com" })).toHaveAttribute("href", "https://www.weatherapi.com/");
    expect(bloque.getByText(/Servicio Meteorológico Nacional/)).toBeInTheDocument();
    expect(pedidos).toEqual(["/api/campos/ca-2/pronostico", "/api/campos/ca-1/pronostico"]);
    guardar(consultas, "prueba");
    const guardado = localStorage.getItem("micampo:datos:prueba");
    expect(guardado).toContain("La Loma");
    expect(guardado).not.toContain("pronostico");
    expect(guardado).not.toContain("WeatherAPI.com");
  });

  it("el encargado ve quién puede cargar la ubicación y puede seguir usando Lluvias", async () => {
    abrir("encargado");
    const bloque = await pronostico();
    expect(await bloque.findByText(/Pedile al dueño que la cargue/)).toBeInTheDocument();
    expect(bloque.queryByRole("link", { name: "Cargar la ubicación" })).toBeNull();
    expect(await screen.findByRole("button", { name: "Guardar lluvia" })).toBeEnabled();
  });

  it("sin pronóstico, muestra el aviso y conserva el calendario", async () => {
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json({ estado: "no_disponible" })));
    abrir("dueno");
    const bloque = await pronostico();
    expect(await bloque.findByText(/Pronóstico no disponible/)).toBeInTheDocument();
    expect(bloque.getByRole("link", { name: "Powered by WeatherAPI.com" })).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Lluvias de diciembre 2026" })).toBeInTheDocument();
  });

  it.each([23, 24])("con un pronóstico de hace %i h respeta el vencimiento", async (horas) => {
    const campo = { id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO };
    const dato = pronosticoSimulado(campo, sumarDias(HOY, -1));
    servidor.use(http.get("*/api/campos/ca-2/pronostico", () => HttpResponse.json({
      ...dato,
      actualizado_en: new Date(+AHORA - horas * 60 * 60_000).toISOString(),
      desactualizado: true,
    })));
    abrir("dueno");
    const bloque = await pronostico();
    if (horas === 24) {
      expect(await bloque.findByText(/Pronóstico no disponible/)).toBeInTheDocument();
    } else {
      expect(await bloque.findByText("Desactualizado")).toBeInTheDocument();
      expect(bloque.getByText("ayer, 16:00")).toBeInTheDocument();
      expect(bloque.getAllByRole("columnheader")).toHaveLength(2);
    }
  });

  it.each([
    ["Lluvias", "/lluvias", "*/api/campos/:id/pronostico", "Pronóstico"],
    ["la orden", "/ordenes/or-1", "*/api/ordenes/:id/ventana", "Cuándo conviene pulverizar"],
  ])("en %s, un no_disponible se vuelve a pedir al volver a la pantalla pasado un minuto", async (_donde, ruta, url, region) => {
    orden();
    let pedidos = 0;
    servidor.use(http.get(url, () => { pedidos++; return HttpResponse.json({ estado: "no_disponible" }); }));
    abrir("dueno", ruta);
    const bloque = within(await screen.findByRole("region", { name: region }));
    await bloque.findByText(/Probá de nuevo en un rato/);
    const volver = () => act(async () => { window.dispatchEvent(new Event("visibilitychange")); });
    await volver();
    expect(pedidos).toBe(1);
    vi.setSystemTime(new Date(+AHORA + 61_000));
    await volver();
    await waitFor(() => expect(pedidos).toBe(2));
  });

  it("pasado el tope por hora, avisa enseguida y no insiste", async () => {
    let pedidos = 0;
    servidor.use(http.get("*/api/campos/:id/pronostico", () => {
      pedidos++;
      return HttpResponse.json({ error: "demasiados_pedidos", mensaje: "Esperá un rato.", campo: null }, { status: 429, headers: { "Retry-After": "1" } });
    }));
    abrir("dueno");
    expect(await (await pronostico()).findByText(/Pronóstico no disponible/)).toBeInTheDocument();
    expect(pedidos).toBe(1);
  });
});
