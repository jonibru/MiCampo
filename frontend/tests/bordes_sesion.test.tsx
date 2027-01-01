// Bordes de sesión y permisos (RB-18, RNF-16): 401/403 en medio de una carga, ciclos de pedidos sin fin,
// datos de una sesión visibles en la siguiente, encargado contra la API.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrirDiaDeLluvia, abrirCarga, abrir, barra, salir } from "./abrir";
import { servidor } from "./preparar";

function contar(ruta: RegExp) {
  const pedidos: string[] = [];
  servidor.events.on("request:start", ({ request }) => {
    const p = new URL(request.url).pathname;
    if (ruta.test(p)) pedidos.push(`${request.method} ${p}`);
  });
  return pedidos;
}

const esperar = (ms: number) => new Promise((r) => setTimeout(r, ms));

const SIN_SESION = { error: "sin_sesion", mensaje: "Tu sesión venció. Volvé a entrar." };
const SIN_ACCESO = { error: "sin_acceso", mensaje: "Tu usuario no tiene acceso a ningún establecimiento." };

describe("ciclos de pedidos", () => {
  it("401 en todo (también en /api/yo): vuelve a Entrar y deja de pedir", async () => {
    const pedidos = contar(/^\/api\//);
    servidor.use(
      http.get("*/api/yo", () => HttpResponse.json(SIN_SESION, { status: 401 })),
      http.get("*/api/lluvias", () => HttpResponse.json(SIN_SESION, { status: 401 })),
    );
    abrir("dueno");
    await screen.findByRole("button", { name: "Entrar" });
    const antes = pedidos.length;
    await esperar(800);
    expect(pedidos.length).toBe(antes);
    expect(antes).toBeLessThanOrEqual(2);
  });

  it("401 sin cuerpo: también vuelve a Entrar sin ciclo", async () => {
    const pedidos = contar(/^\/api\//);
    servidor.use(http.get("*/api/lluvias", () => new HttpResponse(null, { status: 401 })));
    abrir("dueno");
    await screen.findByRole("button", { name: "Entrar" });
    const antes = pedidos.length;
    await esperar(800);
    expect(pedidos.length).toBe(antes);
  });

  it("403 sin_acceso en /api/yo no se vuelve a pedir en ciclo", async () => {
    const pedidos = contar(/^\/api\/yo$/);
    abrir("baja");
    await screen.findByText("Tu usuario no tiene acceso a ningún establecimiento.");
    await esperar(800);
    expect(pedidos.length).toBeLessThanOrEqual(1);
  });

  // Si /api/lluvias responde 403 sin_acceso pero /api/yo sigue en 200 (una baja que /api/yo todavía no ve, un
  // administrador con X-Establecimiento-Id más adelante): no hay ciclo de pedidos (yo, lluvias, yo y se frena)...
  it("403 sin_acceso en una lectura con /api/yo todavía en 200 no genera pedidos sin fin", async () => {
    const pedidos = contar(/^\/api\//);
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json(SIN_ACCESO, { status: 403 })));
    abrir("dueno");
    await screen.findByRole("heading", { name: "Lluvias" });
    await esperar(1500);
    // Dos veces la cuenta y las lluvias (las del mes y las del año), y una las labores y los campos.
    const antes = pedidos.length;
    expect(antes).toBeLessThanOrEqual(9);
    await esperar(800);
    expect(pedidos.length).toBe(antes);
  });

  // ...pero ERROR: alPerderAcceso (sesion.tsx:62-65) borra la consulta de lluvias mientras la pantalla la sigue
  // mirando; /api/yo vuelve bien y la lista queda en "Cargando…" para siempre, sin error ni Reintentar.
  it("403 sin_acceso en una lectura con /api/yo en 200: la lista no queda en Cargando para siempre", async () => {
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json(SIN_ACCESO, { status: 403 })));
    abrir("dueno");
    await screen.findByRole("heading", { name: "Lluvias" });
    await esperar(1500);
    expect(screen.queryByText("Cargando…")).not.toBeInTheDocument();
  });

  it("403 sin_permiso al leer no corta el acceso ni genera ciclo: muestra el mensaje", async () => {
    const pedidos = contar(/^\/api\//);
    servidor.use(http.get("*/api/lluvias", () =>
      HttpResponse.json({ error: "sin_permiso", mensaje: "No podés ver esto." }, { status: 403 })));
    abrir("encargado");
    // Uno en el resumen por zona y otro en el calendario.
    await waitFor(() => expect(screen.getAllByText(/No podés ver esto\./)).toHaveLength(2));
    const antes = pedidos.length;
    await esperar(800);
    expect(pedidos.length).toBe(antes);
    expect(screen.getByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
  });
});

describe("sesión que se corta en medio de una carga", () => {
  it("401 al revisar: vuelve a Entrar y no guarda nada", async () => {
    servidor.use(http.post("*/api/lluvias/revisar", () => HttpResponse.json(SIN_SESION, { status: 401 })));
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
    expect(estadoSimulada().lluvias).toHaveLength(3);
  });

  it("401 al anular: vuelve a Entrar, el diálogo desaparece y no anula", async () => {
    servidor.use(http.post("*/api/lluvias/:id/anular", () => HttpResponse.json(SIN_SESION, { status: 401 })));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirDiaDeLluvia(usuario, "mié 2/12");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm de lluvia general del mié 2/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByRole("button", { name: "Entrar" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(estadoSimulada().lluvias.every((l) => l.anulada_en === null)).toBe(true);
  });

  it("dado de baja con el diálogo de anular abierto: no anula y no queda nada a la vista", async () => {
    const { usuario } = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    // La suya (12,5 mm) es del 27/11: está en el mes anterior del calendario.
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    const detalle = await abrirDiaDeLluvia(usuario, "vie 27/11");
    await usuario.click(detalle.getByRole("button", { name: /Anular 12,5 mm/ }));
    estadoSimulada().usuarios["u-encargado"].activa = false;
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText("Tu usuario no tiene acceso a ningún establecimiento.");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByText(/Total del mes:/)).not.toBeInTheDocument();
    expect(estadoSimulada().lluvias.every((l) => l.anulada_en === null)).toBe(true);
  });
});

describe("datos entre sesiones (RB-18)", () => {
  it("lo escrito en el formulario y el mensaje de Listo no pasan a la sesión siguiente", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    await usuario.type(screen.getByLabelText("Milímetros"), "99");
    // Salir con la lluvia a medio cargar pide confirmación (no perder una carga, critique F1).
    await usuario.click(barra().getByRole("link", { name: "Más" }));
    await usuario.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Descartar y salir" }));
    await usuario.click(await screen.findByRole("button", { name: "Salir" }));
    await usuario.type(await screen.findByLabelText("Email"), "encargado@prueba.com");
    await usuario.type(screen.getByLabelText("Contraseña"), "una-clave-larga");
    await usuario.click(screen.getByRole("button", { name: "Entrar" }));
    await screen.findByRole("heading", { name: "Lluvias" });
    expect(await screen.findByLabelText("Milímetros")).toHaveValue("");
    expect(screen.queryByText(/Listo:/)).not.toBeInTheDocument();
  });

  it("al entrar como encargado después del dueño, no ve botones de anular de la sesión anterior", async () => {
    // Dos cargas del mismo día, para que el dueño vea ambos botones y el encargado solo el de la suya.
    estadoSimulada().lluvias.push(
      { id: "dic-pedro", fecha: "2026-12-01", decimos: 30, origen: "panel", creado_por: "u-encargado",
        creado_en: "2026-12-01T10:00:00-03:00", anulada_en: null, anulada_por: null, motivo_anulacion: null },
      { id: "dic-juan", fecha: "2026-12-01", decimos: 20, origen: "bot", creado_por: "u-dueno",
        creado_en: "2026-12-01T10:00:00-03:00", anulada_en: null, anulada_por: null, motivo_anulacion: null },
    );
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 30 mm");
    const detalleDueno = await abrirDiaDeLluvia(usuario, "mar 1/12");
    expect(detalleDueno.getAllByRole("button", { name: /^Anular/ })).toHaveLength(2);
    await usuario.click(detalleDueno.getByRole("button", { name: "Volver" }));
    await salir(usuario);
    await usuario.type(await screen.findByLabelText("Email"), "encargado@prueba.com");
    await usuario.type(screen.getByLabelText("Contraseña"), "una-clave-larga");
    await usuario.click(screen.getByRole("button", { name: "Entrar" }));
    await screen.findByRole("heading", { name: "Lluvias" });
    // La sesión nueva solo puede anular la carga propia.
    expect(screen.queryAllByRole("button", { name: /^Anular/ }).length).toBeLessThanOrEqual(1);
    await screen.findByText("Total del mes: 30 mm");
    const detalleEncargado = await abrirDiaDeLluvia(usuario, "mar 1/12");
    expect(detalleEncargado.getAllByRole("button", { name: /^Anular/ })).toHaveLength(1);
    expect(detalleEncargado.getByRole("button", { name: "Anular 3 mm de lluvia general del mar 1/12" })).toBeInTheDocument();
  });

  it("una respuesta lenta de la sesión anterior no reaparece después de salir", async () => {
    let soltar!: () => void;
    const lenta = new Promise<void>((r) => (soltar = r));
    const { usuario, consultas } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    servidor.use(http.get("*/api/lluvias", async () => { await lenta; return undefined; }, { once: true }));
    void consultas.invalidateQueries({ queryKey: ["lluvias"] });
    await salir(usuario);
    await screen.findByRole("button", { name: "Entrar" });
    soltar();
    await esperar(200);
    expect(consultas.getQueryCache().getAll()).toHaveLength(0);
  });
});

describe("permisos contra la API (no alcanza con ocultar el botón)", () => {
  async function pedir(token: string, metodo: string, ruta: string, cuerpo?: unknown) {
    return fetch(`${window.location.origin}${ruta}`, {
      method: metodo,
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
    });
  }

  it("el encargado no puede anular una ajena aunque mande el pedido a mano", async () => {
    const ajena = estadoSimulada().lluvias.find((l) => l.creado_por === "u-dueno")!;
    const r = await pedir("sim-encargado", "POST", `/api/lluvias/${ajena.id}/anular`, { motivo: null });
    expect(r.status).toBe(403);
    expect(await r.json()).toMatchObject({ error: "sin_permiso" });
    expect(ajena.anulada_en).toBeNull();
  });

  it("sin token o con token inventado: 401; dado de baja: 403 sin_acceso en todo", async () => {
    expect((await fetch(`${window.location.origin}/api/lluvias`)).status).toBe(401);
    expect((await pedir("inventado", "GET", "/api/lluvias")).status).toBe(401);
    expect((await pedir("sim-baja", "GET", "/api/lluvias")).status).toBe(403);
    expect((await pedir("sim-baja", "POST", "/api/lluvias", { fecha: "2026-12-03", mm: "5" })).status).toBe(403);
    expect(estadoSimulada().lluvias).toHaveLength(3);
  });

  it("anular dos veces la misma: la segunda da 404 y no cambia quién ni el motivo", async () => {
    const l = estadoSimulada().lluvias[0];
    expect((await pedir("sim-dueno", "POST", `/api/lluvias/${l.id}/anular`, { motivo: "Primera" })).status).toBe(204);
    const r = await pedir("sim-dueno", "POST", `/api/lluvias/${l.id}/anular`, { motivo: "Segunda" });
    expect(r.status).toBe(404);
    expect(l.motivo_anulacion).toBe("Primera");
  });

  it("el dueño ve todas como anulables y el encargado solo las suyas en la respuesta", async () => {
    const d = await (await pedir("sim-dueno", "GET", "/api/lluvias")).json();
    const e = await (await pedir("sim-encargado", "GET", "/api/lluvias")).json();
    expect(d.lluvias.every((l: { puede_anular: boolean }) => l.puede_anular)).toBe(true);
    expect(e.lluvias.filter((l: { puede_anular: boolean }) => l.puede_anular)).toHaveLength(1);
  });
});

describe("login", () => {
  it("doble Enter en Entrar no rompe nada y entra una vez", async () => {
    const { usuario } = abrir(null);
    await usuario.type(await screen.findByLabelText("Email"), "dueno@prueba.com");
    await usuario.type(screen.getByLabelText("Contraseña"), "una-clave-larga{Enter}{Enter}");
    expect(await screen.findByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
  });

  it("email con mayúsculas y espacios entra; contraseña de 7 caracteres no", async () => {
    const { usuario } = abrir(null);
    await usuario.type(await screen.findByLabelText("Email"), "  DUENO@prueba.com  ");
    await usuario.type(screen.getByLabelText("Contraseña"), "1234567");
    await usuario.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByText("El email o la contraseña no coinciden.")).toBeInTheDocument();
    await usuario.type(screen.getByLabelText("Contraseña"), "8");
    await usuario.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("heading", { name: "Lluvias" })).toBeInTheDocument();
  });
});
