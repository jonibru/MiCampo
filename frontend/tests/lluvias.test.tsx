// Pantalla de lluvias (RF-35): cargar, ver en el calendario del mes con su total y anular (RN-09), con las mismas
// validaciones y avisos que el bot.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrirDiaDeLluvia, abrirCarga, abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

// Estado inicial de la simulada (estado.ts), con hoy = 3/12/2026:
//   ayer (2/12)  25 mm   por WhatsApp, Juan (dueño)
//   27/11        12,5 mm en el panel, Pedro (encargado)
//   13/11        40 mm   por WhatsApp, Juan
// El calendario abre en diciembre: total del mes 25 mm. Noviembre: 52,5 mm.

function lista() {
  return screen.getByRole("list", { name: "Días con lluvia registrada" });
}

function contarPedidos(metodo: string, ruta: RegExp) {
  const pedidos: Request[] = [];
  servidor.events.on("request:start", ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) pedidos.push(request.clone());
  });
  return pedidos;
}

describe("ver lluvias", () => {
  it("muestra una fila por día con su lluvia, y el mes anterior trae las suyas", async () => {
    const { usuario } = abrir("dueno");
    expect(await screen.findByText("Total del mes: 25 mm")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "diciembre 2026" })).toBeInTheDocument();
    let items = within(lista()).getAllByRole("listitem");
    expect(items).toHaveLength(1);
    expect(items[0]).toHaveTextContent(/mié 2\/12.*25 mm/);
    expect(items[0]).not.toHaveTextContent(/Juan Pérez|WhatsApp/);

    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(await screen.findByText("Total del mes: 52,5 mm")).toBeInTheDocument();
    items = within(lista()).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent(/vie 27\/11.*12,5 mm/);
    expect(items[0]).not.toHaveTextContent(/Pedro Gómez|en el panel/);
    expect(items[1]).toHaveTextContent(/vie 13\/11.*40 mm/);
  });

  it("un mes sin lluvias lo dice, con total 0", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByText("Total del mes: 52,5 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    expect(await screen.findByText("No hay lluvias cargadas este mes.")).toBeInTheDocument();
    expect(screen.getByText("Total del mes: 0 mm")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "octubre 2026" })).toBeInTheDocument();
  });
});

describe("datos que pueden faltar", () => {
  it("muestra el día y su detalle con datos antiguos, sin nombre ni origen", async () => {
    servidor.use(http.get("*/api/lluvias", () => HttpResponse.json({
      desde: "2026-12-01", hasta: "2026-12-31", total_mm: "5.0",
      lluvias: [{ id: "x", fecha: HOY, mm: "5.0", origen: "bot", creado_por: { id: "otro", nombre: null },
        creado_en: "2026-12-03T10:00:00-03:00", puede_anular: false }],
    })));
    const { usuario } = abrir("encargado");
    const detalle = await abrirDiaDeLluvia(usuario, "jue 3/12");
    expect(detalle.getByText("Lluvia general · 5 mm")).toBeInTheDocument();
    expect(detalle.queryByText(/otra persona|WhatsApp/)).not.toBeInTheDocument();
  });
});

describe("cargar una lluvia", () => {
  it("'1.000' es ambiguo (¿mil o uno?): pide aclararlo y no manda nada", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias/);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "1.000");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(screen.getByText("¿1.000 son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.")).toBeInTheDocument();
    expect(posts).toHaveLength(0);
  });

  it("guarda fecha y mm, avisa que quedó y actualiza la lista, el total y el calendario", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");

    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "12,5");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));

    expect(await screen.findByText("Listo: 12,5 mm el jue 3/12.")).toBeInTheDocument();
    expect(await screen.findByText("Total del mes: 37,5 mm")).toBeInTheDocument();
    expect(within(lista()).getAllByRole("listitem")[0]).toHaveTextContent(/jue 3\/12.*12,5 mm/);
    expect(screen.getByRole("button", { name: "jueves 3: 12,5 mm" })).toBeInTheDocument();
    expect(screen.getByLabelText("Milímetros")).toHaveValue("");

    // Viaja como texto con punto decimal, nunca como número de coma flotante.
    expect(posts).toHaveLength(1);
    expect(await posts[0].json()).toEqual({ fecha: HOY, mm: "12.5" });
    const guardada = estadoSimulada().lluvias.at(-1)!;
    expect(guardada).toMatchObject({ fecha: HOY, decimos: 125, origen: "panel", creado_por: "u-dueno" });
  });

  it("la fecha arranca en hoy; Ayer la cambia de un toque", async () => {
    const { usuario } = abrir("encargado");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    expect(screen.getByLabelText("Fecha de la lluvia")).toHaveValue(HOY);
    expect(screen.getByRole("button", { name: "Hoy" })).toHaveAttribute("aria-pressed", "true");
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    expect(screen.getByLabelText("Fecha de la lluvia")).toHaveValue("2026-12-02");
    expect(screen.getByLabelText("Fecha de la lluvia")).toHaveAttribute("max", HOY);
  });

  it("si ese día ya hay mm cargados, avisa como el bot y deja corregir sin guardar", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    await usuario.type(screen.getByLabelText("Milímetros"), "25");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));

    expect(await screen.findByText("Ojo: ese día ya hay 25 mm cargados.")).toBeInTheDocument();
    expect(screen.getByText("¿Guardás 25 mm el mié 2/12 igual?")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Corregir" }));

    expect(screen.queryByText(/ya hay 25 mm/)).not.toBeInTheDocument();
    expect(estadoSimulada().lluvias).toHaveLength(3);
    expect(screen.getByLabelText("Milímetros")).toHaveValue("25");
  });

  it("con el aviso, Guardar igual la guarda", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirCarga(usuario);
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    await usuario.type(screen.getByLabelText("Milímetros"), "5");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await usuario.click(await screen.findByRole("button", { name: "Guardar igual" }));

    expect(await screen.findByText("Listo: 5 mm el mié 2/12.")).toBeInTheDocument();
    expect(estadoSimulada().lluvias).toHaveLength(4);
    expect(await screen.findByRole("button", { name: "miércoles 2: 30 mm" })).toBeInTheDocument();
  });

  it("sin mm, pide el dato sin mandar nada", async () => {
    const pedidos = contarPedidos("POST", /^\/api\/lluvias/);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(screen.getByText("Escribí los mm, por ejemplo 25 o 12,5.")).toBeInTheDocument();
    expect(screen.getByLabelText("Milímetros")).toHaveAttribute("aria-invalid", "true");
    await usuario.type(screen.getByLabelText("Milímetros"), "mucho");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(screen.getByText("Escribí los mm, por ejemplo 25 o 12,5.")).toBeInTheDocument();
    expect(pedidos).toHaveLength(0);
  });

  it.each([
    ["-3", "Los mm no pueden ser negativos."],
    ["1000,1", "No puede haber más de 1000 mm en una lluvia."],
  ])("los mm %s los rechaza el backend y el error queda en el campo", async (mm, mensaje) => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), mm);
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText(mensaje)).toBeInTheDocument();
    expect(screen.getByLabelText("Milímetros")).toHaveAttribute("aria-invalid", "true");
    expect(estadoSimulada().lluvias).toHaveLength(3);
  });

  it("una fecha futura la rechaza el backend y el error queda en la fecha", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    const fecha = screen.getByLabelText("Fecha de la lluvia");
    await usuario.clear(fecha);
    await usuario.type(fecha, "2026-12-04");
    await usuario.type(screen.getByLabelText("Milímetros"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("La fecha de la lluvia no puede ser futura.")).toBeInTheDocument();
    expect(fecha).toHaveAttribute("aria-invalid", "true");
    expect(estadoSimulada().lluvias).toHaveLength(3);
  });

  it("dos toques seguidos en Guardar cargan una sola lluvia (RNF-01)", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    const boton = screen.getByRole("button", { name: "Guardar lluvia" });
    await usuario.dblClick(boton);
    await screen.findByText("Listo: 8 mm el jue 3/12.");
    expect(posts).toHaveLength(1);
    expect(estadoSimulada().lluvias).toHaveLength(4);
  });

  it("si se corta la señal al guardar, avisa que puede haber quedado y no reintenta solo (una carga nunca se duplica)", async () => {
    const posts = contarPedidos("POST", /^\/api\/lluvias$/);
    servidor.use(http.post("*/api/lluvias", () => HttpResponse.error()));
    const { usuario } = abrir("dueno");
    await screen.findByText(/Total del mes:/);
    await abrirCarga(usuario);
    await usuario.type(screen.getByLabelText("Milímetros"), "8");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("No sabemos si se guardó: se cortó la conexión. Fijate en la lista antes de volver a cargarla.")).toBeInTheDocument();
    expect(posts).toHaveLength(1);
    // Lo escrito queda, para volver a intentar.
    expect(screen.getByLabelText("Milímetros")).toHaveValue("8");
  });
});

describe("anular una lluvia (RN-09)", () => {
  it("el Anular del detalle es discreto y el rojo queda para confirmar", async () => {
    const { usuario } = abrir("dueno");
    const detalle = await abrirDiaDeLluvia(usuario, "mié 2/12");
    const boton = detalle.getByRole("button", { name: "Anular 25 mm de lluvia general del mié 2/12" });
    expect(boton).toHaveClass("anular");
    expect(boton).not.toHaveClass("boton");
    await usuario.click(boton);
    const confirmacion = within(screen.getByRole("dialog", { name: /^¿Anular/ }));
    expect(confirmacion.getByRole("button", { name: "Anular" })).toHaveClass("boton--principal", "boton--peligro");
  });

  it("el dueño anula cualquiera; no se borra: queda anulada con quién y el motivo", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByText("Total del mes: 52,5 mm");
    await abrirDiaDeLluvia(usuario, "vie 27/11");
    await usuario.click(screen.getByRole("button", { name: "Anular 12,5 mm de lluvia general del vie 27/11" }));

    const dialogo = screen.getByRole("dialog", { name: "¿Anular 12,5 mm de lluvia general del vie 27/11?" });
    await usuario.type(within(dialogo).getByLabelText("Motivo (opcional)"), "Estaba repetida");
    await usuario.click(within(dialogo).getByRole("button", { name: "Anular" }));

    expect(await screen.findByText("Total del mes: 40 mm")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: /^¿Anular/ })).not.toBeInTheDocument();
    expect(within(lista()).getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "viernes 27: sin lluvia" })).toBeInTheDocument();
    const anulada = estadoSimulada().lluvias.find((l) => l.decimos === 125)!;
    expect(anulada).toMatchObject({ anulada_por: "u-dueno", motivo_anulacion: "Estaba repetida" });
    expect(estadoSimulada().lluvias).toHaveLength(3);
  });

  it("un motivo en blanco va nulo, nunca vacío", async () => {
    const posts = contarPedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirDiaDeLluvia(usuario, "mié 2/12");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm de lluvia general del mié 2/12" }));
    const dialogo = screen.getByRole("dialog");
    await usuario.type(within(dialogo).getByLabelText("Motivo (opcional)"), "   ");
    await usuario.click(within(dialogo).getByRole("button", { name: "Anular" }));
    await screen.findByText("Total del mes: 0 mm");
    expect(await posts[0].json()).toEqual({ motivo: null });
  });

  it("Volver cierra sin anular", async () => {
    const { usuario } = abrir("dueno");
    await screen.findByText("Total del mes: 25 mm");
    await abrirDiaDeLluvia(usuario, "mié 2/12");
    await usuario.click(screen.getByRole("button", { name: "Anular 25 mm de lluvia general del mié 2/12" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    expect(screen.getByRole("dialog", { name: "Lluvias del mié 2/12" })).toBeInTheDocument();
    expect(estadoSimulada().lluvias.every((l) => l.anulada_en === null)).toBe(true);
  });

  it("el encargado solo puede anular las suyas", async () => {
    const { usuario } = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    // Diciembre: solo la de Juan.
    expect(within(lista()).getAllByRole("listitem")).toHaveLength(1);
    const ayer = await abrirDiaDeLluvia(usuario, "mié 2/12");
    expect(ayer.queryByRole("button", { name: /^Anular/ })).not.toBeInTheDocument();
    await usuario.click(ayer.getByRole("button", { name: "Volver" }));
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    await screen.findByText("Total del mes: 52,5 mm");
    const propia = await abrirDiaDeLluvia(usuario, "vie 27/11");
    expect(propia.getByRole("button", { name: /Anular/ })).toBeInTheDocument();
    await usuario.click(propia.getByRole("button", { name: "Volver" }));
    const ajena = await abrirDiaDeLluvia(usuario, "vie 13/11");
    expect(ajena.queryByRole("button", { name: /Anular/ })).not.toBeInTheDocument();
  });

  it("si el backend rechaza la anulación, muestra por qué y no cierra", async () => {
    servidor.use(http.post("*/api/lluvias/:id/anular", () =>
      HttpResponse.json({ error: "sin_permiso", mensaje: "Solo podés anular las lluvias que cargaste vos." }, { status: 403 })));
    const { usuario } = abrir("encargado");
    await screen.findByText("Total del mes: 25 mm");
    await usuario.click(screen.getByRole("button", { name: "Mes anterior" }));
    const detalle = await abrirDiaDeLluvia(usuario, "vie 27/11");
    await usuario.click(detalle.getByRole("button", { name: /Anular 12,5 mm/ }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await within(screen.getByRole("dialog")).findByText("Solo podés anular las lluvias que cargaste vos.")).toBeInTheDocument();
    await waitFor(() => expect(estadoSimulada().lluvias.every((l) => l.anulada_en === null)).toBe(true));
  });
});
