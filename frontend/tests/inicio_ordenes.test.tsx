// Las órdenes pendientes en Inicio (pedido del 24/12/2026): se marcan como hechas con un toque y se puede deshacer
// (RF-43, RF-13, RNF-01, RB-02).
import { screen, waitFor, within } from "@testing-library/react";
import { getResponse, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada, handlers } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { orden } from "./datos";
import { HOY, servidor } from "./preparar";

/** La tarjeta de las órdenes, cuando ya llegaron. */
async function seccion() {
  await screen.findByRole("heading", { level: 2, name: /órdenes hechas|(orden|órdenes) pendientes?$/i });
  return screen.getByRole("region", { name: "Órdenes pendientes" });
}
const labores = () => estadoSimulada().labores.filter((l) => !l.anulada_en);

/** Las claves contra duplicados con que se pidió marcar una orden. */
function marcadas() {
  const claves: (string | null)[] = [];
  servidor.events.on("request:start", ({ request }) => { if (new URL(request.url).pathname.endsWith("/hecha")) claves.push(request.headers.get("Idempotency-Key")); });
  return claves;
}

describe("marcar una orden desde Inicio", () => {
  it("con un toque carga la labor de hoy con lo que dice la orden, y lo confirma en el lugar", async () => {
    orden();
    const { usuario } = abrir("dueno", "/inicio");
    const s = within(await seccion());
    expect(s.getByRole("link", { name: /Lote 2 · 80\sha/ })).toHaveAttribute("href", "/ordenes/or-1");
    await usuario.click(s.getByRole("button", { name: "Marcar como hecha la orden 001, Lote 2" }));
    expect(await s.findByText("Se cargó la labor de hoy y se descontaron los productos.")).toBeInTheDocument();
    expect(s.getByText("Orden 001 · Hecha")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(labores()).toHaveLength(3);
    expect(labores().at(-1)).toMatchObject({ fecha: HOY, lote_id: "lo-2", tipo: "pulverizacion_mosquito", ha: "80.00", creado_por: "u-dueno" });
  });

  it("cada orden lleva el dibujo del mosquito, también cuando hay varias", async () => {
    orden();
    orden({ id: "or-2", numero: 2, lote_id: "lo-1", ha: "120" });
    abrir("dueno", "/inicio");
    for (const renglon of within(await seccion()).getAllByRole("listitem")) expect(renglon.querySelector(".dibujo")).toBeInTheDocument();
  });

  it("lo demás de Inicio se pone al día: el gasto y los últimos trabajos", async () => {
    orden();
    const { usuario } = abrir("dueno", "/inicio");
    expect(await screen.findByText("US$ 2.700")).toBeInTheDocument();
    await usuario.click(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    // 80 ha a US$ 12 de servicio, y 200 l de glifosato a US$ 4,20.
    expect(await screen.findByText("US$ 4.500")).toBeInTheDocument();
    const trabajos = screen.getByRole("region", { name: "Últimos trabajos" });
    await waitFor(() => expect(within(trabajos).getAllByRole("listitem")[0]).toHaveTextContent(/^Pulverización con mosquitoHoy · Lote 2$/));
  });

  it("Deshacer anula esa labor, deja el motivo y la orden vuelve a quedar pendiente", async () => {
    orden();
    const { usuario } = abrir("encargado", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    await usuario.click(await screen.findByRole("button", { name: /^Deshacer la orden 001/ }));
    expect(await screen.findByRole("button", { name: /^Marcar como hecha/ })).toBeEnabled();
    expect(screen.queryByText(/Se cargó la labor/)).not.toBeInTheDocument();
    expect(labores()).toHaveLength(2);
    expect(estadoSimulada().labores.at(-1)).toMatchObject({ anulada_por: "u-encargado", motivo_anulacion: "Se deshizo desde Inicio" });
    // Y se puede volver a marcar: es otra labor, con otra clave.
    await usuario.click(screen.getByRole("button", { name: /^Marcar como hecha/ }));
    await screen.findByText(/Se cargó la labor/);
    expect(labores()).toHaveLength(3);
  });

  it("abrir Inicio y marcar varias seguidas no se acerca al límite de 60 pedidos por minuto", async () => {
    for (let n = 1; n <= 4; n++) orden({ id: `or-${n}`, numero: n });
    let pedidos = 0;
    servidor.events.on("request:start", () => { pedidos++; });
    const { usuario } = abrir("dueno", "/inicio");
    await screen.findByText("US$ 2.700");
    for (let n = 1; n <= 4; n++) {
      await usuario.click((await screen.findAllByRole("button", { name: /^Marcar como hecha/ }))[0]);
      await waitFor(() => expect(screen.getAllByText(/Se cargó la labor/)).toHaveLength(n));
    }
    // Ocho para abrir y seis por cada una.
    expect(pedidos).toBeLessThanOrEqual(36);
  });

  it("un doble toque la carga una sola vez", async () => {
    orden();
    const claves = marcadas();
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.dblClick(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    await screen.findByText(/Se cargó la labor/);
    expect(claves).toHaveLength(1);
    expect(labores()).toHaveLength(3);
  });

  it("si se corta después de guardar, dice que no sabe y tocar de nuevo no la carga dos veces (RNF-01)", async () => {
    orden();
    const claves = marcadas();
    servidor.use(http.post("*/api/ordenes/:id/hecha", async ({ request }) => {
      await getResponse(handlers, request.clone());
      return HttpResponse.error();
    }, { once: true }));
    // La lista tampoco llega: la pantalla no se entera sola de que quedó hecha.
    let sinSenal = false;
    servidor.use(http.get("*/api/ordenes", () => (sinSenal ? HttpResponse.error() : undefined)));
    const { usuario } = abrir("dueno", "/inicio");
    const boton = await screen.findByRole("button", { name: /^Marcar como hecha/ });
    sinSenal = true;
    await usuario.click(boton);
    expect(await screen.findByText("Se cortó la conexión y no sabemos si se cargó. Tocá de nuevo: no se carga dos veces.")).toBeInTheDocument();
    sinSenal = false;
    await usuario.click(screen.getByRole("button", { name: /^Marcar como hecha/ }));
    await screen.findByText(/Se cargó la labor/);
    expect(claves[0]).toBeTruthy();
    expect(claves[1]).toBe(claves[0]);
    expect(labores()).toHaveLength(3);
  });

  it("si deja un stock en negativo, avisa y la carga igual (RN-32)", async () => {
    orden({ insumos: [{ producto_id: "pr-1", dosis_ha: "10" }] });
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    await screen.findByText(/Se cargó la labor/);
    expect(within(await seccion()).getByText("Ojo: el stock de Glifosato 66% queda en -600 l.")).toBeInTheDocument();
  });

  it("un rechazo del backend se dice en su renglón y no la da por hecha", async () => {
    orden();
    servidor.use(http.post("*/api/ordenes/:id/hecha", () => HttpResponse.json({ error: "validacion", mensaje: "El lote está cerrado." }, { status: 422 }), { once: true }));
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    expect(await screen.findByText("El lote está cerrado.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Marcar como hecha/ })).toBeEnabled();
    expect(labores()).toHaveLength(2);
  });
});

it("Inicio va en el orden pedido el 26/12/2026: lo que hay que hacer y después el campo; las cuentas, el gasoil y las silobolsas están en Más", async () => {
  orden();
  abrir("dueno", "/inicio");
  const revisar = await screen.findByRole("button", { name: /^Para revisar/ });
  await seccion();
  const enPantalla = [
    ...["Órdenes pendientes", "Stock de insumos"].map((name) => screen.getByRole("region", { name })), revisar,
    ...["Estado productivo", "Últimos trabajos"].map((name) => screen.getByRole("region", { name })),
    ...[/^Lluvias/, /^Gastos/].map((name) => screen.getByRole("link", { name })),
  ];
  expect(screen.queryByText(/gasoil|silobolsa|planificación/i)).not.toBeInTheDocument();
  enPantalla.slice(1).forEach((x, n) => expect(enPantalla[n].compareDocumentPosition(x) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy());
});

describe("el stock en Inicio (26/12/2026)", () => {
  const stock = () => screen.findByRole("region", { name: "Stock de insumos" });

  it("sin nada en negativo lo dice en un renglón y lleva a Stock", async () => {
    abrir("encargado", "/inicio");
    const s = within(await stock());
    expect(await s.findByText("Nada en negativo.")).toBeInTheDocument();
    expect(s.getByRole("link", { name: "Ver todo" })).toHaveAttribute("href", "/productos");
  });

  it("muestra los tres que más faltan y el enlace al resto; no se repiten en Para revisar", async () => {
    const { productos } = estadoSimulada();
    const base = productos.find((p) => p.id === "pr-1")!;
    [-10, -40, -30, -20].forEach((n) => productos.push({ ...base, id: `n${n}`, catalogo_id: null, nombre: `Producto ${-n}`, stock: `${n}.000` }));
    abrir("dueno", "/inicio");
    const s = within(await stock());
    const lista = within(await s.findByRole("list", { name: "Productos en negativo" }));
    expect(lista.getAllByRole("link").map((l) => l.textContent)).toEqual(["Producto 40En negativo-40 l", "Producto 30En negativo-30 l", "Producto 20En negativo-20 l"]);
    expect(s.getByRole("link", { name: "Ver los 4 en negativo" })).toHaveAttribute("href", "/productos?ver=negativos");
    expect(await screen.findByRole("button", { name: "Para revisar (2)" })).toBeInTheDocument();
  });
});

describe("varias, ninguna y quién las ve", () => {
  it("sin órdenes pendientes queda un renglón, y Nueva orden abre la pantalla para armarla y vuelve a Inicio", async () => {
    orden({ labor_id: "la-1" });
    const { usuario } = abrir("encargado", "/inicio");
    const s = within(await seccion());
    expect(s.getByRole("heading", { name: "Sin órdenes pendientes" })).toBeInTheDocument();
    expect(s.queryByRole("listitem")).not.toBeInTheDocument();
    await usuario.click(s.getByRole("link", { name: "Nueva orden" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Orden para el plaguero" })).toBeInTheDocument();
    expect(document.querySelector(".pantalla__volver")).toHaveTextContent("Inicio");
  });

  it("si las órdenes no llegan lo dice: no afirma que no hay pendientes", async () => {
    servidor.use(http.get("*/api/ordenes", () => HttpResponse.json({ error: "sin_permiso", mensaje: "No pudimos cargar las órdenes." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/inicio");
    const s = within(await screen.findByRole("region", { name: "Órdenes pendientes" }));
    expect(await s.findByText(/No pudimos cargar las órdenes\./)).toBeInTheDocument();
    expect(s.queryByText("Sin órdenes pendientes")).not.toBeInTheDocument();
    await usuario.click(s.getByRole("button", { name: "Reintentar" }));
    expect(await s.findByRole("heading", { name: "Sin órdenes pendientes" })).toBeInTheDocument();
  });

  it("con varias dice cuántas faltan; la que se marca queda en su lugar y las otras siguen", async () => {
    orden();
    orden({ id: "or-2", numero: 2, lote_id: "lo-1", ha: "120" });
    const { usuario } = abrir("dueno", "/inicio");
    const s = within(await seccion());
    const numeros = () => s.getAllByRole("listitem").map((x) => x.querySelector(".orden__numero")!.textContent);
    expect(s.getByRole("heading", { name: "2 órdenes pendientes" })).toBeInTheDocument();
    expect(numeros()).toEqual(["Orden 002 · Pendiente", "Orden 001 · Pendiente"]);
    // Se marca la de arriba: si se fuera al final, otro toque en el mismo lugar marcaría la 001.
    await usuario.click(s.getByRole("button", { name: "Marcar como hecha la orden 002, Lote 1" }));
    expect(await s.findByRole("heading", { name: "1 orden pendiente" })).toBeInTheDocument();
    await waitFor(() => expect(numeros()).toEqual(["Orden 002 · Hecha", "Orden 001 · Pendiente"]));
    await usuario.click(s.getByRole("button", { name: /^Deshacer la orden 002/ }));
    await waitFor(() => expect(numeros()).toEqual(["Orden 002 · Pendiente", "Orden 001 · Pendiente"]));
  });

  it("muestra tres y el resto queda en Órdenes; al marcar una aparece la que sigue", async () => {
    for (let n = 1; n <= 4; n++) orden({ id: `or-${n}`, numero: n });
    const { usuario } = abrir("dueno", "/inicio");
    const s = within(await seccion());
    expect(s.getAllByRole("listitem")).toHaveLength(3);
    expect(s.getByRole("link", { name: "Ver las 4" })).toHaveAttribute("href", "/ordenes");
    await usuario.click(s.getAllByRole("button", { name: /^Marcar como hecha/ })[0]);
    await s.findByText(/Se cargó la labor/);
    await waitFor(() => expect(s.getAllByRole("listitem")).toHaveLength(4));
    expect(s.queryByRole("link", { name: /^Ver las/ })).not.toBeInTheDocument();
  });

  it("el encargado también las marca, sin ver un importe (RB-18)", async () => {
    orden();
    const { usuario } = abrir("encargado", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: /^Marcar como hecha/ }));
    await screen.findByText(/Se cargó la labor/);
    expect(labores().at(-1)!.creado_por).toBe("u-encargado");
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });
});
