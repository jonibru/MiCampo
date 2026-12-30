// La ubicación de cada campo y la ventana para pulverizar en la orden (RF-01, RF-46; pedido del 29/12/2026).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { guardar } from "../src/api/guardado";
import type { OrdenSim } from "../src/api/simulada/estado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

const PUNTO = { latitud: "-33.12345", longitud: "-61.54321" };
const campo = () => estadoSimulada().campos.find((c) => c.id === "ca-1")!;

afterEach(() => { Reflect.deleteProperty(navigator, "geolocation"); });

describe("la ubicación del campo", () => {
  async function editar() {
    const { usuario } = abrir("dueno", "/campos");
    await usuario.click(await screen.findByRole("button", { name: "Editar campo La Loma" }));
    return { usuario, casillero: screen.getByLabelText("Ubicación (opcional)"), guardar: () => usuario.click(screen.getByRole("button", { name: "Guardar" })) };
  }
  const cerrado = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  it.each(["-33.12345, -61.54321", "-33.12345,-61.54321", " (-33.12345, -61.54321) ", "-33,12345 -61,54321", "−33.12345; −61.54321"])("se pega: %s", async (texto) => {
    const { usuario, casillero, guardar } = await editar();
    await usuario.type(casillero, texto);
    await guardar();
    await cerrado();
    expect(campo()).toMatchObject({ nombre: "La Loma", ubicacion: PUNTO });
  });

  it("lo que no son dos números, o cae fuera de la Argentina, se dice ahí mismo", async () => {
    const { usuario, casillero, guardar } = await editar();
    for (const [texto, error] of [["-33.1", /^Van la latitud y la longitud/], ["33.1, 61.5", /^Ese punto no está en la Argentina/]] as const) {
      await usuario.clear(casillero);
      await usuario.type(casillero, texto);
      await guardar();
      expect(await screen.findByText(error)).toBeInTheDocument();
    }
    expect(campo().ubicacion).toBeUndefined();
  });

  it("se saca borrándola, y sin tocarla no se manda", async () => {
    campo().ubicacion = PUNTO;
    const cuerpos: unknown[] = [];
    servidor.events.on("request:start", async ({ request }) => { if (request.method === "PATCH") cuerpos.push(await request.clone().json()); });
    const { usuario, casillero, guardar } = await editar();
    expect(casillero).toHaveValue("-33.12345, -61.54321");
    await usuario.type(screen.getByLabelText("Nombre del campo"), " Norte");
    await guardar();
    await cerrado();
    await usuario.click(await screen.findByRole("button", { name: "Editar campo La Loma Norte" }));
    await usuario.clear(screen.getByLabelText("Ubicación (opcional)"));
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await cerrado();
    expect(cuerpos).toEqual([{ nombre: "La Loma Norte" }, { ubicacion: null }]);
    expect(campo().ubicacion).toBeNull();
  });

  it("con «Usar mi ubicación» se completa sola; si el celular no la da, se avisa", async () => {
    let da = false;
    Object.defineProperty(navigator, "geolocation", { configurable: true, value: {
      getCurrentPosition: vi.fn((bien: (p: unknown) => void, mal: () => void) => (da ? bien({ coords: { latitude: -33.123451, longitude: -61.543209 } }) : mal())),
    } });
    const { usuario, casillero } = await editar();
    await usuario.click(screen.getByRole("button", { name: "Usar mi ubicación" }));
    expect(screen.getByRole("alert")).toHaveTextContent("No se pudo obtener tu ubicación");
    da = true;
    await usuario.click(screen.getByRole("button", { name: "Usar mi ubicación" }));
    expect(casillero).toHaveValue("-33.12345, -61.54321");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("la ventana en la orden", () => {
  function orden(cambios: Partial<OrdenSim> = {}) {
    estadoSimulada().ordenes.push({
      id: "or-1", numero: 1, fecha: HOY, lote_id: "lo-2", ha: "80", equipo: "mosquito", tanque: "3000", caldo: "100",
      insumos: [{ producto_id: "pr-1", dosis_ha: "2.5" }], labor_id: null, origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`,
      anulada_en: null, anulada_por: null, motivo_anulacion: null, ...cambios,
    });
  }
  const seccion = async () => within(await screen.findByRole("region", { name: "Cuándo conviene pulverizar" }));

  it("dice los tramos de cada día, con sus avisos y de dónde sale", async () => {
    campo().ubicacion = PUNTO;
    orden();
    abrir("encargado", "/ordenes/or-1");
    const s = await seccion();
    const dia = (nombre: string) => within(s.getByRole("region", { name: nombre }));
    await s.findByRole("region", { name: "Jueves 3/12" });
    expect(dia("Jueves 3/12").getAllByText(/^De \d/).map((t) => t.textContent)).toEqual(["De 8 a 12 h", "De 15 a 20 h"]);
    expect(dia("Jueves 3/12").getAllByText("Con cuidado")).toHaveLength(1);
    expect(dia("Jueves 3/12").getByText(/^Desde las 18 h puede haber inversión térmica/)).toBeInTheDocument();
    expect(dia("Jueves 3/12").queryByText("De noche o con poco sol")).toBeNull();
    expect(dia("Viernes 4/12").getAllByText("De noche o con poco sol")).toHaveLength(1);
    expect(s.getByText(/medí el viento/)).toBeInTheDocument();
    expect(s.getByRole("link", { name: "Powered by WeatherAPI.com" })).toHaveAttribute("href", "https://www.weatherapi.com/");
    expect(s.getByText(/consultá también al Servicio Meteorológico Nacional/)).toBeInTheDocument();
  });

  it("si no hay un buen momento dice por qué", async () => {
    campo().ubicacion = PUNTO;
    estadoSimulada().ventana = {
      estado: "tramos", nota: "n", fuente: { nombre: "WeatherAPI.com", url: "https://www.weatherapi.com/" }, aviso: "a",
      dias: [{ fecha: "2026-12-03", nombre: "jueves 3/12", tramos: [], motivo: "el viento pasa los 20 km/h" }],
    };
    orden();
    abrir("dueno", "/ordenes/or-1");
    expect(await (await seccion()).findByText("De día no hay un buen momento: el viento pasa los 20 km/h.")).toBeInTheDocument();
  });

  it("sin ubicación, el dueño la puede cargar y al encargado se le dice quién", async () => {
    orden();
    const { unmount } = abrir("dueno", "/ordenes/or-1");
    expect(await screen.findByRole("link", { name: "Cargar la ubicación" })).toHaveAttribute("href", "/campos");
    unmount();
    abrir("encargado", "/ordenes/or-1");
    expect(await screen.findByText("Falta la ubicación del campo: la carga el dueño.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Cargar la ubicación" })).toBeNull();
  });

  it("sin pronóstico, el resto de la orden sigue andando", async () => {
    orden();
    servidor.use(http.get("*/api/ordenes/:id/ventana", () => HttpResponse.json({ estado: "no_disponible" })));
    abrir("dueno", "/ordenes/or-1");
    expect(await screen.findByText(/no se pudo traer el pronóstico/)).toBeInTheDocument();
    expect((await seccion()).getByRole("link", { name: "Powered by WeatherAPI.com" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Marcar como hecha" })).toBeEnabled();
  });

  it("no va con el dron", async () => {
    campo().ubicacion = PUNTO;
    orden({ equipo: "dron" });
    abrir("dueno", "/ordenes/or-1");
    await screen.findByRole("table", { name: "Qué va en cada tachada" });
    expect(screen.queryByRole("region", { name: "Cuándo conviene pulverizar" })).toBeNull();
  });

  it("el pronóstico no queda guardado en el celular", async () => {
    campo().ubicacion = PUNTO;
    orden();
    const { consultas } = abrir("dueno", "/ordenes/or-1");
    await (await seccion()).findByText("De 8 a 12 h");
    guardar(consultas, "prueba");
    const guardado = localStorage.getItem("micampo:datos:prueba")!;
    expect(guardado).toContain("Orden 001");
    expect(guardado).not.toContain("Delta T");
  });
});
