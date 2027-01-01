// Calendario de lluvias (RF-35): "ver un calendario con los días donde se cargó una lluvia y cuánto se cargó".
// Criterios de aceptación, la clave contra duplicados de cada carga (docs/api-panel.md, "Cargas sin duplicados",
// RNF-01, RB-02) y bordes del calendario.
import { act, screen, waitFor, within } from "@testing-library/react";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { estadoSimulada, reiniciarSimulada } from "../src/api/simulada/handlers";
import { aDecimos, estadoInicial, type LluviaSim } from "../src/api/simulada/estado";
import { abrirDiaDeLluvia, abrirCarga, abrir } from "./abrir";
import { servidor } from "./preparar";

// Estado inicial (hoy = jueves 3/12/2026): 2/12 25 mm (Juan, bot), 27/11 12,5 mm (Pedro, panel), 13/11 40 mm (Juan, bot).

const DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function lista() {
  return screen.getByRole("list", { name: "Días con lluvia registrada" });
}

function dia(nombre: string) {
  return screen.getByRole("button", { name: nombre });
}

function sumar(fecha: string, decimos: number, por = "u-dueno", extra: Partial<LluviaSim> = {}) {
  const l: LluviaSim = {
    id: `t-${estadoSimulada().lluvias.length}-${fecha}`, fecha, decimos, origen: "panel", creado_por: por,
    creado_en: `${fecha}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...extra,
  };
  estadoSimulada().lluvias.push(l);
  return l;
}

function contarPedidos(metodo: string, ruta: RegExp) {
  const pedidos: Request[] = [];
  servidor.events.on("request:start", ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) pedidos.push(request.clone());
  });
  return pedidos;
}

function rangos(gets: Request[]) {
  return gets.map((g) => {
    const p = new URL(g.url).searchParams;
    return `${p.get("desde")}..${p.get("hasta")}`;
  });
}

/** Cambia el "hoy" del navegador y de la simulada (los tests arrancan el 3/12/2026). */
function hoyEs(fecha: string, hora = "12:00:00") {
  vi.setSystemTime(new Date(`${fecha}T${hora}-03:00`));
  reiniciarSimulada(estadoInicial(fecha));
}

/** Las celdas del cuerpo de la tabla, semana por semana, con el número del día o "" si es un hueco. */
function grilla() {
  const tabla = screen.getByRole("table", { name: /^Lluvias de/ });
  const filas = within(tabla).getAllByRole("row").slice(1);
  return filas.map((f) => within(f).getAllByRole("cell").map((c) => c.querySelector(".calendario__numero")?.textContent ?? ""));
}

/** Guarda en la simulada como el backend real: la lluvia y la clave usada (para simular que la respuesta se perdió). */
function guardarConClave(request: Request, cuerpo: { fecha: string; mm: string }) {
  const l = sumar(cuerpo.fecha, aDecimos(cuerpo.mm)!);
  const clave = request.headers.get("Idempotency-Key");
  if (clave) estadoSimulada().claves[`u-dueno:${clave}`] = l.id;
}

const CORTE = "No sabemos si se guardó: se cortó la conexión. Fijate en la lista antes de volver a cargarla.";

describe("criterios de aceptación: ver los días con lluvia y cuánto se cargó", () => {
  it("abre en el mes actual con los días de lluvia marcados con sus mm", async () => {
    abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    expect(screen.getByRole("heading", { name: "diciembre 2026" })).toBeInTheDocument();
    const conLluvia = dia("miércoles 2: 25 mm");
    expect(conLluvia).toHaveClass("calendario__dia--lluvia");
    expect(conLluvia).toHaveTextContent("225"); // el número del día y los mm
    expect(dia("jueves 3: sin lluvia")).not.toHaveClass("calendario__dia--lluvia");
    expect(dia("jueves 3: sin lluvia")).toHaveClass("calendario__dia--hoy");
    expect(dia("martes 1: sin lluvia")).toBeEnabled();
    // Solo un día con lluvia en diciembre.
    expect(screen.getAllByRole("button", { name: /: [\d.,]+ mm$/ })).toHaveLength(1);
  });

  it("varias cargas el mismo día se suman exacto: 0,1 + 0,2 = 0,3 (sin coma flotante)", async () => {
    sumar("2026-12-01", 1);
    sumar("2026-12-01", 2, "u-encargado");
    const { usuario } = abrir("dueno");
    expect(await screen.findByRole("button", { name: "martes 1: 0,3 mm" })).toBeInTheDocument();
    expect(screen.getByText("Total del mes: 25,3 mm")).toBeInTheDocument();
    await usuario.click(dia("martes 1: 0,3 mm"));
    expect(within(lista()).getAllByRole("listitem")).toHaveLength(2);
    const detalle = within(screen.getByRole("dialog"));
    expect(detalle.getByText("Total del día: 0,3 mm")).toBeInTheDocument();
    expect(detalle.getAllByRole("listitem")).toHaveLength(2);
  });

  it("diez cargas de 0,1 el mismo día dan 1 mm justo", async () => {
    for (let i = 0; i < 10; i++) sumar("2026-12-01", 1);
    abrir("dueno");
    expect(await screen.findByRole("button", { name: "martes 1: 1 mm" })).toBeInTheDocument();
    expect(screen.getByText("Total del mes: 26 mm")).toBeInTheDocument();
  });

  it("navega meses: noviembre muestra 27/11 con 12,5 y 13/11 con 40; Mes siguiente vuelve", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(await screen.findByRole("button", { name: "viernes 27: 12,5 mm" })).toBeInTheDocument();
    expect(dia("viernes 13: 40 mm")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "noviembre 2026" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Lluvias de noviembre 2026" })).toBeInTheDocument();
    expect(screen.getByText("Total del mes: 52,5 mm")).toBeInTheDocument();
    // Ningún día de noviembre es futuro.
    expect(screen.getAllByRole("button", { name: /^(lunes|martes|miércoles|jueves|viernes|sábado|domingo) / }).every((b) => !b.hasAttribute("disabled"))).toBe(true);

    await usuario.click(screen.getByRole("button", { name: "Mes siguiente" }));
    expect(await screen.findByRole("button", { name: "miércoles 2: 25 mm" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "diciembre 2026" })).toBeInTheDocument();
  });

  it("no se puede pasar del mes actual", async () => {
    const gets = contarPedidos("GET", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    const siguiente = screen.getByRole("button", { name: "Mes siguiente" });
    expect(siguiente).toBeDisabled();
    await usuario.click(siguiente);
    expect(screen.getByRole("heading", { name: "diciembre 2026" })).toBeInTheDocument();
    expect(rangos(gets)).not.toContain("2027-01-01..2027-01-31");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(screen.getByRole("button", { name: "Mes siguiente" })).toBeEnabled();
  });

  it("los días futuros están deshabilitados y hoy no", async () => {
    abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    expect(dia("jueves 3: sin lluvia")).toBeEnabled();
    expect(dia("viernes 4: sin lluvia")).toBeDisabled();
    expect(dia("jueves 31: sin lluvia")).toBeDisabled();
    const deshabilitados = screen.getAllByRole("button", { name: /: sin lluvia$/ }).filter((b) => b.hasAttribute("disabled"));
    expect(deshabilitados).toHaveLength(28); // del 4 al 31
  });

  it("tocar un día abre su detalle y Volver devuelve el foco sin cambiar la lista mensual", async () => {
    sumar("2026-12-01", 30, "u-encargado");
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 28 mm");
    expect(within(lista()).getAllByRole("listitem")).toHaveLength(2);

    const casilla = dia("miércoles 2: 25 mm");
    await usuario.click(casilla);
    const detalle = within(screen.getByRole("dialog", { name: "Lluvias del mié 2/12" }));
    expect(detalle.getByText("Total del día: 25 mm")).toBeInTheDocument();
    expect(detalle.getAllByRole("listitem")).toHaveLength(1);
    expect(detalle.getByText("Lluvia general · 25 mm")).toBeInTheDocument();
    await usuario.click(detalle.getByRole("button", { name: "Volver" }));
    expect(screen.getByText("Total del mes: 28 mm")).toBeInTheDocument();
    expect(within(lista()).getAllByRole("listitem")).toHaveLength(2);
    expect(casilla).toHaveFocus();
  });

  it("un día sin registros muestra el detalle vacío", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(dia("jueves 3: sin lluvia"));
    const detalle = within(screen.getByRole("dialog", { name: "Lluvias del jue 3/12" }));
    expect(detalle.getByText("No hay lluvias cargadas ese día.")).toBeInTheDocument();
    expect(detalle.queryByText(/Total del día/)).not.toBeInTheDocument();
  });

  it("al cargar una lluvia se actualizan el calendario y el detalle que se abre desde la lista", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "4,5");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByRole("button", { name: "jueves 3: 4,5 mm" })).toBeEnabled();
    const detalle = await abrirDiaDeLluvia(usuario, "jue 3/12");
    expect(detalle.getByText("Total del día: 4,5 mm")).toBeInTheDocument();
    expect(detalle.getByText("Lluvia general · 4,5 mm")).toBeInTheDocument();
    await usuario.click(detalle.getByRole("button", { name: "Volver" }));
    expect(screen.getByText("Total del mes: 29,5 mm")).toBeInTheDocument();
  });

  it("al cargar una lluvia de un mes que se está mirando, ese mes se actualiza", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByText("Total del mes: 52,5 mm");
    await abrirCarga(usuario);
    const fecha = screen.getByLabelText("Fecha de la lluvia");
    await usuario.clear(fecha);
    await usuario.type(fecha, "2026-11-20");
    await usuario.type(screen.getByLabelText("Milímetros"), "7");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByRole("button", { name: "viernes 20: 7 mm" })).toBeInTheDocument();
    expect(screen.getByText("Total del mes: 59,5 mm")).toBeInTheDocument();
  });

  it("al anular la única lluvia del día elegido, el día queda sin lluvia y la lista vacía", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(dia("miércoles 2: 25 mm"));
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm de lluvia general del mié 2/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    const detalle = within(await screen.findByRole("dialog", { name: "Lluvias del mié 2/12" }));
    expect(await detalle.findByText("No hay lluvias cargadas ese día.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "miércoles 2: sin lluvia" })).toBeInTheDocument();
    await usuario.click(detalle.getByRole("button", { name: "Volver" }));
    expect(screen.getByText("Total del mes: 0 mm")).toBeInTheDocument();
    expect(screen.getByText("No hay lluvias cargadas este mes.")).toBeInTheDocument();
  });

  it("el aviso de anulación se puede cerrar aunque el navegador devuelva una promesa al hacer scroll", async () => {
    const anterior = Object.getOwnPropertyDescriptor(Element.prototype, "scrollIntoView");
    Object.defineProperty(Element.prototype, "scrollIntoView", { configurable: true, value: () => Promise.resolve() });
    try {
      const { usuario } = abrir("dueno");
      const detalle = await abrirDiaDeLluvia(usuario, "mié 2/12");
      await usuario.click(detalle.getByRole("button", { name: /Anular 25 mm/ }));
      await usuario.click(within(screen.getByRole("dialog", { name: /^¿Anular/ })).getByRole("button", { name: "Anular" }));
      expect(await detalle.findByText(/Listo: anulaste los 25 mm/)).toBeInTheDocument();
      await usuario.click(detalle.getByRole("button", { name: "Volver" }));
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
      expect(dia("miércoles 2: sin lluvia")).toHaveFocus();
      expect(screen.getByText("Total del mes: 0 mm")).toBeInTheDocument();
    } finally {
      if (anterior) Object.defineProperty(Element.prototype, "scrollIntoView", anterior);
      else Reflect.deleteProperty(Element.prototype, "scrollIntoView");
    }
  });

  it("al anular una de dos del mismo día, el día resta solo esa", async () => {
    sumar("2026-12-02", 13, "u-dueno");
    const { usuario } = abrir("dueno");
    expect(await screen.findByRole("button", { name: "miércoles 2: 26,3 mm" })).toBeInTheDocument();
    await abrirDiaDeLluvia(usuario, "mié 2/12");
    await usuario.click(screen.getByRole("button", { name: "Anular 1,3 mm de lluvia general del mié 2/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByRole("button", { name: "miércoles 2: 25 mm" })).toBeInTheDocument();
  });

  it("las anuladas no cuentan en el día ni en el total", async () => {
    sumar("2026-12-01", 99, "u-dueno", { anulada_en: "2026-12-01T12:00:00-03:00", anulada_por: "u-dueno" });
    abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    expect(dia("martes 1: sin lluvia")).toBeInTheDocument();
  });

  it("una carga de 0 mm se ve como 0 mm, distinta de un día sin carga", async () => {
    sumar("2026-12-01", 0);
    abrir("dueno");
    expect(await screen.findByRole("button", { name: "martes 1: 0 mm" })).toBeInTheDocument();
  });

  it("el encargado ve Anular solo en las suyas desde el calendario", async () => {
    const { usuario } = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(dia("miércoles 2: 25 mm"));
    expect(screen.queryByRole("button", { name: /^Anular/ })).not.toBeInTheDocument();
    await usuario.keyboard("{Escape}");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await usuario.click(await screen.findByRole("button", { name: "viernes 27: 12,5 mm" }));
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular 12,5 mm de lluvia general del vie 27/11" })).toBeInTheDocument();
    await usuario.keyboard("{Escape}");
    await usuario.click(dia("viernes 13: 40 mm"));
    expect(within(screen.getByRole("dialog")).getAllByRole("listitem")).toHaveLength(1);
    expect(screen.queryByRole("button", { name: /^Anular/ })).not.toBeInTheDocument();
  });
});

describe("el pedido de cada mes y la forma del calendario", () => {
  it("cada mes pide del primer al último día", async () => {
    const gets = contarPedidos("GET", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByText("Total del mes: 52,5 mm");
    // Además de los números y las barras, que salen de un solo pedido del último año.
    expect(rangos(gets).sort()).toEqual(["2025-12-04..2026-12-03", "2026-11-01..2026-11-30", "2026-12-01..2026-12-31"]);
  });

  it("un mes que empieza en domingo (noviembre 2026): seis huecos antes del 1", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByText("Total del mes: 52,5 mm");
    const semanas = grilla();
    expect(semanas[0]).toEqual(["", "", "", "", "", "", "1"]);
    expect(dia("domingo 1: sin lluvia")).toBeInTheDocument();
    expect(semanas.at(-1)).toEqual(["30", "", "", "", "", "", ""]);
    expect(semanas).toHaveLength(6);
  });

  it("un mes que empieza en lunes (junio 2026): sin huecos al principio", async () => {
    hoyEs("2026-06-15");
    abrir("dueno");
    await screen.findByText(/Total del mes:/);
    expect(screen.getByRole("heading", { name: "junio 2026" })).toBeInTheDocument();
    const semanas = grilla();
    expect(semanas[0]).toEqual(["1", "2", "3", "4", "5", "6", "7"]);
    expect(dia("lunes 1: sin lluvia")).toBeInTheDocument();
    expect(semanas.at(-1)).toEqual(["29", "30", "", "", "", "", ""]);
  });

  it("febrero 2027 empieza en lunes y tiene 28 días: cuatro semanas justas", async () => {
    hoyEs("2027-02-28");
    abrir("dueno");
    await screen.findByText(/Total del mes:/);
    const semanas = grilla();
    expect(semanas).toHaveLength(4);
    expect(semanas.flat().every((c) => c !== "")).toBe(true);
    expect(dia("domingo 28: sin lluvia")).toBeEnabled();
  });

  it("febrero bisiesto (2028): llega al 29 y lo pide hasta el 29", async () => {
    hoyEs("2028-03-10");
    const gets = contarPedidos("GET", /^\/api\/lluvias$/);
    sumar("2028-02-29", 55);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(await screen.findByRole("button", { name: "martes 29: 5,5 mm" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "febrero 2028" })).toBeInTheDocument();
    expect(rangos(gets)).toContain("2028-02-01..2028-02-29");
  });

  it("cambio de año: de enero se vuelve a diciembre del año anterior y Mes siguiente vuelve a enero", async () => {
    hoyEs("2027-01-10"); // lluvias: 9/1 (25), 4/1 (12,5) y 21/12/2026 (40)
    const gets = contarPedidos("GET", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 37,5 mm");
    expect(screen.getByRole("heading", { name: "enero 2027" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(await screen.findByText("Total del mes: 40 mm")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "diciembre 2026" })).toBeInTheDocument();
    expect(rangos(gets).filter((r) => r !== "2026-01-11..2027-01-10")).toEqual(["2027-01-01..2027-01-31", "2026-12-01..2026-12-31"]);
    // Días de diciembre: ninguno futuro (hoy es 10/1/2027).
    expect(dia("jueves 31: sin lluvia")).toBeEnabled();
    // El día elegido de otro año lleva el año.
    await usuario.click(dia("lunes 21: 40 mm"));
    expect(screen.getByRole("dialog", { name: "Lluvias del lun 21/12/2026" })).toHaveTextContent("Total del día: 40 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes siguiente" }));
    expect(await screen.findByRole("heading", { name: "enero 2027" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mes siguiente" })).toBeDisabled();
  });

  it("propiedad: cada día muestra la suma exacta de sus cargas y los días suman el total del mes", async () => {
    // Generador fijo (sin azar real): 60 cargas en noviembre con décimos de 0 a 999.
    let semilla = 12345;
    const azar = () => (semilla = (semilla * 1103515245 + 12345) % 2 ** 31) / 2 ** 31;
    const porDia = new Map<number, number>();
    for (const l of estadoSimulada().lluvias) if (l.fecha.startsWith("2026-11")) porDia.set(Number(l.fecha.slice(8)), (porDia.get(Number(l.fecha.slice(8))) ?? 0) + l.decimos);
    for (let i = 0; i < 60; i++) {
      const d = 1 + Math.floor(azar() * 30);
      const decimos = Math.floor(azar() * 1000);
      sumar(`2026-11-${String(d).padStart(2, "0")}`, decimos, azar() < 0.5 ? "u-dueno" : "u-encargado");
      porDia.set(d, (porDia.get(d) ?? 0) + decimos);
    }
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByRole("table", { name: "Lluvias de noviembre 2026" });
    const enTexto = (decimos: number) =>
      `${String(Math.floor(decimos / 10)).replace(/\B(?=(\d{3})+(?!\d))/g, ".")}${decimos % 10 ? `,${decimos % 10}` : ""}`;
    let total = 0;
    for (let d = 1; d <= 30; d++) {
      const nombre = DIAS[(new Date(Date.UTC(2026, 10, d)).getUTCDay() + 6) % 7];
      const decimos = porDia.get(d);
      expect(dia(`${nombre} ${d}: ${decimos === undefined ? "sin lluvia" : `${enTexto(decimos)} mm`}`)).toBeInTheDocument();
      total += decimos ?? 0;
    }
    expect(screen.getByText(`Total del mes: ${enTexto(total)} mm`)).toBeInTheDocument();
  });
});

describe("clave contra duplicados (Idempotency-Key)", () => {
  it("el POST de la carga lleva una clave UUID; revisar y anular no la llevan", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    await abrirDiaDeLluvia(usuario, "mié 2/12");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm de lluvia general del mié 2/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText("Total del mes: 8 mm");
    const porRuta = Object.fromEntries(posts.map((p) => [new URL(p.url).pathname.replace(/\/[^/]+\/anular$/, "/:id/anular"), p.headers.get("Idempotency-Key")]));
    expect(porRuta["/api/lluvias"]).toMatch(UUID);
    expect(porRuta["/api/lluvias/revisar"]).toBeNull();
    expect(porRuta["/api/lluvias/:id/anular"]).toBeNull();
  });

  it("si se corta después de que el backend guardó, reintentar la misma carga usa la misma clave y no duplica", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    servidor.use(http.post("*/api/lluvias", async ({ request }) => {
      guardarConClave(request, (await request.clone().json()) as { fecha: string; mm: string });
      return HttpResponse.error();
    }, { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(CORTE);
    expect(estadoSimulada().lluvias).toHaveLength(4);

    // Reintenta: la revisión avisa que ese día ya hay 8 mm y la persona igual guarda.
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await usuario.click(await screen.findByRole("button", { name: "Guardar igual" }));
    expect(await screen.findByText("Listo: 8 mm el jue 3/12.")).toBeInTheDocument();
    expect(posts).toHaveLength(2);
    expect(posts[1].headers.get("Idempotency-Key")).toBe(posts[0].headers.get("Idempotency-Key"));
    expect(estadoSimulada().lluvias).toHaveLength(4);
    expect(await screen.findByRole("button", { name: "jueves 3: 8 mm" })).toBeInTheDocument();
  });

  it("si se corta antes de llegar al backend, el reintento con la misma clave la guarda una vez", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    servidor.use(http.post("*/api/lluvias", () => HttpResponse.error(), { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(CORTE);
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("Listo: 8 mm el jue 3/12.")).toBeInTheDocument();
    expect(posts[1].headers.get("Idempotency-Key")).toBe(posts[0].headers.get("Idempotency-Key"));
    expect(estadoSimulada().lluvias).toHaveLength(4);
  });

  it("cambiar un dato después del corte genera una clave nueva (es otra carga)", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    servidor.use(http.post("*/api/lluvias", () => HttpResponse.error(), { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    const mm = screen.getByLabelText("Milímetros");
    await usuario.type(mm, "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(CORTE);
    await usuario.clear(mm);
    await usuario.type(mm, "9");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("Listo: 9 mm el jue 3/12.")).toBeInTheDocument();
    expect(posts[1].headers.get("Idempotency-Key")).toMatch(UUID);
    expect(posts[1].headers.get("Idempotency-Key")).not.toBe(posts[0].headers.get("Idempotency-Key"));
  });

  it("después de guardar, la carga siguiente lleva una clave nueva aunque tenga los mismos datos", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await usuario.click(await screen.findByRole("button", { name: "Guardar igual" }));
    await waitFor(() => expect(estadoSimulada().lluvias).toHaveLength(5));
    expect(posts).toHaveLength(2);
    expect(posts[1].headers.get("Idempotency-Key")).not.toBe(posts[0].headers.get("Idempotency-Key"));
    expect(await screen.findByRole("button", { name: "jueves 3: 16 mm" })).toBeInTheDocument();
  });

  it("'Guardar igual' usa la clave de esa carga: tras un corte en Guardar igual, el reintento repite la clave", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    servidor.use(http.post("*/api/lluvias", async ({ request }) => {
      guardarConClave(request, (await request.clone().json()) as { fecha: string; mm: string });
      return HttpResponse.error();
    }, { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    await usuario.type(screen.getByLabelText("Milímetros"), "5");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await usuario.click(await screen.findByRole("button", { name: "Guardar igual" }));
    await screen.findByText(CORTE);
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("Ojo: ese día ya hay 30 mm cargados.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    expect(await screen.findByText("Listo: 5 mm el mié 2/12.")).toBeInTheDocument();
    expect(posts).toHaveLength(2);
    expect(posts[1].headers.get("Idempotency-Key")).toBe(posts[0].headers.get("Idempotency-Key"));
    expect(estadoSimulada().lluvias).toHaveLength(4);
    expect(await screen.findByRole("button", { name: "miércoles 2: 30 mm" })).toBeInTheDocument();
  });

  // RNF-01, contrato "Cargas sin duplicados": la clave va atada a los datos, no a cada toque. Tras un corte en el que
  // el backend sí guardó, tocar "Hoy" ya elegido o reescribir el mismo número no la cambia, y el reintento no duplica.
  it("tras un corte, tocar 'Hoy' ya elegido no cambia la clave: el reintento no duplica", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    servidor.use(http.post("*/api/lluvias", async ({ request }) => {
      guardarConClave(request, (await request.clone().json()) as { fecha: string; mm: string });
      return HttpResponse.error();
    }, { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(CORTE);
    await usuario.click(screen.getByRole("button", { name: "Hoy" })); // ya estaba elegido: no cambia ningún dato
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await usuario.click(await screen.findByRole("button", { name: "Guardar igual" }));
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    expect(posts[1].headers.get("Idempotency-Key")).toBe(posts[0].headers.get("Idempotency-Key"));
    expect(estadoSimulada().lluvias).toHaveLength(4);
  });

  it("tras un corte, borrar y volver a escribir el mismo número no cambia la clave", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    servidor.use(http.post("*/api/lluvias", async ({ request }) => {
      guardarConClave(request, (await request.clone().json()) as { fecha: string; mm: string });
      return HttpResponse.error();
    }, { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    const mm = screen.getByLabelText("Milímetros");
    await usuario.type(mm, "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(CORTE);
    await usuario.type(mm, "{Backspace}8");
    expect(mm).toHaveValue("8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await usuario.click(await screen.findByRole("button", { name: "Guardar igual" }));
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    expect(posts[1].headers.get("Idempotency-Key")).toBe(posts[0].headers.get("Idempotency-Key"));
    expect(estadoSimulada().lluvias).toHaveLength(4);
  });

  // Lo que se ve es lo que se guarda: si mientras se guarda la persona empieza a escribir la lluvia siguiente, el
  // "Listo" no se la borra.
  it("lo que se escribe mientras se guarda no se borra al llegar el Listo", async () => {
    let soltar!: () => void;
    const abierta = new Promise<void>((r) => (soltar = r));
    servidor.use(http.post("*/api/lluvias", async () => { await abierta; return undefined; }, { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    const mm = screen.getByLabelText("Milímetros");
    await usuario.type(mm, "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByRole("button", { name: "Guardando…" });
    await usuario.clear(mm);
    await usuario.type(mm, "12");
    soltar();
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    expect(mm).toHaveValue("12");
  });
});

describe("bordes del calendario", () => {
  it("después de cerrar el detalle se puede cambiar de mes y volver al mes original", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(dia("miércoles 2: 25 mm"));
    await usuario.keyboard("{Escape}");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(await screen.findByText("Total del mes: 52,5 mm")).toBeInTheDocument();
    expect(within(lista()).getAllByRole("listitem")).toHaveLength(2);
    await usuario.click(screen.getByRole("button", { name: "Mes siguiente" }));
    expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("Escape cierra el detalle y devuelve el foco a la casilla", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(dia("miércoles 2: 25 mm"));
    expect(screen.getByRole("dialog")).toHaveFocus();
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(dia("miércoles 2: 25 mm")).toHaveFocus();
  });

  it("al volver de un detalle se puede abrir otro día desde la lista", async () => {
    sumar("2026-12-01", 30);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 28 mm");
    await usuario.click(dia("miércoles 2: 25 mm"));
    await usuario.keyboard("{Escape}");
    const detalle = await abrirDiaDeLluvia(usuario, "mar 1/12");
    expect(detalle.getByText("Total del día: 3 mm")).toBeInTheDocument();
    expect(detalle.queryByText("Lluvia general · 25 mm")).not.toBeInTheDocument();
  });

  it("dos cambios de mes rápidos con la respuesta del primero lenta: queda el último mes, no el lento", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    servidor.use(http.get("*/api/lluvias", async ({ request }) => {
      if (new URL(request.url).searchParams.get("desde") === "2026-11-01") await delay(300);
      return undefined;
    }));
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(await screen.findByText("No hay lluvias cargadas este mes.")).toBeInTheDocument();
    await act(() => new Promise((r) => setTimeout(r, 450)));
    expect(screen.getByRole("heading", { name: "octubre 2026" })).toBeInTheDocument();
    expect(screen.getByText("Total del mes: 0 mm")).toBeInTheDocument();
    expect(screen.queryByText("Total del mes: 52,5 mm")).not.toBeInTheDocument();
  });

  it("si falla al pedir un mes, lo dice con Reintentar; se puede seguir navegando y Reintentar lo trae", async () => {
    let falla = true;
    servidor.use(http.get("*/api/lluvias", ({ request }) =>
      falla && new URL(request.url).searchParams.get("desde") === "2026-11-01"
        ? HttpResponse.json({ error: "servidor", mensaje: "Algo falló del lado del sistema." }, { status: 500 })
        : undefined));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    const reintentar = await screen.findByRole("button", { name: "Reintentar" }, { timeout: 6000 });
    expect(screen.getByRole("alert")).toHaveTextContent(/Algo falló/);
    expect(screen.queryByRole("table", { name: /^Lluvias de/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/Total del mes/)).not.toBeInTheDocument();
    // Las flechas siguen andando.
    expect(screen.getByRole("button", { name: "Mes siguiente" })).toBeEnabled();
    falla = false;
    await usuario.click(reintentar);
    expect(await screen.findByText("Total del mes: 52,5 mm")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  }, 10_000);

  it("con el mes en error, ir al mes siguiente muestra ese mes sin el error", async () => {
    servidor.use(http.get("*/api/lluvias", ({ request }) =>
      new URL(request.url).searchParams.get("desde") === "2026-11-01"
        ? HttpResponse.json({ error: "validacion", mensaje: "No se pudo." }, { status: 422 })
        : undefined));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByRole("button", { name: "Reintentar" });
    await usuario.click(screen.getByRole("button", { name: "Mes siguiente" }));
    expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("accesibilidad: cada día anuncia la lluvia y que abre un diálogo, y la tabla nombra el mes", async () => {
    abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    const tabla = screen.getByRole("table", { name: "Lluvias de diciembre 2026" });
    const encabezados = within(tabla).getAllByRole("columnheader");
    expect(encabezados.map((h) => h.getAttribute("abbr"))).toEqual(DIAS);
    const botones = within(tabla).getAllByRole("button");
    expect(botones).toHaveLength(31);
    for (const [i, b] of botones.entries()) {
      const d = i + 1;
      const nombre = DIAS[(new Date(Date.UTC(2026, 11, d)).getUTCDay() + 6) % 7];
      expect(b).toHaveAccessibleName(new RegExp(`^${nombre} ${d}: (sin lluvia|[\\d.,]+ mm)$`));
      expect(b).toHaveAttribute("aria-haspopup", "dialog");
      expect(b).toHaveAttribute("type", "button");
    }
    // Las flechas tienen nombre y el mes se anuncia al cambiar.
    expect(screen.getByRole("heading", { name: "diciembre 2026" })).toHaveAttribute("aria-live", "polite");
  });

  it("con el teclado: Tab llega a un día, Enter abre el detalle y Espacio activa Volver", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    dia("martes 1: sin lluvia").focus();
    await usuario.tab();
    expect(dia("miércoles 2: 25 mm")).toHaveFocus();
    await usuario.keyboard("{Enter}");
    expect(screen.getByRole("dialog")).toHaveFocus();
    await usuario.tab({ shift: true });
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" })).toHaveFocus();
    await usuario.keyboard(" ");
    expect(dia("miércoles 2: 25 mm")).toHaveFocus();
    // Un día futuro deshabilitado no se puede enfocar con Tab: de hoy se salta al siguiente control.
    dia("jueves 3: sin lluvia").focus();
    await usuario.tab();
    expect(document.activeElement?.getAttribute("aria-label") ?? "").not.toMatch(/^viernes 4/);
  });

  it("si la pantalla quedó abierta y pasó la medianoche, una carga de hoy se ve en el día nuevo", async () => {
    vi.setSystemTime(new Date("2026-12-03T23:59:30-03:00"));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    expect(dia("viernes 4: sin lluvia")).toBeDisabled();
    vi.setSystemTime(new Date("2026-12-04T00:00:30-03:00"));
    estadoSimulada().hoy = "2026-12-04";
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "7");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByRole("button", { name: "viernes 4: 7 mm" })).toBeEnabled();
  });

  // RB-25: si la pantalla quedó abierta el 30/11 y pasa la medianoche, la carga de "hoy" va al 1/12 y el calendario se
  // entera del día nuevo: "Mes siguiente" se habilita para ir a ver lo que se acaba de cargar.
  it("si se pasa de fin de mes con la pantalla abierta, Mes siguiente se habilita y muestra la carga del día 1", async () => {
    hoyEs("2026-11-30", "23:59:30");
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    expect(screen.getByRole("heading", { name: "noviembre 2026" })).toBeInTheDocument();
    vi.setSystemTime(new Date("2026-12-01T00:00:30-03:00"));
    estadoSimulada().hoy = "2026-12-01";
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "7");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Listo: 7 mm el mar 1/12.");
    await waitFor(() => expect(screen.getByRole("button", { name: "Mes siguiente" })).toBeEnabled());
    await usuario.click(screen.getByRole("button", { name: "Mes siguiente" }));
    expect(await screen.findByRole("button", { name: "martes 1: 7 mm" })).toBeInTheDocument();
  });

  it("el encargado no puede anular una ajena aunque fuerce el pedido desde la lista de un día", async () => {
    // Defensa en la API: aunque el botón no esté, el backend rechaza (lo mismo que app.reglas_carga).
    abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    const ajena = estadoSimulada().lluvias.find((l) => l.fecha === "2026-12-02")!;
    const r = await fetch(`http://localhost/api/lluvias/${ajena.id}/anular`, {
      method: "POST", headers: { Authorization: "Bearer sim-encargado", "Content-Type": "application/json" }, body: "{}",
    });
    expect(r.status).toBe(403);
    expect(ajena.anulada_en).toBeNull();
  });
});
