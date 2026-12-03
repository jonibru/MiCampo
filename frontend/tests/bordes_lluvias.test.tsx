// Bordes de la pantalla de lluvias: entradas raras, duplicados (RNF-01), medianoche (RB-25), lo que se ve contra
// lo que se guarda, el diálogo de anular (RN-09) y datos viejos en pantalla.
import { act, screen, waitFor, within } from "@testing-library/react";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { aDecimos } from "../src/api/simulada/estado";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

function lista() {
  return screen.getByRole("list", { name: "Lluvias cargadas" });
}

function contarPedidos(metodo: string, ruta: RegExp) {
  const pedidos: Request[] = [];
  servidor.events.on("request:start", ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) pedidos.push(request.clone());
  });
  return pedidos;
}

/** Una promesa que el test suelta cuando quiere: para respuestas lentas. */
function compuerta() {
  let soltar!: () => void;
  const abierta = new Promise<void>((r) => (soltar = r));
  return { abierta, soltar };
}

/** Guarda en la simulada como lo haría el backend (para simular que guardó y la respuesta se perdió). */
function guardarComoElBackend(cuerpo: { fecha: string; mm: string }) {
  estadoSimulada().lluvias.push({
    id: `perdida-${estadoSimulada().lluvias.length}`, fecha: cuerpo.fecha, decimos: aDecimos(cuerpo.mm)!, origen: "panel",
    creado_por: "u-dueno", creado_en: new Date().toISOString(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
  });
}

async function cargar(mm: string) {
  const r = abrir("dueno");
  await screen.findByText("Total: 77,5 mm");
  await r.usuario.type(screen.getByLabelText("Milímetros"), mm);
  await r.usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
  return r;
}

describe("mm raros escritos en el panel", () => {
  it.each([
    ["0,05", "0,1", 1],
    ["999,95", "1.000", 10000],
    ["0000012,50", "12,5", 125],
    ["0", "0", 0],
  ])("%s se guarda redondeado como en el backend (%s mm)", async (mm, mostrado, decimos) => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    await cargar(mm);
    expect(await screen.findByText(`Listo: ${mostrado} mm el jue 3/12.`)).toBeInTheDocument();
    expect(estadoSimulada().lluvias.at(-1)!.decimos).toBe(decimos);
    // Viaja como texto, nunca como número de JSON.
    expect(typeof ((await posts[0].json()) as { mm: unknown }).mm).toBe("string");
  });

  it.each(["   ", "+5", "٣", "1_000", "1e2", "5,"])("%j no se manda: pide los mm", async (mm) => {
    const pedidos = contarPedidos("POST", /^\/api\/lluvias/);
    await cargar(mm);
    expect(screen.getByText("Escribí los mm, por ejemplo 25 o 12,5.")).toBeInTheDocument();
    expect(screen.getByLabelText("Milímetros")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Milímetros")).toHaveAccessibleDescription("Escribí los mm, por ejemplo 25 o 12,5.");
    expect(pedidos).toHaveLength(0);
  });

  it("un número gigante lo rechaza el backend y no se guarda", async () => {
    await cargar("9".repeat(300));
    expect(await screen.findByText("No puede haber más de 1000 mm en una lluvia.")).toBeInTheDocument();
    expect(estadoSimulada().lluvias).toHaveLength(3);
  });

  it("1000,05 redondea a 1000,1 y se rechaza (borde del máximo)", async () => {
    await cargar("1000,05");
    expect(await screen.findByText("No puede haber más de 1000 mm en una lluvia.")).toBeInTheDocument();
  });

  it("'1.000' (mil con punto de miles) no se guarda en silencio como 1 mm", async () => {
    await cargar("1.000");
    await screen.findByText(/Listo:|Escribí los mm|más de 1000|son miles/);
    // Pasa: se guarda 1 mm ("Listo: 1 mm el jue 3/12."). El panel mismo muestra 1000 como "1.000".
    expect(estadoSimulada().lluvias.at(-1)!.decimos).not.toBe(10);
  });
});

describe("fecha", () => {
  it("con la fecha vacía, pide la fecha sin mandar nada y la marca", async () => {
    const pedidos = contarPedidos("POST", /^\/api\/lluvias/);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    await usuario.clear(screen.getByLabelText("Fecha de la lluvia"));
    await usuario.type(screen.getByLabelText("Milímetros"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(screen.getByText("Elegí la fecha de la lluvia.")).toBeInTheDocument();
    expect(screen.getByLabelText("Fecha de la lluvia")).toHaveAttribute("aria-invalid", "true");
    expect(pedidos).toHaveLength(0);
  });

  it("una fecha inválida (30/2) no llega al backend", async () => {
    const pedidos = contarPedidos("POST", /^\/api\/lluvias/);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    const fecha = screen.getByLabelText("Fecha de la lluvia");
    await usuario.clear(fecha);
    await usuario.type(fecha, "2026-02-30");
    await usuario.type(screen.getByLabelText("Milímetros"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(pedidos).toHaveLength(0);
  });

  it("a las 23:59 la fecha es la del día; el 'hoy' de Argentina manda aunque en UTC ya sea mañana", async () => {
    vi.setSystemTime(new Date("2026-12-03T23:59:00-03:00"));
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    expect(screen.getByLabelText("Fecha de la lluvia")).toHaveValue("2026-12-03");
    await usuario.type(screen.getByLabelText("Milímetros"), "3");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Listo: 3 mm el jue 3/12.");
    expect(estadoSimulada().lluvias.at(-1)!.fecha).toBe("2026-12-03");
  });

  // ERROR (RB-25): la fecha del formulario se fija al abrir la pantalla. Si queda abierta y se pasa la medianoche,
  // la carga va al día anterior aunque la persona nunca eligió fecha (el botón resaltado pasa de "Hoy" a "Ayer").
  it("si la pantalla quedó abierta y pasó la medianoche, la fecha por defecto sigue siendo hoy", async () => {
    vi.setSystemTime(new Date("2026-12-03T23:59:30-03:00"));
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    vi.setSystemTime(new Date("2026-12-04T00:00:30-03:00"));
    estadoSimulada().hoy = "2026-12-04";
    await usuario.type(screen.getByLabelText("Milímetros"), "7");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(/Listo:/);
    expect(estadoSimulada().lluvias.at(-1)!.fecha).toBe("2026-12-04");
  });
});

describe("duplicados (RNF-01)", () => {
  it("Enter tres veces seguidas carga una sola lluvia", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    await usuario.type(screen.getByLabelText("Milímetros"), "8{Enter}{Enter}{Enter}");
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    expect(posts).toHaveLength(1);
    expect(estadoSimulada().lluvias).toHaveLength(4);
  });

  it("doble toque en Guardar igual carga una sola", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    await usuario.type(screen.getByLabelText("Milímetros"), "5");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await usuario.dblClick(await screen.findByRole("button", { name: "Guardar igual" }));
    await screen.findByText("Listo: 5 mm el mié 2/12.");
    expect(posts).toHaveLength(1);
  });

  it("doble toque en Anular manda un solo pedido", async () => {
    const posts = contarPedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm del mié 2/12" }));
    await usuario.dblClick(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText("Total: 52,5 mm");
    expect(posts).toHaveLength(1);
  });

  it("con la respuesta lenta, tocar Guardar muchas veces manda una sola carga", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    const c = compuerta();
    servidor.use(http.post("*/api/lluvias", async () => { await c.abierta; return undefined; }));
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    const boton = screen.getByRole("button", { name: "Guardar lluvia" });
    await usuario.click(boton);
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Guardando…" })).toBeDisabled();
    await usuario.click(screen.getByRole("button", { name: "Guardando…" }));
    await usuario.keyboard("{Enter}");
    c.soltar();
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    expect(posts).toHaveLength(1);
  });

  it("si la respuesta se pierde después de guardar, al reintentar la revisión avisa que ese día ya hay mm", async () => {
    // El backend guardó, pero la respuesta no llegó (se cortó la señal). El panel no tiene clave de idempotencia:
    // lo único que frena el duplicado es el aviso de la revisión.
    servidor.use(
      http.post("*/api/lluvias", async ({ request }) => {
        guardarComoElBackend((await request.json()) as { fecha: string; mm: string });
        return HttpResponse.error();
      }, { once: true }),
    );
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("No sabemos si se guardó: se cortó la conexión. Fijate en la lista antes de volver a cargarla.");
    expect(estadoSimulada().lluvias).toHaveLength(4);
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("Ojo: ese día ya hay 8 mm cargados.")).toBeInTheDocument();
    expect(estadoSimulada().lluvias).toHaveLength(4);
  });
});

describe("lo que se ve es lo que se guarda", () => {
  // ERROR: con el aviso a la vista, los campos siguen editables. Si la persona cambia los mm (o la fecha) y toca
  // "Guardar igual", se guarda lo revisado antes, no lo que muestra el campo; después el campo se vacía.
  it("con el aviso abierto, cambiar los mm no deja guardar el valor viejo", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    const mm = screen.getByLabelText("Milímetros");
    await usuario.type(mm, "25");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByRole("button", { name: "Guardar igual" });
    await usuario.clear(mm);
    await usuario.type(mm, "30");
    const igual = screen.queryByRole("button", { name: "Guardar igual" });
    if (igual) await usuario.click(igual);
    await waitFor(() => expect(screen.queryByText(/Guardando/)).not.toBeInTheDocument());
    // Esperado: o se guardan 30, o el aviso se cierra al cambiar el dato y no se guarda nada todavía.
    expect(estadoSimulada().lluvias.some((l) => l.decimos === 250 && l.fecha === "2026-12-02" && l.origen === "panel")).toBe(false);
  });

  it("con el aviso abierto, tocar Hoy no deja guardar en la fecha vieja", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total:/);
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    await usuario.type(screen.getByLabelText("Milímetros"), "5");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByRole("button", { name: "Guardar igual" });
    await usuario.click(screen.getByRole("button", { name: "Hoy" }));
    const igual = screen.queryByRole("button", { name: "Guardar igual" });
    if (igual) await usuario.click(igual);
    await waitFor(() => expect(screen.queryByText(/Guardando/)).not.toBeInTheDocument());
    expect(estadoSimulada().lluvias.filter((l) => l.origen === "panel" && l.fecha === "2026-12-02" && l.decimos === 50)).toHaveLength(0);
  });

  // ERROR: al cambiar de período, mientras llega la respuesta se muestra el total del período anterior con el botón
  // del nuevo ya marcado y sin ningún indicador (placeholderData). Con señal lenta, "1 año" muestra el total de 30 días.
  it("al cambiar de período no muestra el total del período anterior como si fuera el nuevo", async () => {
    estadoSimulada().lluvias.push({
      id: "vieja", fecha: "2026-06-10", decimos: 100, origen: "panel", creado_por: "u-dueno",
      creado_en: "2026-06-10T10:00:00-03:00", anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    const c = compuerta();
    servidor.use(http.get("*/api/lluvias", async () => { await c.abierta; return undefined; }));
    await usuario.click(screen.getByRole("button", { name: "1 año" }));
    try {
      expect(screen.getByRole("button", { name: "1 año" })).toHaveAttribute("aria-pressed", "true");
      expect(screen.queryByText("Total: 77,5 mm")).not.toBeInTheDocument();
    } finally {
      c.soltar();
    }
  });

  it("'Elegir fechas' con desde posterior a hasta: no muestra lluvias y dice por qué", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Elegir fechas" }));
    const desde = screen.getByLabelText("Desde");
    await usuario.clear(desde);
    await usuario.type(desde, "2026-12-03");
    const hasta = screen.getByLabelText("Hasta");
    await usuario.clear(hasta);
    await usuario.type(hasta, "2026-11-01");
    // No se pide nada: se dice el problema con el texto del backend.
    expect(await screen.findByText("La fecha desde no puede ser posterior a la fecha hasta.")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Lluvias cargadas" })).not.toBeInTheDocument();
  });

  // ERROR/DIVERGENCIA: al borrar "Desde", el panel manda desde= (vacío) y la simulada lo toma como "sin límite":
  // muestra TODA la historia con el campo Desde vacío. El contrato no define desde vacío; el backend real con
  // FastAPI y date lo rechazaría (422) y la pantalla mostraría un error con un Reintentar que no sirve.
  it("con 'Desde' vacío no manda desde= vacío (o lo trata como el contrato: 30 días)", async () => {
    const gets = contarPedidos("GET", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Elegir fechas" }));
    await usuario.clear(screen.getByLabelText("Desde"));
    // Con Desde vacío no se pide nada: se pide completar la fecha.
    expect(await screen.findByText("Elegí las dos fechas.")).toBeInTheDocument();
    expect(gets.every((g) => new URL(g.url).searchParams.get("desde") !== "")).toBe(true);
  });
});

describe("anular: bordes", () => {
  it("el encargado anula una suya recién cargada", async () => {
    const { usuario } = abrir("encargado");
    await screen.findByText("Total: 77,5 mm");
    await usuario.type(screen.getByLabelText("Milímetros"), "4");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText("Total: 81,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Anular 4 mm del jue 3/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText("Total: 77,5 mm")).toBeInTheDocument();
    expect(estadoSimulada().lluvias.at(-1)).toMatchObject({ anulada_por: "u-encargado", motivo_anulacion: null });
  });

  it("motivo con tildes y espacios de más se guarda recortado", async () => {
    const posts = contarPedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm del mié 2/12" }));
    await usuario.type(within(screen.getByRole("dialog")).getByLabelText("Motivo (opcional)"), "  Cargó Pedro, ¡repetida!  ");
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await screen.findByText("Total: 52,5 mm");
    expect(await posts[0].json()).toEqual({ motivo: "Cargó Pedro, ¡repetida!" });
  });

  // ERROR: si otra persona (o el bot) ya la anuló, el backend responde 404 y el diálogo lo dice, pero la lista no se
  // actualiza: al volver sigue mostrando la lluvia y el total la sigue sumando (hasta 30 s o un cambio de foco).
  it("si ya estaba anulada por otro, al volver la lista y el total se actualizan", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    const l = estadoSimulada().lluvias.find((x) => x.decimos === 250)!;
    l.anulada_en = "2026-12-03T14:00:00-03:00";
    l.anulada_por = "u-encargado";
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm del mié 2/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await within(screen.getByRole("dialog")).findByText("La lluvia no existe o ya está anulada.");
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    expect(await screen.findByText("Total: 52,5 mm", {}, { timeout: 1500 })).toBeInTheDocument();
  });

  it("Escape cierra el diálogo sin anular", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm del mié 2/12" }));
    expect(screen.getByRole("dialog")).toHaveFocus();
    await usuario.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(estadoSimulada().lluvias.every((l) => l.anulada_en === null)).toBe(true);
  });

  // ERROR: mientras se anula, "Volver" está deshabilitado pero Escape y el toque en el fondo cierran el diálogo.
  // La persona cree que canceló y la anulación igual se hace (y si falla, el error no se ve).
  it("mientras se está anulando, Escape no cierra el diálogo (como Volver, que está deshabilitado)", async () => {
    const c = compuerta();
    servidor.use(http.post("*/api/lluvias/:id/anular", async () => { await c.abierta; return undefined; }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm del mié 2/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" })).toBeDisabled();
    await usuario.keyboard("{Escape}");
    try {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    } finally {
      c.soltar();
    }
  });

  // ERROR (accesibilidad): al cerrar el diálogo el foco no vuelve al botón que lo abrió; queda en el body.
  it("al cerrar con Volver, el foco vuelve al botón Anular de esa lluvia", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    const boton = screen.getByRole("button", { name: "Anular 25 mm del mié 2/12" });
    await usuario.click(boton);
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    expect(boton).toHaveFocus();
  });

  // ERROR (accesibilidad/uso): Dialogo vuelve a enfocar su contenedor cada vez que la lista se vuelve a dibujar
  // (alCerrar es una función nueva en cada render y está en las dependencias del efecto). Si entra una lluvia por el
  // bot mientras la persona escribe el motivo, el foco salta y lo que sigue escribiendo se pierde.
  it("si la lista se actualiza mientras se escribe el motivo, el foco no se va del campo", async () => {
    const { usuario, consultas } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm del mié 2/12" }));
    const motivo = within(screen.getByRole("dialog")).getByLabelText("Motivo (opcional)");
    await usuario.click(motivo);
    await usuario.type(motivo, "Repe");
    // Llega una lluvia por WhatsApp y la lista se refresca (como al volver a la pestaña).
    estadoSimulada().lluvias.push({
      id: "por-bot", fecha: HOY, decimos: 30, origen: "bot", creado_por: "u-encargado",
      creado_en: "2026-12-03T14:59:00-03:00", anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    await act(() => consultas.invalidateQueries({ queryKey: ["lluvias"] }));
    await screen.findByText("Total: 80,5 mm");
    expect(motivo).toHaveFocus();
  });
});

describe("respuestas lentas o raras al leer", () => {
  it("un 500 sin cuerpo al leer se reintenta y, si se arregla, muestra la lista", async () => {
    let veces = 0;
    servidor.use(http.get("*/api/lluvias", () => (++veces === 1 ? new HttpResponse(null, { status: 500 }) : undefined)));
    abrir("dueno");
    expect(await screen.findByText("Total: 77,5 mm", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(veces).toBe(2);
  });

  it("un 500 que sigue: tres intentos en total y después un mensaje en castellano con Reintentar", async () => {
    let veces = 0;
    servidor.use(http.get("*/api/lluvias", () => { veces++; return new HttpResponse("<h1>Bad Gateway</h1>", { status: 502 }); }));
    abrir("dueno");
    expect(await screen.findByText(/Algo falló del lado del sistema/, {}, { timeout: 6000 })).toBeInTheDocument();
    expect(veces).toBe(3);
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  // ERROR: una respuesta 200 que no es JSON (un portal cautivo de wifi, un proxy) rompe con un SyntaxError del
  // navegador, en inglés, que se muestra tal cual. No es ErrorApi, así que tampoco se reintenta.
  it("un 200 que no es JSON muestra el mensaje común, no un error técnico en inglés", async () => {
    servidor.use(http.get("*/api/lluvias", () => new HttpResponse("<html>Iniciá sesión en el wifi</html>", { status: 200, headers: { "Content-Type": "text/html" } })));
    abrir("dueno");
    await screen.findByRole("button", { name: "Reintentar" }, { timeout: 6000 });
    expect(screen.getByRole("alert")).toHaveTextContent(/Algo falló|No hay conexión/);
  });

  // ERROR (RNF-01): si el guardado llega al backend pero la respuesta 201 no se puede leer, el panel muestra un
  // error técnico, conserva los mm para "volver a intentar" y no refresca la lista: la persona no ve que quedó.
  it("si guardó pero la respuesta no se pudo leer, no muestra un error técnico y refresca la lista", async () => {
    servidor.use(http.post("*/api/lluvias", async ({ request }) => {
      guardarComoElBackend((await request.json()) as { fecha: string; mm: string });
      return new HttpResponse("ok", { status: 201, headers: { "Content-Type": "text/plain" } });
    }, { once: true }));
    const { usuario } = abrir("dueno");
    await screen.findByText("Total: 77,5 mm");
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByRole("alert");
    expect(estadoSimulada().lluvias).toHaveLength(4);
    expect(screen.getByRole("alert")).not.toHaveTextContent(/JSON|token|Unexpected/i);
    expect(await screen.findByText("Total: 85,5 mm", {}, { timeout: 1500 })).toBeInTheDocument();
  });

  it("respuesta lenta del listado: muestra Cargando y después los datos", async () => {
    servidor.use(http.get("*/api/lluvias", async () => { await delay(400); return undefined; }));
    abrir("dueno");
    await screen.findByRole("heading", { name: "Lluvias" });
    expect(screen.getByText("Cargando…")).toBeInTheDocument();
    expect(await screen.findByText("Total: 77,5 mm")).toBeInTheDocument();
    expect(within(lista()).getAllByRole("listitem")).toHaveLength(3);
  });
});
