import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { guardar } from "../src/api/guardado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { pronosticoSimulado } from "../src/api/simulada/pronostico";
import { sumarDias } from "../src/util/fechas";
import { rangoLluvia } from "../src/util/numeros";
import { abrirCarga, abrir } from "./abrir";
import { enLaCompu, orden } from "./datos";
import { AHORA, HOY, servidor } from "./preparar";

afterEach(() => { vi.unstubAllGlobals(); });

const PUNTO = { latitud: "-24.8", longitud: "-65.4" };
const pronostico = async () => within(await screen.findByRole("region", { name: "Pronóstico de pulverización" }));
const columnas = async () => within(await (await pronostico()).findByRole("list", { name: "Pronóstico por día" })).getAllByRole("button");
const ubicarCampos = () => estadoSimulada().campos.forEach((c) => { c.ubicacion = PUNTO; });

describe("pronóstico en Lluvias", () => {
  it("al entrar muestra lo primero de la lista que tenga ubicación, con sus tres días, y guarda únicamente lo demás", async () => {
    estadoSimulada().campos.find((c) => c.id === "ca-1")!.ubicacion = PUNTO;
    estadoSimulada().puntos.push({ id: "p-rivas", nombre: "Rivas", archivado: false, ubicacion: null });
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/pronostico")) pedidos.push(url.pathname + url.search);
    });
    const { consultas } = abrir("dueno");
    const bloque = await pronostico();
    const dias = await columnas();
    expect(bloque.getByText("Campo La Loma")).toBeInTheDocument();
    expect(bloque.queryByRole("combobox")).toBeNull();
    expect(dias).toHaveLength(3);
    expect(dias[0]).toHaveTextContent(/^Jue 3\/12 Hoy\s*Máxima 34°\s*Mínima 21°\s*Viento\s*8-22 km\/h\s*Lluvia 10-20 mm 80 %\s*Humedad 38-95 %\s*Horas de sol 8 h\s*Ver horas$/);
    expect(dias[1]).toHaveTextContent(/^Vie 4\/12 Mañana.*Máxima 30°.*Lluvia 2-5 mm 45 %.*Ver horas$/);
    expect(dias[2]).toHaveTextContent(/^Sáb 5\/12 Pasado.*Lluvia 0 mm 5 %.*Ver horas$/);
    expect(dias.map((d) => within(d).getAllByRole("img").map((i) => i.getAttribute("aria-label")))).toEqual([["Tormenta", "del NE"], ["Lluvia", "del E"], ["Sol", "del SE"]]);
    // Viene del este: la flecha, que sin girar apunta para arriba, mira al oeste.
    expect(within(dias[1]).getByRole("img", { name: "del E" })).toHaveStyle({ rotate: "270deg" });
    expect(dias.map((d) => d.getAttribute("aria-expanded"))).toEqual(["false", "false", "false"]);
    expect(bloque.queryByRole("list", { name: "Pronóstico cada 3 horas" })).toBeNull();
    expect(bloque.queryByText(/recisión|revisibilidad/)).toBeNull();
    expect(bloque.getByText("hoy, 15:00")).toBeInTheDocument();
    expect(bloque.getByRole("link", { name: "Powered by WeatherAPI.com" })).toHaveAttribute("href", "https://www.weatherapi.com/");
    expect(bloque.getByText(/Servicio Meteorológico Nacional/)).toBeInTheDocument();
    expect(pedidos).toEqual(["/api/campos/ca-1/pronostico"]);
    guardar(consultas, "prueba");
    const guardado = localStorage.getItem("micampo:datos:prueba");
    expect(guardado).toContain("La Loma");
    expect(guardado).not.toContain("pronostico");
    expect(guardado).not.toContain("WeatherAPI.com");
  });

  it("si nada tiene ubicación, al encargado le dice que se la pida al dueño y puede seguir usando Lluvias", async () => {
    const { usuario } = abrir("encargado");
    const bloque = await pronostico();
    expect(await bloque.findByText(/Todavía no hay ninguna zona ni campo con ubicación\. Pedile al dueño que la cargue/)).toBeInTheDocument();
    expect(bloque.getByRole("button", { name: "Seleccionar zona" })).toBeInTheDocument();
    await abrirCarga(usuario);
    expect(await screen.findByRole("button", { name: "Guardar lluvia" })).toBeEnabled();
  });

  it("si nada tiene ubicación, al dueño lo invita a cargarla", async () => {
    abrir("dueno");
    expect(await (await pronostico()).findByText(/Cargásela a un campo en Más, Campos y lotes/)).toBeInTheDocument();
  });

  it("de un campo que hereda la ubicación se ve su zona", async () => {
    estadoSimulada().puntos.push({ id: "p-casa", nombre: "Casa", archivado: false, ubicacion: PUNTO });
    estadoSimulada().campos.find((c) => c.id === "ca-2")!.zonas = ["p-casa"];
    abrir("encargado");
    expect(await columnas()).toHaveLength(3);
    const bloque = await pronostico();
    expect(bloque.getByText("Zona Casa", { exact: false })).toHaveTextContent(/^Zona Casa: El Bajo$/);
  });

  it("sin pronóstico, muestra el aviso y conserva el calendario", async () => {
    ubicarCampos();
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json({ estado: "no_disponible" })));
    abrir("dueno");
    const bloque = await pronostico();
    expect(await bloque.findByText(/Pronóstico no disponible/)).toBeInTheDocument();
    expect(bloque.getByRole("link", { name: "Powered by WeatherAPI.com" })).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Lluvias de diciembre 2026" })).toBeInTheDocument();
  });

  it.each([23, 24])("con un pronóstico de hace %i h respeta el vencimiento", async (horas) => {
    const campo = { id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO };
    ubicarCampos();
    const dato = pronosticoSimulado(campo, { ...estadoSimulada(), hoy: sumarDias(HOY, -1) });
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
      expect(bloque.getAllByRole("listitem")).toHaveLength(2);
    }
  });

  it.each([
    ["Lluvias", "/lluvias", "*/api/campos/:id/pronostico", "Pronóstico de pulverización"],
    ["la orden", "/ordenes/or-1", "*/api/ordenes/:id/ventana", "Cuándo conviene pulverizar"],
  ])("en %s, un no_disponible se vuelve a pedir al volver a la pantalla pasado un minuto", async (_donde, ruta, url, region) => {
    orden();
    ubicarCampos();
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

  it("si la ubicación se cargó por WhatsApp, aparece al volver a la pantalla pasado un minuto", async () => {
    abrir("dueno");
    const bloque = await pronostico();
    await bloque.findByText(/Todavía no hay ninguna zona ni campo con ubicación/);
    ubicarCampos();
    vi.setSystemTime(new Date(+AHORA + 61_000));
    await act(async () => { window.dispatchEvent(new Event("visibilitychange")); });
    expect(await bloque.findByRole("list", { name: "Pronóstico por día" })).toBeInTheDocument();
  });

  it("pasado el tope por hora, avisa enseguida y no insiste", async () => {
    ubicarCampos();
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

// Los dos pop ups y las franjas (pedido del 30/12/2026).

const OTRO = { latitud: "-27.56853", longitud: "-61.13742" };
/** Casa, con ubicación, se la da a La Loma; el Lote 3 de El Bajo solo mide ahí la lluvia. Rivas no tiene ubicación ni campos. */
function conZonas() {
  const e = estadoSimulada();
  e.puntos.push(
    { id: "p-casa", nombre: "Casa", archivado: false, ubicacion: PUNTO },
    { id: "p-rivas", nombre: "Rivas", archivado: false, ubicacion: null },
    { id: "p-vieja", nombre: "Vieja", archivado: true, ubicacion: PUNTO },
  );
  e.campos.find((c) => c.id === "ca-1")!.zonas = ["p-casa"];
  e.lotes.find((l) => l.campo_id === "ca-2")!.zonas = ["p-casa"];
}
type Usuario = ReturnType<typeof abrir>["usuario"];
async function abrirPopUp(usuario: Usuario, nombre: string) {
  await usuario.click(await (await pronostico()).findByRole("button", { name: nombre }));
  return within(await screen.findByRole("dialog", { name: nombre }));
}

describe("seleccionar zona", () => {
  beforeEach(conZonas);

  it.each(["dueno", "encargado"] as const)("como %s, muestra lo elegido ahí mismo y no cambia nada", async (quien) => {
    const { usuario } = abrir(quien);
    estadoSimulada().campos.find((c) => c.id === "ca-2")!.ubicacion = PUNTO;
    const antes = structuredClone(estadoSimulada().campos);
    let dialogo = await abrirPopUp(usuario, "Seleccionar zona");
    const casa = await dialogo.findByRole("button", { name: /^Zona · Casa/ });
    expect(dialogo.getAllByRole("listitem").map((l) => l.querySelector(".lista__principal")!.textContent)).toEqual(["Zona · Casa", "Zona · Rivas", "Campo · El Bajo"]);
    expect(casa).toHaveTextContent(/^Zona · CasaLa LomaCon ubicación/);          // el lote de El Bajo usa la ubicación de su campo
    expect(casa).toHaveTextContent("Con ubicación");
    expect(casa).toHaveAttribute("aria-pressed", "true");
    expect(dialogo.getByText(/vale para todos sus campos/)).toBeInTheDocument();
    expect(dialogo.queryAllByRole("button", { name: "Agregar zona o campo" })).toHaveLength(quien === "dueno" ? 1 : 0);
    expect(dialogo.getByRole("button", { name: /^Zona · Rivas/ })).toHaveTextContent("Ningún campo usa su ubicación");
    await usuario.click(dialogo.getByRole("button", { name: /^Campo · El Bajo/ }));

    expect(screen.queryByRole("dialog")).toBeNull();
    const bloque = await pronostico();
    expect(bloque.getByText("Campo El Bajo")).toBeInTheDocument();
    expect(bloque.queryByText("Zona Casa")).toBeNull();
    expect(bloque.queryByText(/Zona Casa/)).toBeNull();
    expect(await columnas()).toHaveLength(3);

    dialogo = await abrirPopUp(usuario, "Seleccionar zona");
    expect(dialogo.getByRole("button", { name: /^Campo · El Bajo/ })).toHaveAttribute("aria-pressed", "true");
    expect(dialogo.getByRole("button", { name: /^Zona · Casa/ })).toHaveAttribute("aria-pressed", "false");
    await usuario.click(dialogo.getByRole("button", { name: /^Zona · Casa/ }));
    expect(bloque.getByText("Zona Casa", { exact: false })).toHaveTextContent(/^Zona Casa: La Loma$/);
    expect(estadoSimulada().campos).toEqual(antes);
  });

  it("un campo con ubicación propia o con dos zonas no figura en la zona: tiene su propio renglón, con su pronóstico", async () => {
    const e = estadoSimulada();
    e.puntos.find((p) => p.id === "p-rivas")!.ubicacion = OTRO;
    Object.assign(e.campos.find((c) => c.id === "ca-1")!, { zonas: ["p-casa", "p-rivas"] });
    Object.assign(e.campos.find((c) => c.id === "ca-2")!, { zonas: ["p-casa"], ubicacion: OTRO });
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => { if (request.url.endsWith("/pronostico")) pedidos.push(new URL(request.url).pathname); });
    const { usuario } = abrir("encargado");
    const dialogo = await abrirPopUp(usuario, "Seleccionar zona");
    await dialogo.findByRole("button", { name: /^Zona · Casa/ });
    expect(dialogo.getAllByRole("listitem").map((l) => [...l.querySelectorAll(".lista__principal, .lista__secundario")].map((t) => t.textContent))).toEqual([
      ["Zona · Casa", "Ningún campo usa su ubicación", "Con ubicación"], ["Zona · Rivas", "Ningún campo usa su ubicación", "Con ubicación"],
      ["Campo · El Bajo", "Ubicación propia"], ["Campo · La Loma", "Ubicación heredada del punto medio entre Casa y Rivas"]]);
    await usuario.click(dialogo.getByRole("button", { name: /^Campo · La Loma/ }));
    expect((await pronostico()).getByText("Campo La Loma", { exact: false })).toHaveTextContent(/^Campo La Loma: ubicación heredada del punto medio entre Casa y Rivas$/);
    await waitFor(() => expect(pedidos.at(-1)).toBe("/api/campos/ca-1/pronostico"));
    expect(await columnas()).toHaveLength(3);
  });

  it("si su zona se archivó, el campo se sigue pudiendo elegir", async () => {
    Object.assign(estadoSimulada().campos.find((c) => c.id === "ca-2")!, { zonas: ["p-vieja"] });
    const { usuario } = abrir("dueno");
    const dialogo = await abrirPopUp(usuario, "Seleccionar zona");
    const campo = await dialogo.findByRole("button", { name: /^Campo · El Bajo/ });
    expect(campo).toHaveTextContent("Ubicación heredada de Vieja");
    expect(dialogo.queryByRole("button", { name: /^Zona · Vieja/ })).toBeNull();
    // A ese no se le carga una desde acá: es para las zonas y los campos con una propia.
    await usuario.click(dialogo.getByRole("button", { name: "Agregar zona o campo" }));
    const lista = within(await screen.findByRole("list", { name: "Zonas y campos" }));
    expect(lista.queryByRole("button", { name: /^Campo/ })).toBeNull();
  });

  it("si la zona no tiene ubicación, el dueño la carga ahí mismo y ve su pronóstico", async () => {
    const { usuario } = abrir("dueno");
    const zonas = await abrirPopUp(usuario, "Seleccionar zona");
    await usuario.click(await zonas.findByRole("button", { name: /^Zona · Rivas.*Tocá para cargarla/ }));
    const dialogo = within(await screen.findByRole("dialog", { name: "Ubicación de la zona Rivas" }));
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(dialogo.getByText(/vale para todos sus campos/)).toBeInTheDocument();
    await usuario.type(dialogo.getByLabelText("Ubicación"), "-27.56853, -61.13742");
    await usuario.click(dialogo.getByRole("button", { name: "Guardar" }));
    const bloque = await pronostico();
    expect(await bloque.findByText("Zona Rivas")).toBeInTheDocument();
    expect(await bloque.findByRole("list", { name: "Pronóstico por día" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(estadoSimulada().puntos.find((p) => p.id === "p-rivas")!.ubicacion).toEqual(OTRO);
  });

  it("al encargado le dice que se la pida al dueño", async () => {
    const { usuario } = abrir("encargado");
    const zonas = await abrirPopUp(usuario, "Seleccionar zona");
    await usuario.click(await zonas.findByRole("button", { name: /^Zona · Rivas.*Pedile al dueño que la cargue/ }));
    expect(await (await pronostico()).findByText("Falta la ubicación de la zona. Pedile al dueño que la cargue.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

it("sin zonas de lluvia, el pop up lo dice", async () => {
  const { usuario } = abrir("dueno");
  const dialogo = await abrirPopUp(usuario, "Seleccionar zona");
  expect(await dialogo.findByText("Todavía no hay zonas de lluvia ni campos con ubicación.")).toBeInTheDocument();
});

describe("agregar zona o campo", () => {
  beforeEach(conZonas);
  beforeEach(() => { estadoSimulada().campos.find((c) => c.id === "ca-2")!.ubicacion = PUNTO; });

  async function agregar(usuario: Parameters<typeof abrirPopUp>[0], lugar: RegExp, titulo: string) {
    await usuario.click((await abrirPopUp(usuario, "Seleccionar zona")).getByRole("button", { name: "Agregar zona o campo" }));
    await usuario.click(await within(await screen.findByRole("dialog", { name: "Agregar zona o campo" })).findByRole("button", { name: lugar }));
    return within(await screen.findByRole("dialog", { name: titulo }));
  }

  it("marca los errores en su lugar y muestra lo guardado", async () => {
    const { usuario } = abrir("dueno");
    const dialogo = await agregar(usuario, /^Campo · El Bajo/, "Ubicación del campo El Bajo");
    const guardar = dialogo.getByRole("button", { name: "Guardar" });
    const casillero = dialogo.getByLabelText("Ubicación");
    await usuario.click(guardar);
    expect(casillero).toHaveAccessibleDescription("Falta la ubicación.");
    await usuario.type(casillero, "por el molino");
    await usuario.click(guardar);
    expect(casillero).toHaveAccessibleDescription(/Van la latitud y la longitud/);
    await usuario.clear(casillero);
    await usuario.type(casillero, "27.56853, 61.13742");
    await usuario.click(guardar);
    await waitFor(() => expect(casillero).toHaveAccessibleDescription(/no está en la Argentina/));
    expect(casillero).toBeInvalid();
    await usuario.clear(casillero);
    await usuario.type(casillero, "-27.56853, -61.13742");
    await usuario.dblClick(guardar);
    const bloque = await pronostico();
    expect(await bloque.findByRole("list", { name: "Pronóstico por día" })).toBeInTheDocument();
    expect(bloque.getByText("Campo El Bajo")).toBeInTheDocument();
    expect(estadoSimulada().campos.find((c) => c.id === "ca-2")!.ubicacion).toEqual(OTRO);
  });

  it("si ya tiene una, avisa que la reemplaza; con doble toque guarda una sola vez y vuelve a pedir el pronóstico", async () => {
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => {
      const { pathname } = new URL(request.url);
      if (pathname.startsWith("/api/puntos-lluvia/")) pedidos.push(`${request.method} ${pathname}`);
    });
    const { usuario } = abrir("dueno");
    await usuario.click(await (await abrirPopUp(usuario, "Seleccionar zona")).findByRole("button", { name: /^Zona · Casa/ }));
    await (await pronostico()).findByRole("list", { name: "Pronóstico por día" });
    const dialogo = await agregar(usuario, /^Zona · Casa/, "Ubicación de la zona Casa");
    expect(dialogo.getByText(/Ya tiene una: -24.8, -65.4. Si guardás otra, la reemplaza/)).toBeInTheDocument();
    await usuario.type(dialogo.getByLabelText("Ubicación"), "-27.56853, -61.13742");
    await usuario.dblClick(dialogo.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(estadoSimulada().puntos.find((p) => p.id === "p-casa")!.ubicacion).toEqual(OTRO);
    expect(pedidos).toEqual(["GET /api/puntos-lluvia/p-casa/pronostico", "PATCH /api/puntos-lluvia/p-casa", "GET /api/puntos-lluvia/p-casa/pronostico"]);
  });

  it("muestra una sola lista, con todas las zonas en uso y solo los campos con ubicación propia", async () => {
    const { usuario } = abrir("dueno");
    await usuario.click((await abrirPopUp(usuario, "Seleccionar zona")).getByRole("button", { name: "Agregar zona o campo" }));
    const lista = within(await screen.findByRole("list", { name: "Zonas y campos" }));
    expect(lista.getAllByRole("button").map((b) => b.querySelector(".lista__principal")!.textContent))
      .toEqual(["Zona · Casa", "Zona · Rivas", "Campo · El Bajo"]);
    expect(lista.getByRole("button", { name: /^Zona · Rivas/ })).toHaveTextContent("Sin ubicación. Tocá para cargarla.");
    expect(screen.queryByText(/Falta un campo/)).toBeNull();
  });

  it("si no se pudo guardar, lo dice y no se cierra", async () => {
    servidor.use(http.patch("*/api/campos/:id", () => HttpResponse.json({ error: "error_interno", mensaje: "Algo falló." }, { status: 500 })));
    const { usuario } = abrir("dueno");
    const dialogo = await agregar(usuario, /^Campo · El Bajo/, "Ubicación del campo El Bajo");
    await usuario.type(await dialogo.findByLabelText("Ubicación"), "-27.56853, -61.13742");
    await usuario.click(dialogo.getByRole("button", { name: "Guardar" }));
    expect(await dialogo.findByRole("alert")).toHaveTextContent("Algo falló.");
    expect(dialogo.getByLabelText("Ubicación")).toHaveValue("-27.56853, -61.13742");
  });
});

describe("el día que se toca", () => {
  beforeEach(ubicarCampos);
  const franjas = async () => within(await (await pronostico()).findByRole("list", { name: "Pronóstico cada 3 horas" })).getAllByRole("listitem");
  const horas = async () => (await franjas()).map((f) => within(f).getByRole("heading").textContent);
  const abrirDia = async (usuario: Usuario, n: number) => usuario.click((await columnas())[n]);
  const mostrarGraficos = async (usuario: Usuario) => usuario.click((await pronostico()).getByRole("button", { name: "Mostrar gráficos" }));
  const abierto = async () => (await columnas()).findIndex((d) => d.getAttribute("aria-expanded") === "true");

  it("se despliega debajo de los tres, con todos los datos cada 3 horas desde el bloque en curso, y se vuelve a cerrar", async () => {
    const { usuario } = abrir("encargado");
    const bloque = await pronostico();
    await columnas();
    expect(bloque.queryByRole("button", { name: "Mostrar gráficos" })).toBeNull();
    await abrirDia(usuario, 0);
    expect(bloque.getByRole("heading", { name: /Jueves 3 de diciembre/ })).toBeInTheDocument();
    expect(bloque.queryByRole("group", { name: /^Por hora/ })).toBeNull();
    expect(await horas()).toEqual(["15 a 18 hAhora", "18 a 21 h", "21 a 24 h"]);
    expect((await franjas())[0]).toHaveTextContent(/Viento22 km\/h NERáfagas 38 km\/hDelta T7,0 a 11,2Malo: altoHumedad38 a 55 %Temperatura30 a 34 °CPrecipitación2-5 mmProb\. 60 %$/);
    expect(within((await franjas())[1]).getByRole("img")).toHaveAccessibleName("Tormenta");
    expect(bloque.getByText(/Delta T: bueno de 2 a 8, con cuidado de 8 a 10, malo por debajo de 2 o por encima de 10/)).toBeInTheDocument();

    const sabado = (await columnas())[2];
    await usuario.click(sabado);
    expect(sabado).toHaveFocus();
    expect(sabado).toHaveTextContent(/Cerrar$/);
    expect(await abierto()).toBe(2);
    expect(await columnas()).toHaveLength(3);
    expect(await horas()).toEqual(["0 a 3 h", "3 a 6 h", "6 a 9 h", "9 a 12 h", "12 a 15 h", "15 a 18 h", "18 a 21 h", "21 a 24 h"]);
    const etiquetas = (await franjas()).map((f) => f.querySelector(".delta")?.textContent);
    expect(etiquetas).toEqual(["Bueno", "Bueno", "Bueno", "Con cuidado", undefined, "Malo: alto", "Bueno", "Bueno"]);
    expect((await franjas())[4]).toHaveTextContent(/Ráfagas —Sin datoDelta T—Sin datoHumedad—Sin datoTemperatura27 a 28 °C/);
    await usuario.click(sabado);
    expect(await abierto()).toBe(-1);
    expect(bloque.queryByRole("list", { name: "Pronóstico cada 3 horas" })).toBeNull();
  });

  it("Mostrar gráficos trae la temperatura, la lluvia y el viento de las 24 horas, y con las flechas se lee cada una", async () => {
    const { usuario } = abrir("dueno");
    const bloque = await pronostico();
    await abrirDia(usuario, 0);
    await mostrarGraficos(usuario);
    const grafico = bloque.getByRole("group", { name: /^Por hora: temperatura de 21 a 34 grados, máxima a las 15 h; probabilidad de lluvia de hasta 80 %, a las 19 h; viento de 8 a 22 km\/h, máximo a las 16 h\./ });
    expect(grafico.querySelectorAll(".grafico__lluvia i")).toHaveLength(24);
    const lineas = [...grafico.querySelectorAll("path")].map((l) => l.getAttribute("d")!);
    expect(lineas.map((l) => [l.match(/M/g)!.length, l.match(/L/g)!.length])).toEqual([[1, 23], [1, 23]]);
    expect(within(grafico).getByText("Ahora")).toBeInTheDocument();
    act(() => grafico.focus());
    await usuario.keyboard("{ArrowRight}{ArrowRight}");
    expect(bloque.getByRole("status")).toHaveTextContent(/^13 h 33 °C 35 % 18 km\/h$/);
    await abrirDia(usuario, 1);
    expect(within(bloque.getByRole("group", { name: /^Por hora: temperatura de 20 a 30 grados/ })).queryByText("Ahora")).toBeNull();
    await usuario.click(bloque.getByRole("button", { name: "Ocultar gráficos" }));
    expect(bloque.queryByRole("group", { name: /^Por hora/ })).toBeNull();
  });

  it("en la compu los gráficos de los tres días se muestran juntos, cada uno en su columna, y al tocar un día se suman solo las horas", async () => {
    enLaCompu();
    const { usuario } = abrir("dueno");
    const bloque = await pronostico();
    const dias = await columnas();
    expect(dias.map((d) => d.querySelector("time")!.textContent)).toEqual(["Jueves 3/12 Hoy", "Viernes 4/12 Mañana", "Sábado 5/12 Pasado"]);
    expect(bloque.queryByRole("group", { name: /^Por hora/ })).toBeNull();
    await mostrarGraficos(usuario);
    const graficos = () => bloque.getAllByRole("group", { name: /^Por hora/ }).map((g) => g.getAttribute("aria-label")!.match(/de (\d+ a \d+) grados/)![1]);
    expect(graficos()).toEqual(["21 a 34", "20 a 30", "18 a 28"]);
    await abrirDia(usuario, 1);
    expect(graficos()).toHaveLength(3);
    expect(bloque.getAllByRole("button", { name: "Ocultar gráficos" })).toHaveLength(1);
    expect(await franjas()).toHaveLength(8);
  });

  it("si a una hora le falta un dato, la línea se corta y no baja a 0; sin el viento por hora, ese gráfico no va", async () => {
    const dato = pronosticoSimulado({ id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO }, estadoSimulada());
    if (dato.estado !== "listo") throw new Error();
    let horasSin = dato.horas!.map((h) => (h.hora.includes("T10:") ? { ...h, temp_c: null, prob_lluvia: null, viento_kmh: null } : h));
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json({ ...dato, horas: horasSin })));
    const primera = abrir("dueno");
    await abrirDia(primera.usuario, 0);
    await mostrarGraficos(primera.usuario);
    const grafico = (await pronostico()).getByRole("group", { name: /^Por hora: temperatura de 21 a 34 grados.*viento de 8 a 22/ });
    expect([...grafico.querySelectorAll("path")].map((l) => l.getAttribute("d")!.match(/M/g)!.length)).toEqual([2, 2]);
    primera.unmount();

    horasSin = dato.horas!.map(({ viento_kmh: _v, ...h }) => h);
    const { usuario } = abrir("dueno");
    await abrirDia(usuario, 0);
    await mostrarGraficos(usuario);
    expect((await pronostico()).getByRole("group", { name: /^Por hora/ })).not.toHaveAccessibleName(/viento/);
    expect((await pronostico()).queryByText("Viento (km/h)")).toBeNull();
  });

  it("al tocar o pasar por un punto sale una burbuja con la hora y el valor; donde no hay dato lo dice; los ejes orientan", async () => {
    const dato = pronosticoSimulado({ id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO }, estadoSimulada());
    if (dato.estado !== "listo") throw new Error();
    const horas = dato.horas!.map((h) => (h.hora.includes("T10:") ? { ...h, temp_c: null, prob_lluvia: null } : h));
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json({ ...dato, horas })));
    const { usuario } = abrir("dueno");
    await abrirDia(usuario, 0);
    await mostrarGraficos(usuario);
    const zona = (await pronostico()).getByRole("group", { name: /^Por hora/ });
    zona.getBoundingClientRect = () => ({ left: 0, width: 240 }) as DOMRect;
    const [temp, lluvia, viento] = zona.querySelectorAll(".grafico__serie");
    const burbujas = () => [...zona.querySelectorAll(".grafico__burbuja")].map((b) => b.textContent);
    const tocar = (donde: Element, hora: number, pointerType = "touch") => fireEvent.pointerDown(donde, { clientX: hora * 10 + 5, pointerType });

    expect([...zona.querySelectorAll(".grafico__marca")].map((m) => m.textContent)).toEqual(expect.arrayContaining(["0 %", "50 %", "100 %", "34°", "18°", "6", "22"]));
    expect(burbujas()).toEqual([]);
    tocar(temp, 13);
    expect(burbujas()).toEqual(["13 h · 33 °C"]);
    fireEvent.pointerLeave(zona, { pointerType: "touch" });         // al levantar el dedo queda
    expect(burbujas()).toHaveLength(1);
    tocar(lluvia, 10);
    expect(burbujas()).toEqual(["10 h · sin dato"]);
    tocar(viento, 16, "mouse");
    expect(burbujas()).toEqual(["16 h · 22 km/h"]);
    fireEvent.pointerLeave(zona, { pointerType: "mouse" });
    expect(burbujas()).toEqual([]);
    tocar(temp, 13);
    fireEvent.pointerDown(document.body);                           // tocar afuera la saca
    expect(burbujas()).toEqual([]);
    tocar(temp, 13);
    fireEvent.pointerCancel(zona, { pointerType: "touch" });        // se puso a deslizar la pantalla
    expect(burbujas()).toEqual([]);
  });

  it("con otra zona o campo sigue abierto el mismo día", async () => {
    const { usuario } = abrir("dueno");
    const bloque = await pronostico();
    await abrirDia(usuario, 1);
    await usuario.click(await (await abrirPopUp(usuario, "Seleccionar zona")).findByRole("button", { name: /^Campo · La Loma/ }));
    expect(await bloque.findByRole("heading", { name: /Viernes 4 de diciembre/ })).toBeInTheDocument();
    expect(await abierto()).toBe(1);
    expect(bloque.getByText("Campo La Loma")).toBeInTheDocument();
  });

  it("con la pantalla abierta, la franja que termina se va", async () => {
    vi.setSystemTime(new Date("2026-12-03T17:59:58.800-03:00"));
    const { usuario } = abrir("dueno");
    await abrirDia(usuario, 0);
    expect((await horas())[0]).toBe("15 a 18 hAhora");
    await waitFor(async () => expect(await horas()).toEqual(["18 a 21 hAhora", "21 a 24 h"]), { timeout: 3000 });
  });

  it("a la medianoche el día abierto se va y quedan los que siguen", async () => {
    vi.setSystemTime(new Date("2026-12-03T23:59:58.500-03:00"));
    const { usuario } = abrir("dueno");
    await abrirDia(usuario, 0);
    expect(await horas()).toEqual(["21 a 24 hAhora"]);
    await waitFor(async () => expect(await columnas()).toHaveLength(2), { timeout: 4000 });
    const dias = await columnas();
    expect(dias[0]).toHaveTextContent(/^Vie 4\/12 Hoy/);
    expect(await abierto()).toBe(-1);
  });

  it("al cumplirse 24 horas el pronóstico se va", async () => {
    const dato = pronosticoSimulado({ id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO }, estadoSimulada());
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json({
      ...dato, desactualizado: true, actualizado_en: new Date(+AHORA - 24 * 60 * 60_000 + 1500).toISOString(),
    })));
    const { usuario } = abrir("dueno");
    await abrirDia(usuario, 1);
    expect(await franjas()).toHaveLength(8);
    expect(await (await pronostico()).findByText(/Pronóstico no disponible/, undefined, { timeout: 4000 })).toBeInTheDocument();
  });

  it("con el backend anterior no se rompe: lo que no viene es «—»", async () => {
    const dato = pronosticoSimulado({ id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO }, estadoSimulada());
    if (dato.estado !== "listo") throw new Error();
    const { delta_t_limites: _l, horas: _h, franjas: conTodo, ...viejo } = dato;
    const dias = dato.dias.map(({ cielo: _c, cielo_noche: _n, horas_sol: _h, viento_min_kmh: _v, humedad_min: _i, humedad_max: _j, ...d }) => d);
    const franjasViejas = conTodo!.map(({ cielo: _c, humedad_min: _a, humedad_max: _b, delta_t_min: _d, delta_t_max: _e, delta_t_estado: _s, ...f }) => f);
    let cuerpo: object = { ...viejo, dias, franjas: franjasViejas };
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json(cuerpo)));
    const primera = abrir("dueno");
    const [hoy] = await columnas();
    expect(hoy).toHaveTextContent(/Viento\s*22 km\/h\s*Lluvia 10-20 mm 80 %\s*Humedad —Sin dato\s*Horas de sol —Sin dato/);
    expect(within(hoy).getAllByRole("img")).toHaveLength(1);
    await abrirDia(primera.usuario, 0);
    expect((await pronostico()).queryByRole("button", { name: "Mostrar gráficos" })).toBeNull();
    expect((await franjas())[0]).toHaveTextContent(/Delta T—Sin datoHumedad—Sin datoTemperatura30 a 34 °C/);
    expect((await pronostico()).queryByText(/bueno de/)).toBeNull();
    primera.unmount();

    cuerpo = { ...viejo, dias };
    const { usuario } = abrir("dueno");
    await abrirDia(usuario, 0);
    expect((await pronostico()).getByText(/No está el pronóstico cada 3 horas/)).toBeInTheDocument();
  });

  it("sin un dato del día muestra «—» y nunca 0, y un dibujo desconocido no se inventa", async () => {
    const dato = pronosticoSimulado({ id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO }, estadoSimulada());
    if (dato.estado !== "listo") throw new Error();
    const vacio = { lluvia_mm: null, prob_lluvia: null, viento_min_kmh: null, viento_max_kmh: null, humedad_min: null, humedad_max: null, rafaga_max_kmh: null, viento_direccion: null, temp_min_c: null, temp_max_c: null, cielo: "granizo", cielo_noche: null, horas_sol: null };
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json({ ...dato, dias: [{ fecha: HOY, ...vacio }] })));
    abrir("dueno");
    const [hoy] = await columnas();
    expect(hoy.textContent!.match(/—Sin dato/g)).toHaveLength(7);
    expect(hoy).not.toHaveTextContent(/\b0\b/);
    expect(within(hoy).queryByRole("img")).toBeNull();
  });
});

it.each([
  ["0", "0 mm"], ["0.0", "0 mm"], ["0.1", "0-2 mm"], ["2", "0-2 mm"], ["2.1", "2-5 mm"], ["5.0", "2-5 mm"], ["5.1", "5-10 mm"], ["10", "5-10 mm"],
  ["10.1", "10-20 mm"], ["20", "10-20 mm"], ["20.1", "20-50 mm"], ["50", "20-50 mm"], ["50.1", "más de 50 mm"], ["320", "más de 50 mm"],
  [null, null], [undefined, null], ["", null], ["-1", null], ["x", null],
])("la lluvia de %s mm va en el rango %s", (mm, rango) => {
  expect(rangoLluvia(mm)).toBe(rango);
});
