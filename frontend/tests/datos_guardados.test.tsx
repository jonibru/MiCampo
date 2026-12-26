// Lo último que se vio queda guardado en el celular (pedido del 17/12/2026): al abrir se muestra al instante y se
// actualiza atrás, con una línea que dice de cuándo son los datos. Sin señal, se ven los datos guardados en vez de un
// error. Lo guardado es de cada persona y se borra al salir (RB-18, RNF-16).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, salir } from "./abrir";
import { AHORA, servidor } from "./preparar";

const CLAVE_DUENO = "micampo:datos:sim-dueno";

/** Abre y espera a que lo que se vio quede guardado en el celular. */
async function verYGuardar(como: "dueno" | "encargado", texto = "Total del mes: 25 mm") {
  const vista = abrir(como);
  expect(await screen.findByText(texto)).toBeInTheDocument();
  await waitFor(() => expect(localStorage.getItem(`micampo:datos:sim-${como}`)).toContain("lluvias"), { timeout: 3000 });
  vista.unmount();
}

/** Lluvias tarda en responder hasta que se llame a la función que devuelve. */
function lluviasDemoradas() {
  let soltar = () => {};
  const espera = new Promise<void>((r) => (soltar = r));
  servidor.use(http.get("*/api/lluvias", async () => {
    await espera;
    return undefined; // sigue con la API simulada
  }));
  return () => soltar();
}

describe("datos guardados en el celular", () => {
  it("al volver a abrir muestra lo de la vez pasada al instante, avisa que actualiza y después muestra lo nuevo", async () => {
    await verYGuardar("dueno");
    // Una hora después cargaron otra lluvia de hoy por WhatsApp.
    vi.setSystemTime(new Date(AHORA.getTime() + 60 * 60_000));
    estadoSimulada().lluvias.unshift({ ...estadoSimulada().lluvias[0], id: "lluvia-nueva", fecha: "2026-12-03", decimos: 100 });
    const soltar = lluviasDemoradas();

    abrir("dueno");
    try {
      // La caché puede mostrarse antes de que React Query notifique el inicio de la actualización.
      // Ambos tienen que aparecer mientras la respuesta de lluvias sigue bloqueada.
      expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
      expect(await screen.findByText("Datos de hoy 15:00 · actualizando…")).toBeInTheDocument();
    } finally {
      soltar();
    }
    expect(await screen.findByText("Total del mes: 35 mm")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/actualizando/)).not.toBeInTheDocument());
  });

  it("sin señal muestra lo guardado, no un error, y avisa de cuándo es con Reintentar", { timeout: 15_000 }, async () => {
    await verYGuardar("dueno");
    vi.setSystemTime(new Date(AHORA.getTime() + 60 * 60_000));
    let haySenal = false;
    servidor.use(http.all("*/api/*", () => (haySenal ? undefined : HttpResponse.error())));

    const { usuario } = abrir("dueno");
    expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
    const aviso = await screen.findByText("Sin conexión. Datos de hoy 15:00.", {}, { timeout: 8000 });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText("Total del mes: 25 mm")).toBeInTheDocument();

    haySenal = true;
    await usuario.click(within(aviso.parentElement!).getByRole("button", { name: "Reintentar" }));
    await waitFor(() => expect(screen.queryByText(/Sin conexión/)).not.toBeInTheDocument());
  });

  it("sin nada guardado se carga como siempre, sin la línea de datos guardados", async () => {
    abrir("dueno");
    expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
    expect(screen.queryByText(/Datos de|Datos del/)).not.toBeInTheDocument();
  });

  it("lo de más de 7 días no se muestra: se descarta y se pide de nuevo", async () => {
    await verYGuardar("dueno");
    vi.setSystemTime(new Date(AHORA.getTime() + 8 * 24 * 60 * 60_000));
    const soltar = lluviasDemoradas();
    abrir("dueno");
    await waitFor(() => expect(localStorage.getItem(CLAVE_DUENO)).toBeNull());
    // Mientras lluvias no responde, no hay nada viejo a la vista.
    await waitFor(() => expect(screen.getByText("Cargando…")).toBeInTheDocument()); // el de la sesión se cambia por el de lluvias
    expect(screen.queryByText(/Total del mes/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Datos del/)).not.toBeInTheDocument();
    soltar();
  });

  it("al entrar otra persona en el mismo celular se borra lo guardado de la anterior y no ve nada de eso", async () => {
    await verYGuardar("dueno");
    expect(localStorage.getItem(CLAVE_DUENO)).not.toBeNull();
    abrir("encargado");
    await waitFor(() => expect(localStorage.getItem(CLAVE_DUENO)).toBeNull());
    expect(screen.queryByText("Total del mes: 25 mm")).not.toBeInTheDocument();
  });

  it("al salir se borra todo lo guardado", async () => {
    await verYGuardar("dueno");
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await salir(usuario);
    await screen.findByRole("button", { name: /Entrar/ });
    await new Promise((r) => setTimeout(r, 1200)); // pasado el guardado programado, sigue sin nada
    expect(Object.keys(localStorage).filter((k) => k.startsWith("micampo:datos:"))).toEqual([]);
  });

  it("si el establecimiento cambió desde otro aparato, lo guardado del anterior se descarta y se pide de nuevo", async () => {
    await verYGuardar("dueno");
    // Lo guardado dice otro establecimiento que el que va a responder /api/yo.
    const guardado = JSON.parse(localStorage.getItem(CLAVE_DUENO)!);
    for (const q of guardado.estado.queries) if (q.queryKey[0] === "yo") q.state.data.establecimiento.id = "est-anterior";
    localStorage.setItem(CLAVE_DUENO, JSON.stringify(guardado));
    vi.setSystemTime(new Date(AHORA.getTime() + 60 * 60_000));
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => pedidos.push(new URL(request.url).pathname));
    abrir("dueno");
    await waitFor(() => expect(pedidos).toContain("/api/lluvias"));
  });
});
