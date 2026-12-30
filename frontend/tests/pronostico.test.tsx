import { act, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { guardar } from "../src/api/guardado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { pronosticoSimulado } from "../src/api/simulada/pronostico";
import { sumarDias } from "../src/util/fechas";
import { abrirCarga, abrir } from "./abrir";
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
    expect(await bloque.findByText("Falta la ubicación del campo.")).toBeInTheDocument();
    expect(bloque.getByRole("button", { name: "Seleccionar zona" })).toBeInTheDocument();
    expect(pedidos).toEqual(["/api/campos/ca-2/pronostico"]);
    await usuario.selectOptions(selector, "ca-1");
    const dias = within(await bloque.findByRole("list", { name: "Pronóstico por día" })).getAllByRole("listitem");
    expect(dias).toHaveLength(3);
    expect(dias[0]).toHaveTextContent(/^jue 3\/12\s*12,4 mm\s*Probabilidad de lluvia: 80 %\s*Viento\s*22 km\/h NE\s*Ráfagas 38$/);
    expect(dias[1]).toHaveTextContent(/^vie 4\/12\s*3,2 mm\s*Probabilidad de lluvia: 45 %\s*Viento\s*16 km\/h E\s*Ráfagas 27$/);
    expect(dias[2]).toHaveTextContent(/^sáb 5\/12\s*0 mm\s*Probabilidad de lluvia: 5 %\s*Viento\s*12 km\/h SE\s*Ráfagas —Sin dato$/);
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
    const { usuario } = abrir("encargado");
    const bloque = await pronostico();
    expect(await bloque.findByText(/Pedile al dueño que la cargue/)).toBeInTheDocument();
    expect(bloque.getByRole("button", { name: "Seleccionar zona" })).toBeInTheDocument();
    await abrirCarga(usuario);
    expect(await screen.findByRole("button", { name: "Guardar lluvia" })).toBeEnabled();
  });

  it("muestra el pronóstico y el origen de la ubicación heredada de dos zonas", async () => {
    estadoSimulada().puntos.push(
      { id: "p-casa", nombre: "Casa", archivado: false, ubicacion: PUNTO },
      { id: "p-rivas", nombre: "Rivas", archivado: false, ubicacion: { latitud: "-24.6", longitud: "-65.2" } },
    );
    estadoSimulada().campos.find((c) => c.id === "ca-2")!.zonas = ["p-casa", "p-rivas"];
    abrir("encargado");
    const bloque = await pronostico();
    expect(await bloque.findByText("Ubicación heredada del punto medio entre Casa y Rivas")).toBeInTheDocument();
    expect(await bloque.findByRole("list", { name: "Pronóstico por día" })).toBeInTheDocument();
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

  it("si la ubicación se cargó por WhatsApp, aparece al volver a la pantalla pasado un minuto", async () => {
    abrir("dueno");
    const bloque = await pronostico();
    await bloque.findByText("Falta la ubicación del campo.");
    estadoSimulada().campos.forEach((c) => { c.ubicacion = PUNTO; });
    vi.setSystemTime(new Date(+AHORA + 61_000));
    await act(async () => { window.dispatchEvent(new Event("visibilitychange")); });
    expect(await bloque.findByRole("list", { name: "Pronóstico por día" })).toBeInTheDocument();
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

// Los dos pop ups y las franjas (pedido del 30/12/2026).

const OTRO = { latitud: "-27.56853", longitud: "-61.13742" };
/** Casa, con ubicación, la usan La Loma y el Lote 3 de El Bajo; Rivas no tiene ubicación ni campos. */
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

  it.each(["dueno", "encargado"] as const)("como %s, muestra el de la zona ahí mismo, no cambia nada y se puede volver al campo", async (quien) => {
    const { usuario } = abrir(quien);
    const antes = structuredClone(estadoSimulada().campos);
    const lote = estadoSimulada().lotes.find((l) => l.campo_id === "ca-2")!.nombre;
    let dialogo = await abrirPopUp(usuario, "Seleccionar zona");
    const casa = await dialogo.findByRole("button", { name: /^Casa/ });
    await waitFor(() => expect(casa).toHaveTextContent(`La Loma, ${lote} (El Bajo)`));
    expect(casa).toHaveTextContent("Con ubicación");
    expect(dialogo.getByText(/vale para todos sus campos/)).toBeInTheDocument();
    expect(dialogo.queryAllByRole("button", { name: "Agregar zona o campo" })).toHaveLength(quien === "dueno" ? 1 : 0);
    expect(dialogo.getByRole("button", { name: /^Rivas/ })).toHaveTextContent("Sin campos ni lotes");
    expect(dialogo.queryByRole("button", { name: /^Vieja/ })).toBeNull();
    await usuario.click(casa);

    expect(screen.queryByRole("dialog")).toBeNull();
    const bloque = await pronostico();
    expect(await bloque.findByRole("list", { name: "Pronóstico por día" })).toBeInTheDocument();
    expect(bloque.getByText("Zona Casa")).toBeInTheDocument();
    expect(bloque.getByText(`La Loma, ${lote} (El Bajo)`)).toBeInTheDocument();
    expect(bloque.queryByRole("combobox", { name: "Campo" })).toBeNull();
    expect(screen.getByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
    expect(estadoSimulada().campos).toEqual(antes);

    dialogo = await abrirPopUp(usuario, "Seleccionar zona");
    expect(dialogo.getByRole("button", { name: /^Casa/ })).toHaveAttribute("aria-pressed", "true");
    expect(dialogo.getByRole("button", { name: /^Rivas/ })).toHaveAttribute("aria-pressed", "false");
    await usuario.click(dialogo.getByRole("button", { name: "Cerrar" }));
    await usuario.click(bloque.getByRole("button", { name: "Ver por campo" }));
    expect(bloque.getByRole("combobox", { name: "Campo" })).toHaveValue("ca-2");
    expect(bloque.queryByText("Zona Casa")).toBeNull();
  });

  it("si la zona no tiene ubicación, el dueño la carga ahí mismo y ve su pronóstico", async () => {
    const { usuario } = abrir("dueno");
    const zonas = await abrirPopUp(usuario, "Seleccionar zona");
    await usuario.click(await zonas.findByRole("button", { name: /^Rivas.*Tocá para cargarla/ }));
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
    await usuario.click(await zonas.findByRole("button", { name: /^Rivas.*Pedile al dueño que la cargue/ }));
    expect(await (await pronostico()).findByText("Falta la ubicación de la zona. Pedile al dueño que la cargue.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

it("sin zonas de lluvia, el pop up lo dice", async () => {
  const { usuario } = abrir("dueno");
  const dialogo = await abrirPopUp(usuario, "Seleccionar zona");
  expect(await dialogo.findByText(/Todavía no hay zonas de lluvia/)).toBeInTheDocument();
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
    expect(bloque.getByText("Ubicación propia")).toBeInTheDocument();
    expect(bloque.getByRole("combobox", { name: "Campo" })).toHaveValue("ca-2");
    expect(estadoSimulada().campos.find((c) => c.id === "ca-2")!.ubicacion).toEqual(OTRO);
  });

  it("si ya tiene una, avisa que la reemplaza; con doble toque guarda una sola vez y vuelve a pedir el pronóstico", async () => {
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => {
      const { pathname } = new URL(request.url);
      if (pathname.startsWith("/api/puntos-lluvia/")) pedidos.push(`${request.method} ${pathname}`);
    });
    const { usuario } = abrir("dueno");
    await usuario.click(await (await abrirPopUp(usuario, "Seleccionar zona")).findByRole("button", { name: /^Casa/ }));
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
    expect(screen.getByText(/¿Falta un campo\? Cargale la ubicación en Más, Campos y lotes/)).toBeInTheDocument();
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

describe("cada 3 horas", () => {
  beforeEach(() => { estadoSimulada().campos.forEach((c) => { c.ubicacion = PUNTO; }); });
  const horas = (tabla: HTMLElement) => within(tabla).getAllByRole("rowheader").map((h) => h.textContent);

  it("arranca por día y, al elegirlo, muestra cada franja en su día desde la que está en curso", async () => {
    const { usuario } = abrir("encargado");
    const bloque = await pronostico();
    expect(await bloque.findByRole("button", { name: "Por día" })).toHaveAttribute("aria-pressed", "true");
    await usuario.click(bloque.getByRole("button", { name: "Cada 3 horas" }));
    expect(bloque.queryByRole("list", { name: "Pronóstico por día" })).toBeNull();
    const [jueves, viernes, sabado] = bloque.getAllByRole("table");
    expect(bloque.getAllByRole("table").map((t) => t.querySelector("caption")!.textContent)).toEqual(["jue 3/12", "vie 4/12", "sáb 5/12"]);
    expect(horas(jueves)).toEqual(["15 a 18ahora", "18 a 21", "21 a 24"]);
    expect(horas(viernes)).toEqual(["0 a 3", "3 a 6", "6 a 9", "9 a 12", "12 a 15", "15 a 18", "18 a 21", "21 a 24"]);
    expect(within(jueves).getAllByRole("row")[2]).toHaveTextContent(/^18 a 21\s*7,8 mm\s*Probabilidad: 80 %\s*19 NE\s*Ráfagas 34\s*27 a 30$/);
    expect(within(sabado).getAllByRole("row")[5]).toHaveTextContent(/^12 a 15\s*0 mm.*Ráfagas —Sin dato/);
  });

  it("con la pantalla abierta, la franja que termina se va", async () => {
    vi.setSystemTime(new Date("2026-12-03T17:59:58.800-03:00"));
    const { usuario } = abrir("dueno");
    const bloque = await pronostico();
    await usuario.click(await bloque.findByRole("button", { name: "Cada 3 horas" }));
    expect(horas(bloque.getAllByRole("table")[0])[0]).toBe("15 a 18ahora");
    await waitFor(() => expect(horas(bloque.getAllByRole("table")[0])).toEqual(["18 a 21ahora", "21 a 24"]));
  });

  it("si el backend todavía no manda las franjas, lo dice y por día sigue andando", async () => {
    const { franjas: _, ...viejo } = pronosticoSimulado({ id: "ca-2", nombre: "El Bajo", archivado: false, ubicacion: PUNTO }, estadoSimulada()) as { franjas?: unknown };
    servidor.use(http.get("*/api/campos/:id/pronostico", () => HttpResponse.json(viejo)));
    const { usuario } = abrir("dueno");
    const bloque = await pronostico();
    expect(await bloque.findByRole("list", { name: "Pronóstico por día" })).toBeInTheDocument();
    await usuario.click(bloque.getByRole("button", { name: "Cada 3 horas" }));
    expect(bloque.getByText(/No está el pronóstico cada 3 horas/)).toBeInTheDocument();
  });
});
