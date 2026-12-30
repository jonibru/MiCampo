// Puntos de lluvia (RF-35, pedido del 22/12/2026): administrarlos, cargar por punto y ver el promedio del día.
import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrirCarga, abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

const NOMBRES = ["Casa", "Rivas", "Estancia", "Gustavo"];
const conPuntos = () => estadoSimulada().puntos.push(...NOMBRES.map((nombre) => ({ id: `p-${nombre}`, nombre, archivado: false })));

async function cargar(usuario: ReturnType<typeof abrir>["usuario"], mm: Record<string, string>) {
  await abrirCarga(usuario);
  for (const [punto, valor] of Object.entries(mm)) await usuario.type(await screen.findByLabelText(punto), valor);
  await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
}

describe("cargar por punto", () => {
  beforeEach(conPuntos);

  it("un casillero por punto; el día muestra el promedio y, al tocarlo, lo de cada uno", async () => {
    const { usuario } = abrir("dueno");
    await cargar(usuario, { Casa: "15", Rivas: "20", Estancia: "40", Gustavo: "15" });
    expect(await screen.findByText("Listo: 22,5 mm de promedio en 4 zonas el jue 3/12.")).toBeInTheDocument();
    expect(await screen.findByText("Total del mes: 47,5 mm")).toBeInTheDocument();     // 22,5 de hoy y 25 de ayer
    await usuario.click(screen.getByRole("button", { name: "jueves 3: 22,5 mm" }));
    expect(screen.getByText("Total del día: 22,5 mm")).toBeInTheDocument();
    const lista = screen.getByRole("list", { name: "Lluvia por zona y cargas generales" });
    expect(within(lista).getAllByRole("listitem")).toHaveLength(4);
    expect(within(lista).getByText("Rivas · 20 mm")).toBeInTheDocument();
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    await abrirCarga(usuario);
    expect(screen.getByLabelText("Casa")).toHaveValue("");
  });

  it("un punto vacío cuenta como 0 y no se guarda como carga", async () => {
    const { usuario } = abrir("dueno");
    await cargar(usuario, { Casa: "15", Rivas: "20" });
    expect(await screen.findByText("Listo: 8,8 mm de promedio en 4 zonas el jue 3/12.")).toBeInTheDocument();
    expect(estadoSimulada().lluvias.filter((l) => l.fecha === HOY).map((l) => l.punto_id)).toEqual(["p-Casa", "p-Rivas"]);
    await usuario.click(await screen.findByRole("button", { name: "jueves 3: 8,8 mm" }));
    expect(screen.getByText("Total del día: 8,8 mm")).toBeInTheDocument();
    expect(screen.getByText("Estancia · 0 mm")).toBeInTheDocument();
  });

  it("general: un solo casillero, que vale para todos los puntos", async () => {
    const { usuario } = abrir("dueno");
    await abrirCarga(usuario);
    await screen.findByLabelText("Casa");
    expect(screen.getByRole("button", { name: "Por zona" })).toHaveAttribute("aria-pressed", "true");
    await usuario.click(screen.getByRole("button", { name: "Ayer" }));
    await usuario.click(screen.getByRole("button", { name: "General" }));
    expect(screen.queryByLabelText("Casa")).toBeNull();
    expect(screen.getByText("Vale para todas las zonas.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ayer" })).toHaveAttribute("aria-pressed", "true");   // la fecha se mantiene
    await usuario.click(screen.getByRole("button", { name: "Hoy" }));
    await usuario.type(screen.getByLabelText("Milímetros"), "12");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("Listo: 12 mm el jue 3/12.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "jueves 3: 12 mm" })).toBeInTheDocument();
  });

  it("con lluvia general ese día, avisa que se suma a los puntos", async () => {
    const { usuario } = abrir("dueno");
    await abrirCarga(usuario);
    await usuario.click(await screen.findByRole("button", { name: "General" }));
    await usuario.type(screen.getByLabelText("Milímetros"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(/^Listo:/);
    await usuario.click(screen.getByRole("button", { name: "Por zona" }));
    await cargar(usuario, { Casa: "4" });
    expect(await screen.findByText("Ojo: ese día ya hay 10 mm de lluvia general, que se suman a todos los puntos.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    expect(await screen.findByRole("button", { name: "jueves 3: 11 mm" })).toBeInTheDocument();
  });

  it("sin ningún número no guarda, y un número mal escrito se marca en su punto", async () => {
    const { usuario } = abrir("dueno");
    await abrirCarga(usuario);
    await screen.findByLabelText("Casa");
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    expect(await screen.findByText("Escribí los mm de al menos una zona.")).toBeInTheDocument();
    await cargar(usuario, { Casa: "10", Rivas: "2000" });
    expect(await screen.findByText("No puede haber más de 1000 mm en una lluvia.")).toBeInTheDocument();
    expect(screen.getByLabelText("Rivas")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Casa")).toHaveAttribute("aria-invalid", "false");
  });

  it("si ese punto ya tiene mm ese día, avisa y deja guardar igual", async () => {
    const { usuario } = abrir("dueno");
    await cargar(usuario, { Casa: "15" });
    await screen.findByText(/^Listo:/);
    await cargar(usuario, { Casa: "5" });
    expect(await screen.findByText("Ojo: ese día ya hay 15 mm cargados en Casa.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Guardar igual" }));
    await waitFor(() => expect(estadoSimulada().lluvias.filter((l) => l.fecha === HOY)).toHaveLength(2));
  });

  it("si se corta la señal, el reintento lleva la misma clave", async () => {
    const claves: (string | null)[] = [];
    servidor.use(http.post("*/api/lluvias/mediciones", ({ request }) => {
      claves.push(request.headers.get("Idempotency-Key"));
      return claves.length === 1 ? HttpResponse.error() : undefined;
    }));
    const { usuario } = abrir("dueno");
    await cargar(usuario, { Casa: "15" });
    await waitFor(() => expect(claves).toHaveLength(1));
    await abrirCarga(usuario);
    await waitFor(() => expect(screen.getByRole("button", { name: "Guardar lluvia" })).toBeEnabled());
    await usuario.click(screen.getByRole("button", { name: "Guardar lluvia" }));
    await screen.findByText(/^Listo:/);
    expect(claves[1]).toBe(claves[0]);
  });
});

describe("sin puntos", () => {
  it("la carga sigue con un solo casillero", async () => {
    const { usuario } = abrir("dueno");
    await abrirCarga(usuario);
    expect(await screen.findByLabelText("Milímetros")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Por zona" })).toBeNull();
    expect(screen.getByRole("link", { name: /Agregá las zonas/ })).toHaveAttribute("href", "/puntos-lluvia");
  });
});

describe("administrar los puntos", () => {
  it("el dueño agrega, renombra y archiva", async () => {
    const { usuario } = abrir("dueno", "/puntos-lluvia");
    await screen.findByText(/Todavía no hay zonas/);
    await usuario.click(screen.getByRole("button", { name: "Nueva zona" }));
    await usuario.type(screen.getByLabelText("Nombre de la zona"), "Casa");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await usuario.click(await screen.findByRole("button", { name: "Editar Casa" }));
    await usuario.type(screen.getByLabelText("Nombre de la zona"), " nueva");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await usuario.click(await screen.findByRole("button", { name: "Editar Casa nueva" }));
    await usuario.click(screen.getByRole("button", { name: "Archivar" }));
    expect(await screen.findByText(/Todavía no hay zonas/)).toBeInTheDocument();
  });

  it("un nombre repetido se marca y el encargado agrega pero no edita", async () => {
    conPuntos();
    const { usuario } = abrir("encargado", "/puntos-lluvia");
    await screen.findByText("Casa");
    expect(screen.queryByRole("button", { name: "Editar Casa" })).toBeNull();
    await usuario.click(screen.getByRole("button", { name: "Nueva zona" }));
    await usuario.type(screen.getByLabelText("Nombre de la zona"), "casa");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Ya hay un punto de lluvia con ese nombre.")).toBeInTheDocument();
  });
});
