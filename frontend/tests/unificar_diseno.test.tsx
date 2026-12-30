// Simplificar y unificar el panel (pedido del 29/12/2026): importes con una sola regla, el detalle de las labores de un tipo, "En preparación"
// en un renglón, el buscador, la búsqueda en Lotes, los datos que faltan en Lotes sembrados y lo que se fija en los estilos.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { enTotal, porHa, valorHa } from "../src/util/numeros";
import { coincide } from "../src/util/texto";
import { abrirCarga, abrir } from "./abrir";
import { enLaCompu, siembra, sojaEnElLote2 } from "./datos";
import { HOY, servidor } from "./preparar";

afterEach(() => vi.unstubAllGlobals());
const css = readFileSync(resolve(__dirname, "../src/estilos.css"), "utf8");

describe("importes", () => {
  it("por ha, siempre con dos decimales y diciendo que es por ha", () => {
    expect([porHa("82.1"), porHa("45"), porHa("22.505"), valorHa("-3")]).toEqual(["US$ 82,10 por ha", "US$ 45,00 por ha", "US$ 22,51 por ha", "US$ -3,00"]);
    expect(porHa("1500", "ARS")).toBe("$ 1.500,00 por ha");
  });
  it("un total, sin centavos; lo que no llega a 1 no se muestra como cero", () => {
    expect([enTotal("18474.30"), enTotal("18474.50"), enTotal("0"), enTotal("0.40")]).toEqual(["US$ 18.474", "US$ 18.475", "US$ 0", "US$ 0,4"]);
  });
});

describe("las labores de un tipo", () => {
  /** Tres siembras en el Lote 1: dos enteras y una de 60 ha, que costó otra cosa. */
  function tresSiembras() {
    siembra("lo-1", "2026-11-10", "120.00");
    siembra("lo-1", "2026-11-24", "60.00", { costos: { precio_servicio_ha_usd: "82.1000", costo_servicio_usd: "4926.00", costo_insumos_usd: "0.00", costo_total_usd: "4926.00", costo_total_ha_usd: "82.10", costo_incompleto: false } });
    siembra("lo-1", "2026-12-01", "120.00");
  }
  const abrirGasto = async (u: ReturnType<typeof abrir>["usuario"]) =>
    u.click(await within(await screen.findByRole("region", { name: "Gasto del lote" })).findByRole("button", { name: /^US\$/ }));

  it("al tocar Siembra aparecen las tres, con su fecha y lo que costó cada una por ha", async () => {
    tresSiembras();
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await abrirGasto(usuario);
    const tipos = within(screen.getByRole("list", { name: "Gasto por tipo de labor" }));
    const siembras = tipos.getByRole("button", { name: /^Siembra/ });
    expect(siembras).toHaveTextContent("3 labores");
    expect(siembras).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("list", { name: "Labores de siembra" })).not.toBeInTheDocument();
    await usuario.click(siembras);
    const renglones = within(screen.getByRole("list", { name: "Labores de siembra" })).getAllByRole("link");
    expect(renglones.map((r) => r.textContent)).toEqual([
      "Mar 10/11120 haUS$ 45,00 por haUS$ 5.400 en total",
      "Mar 24/1160 haUS$ 82,10 por haUS$ 4.926 en total",
      "Mar 1/12120 haUS$ 45,00 por haUS$ 5.400 en total",
    ]);
    expect(screen.getByText(/por ha trabajada/)).toBeInTheDocument();
    await usuario.click(renglones[1]);
    expect(await screen.findByRole("region", { name: "Costo" })).toHaveTextContent("US$ 82,10 por ha");
  });

  it("la que no tiene costo lo dice, no muestra cero", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await abrirGasto(usuario);
    await usuario.click(within(screen.getByRole("list", { name: "Gasto por tipo de labor" })).getByRole("button", { name: /^Disco desencontrado/ }));
    const lista = screen.getByRole("list", { name: "Labores de disco desencontrado" });
    expect(lista).toHaveTextContent("Sin costo todavía");
    expect(lista).not.toHaveTextContent("US$");
  });
});

it("en Gastos, En preparación es un renglón con el total y al tocarlo muestra los lotes", async () => {
  estadoSimulada().lotes.find((l) => l.id === "lo-3")!.ciclo = { ...structuredClone(estadoSimulada().lotes.find((l) => l.id === "lo-2")!.ciclo!), id: "ci-3", ha_limpias: "50.00" };
  siembra("lo-2", HOY, "80.00");
  siembra("lo-3", HOY, "50.00");
  const { usuario } = abrir("dueno", "/gastos");
  const renglon = await screen.findByRole("button", { name: /^En preparación/ });
  expect(renglon).toHaveTextContent("2 lotesUS$ 5.850");
  expect(screen.queryByRole("list", { name: "Lotes en preparación" })).not.toBeInTheDocument();
  await usuario.click(renglon);
  const lotes = within(screen.getByRole("list", { name: "Lotes en preparación" })).getAllByRole("link");
  expect(lotes.map((l) => l.textContent)).toEqual([expect.stringMatching(/^Lote 2La Loma.*US\$ 3\.600/), expect.stringMatching(/^Lote 3El Bajo.*US\$ 2\.250/)]);
});

describe("el buscador", () => {
  const casillero = () => screen.findByRole("searchbox", { name: "Lote, producto o pantalla" });

  it("se abre con la lupa, encuentra sin tildes ni mayúsculas y Enter abre lo primero", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Buscar" }));
    expect(await casillero()).toHaveFocus();
    await usuario.keyboard("loma lote 1");
    expect(await within(await screen.findByRole("region", { name: "Lotes" })).findAllByRole("link")).toHaveLength(1);
    await usuario.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { level: 1, name: "Lote 1" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("también con Ctrl+K; un producto lleva al stock, ya buscado", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await screen.findByRole("button", { name: "Buscar" });
    await usuario.keyboard("{Control>}k{/Control}");
    await usuario.type(await casillero(), "glifosato");
    await usuario.click(await within(await screen.findByRole("region", { name: "Productos" })).findByRole("link", { name: /^Glifosato 66%/ }));
    expect(await screen.findByDisplayValue("Glifosato 66%")).toBeInTheDocument();
  });

  it("lo que no está lo dice", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Buscar" }));
    await usuario.type(await casillero(), "zzz");
    expect(await screen.findByText("No hay nada con ese nombre.")).toBeInTheDocument();
  });

  it("el encargado sin costos no encuentra gastos ni cuentas (RB-18)", async () => {
    const { usuario } = abrir("encargado", "/inicio");
    await usuario.click(await screen.findByRole("button", { name: "Buscar" }));
    for (const palabra of ["gastos", "cuentas"]) {
      await usuario.clear(await casillero());
      await usuario.type(await casillero(), palabra);
      expect(await screen.findByText("No hay nada con ese nombre.")).toBeInTheDocument();
    }
    expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  });

  it("con una carga sin guardar, pregunta antes de salir", async () => {
    const { usuario } = abrir("dueno", "/lluvias");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "12");
    await usuario.click(screen.getByRole("button", { name: "Buscar" }));
    await usuario.type(await casillero(), "historial{Enter}");
    expect(await screen.findByRole("dialog", { name: /Descartar/ })).toBeInTheDocument();
  });

  it("todas las palabras tienen que estar, en cualquier orden", () => {
    expect([coincide("Maíz tardío", "maiz"), coincide("Lote 1 La Loma", "loma 1"), coincide("Lote 1", "lote 2")]).toEqual([true, true, false]);
  });
});

it("en Lotes se busca por nombre o campo cuando hay más de 6", async () => {
  const e = estadoSimulada();
  const { unmount } = abrir("dueno", "/lotes");
  await screen.findByRole("link", { name: /^Lote 1,/ });
  expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
  unmount();
  const base = e.lotes.find((l) => l.id === "lo-3")!;
  for (let n = 4; n <= 8; n++) e.lotes.push({ ...structuredClone(base), id: `lo-${n}`, nombre: `Lote ${n}` });
  const { usuario } = abrir("dueno", "/lotes");
  await usuario.type(await screen.findByRole("searchbox"), "loma");
  await waitFor(() => expect(screen.queryByRole("link", { name: /^Lote 3,/ })).not.toBeInTheDocument());
  expect(screen.getByRole("link", { name: /^Lote 1,/ })).toBeInTheDocument();
});

it("en Lotes sembrados, lo que falta se dice una sola vez arriba, con el botón para cargarlo", async () => {
  sojaEnElLote2();
  abrir("dueno", "/cuanto-me-deja/sembrados");
  const aviso = await screen.findByRole("region", { name: "Lo que falta" });
  expect(aviso).toHaveTextContent("A 2 lotes les faltan datos");
  expect(within(aviso).getByText("Falta el precio de venta y el gasto total por ha de soja.")).toBeInTheDocument();
  expect(within(aviso).getAllByRole("link", { name: "Cargar valores de soja" })).toHaveLength(1);
});

it("en la compu, Más no repite lo que está en la barra", async () => {
  enLaCompu();
  abrir("dueno", "/mas");
  await screen.findByRole("heading", { level: 1, name: "Más" });
  const contenido = within(screen.getByRole("main"));
  expect(await contenido.findByRole("link", { name: /^Gastos/ })).toBeInTheDocument();
  expect(contenido.queryByRole("link", { name: /^(Lluvias|Cuentas de rendimiento)/ })).not.toBeInTheDocument();
});

it("Comparar dibuja para qué lado se va la diferencia, con el importe escrito", async () => {
  sojaEnElLote2();
  abrir("dueno", "/analisis");
  const caja = await screen.findByRole("region", { name: "De dónde sale la diferencia" });
  expect(caja).toHaveTextContent("US$ 45,00 más por ha en Lote 2");
  expect(caja).toHaveTextContent("US$ 22,50 más por ha en Lote 1");
});

it("lo que no se pudo traer avisa igual en todos lados y se reintenta ahí mismo", async () => {
  servidor.use(http.get("*/api/lotes/:id/gasto", () => HttpResponse.json({ error: "x", mensaje: "Sin conexión." }, { status: 403 }), { once: true }));
  const { usuario } = abrir("dueno", "/lotes/lo-1");
  const gasto = await screen.findByRole("region", { name: "Gasto del lote" });
  await usuario.click(await within(gasto).findByRole("button", { name: "Reintentar" }));
  expect(await within(gasto).findByText("US$ 2.700 en total")).toBeInTheDocument();
});

describe("los estilos", () => {
  it("usan solo los cuatro pesos de letra", () => {
    const usados = [...css.replace(/@font-face\s*{[^}]*}/g, "").matchAll(/font-weight:\s*([^;}]+)/g)].map((m) => m[1].trim());
    expect(usados.length).toBeGreaterThan(20);
    expect(usados.filter((p) => !/^(var\(--peso-(texto|medio|fuerte|numero)\)|inherit)$/.test(p))).toEqual([]);
  });
  it("los colores del gasto no son los de ningún cultivo", () => {
    const de = (que: string) => [...css.matchAll(new RegExp(`--${que}-[a-z]+:\\s*(#[0-9a-f]{6})`, "g"))].map((m) => m[1]);
    expect(de("gasto")).toHaveLength(3);
    expect(de("gasto").filter((c) => de("surco").includes(c))).toEqual([]);
  });
});
