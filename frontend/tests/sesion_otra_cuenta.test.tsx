// Un pedido es de quien lo originó: si en el aparato ya entró otra persona, un 401 que llega tarde no repite la carga
// con la sesión nueva ni la cierra (RB-18, RNF-16).
import { act, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrirCarga, abrir } from "./abrir";
import { servidor } from "./preparar";

const SIN_SESION = { error: "sin_sesion", mensaje: "Tu sesión venció. Volvé a entrar." };
const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));
type Panel = ReturnType<typeof abrir>;
const credencial = (usuario: string, token = usuario, ingreso = "1") => ({ usuario, token, ingreso });

/**
 * El primer guardado de lluvia queda en camino hasta `soltar()`, que lo contesta con 401. Los que sigan van al backend
 * simulado, salvo que `siempre` los rechace a todos. `tokens` dice con qué sesión salió cada uno.
 */
function guardadoLento({ siempre = false } = {}) {
  let soltar!: () => void;
  const suelta = new Promise<void>((r) => (soltar = r));
  const tokens: (string | null)[] = [];
  servidor.use(http.post("*/api/lluvias", async ({ request }) => {
    tokens.push(request.headers.get("Authorization"));
    if (tokens.length === 1) await suelta;
    else if (!siempre) return undefined;
    return HttpResponse.json(SIN_SESION, { status: 401 });
  }));
  return { tokens, soltar };
}

async function cargarLluvia({ usuario }: Panel) {
  await screen.findByText(/Total del mes:/);
  await abrirCarga(usuario);
  await usuario.type(screen.getByLabelText("Milímetros"), "10");
  await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
}

const entraElDueno = ({ auth }: Panel) => act(() => auth.entrar("dueno@prueba.com", "una-clave-larga"));

/** Otra pestaña entró con la del dueño y el aviso todavía no llegó a esta. */
function entraElDuenoSinAviso({ auth }: Panel) {
  vi.spyOn(auth, "token").mockResolvedValue(credencial("sim-dueno", "sim-dueno", "2"));
  vi.spyOn(auth, "renovar").mockResolvedValue(credencial("sim-dueno", "sim-dueno", "2"));
  vi.spyOn(auth, "sesionAhora").mockReturnValue({ usuario: "sim-dueno", ingreso: "2" });
  vi.spyOn(auth, "usuario").mockResolvedValue("sim-dueno");
}

async function sigueAdentroElDueno({ auth }: Panel, salir: ReturnType<typeof vi.spyOn>) {
  await esperar(300);
  expect(salir).not.toHaveBeenCalled();
  expect(await auth.usuario()).toBe("sim-dueno");
  expect(screen.queryByRole("button", { name: "Entrar" })).not.toBeInTheDocument();
  expect(estadoSimulada().lluvias).toHaveLength(3);
}

describe("401 que llega tarde, con otra persona ya adentro", () => {
  it("la carga del encargado no se repite a nombre del dueño", async () => {
    const lento = guardadoLento();
    const panel = abrir("encargado");
    const salir = vi.spyOn(panel.auth, "salir");
    const renovar = vi.spyOn(panel.auth, "renovar");
    await cargarLluvia(panel);
    await waitFor(() => expect(lento.tokens).toHaveLength(1));
    await entraElDueno(panel);
    lento.soltar();
    await sigueAdentroElDueno(panel, salir);
    expect(lento.tokens).toEqual(["Bearer sim-encargado"]);
    expect(renovar).not.toHaveBeenCalled(); // ni se toca la sesión nueva
  });

  it("aunque todo vuelva con 401, no se le cierra la sesión al dueño", async () => {
    const lento = guardadoLento({ siempre: true });
    const panel = abrir("encargado");
    const salir = vi.spyOn(panel.auth, "salir");
    await cargarLluvia(panel);
    await waitFor(() => expect(lento.tokens).toHaveLength(1));
    await entraElDueno(panel);
    lento.soltar();
    await sigueAdentroElDueno(panel, salir);
    expect(lento.tokens).toEqual(["Bearer sim-encargado"]);
  });

  it("si el dueño entra mientras se renueva la sesión, tampoco se repite", async () => {
    const lento = guardadoLento();
    const panel = abrir("encargado");
    const salir = vi.spyOn(panel.auth, "salir");
    let renovado!: (c: ReturnType<typeof credencial>) => void;
    const renovar = vi.spyOn(panel.auth, "renovar").mockReturnValue(new Promise((r) => (renovado = r)));
    await cargarLluvia(panel);
    await waitFor(() => expect(lento.tokens).toHaveLength(1));
    lento.soltar();
    await waitFor(() => expect(renovar).toHaveBeenCalled());
    await entraElDueno(panel);
    renovado(credencial("sim-dueno", "sim-dueno", "2"));
    await sigueAdentroElDueno(panel, salir);
    expect(lento.tokens).toEqual(["Bearer sim-encargado"]);
  });

  it("si el dueño entra con la repetición en camino y también vuelve con 401, su sesión queda abierta", async () => {
    let soltar!: () => void;
    const suelta = new Promise<void>((r) => (soltar = r));
    const tokens: (string | null)[] = [];
    servidor.use(http.post("*/api/lluvias", async ({ request }) => {
      tokens.push(request.headers.get("Authorization"));
      if (tokens.length === 2) await suelta;
      return HttpResponse.json(SIN_SESION, { status: 401 });
    }));
    const panel = abrir("encargado");
    const salir = vi.spyOn(panel.auth, "salir");
    vi.spyOn(panel.auth, "renovar").mockResolvedValue(credencial("sim-encargado", "sim-encargado-renovado"));
    await cargarLluvia(panel);
    await waitFor(() => expect(tokens).toHaveLength(2));
    await entraElDueno(panel);
    soltar();
    await sigueAdentroElDueno(panel, salir);
    expect(tokens).toEqual(["Bearer sim-encargado", "Bearer sim-encargado-renovado"]);
  });

  it("con el aviso de la otra pestaña sin llegar: ni se repite ni se cierra la sesión", async () => {
    const lento = guardadoLento({ siempre: true });
    const panel = abrir("encargado");
    const salir = vi.spyOn(panel.auth, "salir");
    await cargarLluvia(panel);
    await waitFor(() => expect(lento.tokens).toHaveLength(1));
    entraElDuenoSinAviso(panel);
    lento.soltar();
    await sigueAdentroElDueno(panel, salir);
    expect(lento.tokens).toEqual(["Bearer sim-encargado"]);
  });

  it("si la sesión ya es del dueño al momento de enviar, la carga no sale", async () => {
    const lento = guardadoLento();
    const panel = abrir("encargado");
    const salir = vi.spyOn(panel.auth, "salir");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(panel.usuario);
    await panel.usuario.type(screen.getByLabelText("Milímetros"), "10");
    entraElDuenoSinAviso(panel);
    await panel.usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await sigueAdentroElDueno(panel, salir);
    expect(lento.tokens).toEqual([]);
  });
});

describe("401 con la misma persona adentro", () => {
  it("se renueva, se repite y queda cargada a su nombre", async () => {
    const lento = guardadoLento();
    const panel = abrir("encargado");
    const salir = vi.spyOn(panel.auth, "salir");
    // El backend simulado reconoce a la persona por el token: el "renovado" es el mismo suyo, distinto del vencido.
    vi.spyOn(panel.auth, "token").mockResolvedValue(credencial("sim-encargado", "sim-vencido"));
    vi.spyOn(panel.auth, "renovar").mockResolvedValue(credencial("sim-encargado"));
    servidor.use(http.all("*/api/*", ({ request }) => {
      if (request.headers.get("Authorization") === "Bearer sim-vencido" && !request.url.endsWith("/api/lluvias")) {
        return HttpResponse.json(SIN_SESION, { status: 401 });
      }
      return undefined;
    }));
    await cargarLluvia(panel);
    await waitFor(() => expect(lento.tokens).toHaveLength(1));
    lento.soltar();
    expect(await screen.findByText("Listo: 10 mm el jue 3/12.")).toBeInTheDocument();
    expect(lento.tokens).toEqual(["Bearer sim-vencido", "Bearer sim-encargado"]);
    expect(salir).not.toHaveBeenCalled();
    expect(estadoSimulada().lluvias).toHaveLength(4);
    expect(estadoSimulada().lluvias.at(-1)!.creado_por).toBe("u-encargado");
  });
});
