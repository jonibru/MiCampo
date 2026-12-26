// Filtros del Historial (RF-38, HU-19; decisiones del 18/12/2026): por tipo, lote, persona, fechas y anuladas, en la
// dirección, con permisos por rol (RB-18); y las anuladas con quién, cuándo y por qué.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { LluviaSim } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

// Estado inicial (hoy jueves 3/12/2026): pulverización ayer en Lote 1 (Juan, bot), disco hace 2 días en Lote 1 (Pedro,
// panel, costo incompleto); lluvias hace 1 (Juan), 6 (Pedro) y 20 días (Juan).

type Usuario = ReturnType<typeof abrir>["usuario"];
const cargas = () => screen.findByRole("region", { name: "Cargas" });
const nombres = async () => within(await cargas()).getAllByRole("button").filter((b) => b.classList.contains("carga__boton")).map((b) => b.getAttribute("aria-label"));
const dialogo = () => within(screen.getByRole("dialog", { name: "Filtrar" }));

async function filtrar(usuario: Usuario, elegir: () => Promise<void>) {
  await usuario.click(await screen.findByRole("button", { name: /^Filtrar/ }));
  await elegir();
  await usuario.click(dialogo().getByRole("button", { name: "Ver cargas" }));
}

/** Los pedidos al historial, con sus parámetros. */
function pedidos() {
  const lista: URLSearchParams[] = [];
  servidor.events.on("request:start", ({ request }) => {
    const url = new URL(request.url);
    if (url.pathname.endsWith("/api/historial")) lista.push(url.searchParams);
  });
  return lista;
}

function anularLabor(id: string, motivo: string | null = "Era otro lote") {
  Object.assign(estadoSimulada().labores.find((l) => l.id === id)!, {
    anulada_en: "2026-12-03T09:30:00-03:00", anulada_por: "u-encargado", motivo_anulacion: motivo,
  });
}

function gasoil() {
  estadoSimulada().combustible.push({
    id: "g1", tipo: "compra", proveedor: null, fecha: "2026-12-03", litros: "100.00", moneda: "ARS", precio_litro: "2000.0000", importe_total: "200000.00", tipo_cambio: "1000.0000",
    total_usd: "200.00", precio_litro_usd: "2.0000", origen: "bot", creado_por: "u-dueno", creado_en: "2026-12-03T10:00:00-03:00",
    anulada_en: null, anulada_por: null, motivo_anulacion: null,
  });
}

describe("elegir filtros", () => {
  it("por tipo: solo esas cargas, todas a la vista, con la cantidad y la pastilla para sacarlo", async () => {
    const { usuario } = abrir("dueno", "/historial");
    await filtrar(usuario, () => usuario.click(dialogo().getByRole("button", { name: "Lluvia" })));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(async () => expect(await nombres()).toEqual(["Lluvia de 25 mm", "Lluvia de 12,5 mm", "Lluvia de 40 mm"]));
    expect(screen.getByText("3 cargas")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Filtrar (1)" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Sacar el filtro Lluvia" }));
    expect(await screen.findByRole("button", { name: /^Pulverización/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Filtrar" })).toHaveFocus();
  });

  it("se combinan: tipo, persona y lote", async () => {
    const vistos = pedidos();
    const { usuario } = abrir("dueno", "/historial");
    await filtrar(usuario, async () => {
      await usuario.click(dialogo().getByRole("button", { name: "Labor" }));
      await usuario.selectOptions(dialogo().getByLabelText("Lote"), "lo-1");
      await usuario.selectOptions(await dialogo().findByRole("option", { name: "Pedro Gómez" }).then(() => dialogo().getByLabelText("Quién cargó")), "u-encargado");
    });
    await waitFor(async () => expect(await nombres()).toEqual(["Disco desencontrado en Lote 1, 60 ha"]));
    expect(Object.fromEntries(vistos.at(-1)!)).toEqual({ tipo: "labor", lote: "lo-1", persona: "u-encargado", desde: "2026-06-03", hasta: "2026-12-03", limite: "15" });
    const pastillas = within(screen.getByRole("list", { name: "Filtros elegidos" })).getAllByRole("button").map((b) => b.textContent);
    expect(pastillas).toEqual(["Labor", "La Loma · Lote 1", "Pedro Gómez"]);
  });

  it("este año y fechas a elección; el encabezado dice el período", async () => {
    const vistos = pedidos();
    const { usuario } = abrir("dueno", "/historial");
    await filtrar(usuario, () => usuario.click(dialogo().getByRole("button", { name: "Este año" })));
    await waitFor(() => expect(vistos.at(-1)!.get("desde")).toBe("2026-01-01"));
    expect(screen.getByText("Lo cargado: este año")).toBeInTheDocument();
    await filtrar(usuario, async () => {
      await usuario.click(dialogo().getByRole("button", { name: "Elegir" }));
      const desde = dialogo().getByLabelText("Desde");
      await usuario.clear(desde);
      await usuario.type(desde, "2026-11-20");
      await usuario.type(dialogo().getByLabelText("Hasta (vacío: hoy)"), "2026-12-01");
    });
    await waitFor(() => expect([vistos.at(-1)!.get("desde"), vistos.at(-1)!.get("hasta")]).toEqual(["2026-11-20", "2026-12-01"]));
    await waitFor(async () => expect(await nombres()).toEqual(["Disco desencontrado en Lote 1, 60 ha", "Lluvia de 12,5 mm"]));
  });

  it("fechas al revés o sin desde: lo dice y no cierra", async () => {
    const { usuario } = abrir("dueno", "/historial");
    await filtrar(usuario, () => usuario.click(dialogo().getByRole("button", { name: "Elegir" })));
    expect(dialogo().getByRole("alert")).toHaveTextContent("Elegí desde qué día.");
    await usuario.type(dialogo().getByLabelText("Desde"), "2026-12-02");
    await usuario.type(dialogo().getByLabelText("Hasta (vacío: hoy)"), "2026-12-01");
    await usuario.click(dialogo().getByRole("button", { name: "Ver cargas" }));
    expect(dialogo().getByRole("alert")).toHaveTextContent("Tiene que ser antes de la fecha hasta.");
  });

  it("Limpiar saca todo y vuelven todas las cargas", async () => {
    const { usuario } = abrir("dueno", "/historial?tipo=lluvia&persona=u-dueno");
    await waitFor(async () => expect(await nombres()).toHaveLength(2));
    await usuario.click(screen.getByRole("button", { name: "Limpiar" }));
    await waitFor(async () => expect(await nombres()).toHaveLength(5));
    expect(screen.queryByRole("list", { name: "Filtros elegidos" })).not.toBeInTheDocument();
  });

  it("cerrar el diálogo sin tocar Ver cargas no cambia nada", async () => {
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: "Filtrar" }));
    await usuario.click(dialogo().getByRole("button", { name: "Gasoil" }));
    await usuario.keyboard("{Escape}");
    expect(await screen.findByRole("button", { name: "Filtrar" })).toHaveFocus();
    expect(screen.queryByRole("list", { name: "Filtros elegidos" })).not.toBeInTheDocument();
  });
});

describe("los filtros se mantienen", () => {
  it("al entrar a una labor y volver", async () => {
    const { usuario } = abrir("dueno", "/historial?tipo=labor&persona=u-encargado");
    await usuario.click(await screen.findByRole("button", { name: /^Disco/ }));
    await usuario.click(screen.getByRole("link", { name: "Ver la labor" }));
    await screen.findByRole("button", { name: "Anular labor" });
    await usuario.click(within(screen.getByRole("banner")).getByRole("link", { name: "Historial" }));
    expect(await screen.findByRole("button", { name: "Sacar el filtro Pedro Gómez" })).toBeInTheDocument();
    expect(await nombres()).toEqual(["Disco desencontrado en Lote 1, 60 ha"]);
  });

  it("lo que no vale en la dirección se ignora", async () => {
    abrir("dueno", "/historial?tipo=cosecha&desde=2026-02-30&anuladas=x&ver=nada");
    expect(await screen.findByRole("button", { name: "Filtrar" })).toBeInTheDocument();
    await cargas();
    expect(screen.queryByRole("list", { name: "Filtros elegidos" })).not.toBeInTheDocument();
  });
});

describe("sin resultados", () => {
  it("lo dice y deja limpiar", async () => {
    const { usuario } = abrir("dueno", "/historial?tipo=compra");
    expect(await screen.findByText("No hay cargas con esos filtros.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Limpiar los filtros" }));
    expect(await cargas()).toBeInTheDocument();
  });

  it("gasoil o compras de un lote: explica que son del establecimiento y ofrece sacar solo el lote", async () => {
    gasoil();
    const { usuario } = abrir("dueno", "/historial?tipo=gasoil&lote=lo-1");
    expect(await screen.findByText("El gasoil es de todo el establecimiento, no de un lote.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Sacar el lote" }));
    await waitFor(async () => expect(await nombres()).toEqual(["Compra de gasoil, 100\u00a0litros"]));
  });

  it("costo incompleto sin ninguna pendiente", async () => {
    estadoSimulada().labores.forEach((l) => (l.costos.costo_incompleto = false));
    abrir("dueno", "/historial?ver=costo-incompleto");
    expect(await screen.findByText("No hay labores con costo incompleto.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ver todos" })).toBeInTheDocument();
  });
});

it("con un lote entran las lluvias, aclaradas; el gasoil no (RF-35)", async () => {
  gasoil();
  abrir("dueno", "/historial?lote=lo-1");
  const lista = await nombres();
  expect(lista).toHaveLength(5);
  expect(lista.some((n) => /gasoil/i.test(n!))).toBe(false);
  expect(screen.getByRole("button", { name: "Lluvia de 25 mm" })).toHaveTextContent("De todo el establecimiento");
});

describe("anuladas (RF-38, RN-09)", () => {
  it("no se ven salvo que se pidan; solo anuladas muestra quién, cuándo y por qué", async () => {
    anularLabor("la-1");
    const { usuario } = abrir("dueno", "/historial");
    await cargas();
    expect(screen.queryByRole("button", { name: /^Pulverización/ })).not.toBeInTheDocument();
    await filtrar(usuario, () => usuario.click(dialogo().getByRole("button", { name: "Solo anuladas" })));
    await usuario.click(await screen.findByRole("button", { name: "Pulverización con mosquito en Lote 1, 120 ha, anulada" }));
    const [item] = within(await cargas()).getAllByRole("listitem");
    expect(item).toHaveTextContent("Anulada");
    const fila = (n: string) => within(item).getByRole("rowheader", { name: n }).closest("tr");
    expect(fila("Cargó")).toHaveTextContent("Juan Pérez · por WhatsApp");
    expect(fila("Anuló")).toHaveTextContent("Pedro Gómez · en el panel");
    expect(fila("Se anuló")).toHaveTextContent("Hoy, 09:30");
    expect(fila("Motivo")).toHaveTextContent("Era otro lote");
  });

  it("incluirlas las mezcla con las vigentes; una lluvia anulada no se vuelve a anular", async () => {
    Object.assign(estadoSimulada().lluvias[0], { anulada_en: "2026-12-03T09:30:00-03:00", anulada_por: "u-dueno" });
    const { usuario } = abrir("dueno", "/historial?anuladas=con");
    await waitFor(async () => expect(await nombres()).toHaveLength(5));
    await usuario.click(screen.getByRole("button", { name: "Lluvia de 25 mm, anulada" }));
    expect(screen.getByRole("rowheader", { name: "Motivo" }).closest("tr")).toHaveTextContent("Sin motivo");
    expect(screen.queryByRole("button", { name: "Anular esta lluvia" })).not.toBeInTheDocument();
  });

  it("el detalle de una labor anulada: el dueño la ve con sus datos; el encargado, no", async () => {
    anularLabor("la-1");
    const v = abrir("dueno", "/labores/la-1");
    expect(await screen.findByText(/^Anulada\. El stock/)).toHaveTextContent("Pedro Gómez, hoy, 09:30");
    expect(screen.getByText("Era otro lote")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anular labor" })).not.toBeInTheDocument();
    v.unmount();
    abrir("encargado", "/labores/la-1");
    expect(await screen.findByText("No encontramos esa labor. Puede estar anulada.")).toBeInTheDocument();
  });

  it("si se anula una labor desde su detalle, al volver ya no está", async () => {
    const { usuario } = abrir("dueno", "/historial?tipo=labor");
    await usuario.click(await screen.findByRole("button", { name: /^Disco/ }));
    await usuario.click(screen.getByRole("link", { name: "Ver la labor" }));
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText(/^Anulada\./);
    await usuario.click(within(screen.getByRole("banner")).getByRole("link", { name: "Historial" }));
    await waitFor(async () => expect(await nombres()).toEqual(["Pulverización con mosquito en Lote 1, 120 ha"]));
  });
});

describe("el encargado (RB-18)", () => {
  it("no tiene los filtros por persona ni anuladas, y no pide las personas", async () => {
    let personas = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.url.endsWith("/personas")) personas++; });
    const { usuario } = abrir("encargado", "/historial");
    await usuario.click(await screen.findByRole("button", { name: "Filtrar" }));
    expect(dialogo().getByLabelText("Lote")).toBeInTheDocument();
    expect(dialogo().queryByLabelText("Quién cargó")).not.toBeInTheDocument();
    expect(dialogo().queryByRole("button", { name: "Solo anuladas" })).not.toBeInTheDocument();
    expect(personas).toBe(0);
  });

  it("si llegan en la dirección se ignoran: ve lo mismo de siempre", async () => {
    const vistos = pedidos();
    abrir("encargado", "/historial?persona=u-dueno&anuladas=solo&ver=costo-incompleto");
    await cargas();
    expect([...vistos[0].keys()].sort()).toEqual(["desde", "hasta", "limite"]);
    expect(screen.queryByRole("list", { name: "Filtros elegidos" })).not.toBeInTheDocument();
  });

  it("la API simulada rechaza lo mismo que el backend", async () => {
    for (const q of ["?persona=u-dueno", "?anuladas=con", "?ver=costo-incompleto", "/personas"]) {
      const r = await fetch(`http://localhost/api/historial${q}`, { headers: { Authorization: "Bearer sim-encargado" } });
      expect(r.status, q).toBe(403);
    }
  });
});

describe("de a páginas", () => {
  const muchas = (n: number) => {
    const e = estadoSimulada();
    const base: LluviaSim = e.lluvias[0];
    e.lluvias = Array.from({ length: n }, (_, i) => ({ ...base, id: `ll-${String(i).padStart(3, "0")}`, decimos: 10 * (i + 1), fecha: "2026-12-02" }));
  };

  it("Mostrar más trae las que siguen, sin repetir ni saltear", async () => {
    muchas(35);
    const { usuario } = abrir("dueno", "/historial?tipo=lluvia");
    expect(await screen.findByText("35 cargas")).toBeInTheDocument();
    expect(await nombres()).toHaveLength(15);
    await usuario.click(screen.getByRole("button", { name: "Mostrar más (quedan 20)" }));
    await usuario.click(await screen.findByRole("button", { name: "Mostrar más (quedan 5)" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: /^Mostrar más/ })).not.toBeInTheDocument());
    const todas = await nombres();
    expect(todas).toHaveLength(35);
    expect(new Set(todas).size).toBe(35);
  });

  it("si falla la página siguiente se queda lo que ya se ve y se puede reintentar", async () => {
    muchas(16);
    const { usuario } = abrir("dueno", "/historial?tipo=lluvia");
    const mas = await screen.findByRole("button", { name: "Mostrar más (queda 1)" });
    let falla = true;
    servidor.use(http.get("*/api/historial", () => (falla ? HttpResponse.error() : undefined)));
    await usuario.click(mas);
    expect(await screen.findByText(/^No se pudieron traer las que siguen/, undefined, { timeout: 8000 })).toBeInTheDocument();
    expect(await nombres()).toHaveLength(15);
    falla = false;
    await usuario.click(screen.getByRole("button", { name: "Mostrar más (queda 1)" }));
    await waitFor(async () => expect(await nombres()).toHaveLength(16));
  }, 15_000);
});
