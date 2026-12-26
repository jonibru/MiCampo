// Arreglos chicos de la crítica del 15/12/2026: "Volver" a la pantalla de origen en Productos, Valores y Campos; el
// origen en "Ver las labores"; las alertas de Inicio llevan a la lista filtrada (decisión del 17/12: filtrada, con un
// aviso y "Ver todos"); y sin conexión, un solo aviso en Inicio en vez de un error por sección.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

const volver = () => within(screen.getByRole("banner")).getByRole("link");
const desde = (pathname: string, a: string, texto: string) => ({ pathname, state: { de: { a, texto } } });

describe("Volver a la pantalla de origen", () => {
  it.each([
    ["/productos", "Stock de insumos"],
    ["/valores", "Valores de referencia"],
    ["/campos", "Campos y lotes"],
  ])("%s vuelve a donde se vino y, entrando directo, a Más", async (ruta, titulo) => {
    const { unmount } = abrir("dueno", desde(ruta, "/gastos", "Gastos"));
    await screen.findByRole("heading", { name: titulo });
    expect(volver()).toHaveTextContent("Gastos");
    expect(volver()).toHaveAttribute("href", "/gastos");
    unmount();
    abrir("dueno", ruta);
    await screen.findByRole("heading", { name: titulo });
    expect(volver()).toHaveTextContent("Más");
  });
});

describe("Ver las labores", () => {
  it("desde una labor que no se encuentra, las labores del Historial vuelven a donde se vino", async () => {
    const { usuario } = abrir("dueno", desde("/labores/no-existe", "/lotes", "Lotes"));
    await usuario.click(await screen.findByRole("link", { name: "Ver las labores" }));
    await screen.findByRole("button", { name: "Sacar el filtro Labor" });
    expect(volver()).toHaveTextContent("Lotes");
  });
});

describe("alertas de Inicio, filtradas", () => {
  async function alerta(usuario: ReturnType<typeof abrir>["usuario"], nombre: RegExp) {
    await usuario.click(await screen.findByRole("button", { name: /^Para revisar \(\d+\)$/ }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("link", { name: nombre }));
  }

  it("stock negativo: solo esos productos, con el aviso; Ver todos saca el filtro y Volver sigue yendo a Inicio", async () => {
    estadoSimulada().productos.find((p) => p.id === "pr-1")!.stock = "-500.000";
    const { usuario } = abrir("dueno", "/inicio");
    await usuario.click(await screen.findByRole("link", { name: /^Glifosato 66%.*-800 l/ }));
    expect(await screen.findByText("Solo los productos con stock negativo")).toBeInTheDocument();
    expect(screen.getByText("Glifosato 66%")).toBeInTheDocument();
    expect(screen.queryByText("Urea granulada")).not.toBeInTheDocument();
    expect(volver()).toHaveTextContent("Inicio");
    await usuario.click(screen.getByRole("button", { name: "Ver todos" }));
    expect(await screen.findByRole("region", { name: "Fertilizantes" })).toBeInTheDocument();
    expect(screen.queryByText("Solo los productos con stock negativo")).not.toBeInTheDocument();
    expect(volver()).toHaveTextContent("Inicio");
  });

  it("sin precio: solo los productos que cuenta la alerta", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await alerta(usuario, /1 producto sin precio/);
    expect(await screen.findByText("Solo los productos sin precio")).toBeInTheDocument();
    expect(screen.getByText("Urea granulada")).toBeInTheDocument();
    expect(screen.queryByText("Glifosato 66%")).not.toBeInTheDocument();
  });

  it("costo incompleto: solo esas labores", async () => {
    const { usuario } = abrir("dueno", "/inicio");
    await alerta(usuario, /labor con costo incompleto/);
    expect(await screen.findByText("Solo las labores con costo incompleto")).toBeInTheDocument();
    const lista = await screen.findByRole("region", { name: "Cargas" });
    expect(within(lista).getAllByRole("listitem")).toHaveLength(1);
    await usuario.click(within(lista).getByRole("button", { name: /^Disco/ }));
    expect(within(lista).getByText("Costo incompleto")).toBeInTheDocument();
    expect(volver()).toHaveTextContent("Inicio");
    await usuario.click(screen.getByRole("button", { name: "Ver todos" }));
    expect(await screen.findByRole("button", { name: /^Pulverización con mosquito/ })).toBeInTheDocument();
    expect(screen.queryByText("Solo las labores con costo incompleto")).not.toBeInTheDocument();
  });

  it("un filtro que ya no tiene nada lo dice y deja ver todos", async () => {
    const { usuario } = abrir("dueno", "/productos?ver=negativos");
    expect(await screen.findByText("No hay productos con stock negativo.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Ver todos" }));
    expect(await screen.findByRole("region", { name: "Herbicidas" })).toBeInTheDocument();
  });

  it("un filtro desconocido en la dirección se ignora", async () => {
    abrir("dueno", "/productos?ver=cualquiera");
    expect(await screen.findByRole("region", { name: "Fertilizantes" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ver todos" })).not.toBeInTheDocument();
  });

  it("el encargado sin costos no puede filtrar por costo incompleto: ve todas", async () => {
    abrir("encargado", "/labores?ver=costo-incompleto");
    const lista = await screen.findByRole("region", { name: "Cargas" });
    expect(within(lista).getAllByRole("listitem").length).toBeGreaterThan(1);
    expect(screen.queryByRole("button", { name: "Ver todos" })).not.toBeInTheDocument();
  });
});

describe("Inicio sin conexión", () => {
  it("un solo aviso arriba, sin un error por sección; Reintentar vuelve a pedir todo", async () => {
    let sinSenal = true;
    servidor.use(
      http.get("*/api/*", ({ request }) => (sinSenal && !new URL(request.url).pathname.endsWith("/api/yo") ? HttpResponse.error() : undefined)),
    );
    const { usuario } = abrir("dueno", "/inicio");
    const aviso = await screen.findByRole("alert", undefined, { timeout: 6000 });
    expect(aviso).toHaveTextContent("No hay conexión. Revisá la señal y probá de nuevo.");
    await waitFor(() => expect(screen.getAllByRole("alert")).toHaveLength(1), { timeout: 6000 });
    expect(screen.getAllByRole("button", { name: "Reintentar" })).toHaveLength(1);
    sinSenal = false;
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(await within(screen.getByRole("region", { name: "Estado productivo" })).findByText("120 ha")).toBeInTheDocument();
  }, 20_000);

  it("un error que no es de conexión sigue en su sección", async () => {
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json({ error: "servidor", mensaje: "Algo falló del lado del sistema. Probá de nuevo en un rato." }, { status: 500 })));
    abrir("dueno", "/inicio");
    const alerta = await screen.findByRole("alert", undefined, { timeout: 6000 });
    expect(alerta).toHaveTextContent("Algo falló");
    expect(alerta.closest(".dato")).toHaveTextContent(/^Lluvias/);
    // El botón no queda adentro de un enlace, y lo demás se ve igual.
    expect(alerta.closest("a")).toBeNull();
    expect(screen.getAllByRole("button", { name: "Reintentar" })).toHaveLength(1);
    expect(screen.getByRole("region", { name: "Estado productivo" })).toHaveTextContent("120 ha");
  }, 20_000);
});
