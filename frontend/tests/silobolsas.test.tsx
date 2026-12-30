// Silobolsas (RN-33, RF-43; decisiones D2 y D9 del 23/12/2026): cargar, ver la lista y el detalle, anular con motivo
// (RN-09) y verlas en el Historial y en su lote (RF-38). Sin importes: las cargan y las ven el dueño y el encargado (RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { GranoSim, SilobolsaSim } from "../src/api/simulada/estado";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

function pedidos(metodo: string, ruta: RegExp) {
  const vistos: { cuerpo: unknown; clave: string | null }[] = [];
  servidor.events.on("request:start", async ({ request }) => {
    if (request.method === metodo && ruta.test(new URL(request.url).pathname)) {
      vistos.push({ cuerpo: await request.clone().json().catch(() => null), clave: request.headers.get("Idempotency-Key") });
    }
  });
  return vistos;
}

function silo(s: Partial<SilobolsaSim> & { id: string }): SilobolsaSim {
  return {
    nombre: "Silobolsa 1", fecha: HOY, lote_id: "lo-1", cultivo_id: "cu-4", toneladas: "120", variedad: null, humedad: null,
    lote_origen_id: "lo-1", origen: "bot", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null,
    motivo_anulacion: null, ...s,
  };
}

type Usuario = ReturnType<typeof abrir>["usuario"];
const campoDe = (etiqueta: string | RegExp) => screen.getByLabelText(etiqueta);
const DONDE = "Dónde está";
const CANTIDAD = "Cantidad en toneladas";
const HUMEDAD = "Humedad (opcional)";
const VARIEDAD = "Variedad (opcional)";
const ORIGEN = "De qué lote salió el grano (opcional)";
const guardar = (usuario: Usuario) => usuario.click(screen.getByRole("button", { name: "Guardar silobolsa" }));

async function formulario(rol: "dueno" | "encargado" = "dueno") {
  const { usuario } = abrir(rol, "/silobolsas/nueva");
  // La primera pantalla de cada archivo tarda más en armarse: se espera con margen a que lleguen lotes, granos y nombre.
  await waitFor(() => {
    expect(within(campoDe(DONDE)).getByRole("option", { name: "Lote 1 · La Loma" })).toBeInTheDocument();
    expect(within(campoDe("Grano")).getByRole("option", { name: "Girasol" })).toBeInTheDocument();
    expect(campoDe("Nombre")).not.toHaveValue("");
  }, { timeout: 5000 });
  return usuario;
}

async function llenar(usuario: Usuario, { lugar = "Lote 1 · La Loma", grano = "Girasol", cantidad = "120" } = {}) {
  await usuario.selectOptions(campoDe(DONDE), lugar);
  await usuario.selectOptions(campoDe("Grano"), grano);
  await usuario.type(campoDe(CANTIDAD), cantidad);
}

// Armarla descuenta una vacía del stock (RF-19, RN-15; 28/12/2026).
describe("la vacía que se usó", () => {
  const VACIA = "Silobolsa vacía que se usó";
  const producto = (id: string, nombre: string) => ({ id, nombre, catalogo_id: null, categoria: "silobolsa", unidad: "unidad", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: "80.0000", stock: "4.000" }) as const;

  it("propone la única que hay, la descuenta, y anular la silobolsa la devuelve", async () => {
    estadoSimulada().productos.push(producto("pr-s1", "Silobolsas"));
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    const usuario = await formulario();
    expect(await screen.findByLabelText(VACIA)).toHaveDisplayValue("Silobolsas · 4 en stock");
    expect(screen.getByText("Sale 1 unidad del stock. Gasto del establecimiento: US$ 80.")).toBeInTheDocument();
    await llenar(usuario);
    await guardar(usuario);
    await screen.findByText(/^Listo:/);
    expect(guardadas[0].cuerpo).toMatchObject({ vacia_id: "pr-s1" });
    const [uso] = estadoSimulada().usos.filter((u) => u.producto_id === "pr-s1");
    expect(uso).toMatchObject({ cantidad: "1.000", costo_usd: "80.00", anulada_en: null });
    await usuario.click(screen.getByRole("link", { name: "Ver las silobolsas" }));
    await usuario.click(await screen.findByRole("link", { name: /Silobolsa 1/ }));
    expect(await screen.findByText("1 Silobolsas")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Anular silobolsa" }));
    const dialogo = within(await screen.findByRole("dialog"));
    expect(dialogo.getByText(/La vacía vuelve al stock\./)).toBeInTheDocument();
    await usuario.click(dialogo.getByRole("button", { name: /^Anular/ }));
    await waitFor(() => expect(uso.anulada_en).not.toBeNull());
  });

  it("avisa si falta precio y el stock queda en negativo", async () => {
    estadoSimulada().productos.push({ ...producto("pr-s1", "Vacía"), precio: null, stock: "0.000" });
    await formulario();
    expect(await screen.findByText(/Sin precio.*queda en -1\./)).toBeInTheDocument();
  });

  it("sin acceso a costos muestra el descuento sin revelar el importe", async () => {
    estadoSimulada().productos.push(producto("pr-s1", "Vacía"));
    await formulario("encargado");
    expect(await screen.findByText("Sale 1 unidad del stock. Su costo suma al gasto del establecimiento.")).toBeInTheDocument();
  });

  it("con más de una clase hay que elegir, y se puede no descontar", async () => {
    estadoSimulada().productos.push(producto("pr-s1", "Silobolsa 9x75"), producto("pr-s2", "Silobolsa 6x60"));
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    const usuario = await formulario();
    await screen.findByLabelText(VACIA);
    await llenar(usuario);
    await guardar(usuario);
    expect(await screen.findByText("Elegí qué silobolsa vacía se usó.")).toBeInTheDocument();
    expect(guardadas).toHaveLength(0);
    await usuario.selectOptions(campoDe(VACIA), "No descontar del stock");
    expect(screen.getByText(/No se descuenta del stock ni se suma otro gasto/)).toBeInTheDocument();
    await guardar(usuario);
    await screen.findByText(/^Listo:/);
    expect(guardadas[0].cuerpo).toMatchObject({ vacia_id: null });
    expect(estadoSimulada().usos).toHaveLength(0);
  });
});

describe("cargar una silobolsa", () => {
  it("con el nombre que sigue y el lote donde está como origen; dice cómo quedó", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1" }));
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    const usuario = await formulario();
    expect(campoDe("Nombre")).toHaveValue("Silobolsa 2");
    expect(campoDe("Nombre")).toHaveAccessibleDescription("Es el que sigue. Cambialo si la bolsa tiene otro.");
    await llenar(usuario);
    await usuario.type(campoDe(HUMEDAD), "10,5");
    expect(campoDe(ORIGEN)).toHaveDisplayValue("Lote 1 · La Loma");
    expect(campoDe(ORIGEN)).toHaveAccessibleDescription("Pusimos el mismo lote donde está la bolsa. Si el grano es de varios, dejalo sin anotar.");
    await guardar(usuario);
    expect(await screen.findByText("Listo: Silobolsa 2, 120 t de girasol en el Lote 1.")).toBeInTheDocument();
    expect(guardadas).toHaveLength(1);
    expect(guardadas[0].cuerpo).toEqual({
      fecha: HOY, nombre: "Silobolsa 2", lote_id: "lo-1", cultivo_id: "cu-4", toneladas: "120", variedad: null, humedad: "10.5", lote_origen_id: "lo-1", vacia_id: null,
    });
    expect(guardadas[0].clave).toBeTruthy();
    expect(estadoSimulada().silobolsas[1]).toMatchObject({ origen: "panel", humedad: "10.5", toneladas: "120" });
  });

  it("en la casa no propone de qué lote salió, y se puede elegir", async () => {
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    const usuario = await formulario();
    await llenar(usuario, { lugar: "En la casa" });
    expect(campoDe(ORIGEN)).toHaveDisplayValue("Sin anotar");
    await usuario.selectOptions(campoDe(ORIGEN), "Lote 3 · El Bajo");
    await guardar(usuario);
    expect(await screen.findByText("Listo: Silobolsa 1, 120 t de girasol en la casa.")).toBeInTheDocument();
    expect(guardadas[0].cuerpo).toMatchObject({ lote_id: null, lote_origen_id: "lo-3" });
  });

  it("el origen propuesto acompaña al lugar hasta que se elige otro; sin anotar queda sin anotar", async () => {
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    const usuario = await formulario();
    await llenar(usuario);
    await usuario.selectOptions(campoDe(DONDE), "Lote 2 · La Loma");
    expect(campoDe(ORIGEN)).toHaveDisplayValue("Lote 2 · La Loma");
    await usuario.selectOptions(campoDe(ORIGEN), "Sin anotar");
    await usuario.selectOptions(campoDe(DONDE), "Lote 1 · La Loma");
    expect(campoDe(ORIGEN)).toHaveDisplayValue("Sin anotar");
    await guardar(usuario);
    await screen.findByText(/^Listo:/);
    expect(guardadas[0].cuerpo).toMatchObject({ lote_id: "lo-1", lote_origen_id: null });
  });

  it("ofrece las variedades que ya usa el establecimiento para ese grano, y solo esas", async () => {
    const semilla = { catalogo_id: null, categoria: "semilla", unidad: "bolsa", kg_por_bolsa: "20.00", semillas_por_bolsa: null, precio: null, stock: "0.000" } as const;
    estadoSimulada().productos.push({ ...semilla, id: "pr-8", nombre: "SYN 3970", cultivo_id: "cu-4" }, { ...semilla, id: "pr-9", nombre: "DM 46i20", cultivo_id: "cu-1" });
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    const usuario = await formulario();
    expect(screen.queryByRole("group", { name: "Variedades que ya usás" })).not.toBeInTheDocument();
    await llenar(usuario);
    const variedades = within(await screen.findByRole("group", { name: "Variedades que ya usás" }));
    expect(variedades.getAllByRole("button").map((b) => b.textContent)).toEqual(["SYN 3970"]);
    await usuario.click(variedades.getByRole("button", { name: "SYN 3970" }));
    expect(campoDe(VARIEDAD)).toHaveValue("SYN 3970");
    await guardar(usuario);
    await screen.findByText(/^Listo:/);
    expect(guardadas[0].cuerpo).toMatchObject({ variedad: "SYN 3970" });
  });

  it("no ofrece los lotes de campos archivados", async () => {
    await formulario();
    expect(within(campoDe(DONDE)).getAllByRole("option").map((o) => o.textContent))
      .toEqual(["Elegí…", "En la casa", "Lote 3 · El Bajo", "Lote 1 · La Loma", "Lote 2 · La Loma"]);
  });

  it("dice lo que falta en cada campo y no manda nada: la casa no se da por supuesta", async () => {
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    const usuario = await formulario();
    await usuario.clear(campoDe("Nombre"));
    await usuario.type(campoDe(HUMEDAD), "poca");
    await guardar(usuario);
    expect(campoDe("Nombre")).toBeInvalid();
    expect(campoDe(DONDE)).toHaveAccessibleDescription("Elegí dónde está la bolsa.");
    expect(campoDe("Grano")).toHaveAccessibleDescription("Elegí el grano.");
    expect(campoDe(CANTIDAD)).toHaveAccessibleDescription("Escribí las toneladas, por ejemplo 120.");
    expect(campoDe(HUMEDAD)).toHaveAccessibleDescription("Escribí la humedad, por ejemplo 10,5.");
    expect(guardadas).toHaveLength(0);
  });

  it.each([
    ["600", "Son más de 500 toneladas para una sola silobolsa. ¿No serán kilos?"],
    ["120.000", "¿120.000 son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5."],
    ["0", "La cantidad tiene que ser más que cero."],
  ])("con %s toneladas no guarda y lo explica", async (cantidad, mensaje) => {
    const usuario = await formulario();
    await llenar(usuario, { cantidad });
    await guardar(usuario);
    expect(await screen.findByText(mensaje)).toBeInTheDocument();
    expect(campoDe(CANTIDAD)).toBeInvalid();
    expect(estadoSimulada().silobolsas).toHaveLength(0);
  });

  it("un nombre repetido lo dice en su campo, sin mirar mayúsculas ni acentos", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1", nombre: "La del galpón" }));
    const usuario = await formulario();
    await llenar(usuario);
    await usuario.clear(campoDe("Nombre"));
    await usuario.type(campoDe("Nombre"), "LA DEL GALPON");
    await guardar(usuario);
    expect(await screen.findByText("Ya hay una silobolsa con ese nombre.")).toBeInTheDocument();
    expect(campoDe("Nombre")).toBeInvalid();
  });

  it("un corte al guardar avisa que no sabe si se guardó, y al reintentar usa la misma clave contra duplicados", async () => {
    const guardadas = pedidos("POST", /^\/api\/silobolsas$/);
    servidor.use(http.post("*/api/silobolsas", () => HttpResponse.error(), { once: true }));
    const usuario = await formulario();
    await llenar(usuario);
    await guardar(usuario);
    expect(await screen.findByText(/No sabemos si se guardó/)).toBeInTheDocument();
    await guardar(usuario);
    await screen.findByText(/^Listo:/);
    expect(guardadas).toHaveLength(2);
    expect(guardadas[0].clave).toBe(guardadas[1].clave);
    expect(estadoSimulada().silobolsas).toHaveLength(1);
  });

  it("Cargar otra arranca de cero, con el número que sigue", async () => {
    const usuario = await formulario();
    await llenar(usuario);
    await guardar(usuario);
    await usuario.click(await screen.findByRole("button", { name: "Cargar otra" }));
    await waitFor(() => expect(campoDe("Nombre")).toHaveValue("Silobolsa 2"));
    expect(campoDe(CANTIDAD)).toHaveValue("");
    expect(campoDe(DONDE)).toHaveDisplayValue("Elegí…");
  });

  it("el encargado también la carga", async () => {
    const usuario = await formulario("encargado");
    await llenar(usuario);
    await guardar(usuario);
    await screen.findByText(/^Listo:/);
    expect(estadoSimulada().silobolsas[0]).toMatchObject({ creado_por: "u-encargado" });
  });

  it("si se sale con algo escrito, pregunta antes de descartarlo", async () => {
    const usuario = await formulario();
    await usuario.type(campoDe(CANTIDAD), "120");
    await usuario.click(within(screen.getByRole("navigation", { name: "Secciones" })).getByRole("link", { name: "Inicio" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("una silobolsa");
  });
});

describe("la lista", () => {
  it("muestra el total por grano y cada una con su grano, dónde está y sus toneladas; lleva al detalle", async () => {
    estadoSimulada().silobolsas.push(
      silo({ id: "s1", fecha: "2026-06-18", lote_id: null, cultivo_id: "cu-5", toneladas: "150" }),
      silo({ id: "s2", nombre: "Silobolsa 2", fecha: "2026-12-01", toneladas: "89.5", lote_id: "lo-3" }),
      silo({ id: "s3", nombre: "La del fondo" }),
      silo({ id: "s4", nombre: "Anulada", anulada_en: "x", anulada_por: "u-dueno" }));
    const { usuario } = abrir("dueno", "/silobolsas");
    const totales = within(await screen.findByRole("region", { name: "Total por grano" }));
    expect(totales.getAllByRole("button").map((x) => x.textContent)).toEqual(["Todas", "Girasol: 209,5 t", "Sorgo: 150 t"]);
    const filas = within(screen.getByRole("list", { name: "Silobolsas cargadas" })).getAllByRole("listitem");
    expect(filas).toHaveLength(3);
    expect(filas[0]).toHaveTextContent(/^La del fondoGirasol · en el Lote 1Hoy120 t$/);
    expect(filas[1]).toHaveTextContent(/^Silobolsa 2Girasol · en el Lote 3Mar 1\/1289,5 t$/);
    expect(filas[2]).toHaveTextContent(/Sorgo · en la casa/);
    await usuario.click(within(filas[0]).getByRole("link"));
    expect(await screen.findByRole("heading", { name: "La del fondo" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("link", { name: "Silobolsas" }));
    expect(await screen.findByRole("heading", { name: "Silobolsas" })).toBeInTheDocument();
  });

  it("tocar un grano deja solo sus silobolsas; Todas las vuelve a mostrar", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1", cultivo_id: "cu-5" }), silo({ id: "s2", nombre: "Silobolsa 2" }));
    const { usuario } = abrir("dueno", "/silobolsas");
    const sorgo = await screen.findByRole("button", { name: "Sorgo: 120 t" });
    const filas = () => within(screen.getByRole("list", { name: "Silobolsas cargadas" })).getAllByRole("listitem");
    expect(filas()).toHaveLength(2);
    await usuario.click(sorgo);
    expect(sorgo).toHaveAttribute("aria-pressed", "true");
    expect(filas()).toHaveLength(1);
    expect(filas()[0]).toHaveTextContent("Sorgo");
    await usuario.click(screen.getByRole("button", { name: "Todas" }));
    expect(filas()).toHaveLength(2);
  });

  it("con dos lotes del mismo nombre, dice de qué campo es", async () => {
    estadoSimulada().lotes.push({ id: "lo-9", campo_id: "ca-2", nombre: "Lote 1", ha_limpias: "10.00", ha_monte: "0.00", ciclo: null, cerrados: [] });
    estadoSimulada().silobolsas.push(silo({ id: "s1", lote_id: "lo-9" }));
    abrir("dueno", "/silobolsas");
    expect(await screen.findByText("Girasol · en el Lote 1 (El Bajo)")).toBeInTheDocument();
  });

  it("sin ninguna lo dice y ofrece cargar", async () => {
    abrir("dueno", "/silobolsas");
    expect(await screen.findByText("No hay silobolsas cargadas.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cargar silobolsa" })).toHaveAttribute("href", "/silobolsas/nueva");
    expect(screen.getByRole("link", { name: "Más", current: "page" })).toBeInTheDocument();
  });

  it("si falla, lo dice y deja reintentar", async () => {
    servidor.use(http.get("*/api/silobolsas", () => HttpResponse.json({ error: "sin_permiso", mensaje: "No pudimos traerlas." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/silobolsas");
    expect(await screen.findByText(/No pudimos traerlas\./)).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("No hay silobolsas cargadas.")).toBeInTheDocument();
  });
});

describe("el detalle y anular", () => {
  it("muestra los datos y quién la cargó", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1", variedad: "SYN 3970", humedad: "10.5" }));
    abrir("encargado", "/silobolsas/s1");
    expect(await screen.findByRole("heading", { name: "Silobolsa 1" })).toBeInTheDocument();
    const datos = screen.getByRole("region", { name: "Datos de la silobolsa" });
    expect([...datos.querySelectorAll("dt")].map((d) => `${d.textContent}: ${d.nextSibling?.textContent}`)).toEqual([
      "Dónde está: La Loma · Lote 1", "Grano: Girasol", "Variedad: SYN 3970", "Humedad: 10,5%", "Salió del: Lote 1",
      "Fecha: Jueves 3 de diciembre"]);
    expect(datos).toHaveTextContent(/^120 t/);
    expect(screen.getByRole("region", { name: "Quién la cargó" })).toHaveTextContent("Juan Pérez");
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
    // La cargó otra persona: el encargado no la anula (RN-09).
    expect(screen.queryByRole("button", { name: "Anular silobolsa" })).not.toBeInTheDocument();
  });

  it("se anula con motivo: lo avisa, sale de la lista y el nombre queda libre", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1" }));
    const anulaciones = pedidos("POST", /\/anular$/);
    const { usuario } = abrir("dueno", "/silobolsas/s1");
    await usuario.click(await screen.findByRole("button", { name: "Anular silobolsa" }));
    const dialogo = within(screen.getByRole("dialog", { name: "¿Anular Silobolsa 1?" }));
    await usuario.type(dialogo.getByLabelText("Motivo (opcional)"), "estaba repetida");
    await usuario.click(dialogo.getByRole("button", { name: "Anular" }));
    expect(await screen.findByText("Listo: anulaste Silobolsa 1 (120 t de girasol).")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anular silobolsa" })).not.toBeInTheDocument();
    expect(anulaciones[0].cuerpo).toEqual({ motivo: "estaba repetida" });
    await usuario.click(screen.getByRole("link", { name: "Silobolsas" }));
    expect(await screen.findByText("No hay silobolsas cargadas.")).toBeInTheDocument();
  });

  it("si ya la anuló otra persona, lo dice en el diálogo", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1" }));
    const { usuario } = abrir("dueno", "/silobolsas/s1");
    await usuario.click(await screen.findByRole("button", { name: "Anular silobolsa" }));
    estadoSimulada().silobolsas[0].anulada_en = "x";
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText("La silobolsa no existe o ya está anulada.")).toBeInTheDocument();
  });

  it("una que no existe o está anulada no rompe la pantalla", async () => {
    abrir("dueno", "/silobolsas/nada");
    expect(await screen.findByText("No encontramos esa silobolsa. Puede estar anulada.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver las silobolsas" })).toHaveAttribute("href", "/silobolsas");
  });
});

describe("en el Historial y en el lote (RF-38)", () => {
  const FILA = "Silobolsa 1, 120 t de girasol en el Lote 1";

  it("aparece con su ícono, se amplía, lleva al detalle y se anula desde ahí", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1", humedad: "10.5" }));
    const { usuario } = abrir("dueno", "/historial?tipo=silobolsa");
    const fila = await screen.findByRole("button", { name: FILA });
    expect(fila.querySelector("[data-icono]")).toHaveAttribute("data-icono", "silobolsa");
    expect(screen.getByText("1 carga")).toBeInTheDocument();
    await usuario.click(fila);
    expect(screen.getByRole("rowheader", { name: "Humedad" }).nextSibling).toHaveTextContent("10,5%");
    expect(screen.getByRole("link", { name: "Ver la silobolsa" })).toHaveAttribute("href", "/silobolsas/s1");
    await usuario.click(screen.getByRole("button", { name: "Anular esta silobolsa" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText("Listo: anulaste Silobolsa 1 (120 t de girasol).")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("button", { name: FILA })).not.toBeInTheDocument());
  });

  it("anulada, el dueño la ve con quién y por qué, sin enlace al detalle", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1", anulada_en: `${HOY}T12:00:00-03:00`, anulada_por: "u-dueno", motivo_anulacion: "repetida" }));
    const { usuario } = abrir("dueno", "/historial?tipo=silobolsa&anuladas=solo");
    await usuario.click(await screen.findByRole("button", { name: `${FILA}, anulada` }));
    expect(screen.getByRole("rowheader", { name: "Motivo" }).nextSibling).toHaveTextContent("repetida");
    expect(screen.queryByRole("link", { name: "Ver la silobolsa" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anular esta silobolsa" })).not.toBeInTheDocument();
  });

  it("sale en su lote, y no en los demás", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1" }), silo({ id: "s2", nombre: "Silobolsa 2", lote_id: null }));
    abrir("dueno", "/lotes/lo-1");
    expect(await screen.findByRole("button", { name: FILA })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Silobolsa 2/ })).not.toBeInTheDocument();
  });
});

describe("en el detalle del lote (RN-33, RF-44)", () => {
  const seccion = () => screen.findByRole("region", { name: "Silobolsas en el lote" }, { timeout: 5000 });
  /** Una salida de grano de esa silobolsa. */
  const salida = (silobolsa_id: string, toneladas: string) => ({
    id: `m-${silobolsa_id}`, tipo: "ajuste", fecha: HOY, cultivo_id: "cu-4", lote_id: null, ciclo_id: null, toneladas, silobolsa_id, motivo: "consumo", acopio_id: null,
    campo_id: null, vendido: false, precio: null, condicion: null, comprador: null, humedad: null, camiones: null, origen: "panel", creado_por: "u-dueno",
    creado_en: `${HOY}T11:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
  }) as unknown as GranoSim;

  it.each(["dueno", "encargado"] as const)("el %s ve cuántas hay, el total por grano y cada una con su grano y sus toneladas", async (rol) => {
    estadoSimulada().silobolsas.push(
      silo({ id: "s1", nombre: "Silobolsa 1", fecha: "2026-12-01", cultivo_id: "cu-5", toneladas: "150" }),
      silo({ id: "s2", nombre: "Silobolsa 2", fecha: "2026-12-02", toneladas: "89.5" }),
      silo({ id: "s3", nombre: "Silobolsa 3" }));
    const { usuario } = abrir(rol, "/lotes/lo-1");
    const caja = within(await seccion());
    expect(caja.getByText("Hay 3 en este lote: 209,5 t de girasol y 150 t de sorgo.")).toBeInTheDocument();
    expect(caja.getAllByRole("listitem").map((x) => x.textContent)).toEqual(["Silobolsa 3Girasol120 t", "Silobolsa 2Girasol89,5 t", "Silobolsa 1Sorgo150 t"]);
    expect(caja.queryByText(/\$/)).not.toBeInTheDocument();
    await usuario.click(caja.getByRole("link", { name: /Silobolsa 2/ }));
    expect(await screen.findByRole("heading", { name: "Silobolsa 2" })).toBeInTheDocument();
  });

  it("muestra lo que le queda a cada una, y no las vacías, las anuladas ni las que están en otro lado", async () => {
    const e = estadoSimulada();
    e.silobolsas.push(
      silo({ id: "s1" }), silo({ id: "s2", nombre: "Vacía" }), silo({ id: "s3", nombre: "Anulada", anulada_en: "x", anulada_por: "u-dueno" }),
      silo({ id: "s4", nombre: "Otro lote", lote_id: "lo-3" }), silo({ id: "s5", nombre: "En la casa", lote_id: null }));
    e.movimientos.push(salida("s1", "30"), salida("s2", "120"));
    abrir("dueno", "/lotes/lo-1");
    const caja = within(await seccion());
    expect(caja.getByText("Hay 1 en este lote.")).toBeInTheDocument();
    expect(caja.getAllByRole("listitem").map((x) => x.textContent)).toEqual(["Silobolsa 1Girasol90 t"]);
  });

  it("si salió más de lo cargado, lo avisa (RN-32)", async () => {
    const e = estadoSimulada();
    e.silobolsas.push(silo({ id: "s1" }));
    e.movimientos.push(salida("s1", "125"));
    abrir("dueno", "/lotes/lo-1");
    expect(within(await seccion()).getByText("Salió más de lo cargado. Revisalo.")).toBeInTheDocument();
  });

  it("sin ninguna en el lote no aparece", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1", lote_id: null }));
    const listas = pedidos("GET", /^\/api\/silobolsas$/);
    abrir("dueno", "/lotes/lo-1");
    expect(await screen.findByRole("region", { name: "Planificación" }, { timeout: 5000 })).toBeInTheDocument();
    await waitFor(() => expect(listas).toHaveLength(1));
    expect(screen.queryByRole("region", { name: "Silobolsas en el lote" })).not.toBeInTheDocument();
  });

  it("si falla, lo dice y deja reintentar: no da a entender que no hay", async () => {
    estadoSimulada().silobolsas.push(silo({ id: "s1" }));
    servidor.use(http.get("*/api/silobolsas", () => HttpResponse.json({ error: "sin_permiso", mensaje: "No pudimos traerlas." }, { status: 403 }), { once: true }));
    const { usuario } = abrir("dueno", "/lotes/lo-1");
    const caja = within(await seccion());
    await usuario.click(await caja.findByRole("button", { name: "Reintentar" }));
    expect(await caja.findByText("Hay 1 en este lote.")).toBeInTheDocument();
  });
});
