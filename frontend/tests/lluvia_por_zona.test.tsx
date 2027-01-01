// Lluvia por zona (RF-35): la cuenta, el resumen de Lluvias, el detalle de una zona y la tarjeta de Inicio.
import { act, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { estadoSimulada, reiniciarSimulada } from "../src/api/simulada/handlers";
import { estadoInicial } from "../src/api/simulada/estado";
import type { Lluvia } from "../src/api/tipos";
import { haceCuanto, sumarDias } from "../src/util/fechas";
import { acumulado, desdeDe, lluviaPorZona, ultimaLluvia } from "../src/util/lluviaPorZona";
import { abrir, abrirCarga, abrirDiaDeLluvia, abrirEnNavegador } from "./abrir";
import { siembra } from "./datos";
import { HOY, servidor } from "./preparar";

/** En el orden en que las manda la API: por nombre. */
const ZONAS = [{ id: "c", nombre: "Centro" }, { id: "n", nombre: "Norte" }, { id: "s", nombre: "Sur" }];
/** Los datos de la maqueta, al 30/12/2026: fecha, Centro, Norte y Sur. */
const MAQUETA: [string, ...(number | null)[]][] = [
  ["2026-12-30", 6, 28, 0], ["2026-12-26", 0, 12, null], ["2026-12-13", 24, 15, 9], ["2026-12-09", 11, 7, 5], ["2026-12-07", 0, 20, 0],
  ["2026-12-04", 18, 25, 4], ["2026-11-25", 9, 16, 8], ["2026-11-08", 13, 8, 7], ["2026-10-30", 8, 22, 2],
];

let n = 0;
function medir(punto_id: string | null, fecha: string, mm: number, cambios: object = {}) {
  estadoSimulada().lluvias.push({
    id: `m${n++}`, punto_id, fecha, decimos: Math.round(mm * 10), origen: "panel", creado_por: "u-dueno",
    creado_en: `${fecha}T20:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...cambios,
  });
}
const carga = (punto: string | null, fecha: string, mm: string) =>
  ({ fecha, mm, punto: punto ? { id: punto, nombre: punto } : null }) as Lluvia;

function conZonas(...zonas: { id: string; nombre: string }[]) {
  estadoSimulada().lluvias.length = 0;
  estadoSimulada().puntos.push(...zonas.map((z) => ({ ...z, archivado: false })));
}
/** La maqueta entera, con el reloj en el 30/12/2026. */
function maqueta() {
  vi.setSystemTime(new Date("2026-12-30T15:00:00-03:00"));
  reiniciarSimulada(estadoInicial("2026-12-30"));
  conZonas(...ZONAS);
  for (const [f, ...mm] of MAQUETA) mm.forEach((x, i) => x !== null && medir(ZONAS[i].id, f, x));
}
const resumen = async () => within(await screen.findByRole("list", { name: "Lluvia de cada zona" }));
const renglones = async () => (await resumen()).getAllByRole("listitem").map((x) => x.textContent);
const tabla = () => screen.getAllByRole("row").filter((r) => r.closest(".mediciones")).map((r) => [...r.children].map((c) => c.textContent));
const periodo = (nombre: string) => screen.findByRole("button", { name: nombre });
const navegador = () => window.location.pathname + window.location.search;

afterEach(() => vi.restoreAllMocks());

describe("la cuenta", () => {
  it("suma lo propio y la general una sola vez por zona, con dos cargas en un día y sin errores de coma", () => {
    const { zonas, fechas } = lluviaPorZona([carga("n", HOY, "0.1"), carga("n", HOY, "0.2"), carga(null, HOY, "8.0"), carga("otra", "2026-12-01", "50")], ZONAS);
    expect(zonas.map((z) => z.dias.get(HOY))).toEqual(["8.0", "8.3", "8.0"]);
    // Lo de una zona archivada no es una fecha que les falte a las demás.
    expect(fechas).toEqual([HOY]);
  });

  it("un cero no es lo mismo que no medir, y no reemplaza la última lluvia", () => {
    const { zonas: [centro, norte, sur], fechas } = lluviaPorZona([carga("n", "2026-12-01", "5"), carga("c", "2026-12-01", "0"), carga("n", HOY, "0")], ZONAS);
    expect(ultimaLluvia(norte)).toEqual({ fecha: "2026-12-01", mm: "5" });
    expect(ultimaLluvia(centro)).toBeUndefined();
    expect(acumulado(centro, fechas, "2026-11-04")).toEqual({ mm: "0", diasConLluvia: 0, faltan: [HOY] });
    expect(acumulado(sur, fechas, "2026-11-04")).toEqual({ mm: null, diasConLluvia: 0, faltan: [HOY, "2026-12-01"] });
  });

  it("los 30 y 90 días incluyen a hoy, también al cambiar el año", () => {
    expect([desdeDe("30", "2027-01-10"), desdeDe("90", "2027-01-10")]).toEqual(["2026-12-12", "2026-10-13"]);
    const { zonas: [, z], fechas } = lluviaPorZona(["2026-12-12", "2026-12-11", "2026-10-13", "2026-10-12"].map((f) => carga("n", f, "1")), ZONAS);
    expect(acumulado(z, fechas, desdeDe("30", "2027-01-10")).mm).toBe("1");
    expect(acumulado(z, fechas, desdeDe("90", "2027-01-10")).mm).toBe("3");
    expect(haceCuanto("2026-12-31", "2027-01-01")).toBe("Ayer");
  });
});

describe("Lluvias", () => {
  it("la maqueta: última lluvia, 30 y 90 días, con lo que falta medir", async () => {
    maqueta();
    const { usuario } = abrir("dueno", "/lluvias");
    expect(await renglones()).toEqual(["Centromié 30/12 · Hoy6 mm", "Nortemié 30/12 · Hoy28 mm", "Surdom 13/12 · Hace 17 días9 mm"]);
    expect(await periodo("Última lluvia")).toHaveAttribute("aria-pressed", "true");
    expect(tabla().slice(0, 3)).toEqual([["Fecha", "Centro", "Norte", "Sur"], ["mié 30/12", "6", "28", "0"], ["sáb 26/12", "0", "12", "—Sin medición"]]);
    expect(tabla()).toHaveLength(7);
    await usuario.click(screen.getByRole("button", { name: "Ver más fechas" }));
    expect(tabla()).toHaveLength(10);
    await usuario.click(await periodo("30 días"));
    expect(await renglones()).toEqual(["CentroÚltima lluvia · mié 30/1259 mm", "NorteÚltima lluvia · mié 30/12107 mm", "SurÚltima lluvia · dom 13/12Falta 1 medición18 mm"]);
    expect(screen.getByText("Del mar 1/12 al mié 30/12")).toBeInTheDocument();
    expect(tabla()).toHaveLength(7);
    await usuario.click(await periodo("90 días"));
    expect((await renglones()).map((x) => x!.match(/(?:\/12|medición)(\d+ mm)$/)![1])).toEqual(["89 mm", "153 mm", "35 mm"]);
  });

  it("una carga a medio escribir sigue ahí al cambiar de período", async () => {
    conZonas(...ZONAS);
    const { usuario } = abrirEnNavegador("dueno", "/lluvias");
    await abrirCarga(usuario);
    await usuario.type(await screen.findByLabelText("Norte"), "12");
    await usuario.click(await periodo("90 días"));
    expect(await periodo("90 días")).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText("Norte")).toHaveValue("12");
  });

  it("al anular una general se descuenta en todas las zonas", async () => {
    conZonas(...ZONAS);
    medir("n", HOY, 12);
    medir(null, HOY, 8);
    const { usuario } = abrir("dueno", "/lluvias?periodo=30");
    await waitFor(async () => expect((await renglones()).map((x) => x!.match(/12(\d+ mm)$/)![1])).toEqual(["8 mm", "20 mm", "8 mm"]));
    const dia = await abrirDiaDeLluvia(usuario, "jue 3/12");
    await usuario.click(dia.getByRole("button", { name: /Anular 8 mm de lluvia general/ }));
    await usuario.click(within(screen.getByRole("dialog", { name: /^¿Anular 8 mm/ })).getByRole("button", { name: "Anular" }));
    await waitFor(async () => expect(await renglones()).toEqual(["CentroFalta 1 mediciónSin datos", "NorteÚltima lluvia · jue 3/1212 mm", "SurFalta 1 mediciónSin datos"]));
  });

  it("busca más atrás del año con un solo pedido para todas; distingue solo ceros de ninguna medición", async () => {
    conZonas(...ZONAS);
    medir("n", "2025-11-02", 20);
    medir("c", HOY, 0);
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => { if (request.url.includes("desde=0001")) pedidos.push(request.url); });
    abrir("dueno", "/lluvias");
    await waitFor(async () => expect(await renglones()).toEqual(["CentroSin lluvia registrada", "Nortedom 2/11/2025 · Hace 396 días20 mm", "SurSin datos"]));
    expect(pedidos).toHaveLength(1);
  });

  it("si no se puede buscar más atrás, dice hasta dónde se miró", async () => {
    conZonas(...ZONAS);
    servidor.use(http.get("*/api/lluvias", ({ request }) => (request.url.includes("desde=0001") ? HttpResponse.json({ error: "validacion", mensaje: "No" }, { status: 422 }) : undefined)));
    abrir("dueno", "/lluvias");
    expect(await screen.findAllByText("Sin lluvia en el último año")).toHaveLength(3);
  });

  it("sin zonas, un solo renglón con el total del campo, que no lleva a ningún lado, y el acceso para agregarlas", async () => {
    const { usuario } = abrir("dueno", "/lluvias?periodo=30");
    expect(await renglones()).toEqual(["Todo el campoÚltima lluvia · mié 2/1277,5 mm"]);
    expect((await resumen()).queryByRole("link")).not.toBeInTheDocument();
    await abrirCarga(usuario);
    expect(screen.getByRole("link", { name: /Agregá las zonas/ })).toHaveAttribute("href", "/puntos-lluvia");
  });

  it("si fallan las lluvias, avisa y deja reintentar", async () => {
    conZonas(...ZONAS);
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json({ error: "validacion", mensaje: "No se pudo" }, { status: 422 })));
    abrir("dueno", "/lluvias");
    const zonas = within(await screen.findByRole("region", { name: "Lluvia por zona" }));
    expect(await zonas.findByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });
});

describe("el detalle de una zona", () => {
  beforeEach(() => {
    maqueta();
    const { lotes, campos } = estadoSimulada();
    campos.find((c) => c.id === "ca-1")!.zonas = ["s"];
    Object.assign(lotes.find((l) => l.id === "lo-1")!, { zonas: ["s", "n"] });
  });

  it("la última lluvia va aparte del historial, y el acumulado de cada lote es desde su siembra y solo de esta zona", async () => {
    // El ciclo empezó antes, con la preparación: cuenta la siembra.
    siembra("lo-1", "2026-12-10", "120.00");
    abrir("dueno", "/lluvias/zona/s");
    expect(await screen.findByRole("region", { name: "Última lluvia registrada" })).toHaveTextContent("Domingo 13 de diciembre9 mmHace 17 días");
    const lotes = within(screen.getByRole("region", { name: "Desde la siembra de cada lote" }));
    const [uno, dos] = (await lotes.findAllByRole("listitem")).map((x) => x.textContent);
    expect(uno).toMatch(/^Lote 1.*Siembra del jue 10\/12Parcial\. Falta 1 medición.*zona Norte, que acá no se cuenta9 mm$/);
    expect(dos).toMatch(/^Lote 2.*En preparación, sin siembra—$/);
    const mediciones = screen.getByRole("region", { name: "Mediciones" });
    expect([...mediciones.querySelectorAll("dd")].map((d) => d.textContent)).toEqual(["0 mm", "Sin medición", "9 mm", "5 mm", "0 mm", "4 mm"]);
  });

  it("con 30 días muestra el acumulado parcial; sin la labor de siembra lo dice", async () => {
    abrir("encargado", { pathname: "/lluvias/zona/s", search: "?periodo=30" });
    expect(await screen.findByRole("region", { name: "Acumulado registrado" })).toHaveTextContent("18 mmDel mar 1/12 al mié 30/12 · 3 días con lluviaÚltima lluvia · dom 13/12Parcial. Falta 1 medición");
    expect(await screen.findByText(/Falta la fecha de siembra/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Lluvias" })).toHaveAttribute("href", "/lluvias?periodo=30");
  });

  it("una zona que no existe lo dice", async () => {
    abrir("dueno", "/lluvias/zona/nada");
    expect(await screen.findByText(/Esa zona no existe/)).toBeInTheDocument();
  });

  it("al volver con Atrás o con la flecha quedan el período, la posición y el foco, y de ahí se vuelve a Inicio", async () => {
    const { usuario } = abrirEnNavegador("dueno", "/inicio");
    await usuario.click(await screen.findByRole("link", { name: /^Lluvias/ }));
    expect(navegador()).toBe("/lluvias?periodo=30");
    await usuario.click(await periodo("90 días"));
    const sur = async () => (await resumen()).getByRole("link", { name: /^Sur/ });
    const enlace = await sur();
    document.documentElement.scrollTop = 120;
    await usuario.click(enlace);
    expect(navegador()).toBe("/lluvias/zona/s?periodo=90");
    await screen.findByRole("region", { name: "Acumulado registrado" });
    expect(document.documentElement.scrollTop).toBe(0);
    await act(async () => { window.history.back(); await new Promise((r) => setTimeout(r, 100)); });
    expect(navegador()).toBe("/lluvias?periodo=90");
    expect(await sur()).toHaveFocus();
    expect(document.documentElement.scrollTop).toBe(120);
    await usuario.click(await sur());
    await usuario.click(await screen.findByRole("link", { name: "Lluvias" }));
    expect(navegador()).toBe("/lluvias?periodo=90");
    await waitFor(async () => expect(await sur()).toHaveFocus());
    await usuario.click(screen.getAllByRole("link", { name: "Inicio" }).find((e) => e.className === "pantalla__volver")!);
    expect(navegador()).toBe("/inicio");
  });
});

describe("la tarjeta de Inicio", () => {
  const tarjeta = async () => screen.findByRole("link", { name: /^Lluvias/ });

  it("con varias zonas, lo de cada una en 30 días, con las parciales marcadas", async () => {
    maqueta();
    abrir("dueno", "/inicio");
    const t = await tarjeta();
    await waitFor(() => expect(within(t).getAllByRole("listitem").map((x) => x.textContent)).toEqual([
      "CentroÚltima lluvia · mié 30/1259 mm", "NorteÚltima lluvia · mié 30/12107 mm", "SurÚltima lluvia · dom 13/1218 mmParcial"]));
    expect(t).toHaveAttribute("href", "/lluvias?periodo=30");
    expect(t).not.toHaveTextContent("más");
    // En el celular los gastos van arriba; en la compu siguen lado a lado, con la lluvia primero.
    expect(screen.getByRole("link", { name: /^Gastos/ }).compareDocumentPosition(t)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("muestra hasta tres y cuántas más hay", async () => {
    conZonas(...ZONAS, { id: "o", nombre: "Oeste" }, { id: "e", nombre: "Este, al lado de la casa vieja de los Rodríguez" });
    medir("n", sumarDias(HOY, -1), 5);
    abrir("dueno", "/inicio");
    const t = await tarjeta();
    await waitFor(() => expect(within(t).getAllByRole("listitem")).toHaveLength(3));
    expect(t).toHaveTextContent("Y 2 zonas más");
  });

  it("con una sola zona queda la compacta, con lo de esa zona", async () => {
    conZonas(ZONAS[1]);
    medir("n", "2026-12-01", 30);
    medir("n", "2026-10-01", 30);
    abrir("dueno", "/inicio");
    const t = await tarjeta();
    await waitFor(() => expect(t).toHaveTextContent("Últimos 30 días en Norte"));
    expect(t).toHaveTextContent("30 mm");
    expect(within(t).getAllByRole("listitem")).toHaveLength(1);
  });
});
