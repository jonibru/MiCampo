// Lo último que se vio queda guardado en el celular (pedido del 17/12/2026): al abrir se muestra al instante y se
// actualiza atrás, con una línea que dice de cuándo son los datos. Sin señal, se ven los datos guardados en vez de un
// error. Lo guardado es de cada persona y se borra al salir (RB-18, RNF-16).
import { act, screen, waitFor, within } from "@testing-library/react";
import { onlineManager } from "@tanstack/react-query";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { crearClienteConsultas } from "../src/api/consultas";
import { guardar, restaurar } from "../src/api/guardado";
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

  it("al restaurar descarta cada consulta de más de 7 días, aunque lo guardado sea reciente", () => {
    const DIA = 24 * 60 * 60_000;
    const antes = crearClienteConsultas();
    antes.setQueryData(["vieja"], "de hace 6 días", { updatedAt: AHORA.getTime() - 6 * DIA });
    antes.setQueryData(["nueva"], "de hoy");
    guardar(antes, "u");

    vi.setSystemTime(new Date(AHORA.getTime() + 2 * DIA)); // lo guardado tiene 2 días; "vieja", 8
    const despues = crearClienteConsultas();
    restaurar(despues, "u");
    expect(despues.getQueryData(["vieja"])).toBeUndefined();
    expect(despues.getQueryData(["nueva"])).toBe("de hoy");
  });
});

// La baja corta el acceso también a lo que ya se había visto: una vez que el sistema dijo 403 sin_acceso, nada de lo
// guardado vuelve a mostrarse, ni sin señal, hasta que /api/yo responda que tiene acceso (RB-18, RNF-16).
describe("datos guardados y baja del encargado", { timeout: 20_000 }, () => {
  const CLAVE = "micampo:datos:sim-encargado";
  const SIN_ACCESO = "Tu usuario no tiene acceso a ningún establecimiento.";
  const activa = (si: boolean) => { estadoSimulada().usuarios["u-encargado"].activa = si; };
  const cortarSenal = () => servidor.use(http.all("*/api/*", () => HttpResponse.error()));
  const unaHoraDespues = () => vi.setSystemTime(new Date(Date.now() + 60 * 60_000));
  afterEach(() => onlineManager.setOnline(true));

  async function cargarLluvia(usuario: ReturnType<typeof abrir>["usuario"]) {
    await usuario.type(screen.getByLabelText("Milímetros"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
  }

  /** Vuelve a abrir sin señal: tiene que quedar en el aviso de que no se pudo cargar la cuenta, sin ningún dato. */
  async function reabrirSinSenal() {
    unaHoraDespues();
    cortarSenal();
    const vista = abrir("encargado");
    expect(await screen.findByText(/No se pudo cargar tu cuenta/, {}, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.queryByText(/Total del mes/)).not.toBeInTheDocument();
    expect(localStorage.getItem(CLAVE)).toBeNull();
    return vista;
  }

  it("confirmada la baja se borra lo guardado, y al reabrir sin señal no vuelve", async () => {
    await verYGuardar("encargado");
    const vista = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    activa(false);
    await act(() => vista.consultas.invalidateQueries({ queryKey: ["yo"] }));
    expect(await screen.findByText(SIN_ACCESO)).toBeInTheDocument();
    expect(localStorage.getItem(CLAVE)).toBeNull();
    // En memoria tampoco queda nada de lo que había visto.
    expect(vista.consultas.getQueryCache().getAll().filter((q) => q.state.data !== undefined)).toEqual([]);
    await new Promise((r) => setTimeout(r, 1200)); // pasado el guardado programado, sigue sin nada
    vista.unmount();
    await reabrirSinSenal();
  });

  it("si la baja se hizo con el panel cerrado, al abrirlo se borra lo guardado", async () => {
    await verYGuardar("encargado");
    activa(false);
    unaHoraDespues();
    const vista = abrir("encargado");
    expect(await screen.findByText(SIN_ACCESO)).toBeInTheDocument();
    expect(localStorage.getItem(CLAVE)).toBeNull();
    vista.unmount();
    await reabrirSinSenal();
  });

  it("con la pantalla de acceso cortado, quedarse sin señal no trae de vuelta los datos", async () => {
    const vista = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    activa(false);
    await cargarLluvia(vista.usuario);
    expect(await screen.findByText(SIN_ACCESO)).toBeInTheDocument();
    cortarSenal();
    await act(() => vista.consultas.refetchQueries({ queryKey: ["yo"] })); // como al volver a la pestaña
    expect(await screen.findByText(/No se pudo cargar tu cuenta/, {}, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.queryByText(/Total del mes/)).not.toBeInTheDocument();
  });

  it("si una carga dice sin_acceso y la señal se corta antes de confirmarlo, igual no muestra nada", async () => {
    await verYGuardar("encargado");
    const vista = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    activa(false);
    servidor.use(http.get("*/api/yo", () => HttpResponse.error()));
    await cargarLluvia(vista.usuario);
    await waitFor(() => expect(screen.queryByText(/Total del mes/)).not.toBeInTheDocument());
    expect(localStorage.getItem(CLAVE)).toBeNull();
    vista.unmount();
    await reabrirSinSenal();
  });

  it("si el celular queda sin red antes de confirmarlo, tampoco muestra nada", async () => {
    const vista = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    servidor.use(http.post("*/api/lluvias/revisar", () => {
      onlineManager.setOnline(false); // /api/yo queda en pausa: no llega ni a pedirse
      return HttpResponse.json({ error: "sin_acceso", mensaje: SIN_ACCESO }, { status: 403 });
    }));
    await cargarLluvia(vista.usuario);
    await waitFor(() => expect(screen.queryByText(/Total del mes/)).not.toBeInTheDocument());
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it("otra pestaña que todavía tiene los datos no los vuelve a guardar", async () => {
    await verYGuardar("encargado");
    const otra = crearClienteConsultas();
    restaurar(otra, "sim-encargado");
    activa(false);
    unaHoraDespues();
    abrir("encargado");
    await screen.findByText(SIN_ACCESO);
    guardar(otra, "sim-encargado");
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it("si vuelve a tener acceso, con señal ve los datos y vuelve a poder verlos sin señal", async () => {
    await verYGuardar("encargado");
    activa(false);
    unaHoraDespues();
    const cortado = abrir("encargado");
    await screen.findByText(SIN_ACCESO);
    cortado.unmount();

    activa(true);
    await verYGuardar("encargado");
    unaHoraDespues();
    cortarSenal();
    abrir("encargado");
    expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
  });
});
