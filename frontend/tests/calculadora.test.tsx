// ¿Cuánto me deja? (mejoras de diciembre, punto 2; RB-18, RN-29): la lista de lotes, la calculadora de cada uno y con cuántos
// kilos se paga una orden del plaguero. Es un margen: la ve quien ve todo y la guarda solo el dueño.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DatosCalculadora, ProyeccionGuardada } from "../src/api/tipos";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { enLaCompu } from "./datos";
import { HOY, servidor } from "./preparar";

type Usuario = ReturnType<typeof abrir>["usuario"];
const GUARDADA: ProyeccionGuardada = {
  malo: "1500", normal: "2200", bueno: "2800", falta_gastar: "120", gastos_a_mano: null, cosecha: "45", campo: "alquilado_kg", alquiler: "400",
};

/** El lote del diseño: Lote 1 con 80 ha de soja y US$ 84,65 por ha gastados, sin nada incompleto. */
function ejemplo({ guardada, precio = false }: { guardada?: Partial<ProyeccionGuardada> & { gastado_al_guardar?: string }; precio?: boolean } = {}) {
  const e = estadoSimulada();
  const lote = e.lotes.find((l) => l.id === "lo-1")!;
  lote.ha_limpias = lote.ciclo!.ha_limpias = "80.00";
  e.labores = e.labores.filter((l) => l.id === "la-1");
  Object.assign(e.labores[0].costos, { costo_servicio_usd: "6772.00", costo_insumos_usd: "0.00", costo_total_usd: "6772.00" });
  if (precio || guardada) e.granos["cu-1"] = { precio: "300", flete: "55" };
  if (guardada) e.proyecciones["ci-1"] = { ...GUARDADA, gastado_al_guardar: "84.65", ...guardada };
  return e;
}

/** Siembra el Lote 3 con otra soja, para probar lo que comparten los lotes de un grano. */
function otroLoteDeSoja() {
  estadoSimulada().lotes.find((l) => l.id === "lo-3")!.ciclo =
    { id: "ci-3", estado: "abierto", nombre: "Soja 2026/27", cultivo: { id: "cu-1", nombre: "Soja" }, fecha_inicio: HOY, ha_limpias: "50.00" };
}

function pedidos(metodo: string, ruta: RegExp) {
  const vistos: unknown[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) vistos.push(await request.clone().json().catch(() => null));
  });
  return vistos;
}

const campo = (nombre: string) => screen.getByLabelText(nombre);
const boton = (nombre: string) => screen.getByRole("button", { name: nombre });
async function poner(u: Usuario, nombre: string, valor: string) {
  await u.clear(campo(nombre));
  if (valor) await u.type(campo(nombre), valor);
}
const tabla = () => within(screen.getByRole("table", { name: "Si el rinde es" }));
/** Los tres importes de un renglón: malo, normal y bueno. */
const renglon = (titulo: RegExp) => {
  const grupo = tabla().getByRole("rowheader", { name: titulo }).closest("tbody")!;
  return [...grupo.querySelectorAll("td")].map((c) => c.textContent);
};
const paraNoPerder = () => screen.getByText("Para no perder").nextElementSibling!.textContent;

async function abrirCalculadora(rol: "dueno" | "encargado" = "dueno", id = "lo-1") {
  const vista = abrir(rol, `/cuanto-me-deja/${id}`);
  await screen.findByRole("textbox", { name: "Rinde malo, en kilos por ha" });
  return vista;
}

async function llenar(u: Usuario) {
  await poner(u, "Rinde malo, en kilos por ha", "1500");
  await poner(u, "Rinde normal, en kilos por ha", "2200");
  await poner(u, "Rinde bueno, en kilos por ha", "2800");
  await poner(u, "Precio de venta en US$ por tonelada", "300");
  await poner(u, "Flete y comisión en US$ por tonelada", "55");
  await poner(u, "Falta gastar en US$ por ha", "120");
  await poner(u, "Cosecha en US$ por ha", "45");
  await u.click(boton("Alquilado en kilos"));
  await poner(u, "Alquiler en kilos por ha", "400");
}

describe("quién la ve (RB-18)", () => {
  it("el dueño la tiene en Más y entra a la lista de lotes", async () => {
    const { usuario } = abrir("dueno", "/mas");
    await usuario.click(await screen.findByRole("link", { name: /^¿Cuánto me deja\?/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "¿Cuánto me deja?" })).toBeInTheDocument();
    expect(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Más" })).toHaveAttribute("aria-current", "page");
  });

  it.each([["sin_costos", false], ["costos", false], ["todo", true]] as const)("un encargado con visibilidad %s: %s", async (visibilidad, ve) => {
    estadoSimulada().establecimiento.visibilidad_encargado = visibilidad;
    const { unmount } = abrir("encargado", "/mas");
    await screen.findByText("Pedro Gómez");
    expect(screen.queryAllByRole("link", { name: /^¿Cuánto me deja\?/ })).toHaveLength(ve ? 1 : 0);
    unmount();
    for (const ruta of ["/cuanto-me-deja", "/cuanto-me-deja/lo-1"]) {
      const pantalla = abrir("encargado", ruta);
      if (ve) expect(await screen.findByText(ruta.endsWith("lo-1") ? "Tus números" : "Lote 1")).toBeInTheDocument();
      else expect(await screen.findByText("No tenés permiso para ver los márgenes. Pedile al dueño que te los habilite.")).toBeInTheDocument();
      pantalla.unmount();
    }
  });
});

describe("cómo se llega (pedido del 24/12/2026)", () => {
  afterEach(() => vi.unstubAllGlobals());
  // En Inicio se llama Calculadora; la de la barra de la compu dice solo eso.
  const enlace = { name: /^(¿Cuánto me deja\?|(Hacer números)?CalculadoraEl margen)/ };

  it.each([["celular", false], ["compu", true]])("desde Inicio y desde Análisis, en %s, y vuelve a donde estaba", async (_, compu) => {
    if (compu) enLaCompu();
    for (const [ruta, vuelve] of [["/inicio", "Inicio"], ["/analisis", "Análisis"]]) {
      const { usuario, unmount } = abrir("dueno", ruta);
      await usuario.click(await screen.findByRole("link", enlace));
      expect(await screen.findByRole("heading", { level: 1, name: "¿Cuánto me deja?" })).toBeInTheDocument();
      expect(document.querySelector(".pantalla__volver")).toHaveTextContent(vuelve);
      unmount();
    }
  });

  it("entrando directo, vuelve a Más en el celular; en la compu está en la barra y no hay a dónde volver", async () => {
    const celular = abrir("dueno", "/cuanto-me-deja");
    await screen.findByRole("heading", { level: 1, name: "¿Cuánto me deja?" });
    expect(document.querySelector(".pantalla__volver")).toHaveTextContent("Más");
    celular.unmount();
    enLaCompu();
    abrir("dueno", "/cuanto-me-deja");
    await screen.findByRole("heading", { level: 1, name: "¿Cuánto me deja?" });
    expect(document.querySelector(".pantalla__volver")).toBeNull();
  });

  it.each([["sin_costos", 0], ["costos", 0], ["todo", 1]] as const)("un encargado con visibilidad %s ve %i enlaces en Inicio y en Análisis (RB-18)", async (visibilidad, cuantos) => {
    estadoSimulada().establecimiento.visibilidad_encargado = visibilidad;
    const inicio = abrir("encargado", "/inicio");
    await screen.findByRole("region", { name: "Planificación" });
    await screen.findByText("Pulverización con mosquito");
    expect(screen.queryAllByRole("link", enlace)).toHaveLength(cuantos);
    inicio.unmount();
    abrir("encargado", "/analisis");
    await screen.findByText(/^Todavía no hay dos lotes/);
    expect(screen.queryAllByRole("link", enlace)).toHaveLength(cuantos);
  });
});

describe("la lista de lotes", () => {
  it("dice lo que deja cada uno por ha con rinde normal, y sin calcular los que faltan", async () => {
    ejemplo({ guardada: {} });
    otroLoteDeSoja();
    abrir("dueno", "/cuanto-me-deja");
    const soja = within(await screen.findByRole("region", { name: "Soja 2026/27" }));
    expect(soja.getAllByRole("link").map((l) => l.getAttribute("aria-label"))).toEqual([
      "Lote 3, El Bajo, 50 ha. Sin calcular", "Lote 1, La Loma, 80 ha. Deja US$ 191,35 por ha con rinde normal",
    ]);
    expect(screen.getByText(/Todavía sin cultivo: Lote 2\. /)).toBeInTheDocument();
  });

  it("si se pierde plata, lo dice con el signo y en rojo", async () => {
    ejemplo({ guardada: { normal: "1500", malo: "1000" } });
    estadoSimulada().granos["cu-1"].precio = "150";
    abrir("dueno", "/cuanto-me-deja");
    const lote = await screen.findByRole("link", { name: /^Lote 1/ });
    expect(lote).toHaveAccessibleName("Lote 1, La Loma, 80 ha. Perdés US$ 145,15 por ha con rinde normal");
    expect(within(lote).getByText("−US$ 145,15")).toHaveClass("negativo");
  });

  it("entra a la de un lote y vuelve", async () => {
    ejemplo({ guardada: {} });
    const { usuario } = abrir("dueno", "/cuanto-me-deja");
    await usuario.click(await screen.findByRole("link", { name: /^Lote 1/ }));
    expect(await screen.findByText("Lote 1 · Soja 2026/27 · 80 ha")).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Todos los lotes" }));
    expect(await screen.findByRole("region", { name: "Soja 2026/27" })).toBeInTheDocument();
  });

  it("sin ningún lote sembrado explica qué falta", async () => {
    estadoSimulada().lotes[0].ciclo = null;
    abrir("dueno", "/cuanto-me-deja");
    expect(await screen.findByText("Todavía no hay lotes con cultivo.")).toBeInTheDocument();
  });

  it("si no se pudo traer, deja reintentar", async () => {
    servidor.use(http.get("*/api/proyecciones", () => HttpResponse.json({ error: "validacion", mensaje: "Algo falló." }, { status: 422 })));
    abrir("dueno", "/cuanto-me-deja");
    expect(await screen.findByRole("alert")).toHaveTextContent("Algo falló.");
    expect(boton("Reintentar")).toBeInTheDocument();
  });
});

describe("al cerrar el lote (pedido del 24/12/2026)", () => {
  /** Cierra el Lote 1 como lo hace el panel, y después cambia el precio de la soja. */
  function cerrado() {
    const e = ejemplo({ guardada: {} });
    const lote = e.lotes.find((l) => l.id === "lo-1")!;
    lote.cerrados.push({ id: "ci-1", nombre: "Soja 2026/27", fecha_inicio: lote.ciclo!.fecha_inicio, fecha_cierre: HOY, ha_limpias: "80.00", grano: e.granos["cu-1"] });
    lote.ciclo = null;
    e.granos["cu-1"] = { precio: "500", flete: "10" };
  }

  it("la cuenta queda en Cerrados, con el precio del cierre, y se mira sin poder cambiarla", async () => {
    cerrado();
    const { usuario } = abrir("dueno", "/cuanto-me-deja");
    const lista = await screen.findByRole("list", { name: "Cuentas de lotes cerrados" });
    await usuario.click(within(lista).getByRole("link", { name: "Lote 1, Soja 2026/27 · cerrado el jue 3/12. Deja US$ 191,35 por ha con rinde normal" }));
    expect(await screen.findByRole("table", { name: "Si el rinde es" })).toBeInTheDocument();
    expect(renglon(/^Te deja/)).toEqual(["19,85", "191,35", "338,35"]);
    const numeros = screen.getByRole("region", { name: "Los números de la cuenta" });
    expect(numeros).toHaveTextContent("US$ 300 por tonelada");
    expect(numeros).toHaveTextContent("Alquilado, 400 kg por ha");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar" })).not.toBeInTheDocument();
  });

  it("sin cuentas de lotes cerrados no aparece, y una dirección vieja lo dice", async () => {
    const { unmount } = abrir("dueno", "/cuanto-me-deja");
    await screen.findByRole("list", { name: "Lotes de Soja 2026/27" });
    expect(screen.queryByRole("region", { name: "Cerrados" })).not.toBeInTheDocument();
    unmount();
    abrir("dueno", "/cuanto-me-deja/cerrado/nada");
    expect(await screen.findByText("No hay una cuenta guardada de ese lote cerrado.")).toBeInTheDocument();
  });

  it("el encargado que no ve márgenes tampoco la ve (RB-18)", async () => {
    cerrado();
    abrir("encargado", "/cuanto-me-deja/cerrado/ci-1");
    expect(await screen.findByText(/No tenés permiso para ver los márgenes/)).toBeInTheDocument();
  });
});

describe("la calculadora de un lote", () => {
  it("hace la cuenta con los tres rindes mientras se escribe (el ejemplo del diseño), sin guardar nada", async () => {
    ejemplo();
    const guardados = pedidos("PUT", /proyeccion$/);
    const { usuario } = await abrirCalculadora();
    expect(screen.getByText("US$ 84,65 por ha")).toBeInTheDocument();
    expect(renglon(/^Te deja/)).toEqual(["—", "—", "—"]);
    await llenar(usuario);
    expect(renglon(/^Te deja, en US\$ por ha$/)).toEqual(["19,85", "191,35", "338,35"]);
    expect(renglon(/^En las 80 ha, en US\$$/)).toEqual(["1.588", "15.308", "27.068"]);
    expect(paraNoPerder()).toBe("1.419 kg/ha");
    expect(guardados).toEqual([]);
  });

  it("mientras falten datos dice cuáles", async () => {
    ejemplo({ precio: true });
    const { usuario } = await abrirCalculadora();
    expect(screen.getByText("Para ver la cuenta, poné lo que falta gastar, la cosecha y si el campo es propio o alquilado.")).toBeInTheDocument();
    await poner(usuario, "Falta gastar en US$ por ha", "120");
    await poner(usuario, "Cosecha en US$ por ha", "45");
    await usuario.click(boton("Alquilado en %"));
    expect(screen.getByText("Para ver la cuenta, poné el alquiler.")).toBeInTheDocument();
    await poner(usuario, "Alquiler en porcentaje", "20");
    expect(screen.queryByText(/^Para ver la cuenta/)).not.toBeInTheDocument();
    expect(paraNoPerder()).toBe("1.274 kg/ha");
    // Sin los rindes, su columna espera; el equilibrio no los necesita.
    expect(renglon(/^Te deja/)).toEqual(["—", "—", "—"]);
  });

  it("guarda lo que se puso, y después queda así en la lista", async () => {
    ejemplo();
    const guardados = pedidos("PUT", /\/api\/lotes\/lo-1\/proyeccion$/);
    const { usuario } = await abrirCalculadora();
    await llenar(usuario);
    await usuario.click(boton("Guardar"));
    expect(await screen.findByText("Listo: quedó guardado.")).toBeInTheDocument();
    expect(guardados).toEqual([{
      ciclo_id: "ci-1", malo: "1500", normal: "2200", bueno: "2800", precio: "300", flete: "55", falta_gastar: "120", gastos_a_mano: null,
      cosecha: "45", campo: "alquilado_kg", alquiler: "400",
    } satisfies DatosCalculadora]);
    await usuario.click(screen.getByRole("link", { name: "Todos los lotes" }));
    expect(await screen.findByRole("link", { name: /^Lote 1.*US\$ 191,35 por ha/ })).toBeInTheDocument();
  });

  it("al volver a entrar trae lo guardado", async () => {
    ejemplo({ guardada: { cosecha: "45.5", campo: "alquilado_pct", alquiler: "20" } });
    await abrirCalculadora();
    expect(campo("Rinde normal, en kilos por ha")).toHaveValue("2200");
    expect(campo("Cosecha en US$ por ha")).toHaveValue("45,5");
    expect(campo("Alquiler en porcentaje")).toHaveValue("20");
    expect(boton("Alquilado en %")).toHaveAttribute("aria-pressed", "true");
  });

  it("el precio y el flete son del grano: en otro lote de soja ya vienen puestos", async () => {
    ejemplo({ precio: true });
    otroLoteDeSoja();
    await abrirCalculadora("dueno", "lo-3");
    expect(campo("Precio de venta en US$ por tonelada")).toHaveValue("300");
    expect(campo("Flete y comisión en US$ por tonelada")).toHaveValue("55");
    expect(screen.getByText("Valen para todos los lotes de soja.")).toBeInTheDocument();
  });

  it("el gasto se puede poner a mano y deja de contar lo cargado", async () => {
    ejemplo({ guardada: { campo: "propio", alquiler: null } });
    const guardados = pedidos("PUT", /proyeccion$/) as DatosCalculadora[];
    const { usuario } = await abrirCalculadora();
    expect(renglon(/^Te deja/)[1]).toBe("289,35");
    await usuario.click(boton("Lo pongo a mano"));
    expect(screen.queryByText("US$ 84,65 por ha")).not.toBeInTheDocument();
    await poner(usuario, "Gasto de toda la campaña en US$ por ha", "200");
    expect(renglon(/^Te deja/)[1]).toBe("294");
    await usuario.click(boton("Guardar"));
    await screen.findByText("Listo: quedó guardado.");
    expect(guardados[0]).toMatchObject({ gastos_a_mano: "200", falta_gastar: null });
  });

  it("con pérdida lleva el signo y va en rojo", async () => {
    ejemplo({ guardada: { malo: "1000" } });
    await abrirCalculadora();
    const malo = tabla().getByText("−102,65");
    expect(malo).toHaveClass("negativo");
    expect(tabla().getByText("191,35")).not.toHaveClass("negativo");
  });

  it("si el flete se come el precio no hay rinde que alcance", async () => {
    ejemplo({ guardada: {} });
    const { usuario } = await abrirCalculadora();
    await poner(usuario, "Flete y comisión en US$ por tonelada", "300");
    expect(paraNoPerder()).toBe("—");
    expect(screen.getByText("Con estos números no hay rinde que alcance.")).toBeInTheDocument();
  });

  it("avisa lo que se cargó después y las labores sin costo", async () => {
    const e = ejemplo({ guardada: { gastado_al_guardar: "54.65" } });
    e.labores[0].costos.costo_incompleto = true;
    const { usuario } = await abrirCalculadora();
    expect(screen.getByText("Desde que lo pusiste se cargaron US$ 30 por ha. Revisalo.")).toBeInTheDocument();
    expect(screen.getByText("1 labor con costo incompleto")).toBeInTheDocument();
    // Con el gasto a mano, lo cargado no cuenta: los avisos sobran.
    await usuario.click(boton("Lo pongo a mano"));
    expect(screen.queryByText(/^Desde que lo pusiste/)).not.toBeInTheDocument();
    expect(screen.queryByText("1 labor con costo incompleto")).not.toBeInTheDocument();
  });

  it("al guardar marca todo lo que falta, sin mandar nada", async () => {
    ejemplo();
    const guardados = pedidos("PUT", /proyeccion$/);
    const { usuario } = await abrirCalculadora();
    await usuario.click(boton("Guardar"));
    expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual([
      "Falta el rinde malo.", "Falta el rinde normal.", "Falta el rinde bueno.", "Falta el precio de venta.",
      "Falta el flete y comisión. Si no pagás, poné 0.", "Falta lo que queda por gastar. Si no queda nada, poné 0.",
      "Falta la cosecha. Si no cuesta nada, poné 0.", "Elegí si el campo es propio o alquilado.",
    ]);
    expect(guardados).toEqual([]);
  });

  it("un error del backend va en su lugar, y se va al corregirlo", async () => {
    ejemplo({ guardada: {} });
    const { usuario } = await abrirCalculadora();
    await poner(usuario, "Rinde malo, en kilos por ha", "2500");
    await usuario.click(boton("Guardar"));
    expect(await screen.findByRole("alert")).toHaveTextContent("El rinde malo no puede ser más que el normal.");
    expect(campo("Rinde malo, en kilos por ha")).toHaveAccessibleDescription("El rinde malo no puede ser más que el normal.");
    await poner(usuario, "Rinde malo, en kilos por ha", "1500");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("un punto que puede ser de miles se pregunta en el momento, no se adivina", async () => {
    ejemplo({ guardada: {} });
    const { usuario } = await abrirCalculadora();
    await poner(usuario, "Rinde malo, en kilos por ha", "1.500");
    expect(screen.getByRole("alert")).toHaveTextContent("¿1.500 son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.");
    expect(renglon(/^Te deja/)).toEqual(["—", "191,35", "338,35"]);
  });

  it("si el lote cambió de cultivo mientras tanto, lo dice", async () => {
    ejemplo({ guardada: {} });
    const { usuario } = await abrirCalculadora();
    const ciclo = estadoSimulada().lotes.find((l) => l.id === "lo-1")!.ciclo!;
    ciclo.id = "ci-9";
    await usuario.click(boton("Guardar"));
    expect(await screen.findByRole("alert")).toHaveTextContent("El cultivo que estabas mirando ya no es el que tiene el lote. Volvé a entrar.");
  });

  it("lo escrito sin guardar no se pierde sin preguntar, y después de guardar sale directo", async () => {
    ejemplo({ guardada: {} });
    const { usuario } = await abrirCalculadora();
    const salir = () => usuario.click(screen.getByRole("link", { name: "Inicio" }));
    await poner(usuario, "Cosecha en US$ por ha", "50");
    await salir();
    await usuario.click(within(await screen.findByRole("dialog", { name: "¿Descartar los cambios de la cuenta sin guardar?" })).getByRole("button", { name: /^Seguir/ }));
    expect(campo("Cosecha en US$ por ha")).toHaveValue("50");
    await usuario.click(boton("Guardar"));
    await screen.findByText("Listo: quedó guardado.");
    await salir();
    await waitFor(() => expect(screen.queryByText("Tus números")).not.toBeInTheDocument());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("un encargado que ve todo prueba números, pero no guarda ni lo frena la salida", async () => {
    ejemplo({ guardada: {} });
    estadoSimulada().establecimiento.visibilidad_encargado = "todo";
    const { usuario } = await abrirCalculadora("encargado");
    await poner(usuario, "Rinde normal, en kilos por ha", "2500");
    expect(renglon(/^Te deja/)[1]).toBe("264,85");
    expect(screen.queryByRole("button", { name: "Guardar" })).not.toBeInTheDocument();
    expect(screen.getByText("Podés probar con otros números. La guarda solo el dueño.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Inicio" }));
    await waitFor(() => expect(screen.queryByText("Tus números")).not.toBeInTheDocument());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("un lote sin cultivo dice cuándo se puede", async () => {
    abrir("dueno", "/cuanto-me-deja/lo-2");
    expect(await screen.findByText("Este lote todavía no tiene cultivo: se le pone al cargar la siembra.")).toBeInTheDocument();
  });

  it("un lote que no existe no deja reintentar", async () => {
    abrir("dueno", "/cuanto-me-deja/no-existe");
    expect(await screen.findByRole("alert")).toHaveTextContent("El lote no existe.");
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });
});

describe("desde el lote", () => {
  it("el detalle del lote lleva a la suya, y vuelve al lote", async () => {
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    await usuario.click(await screen.findByRole("link", { name: "¿Cuánto me deja?" }));
    expect(await screen.findByText("Tus números")).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Lote" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Lote 1" })).toBeInTheDocument();
  });

  it("no está si el lote no tiene cultivo, ni para quien ve costos pero no márgenes", async () => {
    const { unmount } = abrir("dueno", "/lotes/lo-2");
    await screen.findByRole("heading", { name: "Gasto del lote" });
    expect(screen.queryByRole("link", { name: "¿Cuánto me deja?" })).not.toBeInTheDocument();
    unmount();
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    abrir("encargado", "/lotes/lo-1");
    await screen.findByRole("heading", { name: "Gasto del lote" });
    expect(screen.queryByRole("link", { name: "¿Cuánto me deja?" })).not.toBeInTheDocument();
  });
});

describe("para pagar esta labor, en la orden del plaguero", () => {
  const cuenta = () => within(screen.getByRole("region", { name: "Qué va en cada tachada" }));

  /** Una orden a medio armar en el Lote 1: 2,5 l de glifosato a US$ 4,20 y el mosquito a US$ 12 son US$ 22,50 por ha. */
  async function armar(rol: "dueno" | "encargado" = "dueno") {
    const { usuario } = abrir(rol, "/ordenes/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }, { timeout: 5000 }));
    await poner(usuario, "Tanque en litros", "3000");
    await poner(usuario, "Caldo en litros por ha", "100");
    await usuario.click(boton("Cargar insumo"));
    const pestana = within(screen.getByRole("dialog"));
    await usuario.type(pestana.getByLabelText("Buscar producto"), "Glifosato");
    await usuario.click(await pestana.findByRole("button", { name: /^Glifosato/ }));
    await usuario.type(pestana.getByLabelText(/^Dosis por ha/), "2,5");
    await usuario.click(pestana.getByRole("button", { name: "Confirmar insumo" }));
    return usuario;
  }

  function guardarOrden() {
    estadoSimulada().ordenes.push({
      id: "or-1", numero: 1, fecha: HOY, lote_id: "lo-1", ha: "80", equipo: "mosquito", tanque: "3000", caldo: "100", insumos: [{ producto_id: "pr-1", dosis_ha: "2.5" }],
      labor_id: null, origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
  }

  it("al armarla dice cuántos kilos por ha la pagan", async () => {
    ejemplo({ precio: true });
    await armar();
    expect(await cuenta().findByText("92 kg/ha de soja")).toBeInTheDocument(); // 22,50 ÷ 0,245
    expect(cuenta().getByText("Son US$ 22,5 por ha, con los productos y la aplicación.")).toBeInTheDocument();
  });

  it("con el campo alquilado en porcentaje cuenta solo lo que queda", async () => {
    ejemplo({ guardada: { campo: "alquilado_pct", alquiler: "20" } });
    await armar();
    expect(await cuenta().findByText("115 kg/ha de soja")).toBeInTheDocument();
  });

  it("si falta un precio dice cuál", async () => {
    const e = ejemplo();
    e.productos.find((p) => p.id === "pr-1")!.precio = null;
    delete e.valores["servicio:pulverizacion_mosquito"];
    await armar();
    expect(await cuenta().findByText("Para saberlo falta el precio de Glifosato 66%, el valor de referencia del mosquito y el precio de venta de soja.")).toBeInTheDocument();
  });

  it("en la orden guardada sale lo que calculó el backend, también viniendo de la lista", async () => {
    ejemplo({ precio: true });
    guardarOrden();
    const { usuario } = abrir("dueno", "/ordenes");
    await usuario.click(await screen.findByRole("link", { name: /Lote 1/ }));
    expect(within(await screen.findByRole("region", { name: "Para pagar esta labor" })).getByText("92 kg/ha de soja")).toBeInTheDocument();
  });

  it("quien no ve los márgenes no lo ve, ni se le pide la calculadora", async () => {
    ejemplo({ precio: true });
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    guardarOrden();
    const vistos = pedidos("GET", /proyecci/);
    await armar("encargado");
    expect(await cuenta().findByRole("table")).toBeInTheDocument();
    expect(screen.queryByText("Para pagar esta labor")).not.toBeInTheDocument();
    expect(vistos).toEqual([]);
  });

  it("en un lote sin cultivo no dice nada", async () => {
    ejemplo({ precio: true });
    estadoSimulada().lotes.find((l) => l.id === "lo-1")!.ciclo = null;
    await armar();
    expect(await cuenta().findByRole("table")).toBeInTheDocument();
    expect(screen.queryByText("Para pagar esta labor")).not.toBeInTheDocument();
  });
});

describe("la API simulada responde como el backend (tests/operaciones/test_proyecciones.py)", () => {
  const cuerpo = (cambio: object) => ({ ciclo_id: "ci-1", ...GUARDADA, precio: "300", flete: "55", ...cambio });
  const guardar = async (cambio: object, token = "sim-dueno") => {
    const r = await fetch("http://localhost/api/lotes/lo-1/proyeccion", { method: "PUT", headers: { Authorization: `Bearer ${token}` }, body: JSON.stringify(cuerpo(cambio)) });
    return [r.status, await r.json()] as const;
  };

  it.each([
    [{ bueno: "2000" }, "bueno", "El rinde bueno no puede ser menos que el normal."],
    [{ normal: "200000" }, "normal", "El rinde normal es demasiado grande."],
    [{ precio: "0" }, "precio", "El precio de venta tiene que ser más que cero."],
    [{ flete: "" }, "flete", "Falta el flete y comisión. Si no pagás, poné 0."],
    [{ falta_gastar: null }, "falta_gastar", "Falta lo que queda por gastar. Si no queda nada, poné 0."],
    [{ cosecha: "-1" }, "cosecha", "La cosecha no puede ser negativa."],
    [{ campo: "prestado" }, "campo", "Elegí si el campo es propio o alquilado."],
    [{ campo: "alquilado_pct", alquiler: "101" }, "alquiler", "El alquiler no puede pasar del 100 %."],
    [{ alquiler: "0" }, "alquiler", "El alquiler tiene que ser más que cero."],
    [{ ciclo_id: null }, "ciclo_id", "Falta la campaña."],
  ])("%j: 422 en %s", async (cambio, campo, mensaje) => {
    expect(await guardar(cambio)).toEqual([422, { error: "validacion", mensaje, campo }]);
  });

  it("solo el dueño guarda", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "todo";
    expect(await guardar({}, "sim-encargado")).toEqual([403, { error: "sin_permiso", mensaje: "Solo el dueño puede guardar la calculadora." }]);
  });
});
