// Campo propio o alquilado por campaña y referencias por cultivo (26/12/2026; RF-01, RF-37, RF-47, RN-29, RB-18).
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";

const campo = (nombre: string) => screen.findByRole("region", { name: `Campo ${nombre}` });
const guardar = (d: HTMLElement) => userEvent.click(within(d).getByRole("button", { name: "Guardar" }));

describe("campo propio o alquilado", () => {
  async function dialogo() {
    abrir("dueno", "/campos");
    await userEvent.click(await screen.findByRole("button", { name: "Definir si La Loma es propio o alquilado" }));
    return screen.findByRole("dialog");
  }

  it("arranca sin definir y el dueño carga los kilos y el grano", async () => {
    const d = await dialogo();
    expect(await campo("La Loma")).toHaveTextContent("Campaña 2026/27Sin definir");
    await userEvent.click(within(d).getByRole("button", { name: "Alquilado en kilos" }));
    await guardar(d);
    expect(d).toHaveTextContent("Escribí los kilos, por ejemplo 400.");
    expect(d).toHaveTextContent("Elegí en qué grano se paga.");
    await userEvent.type(within(d).getByLabelText("Kilos por ha"), "400");
    await userEvent.selectOptions(within(d).getByLabelText("Se paga en"), "Soja");
    await guardar(d);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await campo("La Loma")).toHaveTextContent("Alquilado, 400 kg de soja por ha");
    expect(await campo("El Bajo")).toHaveTextContent("Sin definir");
  });

  it("cada campaña lleva lo suyo", async () => {
    const d = await dialogo();
    await userEvent.click(within(d).getByRole("button", { name: "Alquilado en %" }));
    await userEvent.type(within(d).getByLabelText("Parte de lo cosechado"), "20");
    await userEvent.click(within(d).getByRole("button", { name: "2027/28" }));
    expect(within(d).queryByLabelText("Parte de lo cosechado")).not.toBeInTheDocument(); // lo de otra campaña no se arrastra
    await userEvent.click(within(d).getByRole("button", { name: "Propio" }));
    await guardar(d);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(estadoSimulada().alquileres).toEqual([expect.objectContaining({ campana: 2027, modo: "propio", alquiler: null })]);
    expect(await campo("La Loma")).toHaveTextContent("Sin definir");
  });

  it("sin elegir no guarda, y lo que rechaza el servidor va junto al dato", async () => {
    const d = await dialogo();
    await guardar(d);
    expect(d).toHaveTextContent("Elegí si el campo es propio o alquilado.");
    await userEvent.click(within(d).getByRole("button", { name: "Alquilado en %" }));
    await userEvent.type(within(d).getByLabelText("Parte de lo cosechado"), "120");
    await guardar(d);
    expect(await within(d).findByText("El alquiler no puede pasar del 100 %.")).toBeInTheDocument();
    expect(within(d).getByLabelText("Parte de lo cosechado")).toHaveAttribute("aria-invalid", "true");
  });

  it("el encargado lo ve solo si ve todo, y no lo cambia", async () => {
    abrir("encargado", "/campos");
    expect(await campo("La Loma")).not.toHaveTextContent("Sin definir");
  });

  it("el encargado que ve todo lo lee, sin botón", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "todo";
    abrir("encargado", "/campos");
    await waitFor(async () => expect(await campo("La Loma")).toHaveTextContent("Sin definir"));
    expect(screen.queryByRole("button", { name: /propio o alquilado/ })).not.toBeInTheDocument();
  });

  it("un campo con alquiler cargado no se borra (RN-07)", async () => {
    const e = estadoSimulada();
    e.lotes = e.lotes.filter((l) => l.campo_id !== e.campos.find((c) => c.nombre === "El Bajo")!.id);
    e.alquileres.push({ campo_id: e.campos.find((c) => c.nombre === "El Bajo")!.id, campana: 2026, modo: "propio", alquiler: null, cultivo: null });
    abrir("dueno", "/campos");
    await userEvent.click(await screen.findByRole("button", { name: "Editar campo El Bajo" }));
    await userEvent.click(await screen.findByRole("button", { name: "Borrar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Borrar" }));
    expect(await screen.findByText(/tiene lotes o alquiler cargado/)).toBeInTheDocument();
  });
});

describe("valores por cultivo", () => {
  async function porCultivo() {
    const r = abrir("dueno", "/valores");
    await userEvent.click(await screen.findByRole("button", { name: "Por cultivo" }));
    await screen.findByRole("listitem", { name: "Soja" });
    return r;
  }

  it("muestra los rindes de arranque y qué falta cargar", async () => {
    await porCultivo();
    const soja = screen.getByRole("listitem", { name: "Soja" });
    expect(soja).toHaveTextContent("Rindes, en kg por haBajo1.500Normal2.200Bueno3.000");
    expect(soja).toHaveTextContent("Cosecha: US$ 60,00 por ha");
    expect(soja).toHaveTextContent("Flete y comisión: US$ 56 por tonelada");
    expect(soja).toHaveTextContent("Gasto total: sin cargar");
    expect(screen.getByRole("listitem", { name: "Cebada" })).toHaveTextContent("Rindes: sin cargar");
  });

  it("el dueño cambia los de un cultivo", async () => {
    await porCultivo();
    await userEvent.click(screen.getByRole("button", { name: "Editar Soja" }));
    const d = await screen.findByRole("dialog");
    const normal = within(d).getByLabelText("Rinde normal");
    expect(normal).toHaveValue("2200");
    await userEvent.clear(normal);
    await userEvent.type(within(d).getByLabelText("Gasto total"), "320,5");
    await guardar(d);
    expect(await within(d).findByText("Falta el rinde normal.")).toBeInTheDocument();
    await userEvent.type(normal, "2400");
    const flete = within(d).getByLabelText("Flete y comisión");
    expect(flete).toHaveValue("56");
    await userEvent.clear(flete);
    await userEvent.type(flete, "40");
    await guardar(d);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const soja = screen.getByRole("listitem", { name: "Soja" });
    expect(soja).toHaveTextContent("Normal2.400");
    expect(estadoSimulada().granos["cu-1"].flete).toBe("40"); // con el que se paga cada orden
    expect(soja).toHaveTextContent("Gasto total: US$ 320,50 por ha");
  });

  it("el precio de venta se carga acá, con su fecha, y después no se puede dejar vacío", async () => {
    abrir("dueno", "/valores?ver=cultivos&cultivo=cu-2");
    let d = await screen.findByRole("dialog", { name: "Referencias de maíz" });
    await userEvent.type(within(d).getByLabelText("Precio de venta"), "180,5");
    await guardar(d);
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getByRole("listitem", { name: "Maíz" })).toHaveTextContent(/Precio de venta: US\$ 180,5 por tonelada, desde el/);
    await userEvent.click(screen.getByRole("button", { name: "Editar Maíz" }));
    d = await screen.findByRole("dialog", { name: "Referencias de maíz" });
    await userEvent.clear(within(d).getByLabelText("Precio de venta"));
    await guardar(d);
    expect(await within(d).findByText("Falta el precio de venta.")).toBeInTheDocument();
  });

  it("lo escrito en la otra solapa no se pierde al pasar", async () => {
    abrir("dueno", "/valores");
    const siembra = await screen.findByLabelText("Siembra");
    await userEvent.clear(siembra);
    await userEvent.type(siembra, "50");
    await userEvent.click(screen.getByRole("button", { name: "Por cultivo" }));
    await screen.findByRole("listitem", { name: "Soja" });
    expect(screen.getByLabelText("Siembra")).not.toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Por labor" }));
    expect(screen.getByLabelText("Siembra")).toHaveValue("50");
  });

  it("se puede entrar directo, y quien no ve márgenes no los ve (RB-18)", async () => {
    abrir("encargado", "/valores?ver=cultivos");
    expect(await screen.findByText("Los cambia el dueño.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Por cultivo" })).not.toBeInTheDocument();
    expect(screen.queryByRole("listitem", { name: "Soja" })).not.toBeInTheDocument();
  });
});
