// Carga de labor en una sola pantalla (RF-44) y detalle de una labor con su anulación (RF-13, RN-35, RB-18).
// Estado de la simulada: la-1 = pulverización con mosquito ayer en Lote 1 (Juan, por WhatsApp, 19:00, US$ 2.700,
// Glifosato 66% 2,5 l/ha = 300 l); la-2 = disco hace 2 días en Lote 1 (Pedro, en el panel, costo incompleto).
import { cleanup, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, revisarYGuardar } from "./abrir";

const datos = () => within(screen.getByRole("region", { name: "Datos de la labor" }));

describe("detalle de una labor", () => {
  it.each([
    ["pulverizacion_mosquito", false, "Servicio propio"],
    ["pulverizacion_mosquito", true, "Servicio contratado"],
    ["carpida", true, "Servicio contratado"],
    ["carpida", false, null], // no se pregunta: no se sabe
  ])("dice si el servicio fue propio o contratado, también a quien no ve costos: %s, %s", async (codigo, contratado, texto) => {
    const l = estadoSimulada().labores.find((x) => x.id === "la-1")!;
    l.tipo = codigo;
    l.contratado = contratado;
    abrir("encargado", "/labores/la-1");
    await screen.findByRole("region", { name: "Datos de la labor" });
    if (texto) expect(datos().getByText("Cómo se hizo").nextElementSibling).toHaveTextContent(texto);
    else expect(datos().queryByText("Cómo se hizo")).not.toBeInTheDocument();
  });

  it("muestra fecha larga, lote, ha, equipo, insumos, costo y quién la cargó", async () => {
    abrir("dueno", "/labores/la-1");
    expect(await screen.findByRole("heading", { name: "Pulverización con mosquito" })).toBeInTheDocument();
    expect(screen.getByText("Miércoles 2 de diciembre")).toBeInTheDocument();
    expect(datos().getByText("La Loma · Lote 1")).toBeInTheDocument();
    expect(datos().getByText("120 ha")).toBeInTheDocument();
    expect(datos().getByText("Mosquito")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Insumos" })).getByText("2,5 l/ha, 300 l")).toHaveTextContent("a US$ 4,2 por lUS$ 1.260");
    const costo = within(screen.getByRole("region", { name: "Costo" }));
    expect(costo.getByText("US$ 22,50 por ha")).toBeInTheDocument();
    expect(costo.getByText("US$ 2.700")).toBeInTheDocument();
    expect(costo.getByText("Servicio").nextElementSibling).toHaveTextContent("US$ 12,00 por haUS$ 1.440");
    expect(costo.getByText("Insumos").nextElementSibling).toHaveTextContent("US$ 1.260");
    const quien = within(screen.getByRole("region", { name: "Quién la cargó" }));
    expect(quien.getByText("Juan Pérez")).toBeInTheDocument();
    expect(quien.getByText("Ayer, 19:00")).toBeInTheDocument();
    expect(quien.getByText("WhatsApp")).toBeInTheDocument();
  });

  it("la dosis se muestra en la unidad en que se cargó y el total en la del producto (RN-13)", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Siembra");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "soja");
    await usuario.click(await screen.findByRole("button", { name: /^Soja DM 46i20/ }));
    await usuario.type(screen.getByLabelText("Dosis por ha de Soja DM 46i20"), "60");
    await revisarYGuardar(usuario);
    await usuario.click(await screen.findByRole("button", { name: "Guardar igual" })); // la semilla no tiene stock cargado
    await screen.findByText(/^Listo: siembra/);
    const id = estadoSimulada().labores.at(-1)!.id;
    cleanup();
    abrir("dueno", `/labores/${id}`);
    const insumos = await screen.findByRole("region", { name: "Insumos" });
    expect(insumos).toHaveTextContent("60 kg/ha, 120 bolsas");
    expect(insumos).not.toHaveTextContent("bolsas/ha");
  });

  it("cargado en pesos muestra los dólares y también lo dicho en pesos con el dólar usado (RN-01)", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Servicio contratado" }));
    await usuario.type(screen.getByLabelText("Cuánto costó (opcional)"), "15000");
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: fertilización/);
    const id = estadoSimulada().labores.at(-1)!.id;
    cleanup();
    abrir("dueno", `/labores/${id}`);
    const costo = within(await screen.findByRole("region", { name: "Costo" }));
    expect(costo.getByText("Costo", { selector: "dt" }).nextElementSibling).toHaveTextContent("US$ 15,00 por ha");
    expect(costo.getByText("$ 15.000 por ha")).toBeInTheDocument();
    expect(costo.getByText("$ 1.000")).toBeInTheDocument();
  });

  it("cargado en dólares muestra solo dólares", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Servicio contratado" }));
    await usuario.type(screen.getByLabelText("Cuánto costó (opcional)"), "12");
    await usuario.click(screen.getByRole("button", { name: "Dólares" }));
    await revisarYGuardar(usuario);
    await screen.findByText(/^Listo: fertilización/);
    const id = estadoSimulada().labores.at(-1)!.id;
    cleanup();
    abrir("dueno", `/labores/${id}`);
    const costo = await screen.findByRole("region", { name: "Costo" });
    expect(costo).toHaveTextContent("US$ 12");
    expect(costo.textContent).not.toMatch(/(?<!US)\$ /);
    expect(within(costo).queryByText("Dicho en pesos")).not.toBeInTheDocument();
  });

  it("el precio es el que se usó al cargarla, no el de hoy (RN-10); sin precio, lo dice", async () => {
    const e = estadoSimulada();
    e.productos.forEach((p) => { p.precio = "99.0000"; });
    const { unmount } = abrir("dueno", "/labores/la-1");
    expect(await screen.findByRole("region", { name: "Insumos" })).toHaveTextContent("a US$ 4,2 por l");
    unmount();
    e.labores.find((l) => l.id === "la-1")!.insumos.forEach((i) => { i.precio_unitario = i.costo = null; });
    abrir("dueno", "/labores/la-1");
    expect(await screen.findByRole("region", { name: "Insumos" })).toHaveTextContent("Sin precio cargado");
  });

  it("el encargado sin costos no ve ningún importe (RB-18)", async () => {
    abrir("encargado", "/labores/la-1");
    await screen.findByRole("heading", { name: "Pulverización con mosquito" });
    expect(screen.queryByRole("region", { name: "Costo" })).not.toBeInTheDocument();
    expect(document.body).not.toHaveTextContent("US$");
  });

  it("una labor que no se encuentra lo dice y ofrece ver las labores", async () => {
    abrir("dueno", "/labores/no-existe");
    expect(await screen.findByText("No encontramos esa labor. Puede estar anulada.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver las labores" })).toHaveAttribute("href", "/historial?tipo=labor");
  });
});

describe("anular desde el detalle", () => {
  it("el dueño anula con motivo: queda a la vista como anulada, con quién y por qué, y sin botón de anular", async () => {
    const { usuario } = abrir("dueno", "/labores/la-1");
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    const dialogo = within(screen.getByRole("dialog", { name: "¿Anular esta labor?" }));
    expect(dialogo.getByText(/No se borra\. Se devuelve el stock y se revierte el costo\./)).toBeInTheDocument();
    await usuario.type(dialogo.getByLabelText("Motivo (opcional)"), "Era otro lote");
    await usuario.click(dialogo.getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/^Anulada\. El stock y el costo se revirtieron\./)).toBeInTheDocument();
    expect(screen.getByText(/^Juan Pérez, hoy, \d\d:\d\d$/)).toBeInTheDocument();
    expect(screen.getByText("Era otro lote")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anular labor" })).not.toBeInTheDocument();
    expect(estadoSimulada().labores.find((l) => l.id === "la-1")?.anulada_por).toBe("u-dueno");
  });

  it("el encargado anula lo suyo; no ve quién anuló ni el motivo (eso es del dueño)", async () => {
    const { usuario } = abrir("encargado", "/labores/la-2");
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    expect(await screen.findByText(/^Anulada\./)).toBeInTheDocument();
    expect(screen.queryByText("Anuló")).not.toBeInTheDocument();
  });

  it("Volver cierra el diálogo sin anular", async () => {
    const { usuario } = abrir("dueno", "/labores/la-2");
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(estadoSimulada().labores.find((l) => l.id === "la-2")?.anulada_en).toBeNull();
  });
});

describe("cargar labor en una sola pantalla", () => {
  it("los lotes se eligen tocando su tarjeta, con campo, ciclo y ha limpias", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    const lote2 = await screen.findByRole("button", { name: "La Loma · Lote 2" });
    expect(lote2).toHaveTextContent("La Loma · En preparación");
    expect(lote2).toHaveTextContent("80 ha");
    expect(screen.getByRole("button", { name: "El Bajo · Lote 3" })).toHaveTextContent("Sin ciclo");
    await usuario.click(lote2);
    expect(lote2).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText("Hectáreas trabajadas")).toHaveValue("80");
    expect(screen.getByText("El lote tiene 80 ha limpias.")).toBeInTheDocument();
  });

  it.each([
    ["Soja", "soja"], ["Maíz", "maiz"], ["Trigo", "trigo"], ["Sorgo", "sorgo"],
    ["Algodón", "algodon"], ["Girasol", "girasol"], ["Arveja", "soja"],
  ])("el lote con %s va con su color (%s)", async (cultivo, surco) => {
    const lote = estadoSimulada().lotes.find((l) => l.id === "lo-1")!;
    lote.ciclo!.cultivo = { id: "cu-x", nombre: cultivo };
    abrir("dueno", "/labores/nueva");
    const tarjeta = await screen.findByRole("button", { name: "La Loma · Lote 1" });
    expect(tarjeta.querySelector(".punto")).toHaveClass(`surco--${surco}`);
    expect(screen.getByRole("button", { name: "La Loma · Lote 2" }).querySelector(".punto")).toHaveClass("surco--preparacion");
  });

  it("qué se hizo es un desplegable", async () => {
    abrir("dueno", "/labores/nueva");
    const tipo = await screen.findByLabelText("¿Qué se hizo?");
    expect(tipo.tagName).toBe("SELECT");
    expect(within(tipo).getByRole("option", { name: "Pulverización" })).toBeInTheDocument();
  });

  it("la fecha es hoy, ayer u otro día; la de otro día aparece solo al pedirla", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    expect(await screen.findByRole("button", { name: "Hoy" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByLabelText("Fecha de la labor")).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Otro día" }));
    expect(screen.getByLabelText("Fecha de la labor")).toHaveValue("2026-12-03");
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    expect(screen.queryByLabelText("Fecha de la labor")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ayer" })).toHaveAttribute("aria-pressed", "true");
  });

  it("cada insumo por ha muestra el total para las ha de la labor", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
    await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "2,5");
    expect(screen.getByText("l por ha · 300 l en total")).toBeInTheDocument();
  });

  it("después de Listo, 'Cargar otra labor' arranca de cero", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    await revisarYGuardar(usuario);
    expect(await screen.findByText("Listo: fertilización en Lote 2, 80 ha.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cargar otra labor" }));
    expect(screen.getByLabelText("¿Qué se hizo?")).toHaveValue("");
    expect(screen.getByRole("button", { name: "La Loma · Lote 2" })).toHaveAttribute("aria-pressed", "false");
  });

  it("siempre se revisa antes de guardar, aunque no haya avisos (decisión del 4/12/2026)", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Servicio contratado" }));
    await usuario.type(screen.getByLabelText("Cuánto costó (opcional)"), "15000");
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    const revision = within(await screen.findByRole("region", { name: "Revisá antes de guardar" }));
    expect(revision.getByText("Servicio: $ 15.000 por ha")).toBeInTheDocument();
    expect(revision.queryByRole("button", { name: "Guardar igual" })).not.toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
    await usuario.click(revision.getByRole("button", { name: "Guardar labor" }));
    expect(await screen.findByText(/^Listo: fertilización/)).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(3);
  });

  it("nunca pide tipo de cambio", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Servicio contratado" }));
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    expect(screen.queryByText(/tipo de cambio/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/pesos por us/i)).not.toBeInTheDocument();
  });
});
