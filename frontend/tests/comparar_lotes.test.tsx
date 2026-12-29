// Comparar lotes (pedido del 24/12/2026): los del mismo cultivo y campaña. Los costos, solo para quien los ve (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { siembra, sojaEnElLote2 } from "./datos";
import { servidor } from "./preparar";

const filas = (tabla: HTMLElement) => within(tabla).getAllByRole("row").map((f) => [...f.children].map((c) => c.textContent));

it("con un solo lote de cada cultivo no hay qué comparar, y lo dice", async () => {
  abrir("dueno", "/analisis");
  expect(await screen.findByText("Todavía no hay dos lotes con el mismo cultivo en la misma campaña.")).toBeInTheDocument();
});

it("el gasto por ha de cada uno, de más a menos, y de dónde sale la diferencia", async () => {
  sojaEnElLote2();
  abrir("dueno", "/analisis");
  expect(await screen.findByText("Soja 2026/27 · 2 lotes · 200 ha")).toBeInTheDocument();
  const lista = await screen.findByRole("list", { name: "Gasto por ha de cada lote" });
  expect(within(lista).getAllByRole("link").map((x) => x.textContent)).toEqual([
    expect.stringMatching(/^Lote 2US\$ 45,00 por ha/), expect.stringMatching(/^Lote 1US\$ 22,50 por ha.*costo incompleto/)]);
  expect(screen.getByText("El promedio de Soja 2026/27 es US$ 31,50 por ha.")).toBeInTheDocument();
  const diferencia = screen.getByRole("region", { name: "De dónde sale la diferencia" });
  expect(diferencia).toHaveTextContent("Lote 2 lleva US$ 22,50 más por ha.");
  expect(diferencia).toHaveTextContent("Donde más se separan es en siembra: 1 labor en Lote 2 y ninguna en Lote 1.");
  expect(diferencia).toHaveTextContent("Lote 1 tiene labores con costo incompleto: puede cambiar.");
  const tabla = filas(within(diferencia).getByRole("table"));
  expect(tabla[1]).toEqual(["Siembra", "45,00", "0,00"]);
  expect(tabla.at(-1)).toEqual(["Total", "45,00", "22,50"]);
});

it("qué se hizo en cada uno: la siembra, las pulverizaciones y la lluvia desde la primera siembra", async () => {
  sojaEnElLote2();
  siembra("lo-2", "2026-11-28", "80.00", { resiembra: true });
  abrir("dueno", "/analisis");
  const tabla = await screen.findByRole("table", { name: "Trabajos y lluvia de cada lote" });
  // Desde el 20/11 llovió 12,5 y 25 mm: los 40 del 13/11 son de antes. La resiembra no vuelve a contar.
  await waitFor(() => expect(filas(tabla)).toContainEqual(["Lote 2", "vie 20/11", "0", "37,5 mm"]));
  expect(filas(tabla)).toContainEqual(["Lote 1", "sin cargar", "1", "–"]);
});

it("el encargado sin costos ve qué se hizo, y el gasto ni se pide (RB-18)", async () => {
  sojaEnElLote2();
  const vistos: string[] = [];
  servidor.events.on("request:start", ({ request }) => { vistos.push(new URL(request.url).pathname); });
  abrir("encargado", "/analisis");
  await screen.findByRole("table", { name: "Trabajos y lluvia de cada lote" });
  expect(screen.queryByRole("region", { name: "Gasto por ha" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Gastos del año" })).not.toBeInTheDocument();
  expect(screen.queryByText(/US\$/)).not.toBeInTheDocument();
  expect(vistos.filter((p) => p.includes("gasto"))).toEqual([]);
});

it("desde un lote llega con ese elegido, y vuelve al lote", async () => {
  sojaEnElLote2();
  const { usuario } = abrir("dueno", "/lotes/lo-1");
  await usuario.click(await screen.findByRole("link", { name: "Comparar los lotes de soja" }));
  const diferencia = await screen.findByRole("region", { name: "De dónde sale la diferencia" });
  expect(filas(within(diferencia).getByRole("table"))[0]).toEqual(["US$ por ha", "Lote 1", "Lote 2"]);
  await usuario.click(document.querySelector(".pantalla__volver")!);
  expect(await screen.findByRole("heading", { level: 1, name: "Lote 1" })).toBeInTheDocument();
});

it("con el mismo cultivo abierto en dos campañas, son dos grupos y se elige cualquiera", async () => {
  sojaEnElLote2();
  const e = estadoSimulada();
  for (const id of ["lo-8", "lo-9"]) {
    e.lotes.push({ id, campo_id: "ca-2", nombre: `Lote ${id.slice(3)}`, ha_limpias: "40.00", ha_monte: "0.00", cerrados: [],
      ciclo: { id: `ci-${id}`, estado: "abierto", nombre: "Soja 2025/26", cultivo: { id: "cu-1", nombre: "Soja" }, fecha_inicio: "2025-12-10", ha_limpias: "40.00" } });
  }
  const { usuario } = abrir("dueno", "/analisis");
  const nueva = await screen.findByRole("button", { name: "Soja 2026/27" }), vieja = screen.getByRole("button", { name: "Soja 2025/26" });
  await usuario.click(vieja);
  expect(vieja).toHaveAttribute("aria-pressed", "true");
  expect(await screen.findByRole("rowheader", { name: "Lote 8" })).toBeInTheDocument();
  await usuario.click(nueva);
  expect(nueva).toHaveAttribute("aria-pressed", "true");
  expect(await screen.findByRole("rowheader", { name: "Lote 2" })).toBeInTheDocument();
});
