// Lo último que se vio queda guardado en el celular (pedido del 17/12/2026): al abrir se muestra al instante y se
// actualiza atrás, con una línea que dice de cuándo son los datos. Sin señal, se ven los datos guardados en vez de un
// error. Lo guardado es de cada persona y se borra al salir (RB-18, RNF-16).
import { act, renderHook, screen, waitFor, within } from "@testing-library/react";
import { onlineManager } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { crearClienteConsultas } from "../src/api/consultas";
import { cortarAcceso, devolverAcceso, guardar, restaurar } from "../src/api/guardado";
import { useGuardarOrden, useHacerOrden } from "../src/api/ordenes";
import { useCalculadora, useGuardarCalculadora } from "../src/api/proyecciones";
import { useAlquileres, useGuardarAlquiler, useGuardarReferencia, useReferencias } from "../src/api/referencias";
import { autenticacionSimulada } from "../src/auth/autenticacion";
import { CUENTAS_PRUEBA } from "../src/api/simulada/estado";
import { ProveedorSesion, useMostrarIva, useYo } from "../src/sesion";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrirCarga, abrir, salir } from "./abrir";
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
    antes.setQueryData(["yo"], "la cuenta");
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
    await abrirCarga(usuario);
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
    // La baja tiene que descubrirla la carga, después de terminar las lecturas de Lluvias.
    await screen.findByText(/Todavía no hay ninguna zona ni campo con ubicación\. Pedile al dueño que la cargue/);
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

// Los casos que marcó la revisión cruzada del PR 161: otras pestañas, respuestas que llegan tarde y cambios de cuenta.
describe("baja del encargado: pestañas, respuestas tardías y cambio de cuenta", { timeout: 20_000 }, () => {
  const CLAVE = "micampo:datos:sim-encargado";
  const MARCA = "micampo:sin-acceso:sim-encargado";
  const SIN_ACCESO = { error: "sin_acceso", mensaje: "Tu usuario no tiene acceso a ningún establecimiento." };
  const DIA = 24 * 60 * 60_000;
  const baja = () => { estadoSimulada().usuarios["u-encargado"].activa = false; };
  const cortarSenal = () => servidor.use(http.all("*/api/*", () => HttpResponse.error()));
  const unaHoraDespues = () => vi.setSystemTime(new Date(Date.now() + 60 * 60_000));
  const sinTotal = () => expect(screen.queryByText(/Total del mes/)).not.toBeInTheDocument();
  afterEach(() => vi.restoreAllMocks());

  /** Lo que hace otra pestaña al enterarse de la baja: marca el celular, y el navegador les avisa a las demás. */
  function bajaEnOtraPestana() {
    act(() => {
      cortarAcceso("sim-encargado");
      window.dispatchEvent(new StorageEvent("storage", { key: MARCA, newValue: localStorage.getItem(MARCA) }));
    });
  }

  /** /api/yo pedido antes de la baja: la respuesta (200) queda armada y llega cuando se llame a lo que devuelve. */
  function yoEnCamino() {
    let soltar = () => {};
    let pedido = false;
    const espera = new Promise<void>((r) => (soltar = r));
    servidor.use(http.get("*/api/yo", async ({ request }) => {
      const respuesta = (await fetch(request.url + "?antes", { headers: request.headers })).clone();
      pedido = true;
      await espera;
      return respuesta;
    }, { once: true }));
    return { soltar: () => soltar(), llego: () => waitFor(() => expect(pedido).toBe(true)) };
  }

  it("otra pestaña abierta deja de mostrar los datos, aunque se haya quedado sin señal", async () => {
    abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    cortarSenal();
    bajaEnOtraPestana();
    await waitFor(sinTotal);
    expect(await screen.findByText(/No se pudo cargar tu cuenta/, {}, { timeout: 8000 })).toBeInTheDocument();
    sinTotal();
  });

  it("que otra pestaña vuelva a marcar una baja ya avisada no pregunta de nuevo (no se contestan sin fin)", async () => {
    abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    baja();
    bajaEnOtraPestana();
    await screen.findByText(SIN_ACCESO.mensaje);
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => pedidos.push(new URL(request.url).pathname));
    // La otra pestaña recibe su propio 403 y reescribe la marca: acá ya se sabía.
    act(() => void window.dispatchEvent(new StorageEvent("storage", { key: MARCA, oldValue: "antes", newValue: "despues" })));
    await new Promise((r) => setTimeout(r, 500));
    expect(pedidos).toEqual([]);
  });

  it.each([["con el aviso de la otra pestaña", true], ["antes de que llegue el aviso", false]])(
    "un /api/yo pedido antes de la baja no la levanta (%s)", async (_, avisada) => {
      const vista = abrir("encargado");
      await screen.findByText("Total del mes: 25 mm");
      const yo = yoEnCamino();
      void vista.consultas.invalidateQueries({ queryKey: ["yo"] });
      await yo.llego();
      baja();
      if (avisada) bajaEnOtraPestana();
      else cortarAcceso("sim-encargado");
      await act(async () => yo.soltar());
      expect(await screen.findByText(SIN_ACCESO.mensaje)).toBeInTheDocument();
      await new Promise((r) => setTimeout(r, 1200));
      expect(localStorage.getItem(CLAVE)).toBeNull();
      vista.unmount();
      unaHoraDespues();
      cortarSenal();
      abrir("encargado");
      expect(await screen.findByText(/No se pudo cargar tu cuenta/, {}, { timeout: 8000 })).toBeInTheDocument();
      sinTotal();
    });

  it("si de lo guardado venció solo la cuenta, no se muestra nada del establecimiento de antes", async () => {
    await verYGuardar("dueno");
    const guardado = JSON.parse(localStorage.getItem(CLAVE_DUENO)!);
    for (const q of guardado.estado.queries) {
      if (q.queryKey[0] !== "yo") continue;
      q.state.dataUpdatedAt = AHORA.getTime() - 8 * DIA;
      q.state.data.establecimiento.id = "est-anterior";
    }
    localStorage.setItem(CLAVE_DUENO, JSON.stringify(guardado));
    unaHoraDespues();
    servidor.use(http.get("*/api/lluvias", () => new HttpResponse(null, { status: 500 })));
    abrir("dueno");
    await screen.findByRole("heading", { name: "Lluvias" });
    expect(await screen.findByText(/Algo falló del lado del sistema/, {}, { timeout: 8000 })).toBeInTheDocument();
    sinTotal();
  });

  it("un sin_acceso fuera de /api/yo tapa los datos sin esperar a que /api/yo conteste", async () => {
    const vista = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    baja();
    servidor.use(http.get("*/api/yo", () => new Promise<never>(() => {})));
    await abrirCarga(vista.usuario);
    await vista.usuario.type(screen.getByLabelText("Milímetros"), "10");
    await vista.usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await waitFor(() => expect(screen.getByText("Total del mes: 25 mm")).not.toBeVisible());
    expect(screen.queryByRole("heading", { name: "Lluvias" })).not.toBeInTheDocument(); // fuera del árbol accesible
    expect(screen.getByText("Cargando…", { selector: ".espera-inicial *" })).toBeVisible();
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it("si la marca no entra en el celular, igual no muestra los datos", async () => {
    const vista = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    const escribir = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, k: string, v: string) {
      if (k === MARCA) throw new DOMException("lleno", "QuotaExceededError");
      escribir.call(this, k, v);
    });
    baja();
    servidor.use(http.get("*/api/yo", () => HttpResponse.error()));
    await abrirCarga(vista.usuario);
    await vista.usuario.type(screen.getByLabelText("Milímetros"), "10");
    await vista.usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText(/No se pudo cargar tu cuenta/, {}, { timeout: 8000 })).toBeInTheDocument();
    sinTotal();
    expect(localStorage.getItem(CLAVE)).toBeNull();
    // Desde ahí tampoco se vuelve a guardar, aunque no haya quedado marca escrita.
    const otra = crearClienteConsultas();
    otra.setQueryData(["lluvias"], ["algo"]);
    guardar(otra, "sim-encargado");
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it("un sin_acceso que llega tarde, de la cuenta anterior, no corta a quien está ahora", async () => {
    const vista = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    let soltar = () => {};
    const espera = new Promise<void>((r) => (soltar = r));
    servidor.use(http.get("*/api/lluvias", async ({ request }) => {
      if (request.headers.get("Authorization") !== "Bearer sim-dueno") return undefined;
      await espera;
      return HttpResponse.json(SIN_ACCESO, { status: 403 });
    }));
    void vista.consultas.invalidateQueries({ queryKey: ["lluvias"] });
    await act(() => vista.auth.entrar("encargado@prueba.com", "una-clave-larga"));
    await screen.findByText("Total del mes: 25 mm");
    await waitFor(() => expect(localStorage.getItem(CLAVE)).toContain("lluvias"), { timeout: 3000 });
    cortarSenal();
    await act(async () => soltar());
    await new Promise((r) => setTimeout(r, 1200));
    expect(screen.getByText("Total del mes: 25 mm")).toBeInTheDocument();
    expect(localStorage.getItem(CLAVE)).toContain("lluvias");
    expect(localStorage.getItem(MARCA)).toBeNull();
  });

  it("un sin_acceso que /api/yo desmiente destapa la pantalla como estaba, sin pedir todo de nuevo", async () => {
    const vista = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    servidor.use(http.post("*/api/lluvias/revisar", () => HttpResponse.json(SIN_ACCESO, { status: 403 })));
    const pedidos: string[] = [];
    servidor.events.on("request:start", ({ request }) => pedidos.push(new URL(request.url).pathname));
    await abrirCarga(vista.usuario);
    await vista.usuario.type(screen.getByLabelText("Milímetros"), "10");
    await vista.usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await waitFor(() => expect(localStorage.getItem(MARCA)).toBeNull());
    await waitFor(() => expect(screen.getByText("Total del mes: 25 mm")).toBeVisible());
    expect(screen.getByRole("heading", { name: "Lluvias" })).toBeVisible();
    expect(screen.getByLabelText("Milímetros")).toHaveValue("10");
    await new Promise((r) => setTimeout(r, 500));
    expect(pedidos).toEqual(["/api/lluvias/revisar", "/api/yo"]);
  });
});

// Segunda revisión del PR 161: guardados pendientes mientras se verifica y respuestas de cargas que llegan tarde.
describe("baja del encargado: guardados pendientes y respuestas de antes", { timeout: 20_000 }, () => {
  const CLAVE = "micampo:datos:sim-encargado";
  const MARCA = "micampo:sin-acceso:sim-encargado";
  const SIN_ACCESO = "Tu usuario no tiene acceso a ningún establecimiento.";
  const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));
  const nunca = () => new Promise<never>(() => {});

  function avisoDeOtraPestana(usuario: string) {
    act(() => {
      cortarAcceso(usuario);
      const key = `micampo:sin-acceso:${usuario}`;
      window.dispatchEvent(new StorageEvent("storage", { key, newValue: localStorage.getItem(key) }));
    });
  }

  /** El pedido llega al sistema ya, pero la respuesta se entrega cuando se llame a `soltar`. */
  function enCamino(metodo: "get" | "post", ruta: string, cambiar = (cuerpo: object) => cuerpo) {
    let soltar = () => {};
    let pedido = false;
    const espera = new Promise<void>((r) => (soltar = r));
    servidor.use(http[metodo](ruta, async ({ request }) => {
      const cuerpo = await (await fetch(request.clone())).json() as object;
      pedido = true;
      await espera;
      return HttpResponse.json(cambiar(cuerpo));
    }, { once: true }));
    return { soltar: () => soltar(), llego: () => waitFor(() => expect(pedido).toBe(true)) };
  }

  const aLaVista = (el: HTMLElement | null) => {
    for (let n = el; n; n = n.parentElement) if (n.style.display === "none") return false;
    return el !== null;
  };

  it("mientras verifica no vuelve a guardar, aunque otra pestaña ya haya sacado la marca", async () => {
    abrir("encargado");
    await screen.findByText("Total del mes: 25 mm"); // queda un guardado pendiente, a un segundo
    servidor.use(http.get("*/api/yo", nunca));
    avisoDeOtraPestana("sim-encargado");
    devolverAcceso("sim-encargado"); // la otra pestaña ya revalidó, en otro establecimiento
    await esperar(1500);
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it("si el aviso llega cuando ya se guardó lo de antes, lo borra", async () => {
    await verYGuardar("encargado");
    abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    servidor.use(http.get("*/api/yo", nunca));
    // La otra pestaña marcó y sacó la marca antes de que acá llegara el aviso.
    act(() => void window.dispatchEvent(new StorageEvent("storage", { key: MARCA, newValue: "corte" })));
    expect(localStorage.getItem(CLAVE)).toBeNull();
  });

  it("al destapar en otro establecimiento no se ve ni se guarda lo del anterior", async () => {
    abrir("encargado");
    await screen.findByText("Total del mes: 25 mm"); // queda un guardado pendiente, a un segundo
    const yo = enCamino("get", "*/api/yo", (c) => ({ ...c, establecimiento: { id: "est-otro", nombre: "El Otro" } }));
    servidor.use(http.get("*/api/lluvias", nunca));
    avisoDeOtraPestana("sim-encargado");
    await yo.llego();
    let seVio = false;
    const mirar = new MutationObserver(() => { if (aLaVista(screen.queryByText(/Total del mes/))) seVio = true; });
    mirar.observe(document.body, { subtree: true, childList: true, attributes: true });
    yo.soltar();
    await screen.findByRole("heading", { name: "Lluvias" });
    await esperar(1500);
    mirar.disconnect();
    expect(seVio).toBe(false);
    expect(localStorage.getItem(CLAVE)).toContain("est-otro");
    expect(localStorage.getItem(CLAVE)).not.toContain('"lluvias"');
  });

  async function cambiarDeEstablecimiento() {
    const vista = abrir("varios", "/inicio");
    await vista.usuario.click(await screen.findByRole("button", { name: "Cambiar de establecimiento" }));
    const cambio = enCamino("post", "*/api/yo/establecimiento");
    await vista.usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: /El Ombú/ }));
    await cambio.llego();
    return { ...vista, cambio };
  }

  it("un cambio de establecimiento que contesta después de la baja no repone nada", async () => {
    const { consultas, cambio } = await cambiarDeEstablecimiento();
    estadoSimulada().usuarios["u-varios"].activa = false;
    await act(() => consultas.invalidateQueries({ queryKey: ["yo"] }));
    await screen.findByText(SIN_ACCESO);
    servidor.use(http.all("*/api/*", () => HttpResponse.error())); // y se corta la señal
    await act(async () => { cambio.soltar(); await esperar(1500); });
    expect(screen.getByText(SIN_ACCESO)).toBeInTheDocument();
    expect(consultas.getQueryData(["yo"])).toBeUndefined();
    expect(screen.queryByRole("button", { name: "Cambiar de establecimiento" })).not.toBeInTheDocument();
  });

  it("un cambio de establecimiento que contesta cuando entró otra cuenta no se usa ni se guarda con ella", async () => {
    const { consultas, auth, cambio } = await cambiarDeEstablecimiento();
    await act(() => auth.entrar("encargado@prueba.com", "una-clave-larga"));
    const yo = () => consultas.getQueryData<{ rol: string }>(["yo"]);
    await waitFor(() => expect(yo()?.rol).toBe("encargado"));
    await act(async () => { cambio.soltar(); await esperar(1500); });
    expect(yo()?.rol).toBe("encargado");
    expect(localStorage.getItem(CLAVE)).toContain('"rol":"encargado"');
    expect(localStorage.getItem(CLAVE)).not.toContain("Lucía");
  });

  it("un cambio de establecimiento pedido antes de un corte no reemplaza la cuenta mientras se verifica", async () => {
    const { consultas, cambio } = await cambiarDeEstablecimiento();
    const antes = consultas.getQueryData(["yo"]);
    servidor.use(http.get("*/api/yo", nunca));
    avisoDeOtraPestana("sim-varios");
    await act(async () => { cambio.soltar(); await esperar(300); });
    expect(consultas.getQueryData(["yo"])).toBe(antes);
  });

  // Las otras cargas que muestran lo que devolvió el sistema sin volver a pedirlo.
  it.each([
    ["una orden", "*/api/ordenes", useGuardarOrden, { datos: { insumos: [] }, clave: "k" }],
    ["una orden marcada como hecha", "*/api/ordenes/*/hecha", useHacerOrden, { id: "o", clave: "k" }],
    ["la calculadora", "*/api/*", () => useGuardarCalculadora("lote-1"), {}],
    ["una referencia", "*/api/referencias/*", useGuardarReferencia, { cultivoId: "c", datos: {} }],
    ["un alquiler", "*/api/campos/*", useGuardarAlquiler, { campoId: "c", datos: {} }],
  ] as const)("la respuesta de %s que llega cuando entró otra cuenta no queda en su caché", async (_, ruta, gancho, variables) => {
    const auth = autenticacionSimulada(CUENTAS_PRUEBA, "sim-dueno");
    const consultas = crearClienteConsultas();
    let soltar = () => {};
    const espera = new Promise<void>((r) => (soltar = r));
    let pedido = false;
    const responder = async () => { pedido = true; await espera; return HttpResponse.json({ id: "x", dato: "del-anterior", avisos: [] }); };
    servidor.use(http.post(ruta, responder), http.put(ruta, responder));
    const vista = renderHook(() => (gancho as () => { mutate: (v: unknown) => void })(), {
      wrapper: ({ children }: { children: ReactNode }) => <ProveedorSesion auth={auth} consultas={consultas}>{children}</ProveedorSesion>,
    });
    await waitFor(() => expect(vista.result.current).not.toBeNull());
    await esperar(50); // la sesión ya está
    act(() => vista.result.current.mutate(variables));
    await waitFor(() => expect(pedido).toBe(true));
    await act(() => auth.entrar("encargado@prueba.com", "una-clave-larga"));
    await act(async () => { soltar(); await esperar(300); });
    const enCache = consultas.getQueryCache().getAll().map((q) => JSON.stringify(q.state.data));
    expect(enCache.join()).not.toContain("del-anterior");
  });

  /** La sesión sola, sin pantallas, con lo que el gancho esté mirando. */
  function conSesion<T>(gancho: () => T) {
    const auth = autenticacionSimulada(CUENTAS_PRUEBA, "sim-dueno");
    const consultas = crearClienteConsultas();
    const vista = renderHook(gancho, {
      wrapper: ({ children }: { children: ReactNode }) => <ProveedorSesion auth={auth} consultas={consultas}>{children}</ProveedorSesion>,
    });
    return { ...vista, auth, consultas };
  }

  // Corte sin baja: la respuesta se descarta, pero el sistema ya guardó; lo editado se vuelve a pedir.
  it.each([
    ["la calculadora", "*/api/lotes/lote-1/proyeccion", () => ({ visto: useCalculadora("lote-1", true), carga: useGuardarCalculadora("lote-1") }), {}],
    ["una referencia", "*/api/referencias*", () => ({ visto: useReferencias(true), carga: useGuardarReferencia() }), { cultivoId: "c", datos: {} }],
    ["un alquiler", "*/api/*", () => ({ visto: useAlquileres(true), carga: useGuardarAlquiler() }), { campoId: "c", datos: {} }],
  ] as const)("tras un corte que no fue baja, %s no queda con los números viejos", async (_, ruta, gancho, variables) => {
    let guardado = "viejo";
    let soltar = () => {};
    const espera = new Promise<void>((r) => (soltar = r));
    const alGuardar = async ({ request }: { request: Request }) => {
      if (new URL(request.url).pathname === "/api/yo") return undefined;
      guardado = "nuevo";
      await espera;
      return HttpResponse.json({ dato: guardado });
    };
    const alPedir = ({ request }: { request: Request }) =>
      new URL(request.url).pathname === "/api/yo" ? undefined : HttpResponse.json({ dato: guardado });
    servidor.use(http.put(ruta, alGuardar), http.get(ruta, alPedir));
    const { result } = conSesion(() => {
      useYo();
      return (gancho as () => { visto: { data?: unknown }; carga: { mutate: (v: unknown) => void; isSuccess: boolean } })();
    });
    await waitFor(() => expect(result.current.visto.data).toEqual({ dato: "viejo" }));
    act(() => result.current.carga.mutate(variables));
    await waitFor(() => expect(guardado).toBe("nuevo"));
    avisoDeOtraPestana("sim-dueno");
    await waitFor(() => expect(localStorage.getItem("micampo:sin-acceso:sim-dueno")).toBeNull()); // /api/yo confirmó
    await act(async () => soltar());
    await waitFor(() => expect(result.current.carga.isSuccess).toBe(true));
    await waitFor(() => expect(result.current.visto.data).toEqual({ dato: "nuevo" }));
  });

  /** El cambio de IVA llega al sistema ya, y la respuesta se entrega cuando se llame a `soltar`. */
  async function cambiarIva() {
    let soltar = () => {};
    const espera = new Promise<void>((r) => (soltar = r));
    let pedido = false;
    servidor.use(http.put("*/api/configuracion/iva", async () => {
      estadoSimulada().establecimiento.muestra_iva = true;
      pedido = true;
      await espera;
      return HttpResponse.json({ muestra_iva: true });
    }));
    const vista = conSesion(() => ({ yo: useYo(), iva: useMostrarIva() }));
    await waitFor(() => expect(vista.result.current.yo.data?.rol).toBe("dueno"));
    act(() => vista.result.current.iva.mutate(true));
    await waitFor(() => expect(pedido).toBe(true));
    return { ...vista, soltar: () => soltar() };
  }

  it("el IVA que contesta cuando entró otra cuenta no toca la suya", async () => {
    const { result, auth, consultas, soltar } = await cambiarIva();
    estadoSimulada().establecimiento.muestra_iva = false;
    await act(() => auth.entrar("encargado@prueba.com", "una-clave-larga"));
    await waitFor(() => expect(result.current.yo.data?.rol).toBe("encargado"));
    await act(async () => { soltar(); await esperar(300); });
    expect(consultas.getQueryData<{ muestra_iva?: boolean }>(["yo"])?.muestra_iva).toBeFalsy();
  });

  it("tras un corte que no fue baja, el IVA cambiado antes se ve como quedó", async () => {
    const { result, soltar } = await cambiarIva();
    servidor.use(http.get("*/api/yo", () => HttpResponse.json({ ...result.current.yo.data!, muestra_iva: false }), { once: true }));
    avisoDeOtraPestana("sim-dueno");
    await waitFor(() => expect(localStorage.getItem("micampo:sin-acceso:sim-dueno")).toBeNull());
    expect(result.current.yo.data?.muestra_iva).toBeFalsy();
    await act(async () => soltar());
    await waitFor(() => expect(result.current.yo.data?.muestra_iva).toBe(true));
  });
});
