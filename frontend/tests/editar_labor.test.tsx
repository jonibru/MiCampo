// Editar una labor ya cargada y decir con qué se hizo (pedido del 28/12/2026; RN-09, RN-10, RN-11, RN-35, RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";
import { servidor } from "./preparar";

// Simulada: la-1 es una pulverización con mosquito en Lote 1 (La Loma) y la-2, un disco.
const vigentes = () => estadoSimulada().labores.filter((l) => !l.anulada_en);
const ultima = () => estadoSimulada().labores.at(-1)!;
const revisar = () => screen.findByRole("region", { name: "Revisá los cambios" });

async function abrirEdicion(id: string, quien: "dueno" | "encargado" = "dueno") {
  const r = abrir(quien, `/labores/${id}`);
  await r.usuario.click(await screen.findByRole("link", { name: "Editar labor" }));
  await screen.findByRole("form", { name: "Editar labor" });
  return r;
}

describe("editar una labor", () => {
  it("todo viene cargado; se revisa qué cambia, se guarda y el detalle dice qué cambió", async () => {
    const antes = structuredClone(estadoSimulada().labores.find((l) => l.id === "la-2")!);
    const { usuario } = await abrirEdicion("la-2");
    expect(screen.getByLabelText("Lote")).toHaveDisplayValue("La Loma · Lote 1");
    expect(screen.getByLabelText("¿Qué se hizo?")).toHaveDisplayValue("Disco desencontrado");
    expect(screen.queryByLabelText("Cargar en varios lotes")).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Servicio" }));
    await usuario.clear(screen.getByLabelText(/^Cuánto costó/));
    await usuario.type(screen.getByLabelText(/^Cuánto costó/), "22");
    await usuario.click(screen.getByRole("button", { name: "Revisar cambios" }));
    const cambios = await revisar();
    expect(cambios).toHaveTextContent("Hecha conMáquina propiaServicio contratado");
    expect(cambios).toHaveTextContent("US$ 22");
    expect(cambios).not.toHaveTextContent("Hectáreas");
    expect(vigentes().some((l) => l.id === "la-2")).toBe(true); // todavía nada
    await usuario.click(within(cambios).getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("Cambios guardados.")).toBeInTheDocument();
    expect(ultima()).toMatchObject({ corrige_id: "la-2", contratado: true, fecha: antes.fecha, ha: antes.ha, costo_real: { importe: "22", por: "ha", moneda: "USD" } });
    expect(vigentes().some((l) => l.id === "la-2")).toBe(false);
    const quien = await screen.findByRole("region", { name: "Quién la cargó" });
    await waitFor(() => expect(quien).toHaveTextContent("Editó"));
    expect(quien).toHaveTextContent("Qué cambió");
    expect(screen.getByRole("region", { name: "Datos de la labor" })).toHaveTextContent("Hecha conServicio contratado");
  });

  it("cambiar la dosis conserva los otros datos y el precio con que se cargó", async () => {
    const vieja = structuredClone(estadoSimulada().labores.find((l) => l.id === "la-1")!);
    for (const p of estadoSimulada().productos) p.precio = "99.0000";
    const { usuario } = await abrirEdicion("la-1");
    const dosis = screen.getAllByLabelText(/^Dosis por ha de/)[0];
    await usuario.clear(dosis);
    await usuario.type(dosis, "3");
    await usuario.click(screen.getByRole("button", { name: "Revisar cambios" }));
    await usuario.click(within(await revisar()).getByRole("button", { name: "Guardar cambios" }));
    await screen.findByText("Cambios guardados.");
    expect(ultima().insumos[0]).toMatchObject({ dosis_ha: "3.0000", precio_unitario: vieja.insumos[0].precio_unitario });
    expect(ultima()).toMatchObject({ tipo: vieja.tipo, ha: vieja.ha, costo_real: vieja.costo_real, contratado: vieja.contratado });
  });

  it("con la configuración lenta espera: nunca se ve el formulario sin la labor elegida", async () => {
    servidor.use(http.get("*/api/configuracion", async () => { await delay(300); return undefined; }));
    await abrirEdicion("la-2");
    expect(screen.getByLabelText("¿Qué se hizo?")).toHaveDisplayValue("Disco desencontrado");
  });

  it("sin tocar nada lo dice y no guarda", async () => {
    const cuantas = estadoSimulada().labores.length;
    const { usuario } = await abrirEdicion("la-2");
    await usuario.click(screen.getByRole("button", { name: "Revisar cambios" }));
    expect(await screen.findByText("No cambiaste nada.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(cuantas);
  });

  it("si no se tocó el costo, avisa que se mantiene en vez de mandarlo", async () => {
    let cuerpo: Record<string, unknown> = {};
    servidor.use(http.post("*/api/labores/:id/editar/revisar", async ({ request }) => {
      cuerpo = (await request.json()) as Record<string, unknown>;
      return HttpResponse.json({ error: "validacion", mensaje: "Hasta acá." }, { status: 422 });
    }));
    const { usuario } = await abrirEdicion("la-2");
    await usuario.clear(screen.getByLabelText("Hectáreas trabajadas"));
    await usuario.type(screen.getByLabelText("Hectáreas trabajadas"), "50");
    await usuario.click(screen.getByRole("button", { name: "Revisar cambios" }));
    await screen.findByText("Hasta acá.");
    expect(cuerpo).toMatchObject({ ha: "50", mantener_costo: true, costo_real: null });
  });

  it("solo se pregunta antes de salir si se cambió algo", async () => {
    const { usuario } = await abrirEdicion("la-2");
    await usuario.type(screen.getByLabelText("Hectáreas trabajadas"), "1");
    await usuario.click(document.querySelector<HTMLAnchorElement>(".pantalla__volver")!);
    expect(await screen.findByRole("dialog", { name: "¿Descartar una labor sin guardar?" })).toBeInTheDocument();
  });

  it("el encargado no edita las de otro ni ve valores de referencia", async () => {
    estadoSimulada().labores.find((l) => l.id === "la-2")!.creado_por = "u-dueno";
    abrir("encargado", "/labores/la-2/editar");
    expect(await screen.findByText(/no se puede editar/)).toBeInTheDocument();
    expect(screen.queryByRole("form")).not.toBeInTheDocument();
  });
});

describe("con qué se hizo, al cargar", () => {
  it("arranca con máquina propia y su valor de referencia; el dron, con servicio", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await screen.findByRole("option", { name: "Fertilización" });
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    expect(screen.getByRole("button", { name: "Máquina propia" })).toHaveAttribute("aria-pressed", "true");
    expect(await screen.findByText(/^US\$ .* por ha$/)).toBeInTheDocument();
    expect(screen.getByText(/Si fue un servicio tercerizado/)).toBeInTheDocument();
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Dron" }));
    expect(screen.getByRole("button", { name: "Servicio" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText(/^Cuánto costó/)).toBeInTheDocument();
  });

  it("quien no ve costos no pide los valores de referencia", async () => {
    const vistos: string[] = [];
    servidor.events.on("request:start", ({ request }) => { vistos.push(new URL(request.url).pathname); });
    const { usuario } = abrir("encargado", "/labores/nueva");
    await screen.findByRole("option", { name: "Fertilización" });
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    expect(screen.getByRole("button", { name: "Máquina propia" })).toBeInTheDocument();
    expect(vistos).not.toContain("/api/valores-referencia");
  });
});
