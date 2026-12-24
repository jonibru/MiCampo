// Pantalla de campos y lotes (RF-01, RN-07, RN-12): todos los ven; solo el dueño crea, edita, archiva y borra.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir } from "./abrir";

// Estado inicial de la simulada (estado.ts):
//   La Loma:  Lote 1 (120 ha limpias, 30 de monte, ciclo Soja 2026/27 abierto) · Lote 2 (80 ha, en preparación)
//   El Bajo:  Lote 3 (50 ha limpias, 10 de monte, sin ciclo)
//   Campo Viejo (archivado): Lote Viejo (40 ha)

const campo = (nombre: string) => screen.findByRole("region", { name: `Campo ${nombre}` });

describe("ver campos y lotes", () => {
  it("muestra los campos activos con sus lotes, ha y ciclo; los archivados no", async () => {
    abrir("dueno", "/campos");
    const loma = await campo("La Loma");
    const lotes = within(loma).getAllByRole("listitem");
    expect(lotes).toHaveLength(2);
    expect(lotes[0]).toHaveTextContent("Lote 1");
    expect(lotes[0]).toHaveTextContent("120 ha limpias · 30 ha de monte");
    expect(lotes[0]).toHaveTextContent("Soja 2026/27");
    expect(lotes[1]).toHaveTextContent("80 ha limpias");
    expect(lotes[1]).not.toHaveTextContent("monte");
    expect(lotes[1]).toHaveTextContent("En preparación");
    const bajo = await campo("El Bajo");
    expect(bajo).toHaveTextContent("En preparación"); // sin ciclo es lo mismo: no está sembrado (pedido del 24/12)
    expect(bajo).not.toHaveTextContent("Sin ciclo");
    expect(screen.queryByRole("region", { name: "Campo Campo Viejo" })).not.toBeInTheDocument();
  });

  it("el encargado los ve pero no tiene cómo cambiarlos", async () => {
    abrir("encargado", "/campos");
    await campo("La Loma");
    expect(screen.queryByRole("button", { name: /nuevo campo/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /editar/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /agregar lote/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /archivados/i })).not.toBeInTheDocument();
  });
});

describe("campos", () => {
  it("el dueño crea un campo", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Nuevo campo" }));
    await usuario.type(screen.getByLabelText("Nombre del campo"), "San Pedro");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await campo("San Pedro")).toBeInTheDocument();
    expect(screen.getByText("Este campo todavía no tiene lotes.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("pide el nombre y avisa si ya hay un campo con ese nombre", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Nuevo campo" }));
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Escribí el nombre del campo.")).toBeInTheDocument();
    await usuario.type(screen.getByLabelText("Nombre del campo"), "la loma");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Ya hay un campo con ese nombre.")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("el dueño renombra un campo", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("El Bajo");
    await usuario.click(screen.getByRole("button", { name: "Editar campo El Bajo" }));
    const nombre = screen.getByLabelText("Nombre del campo");
    await usuario.clear(nombre);
    await usuario.type(nombre, "El Bajo Norte");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await campo("El Bajo Norte")).toBeInTheDocument();
  });

  it("archiva un campo sin ciclos abiertos: sale de la lista y se ve y se desarchiva desde 'Ver archivados' (RN-07)", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("El Bajo");
    await usuario.click(screen.getByRole("button", { name: "Editar campo El Bajo" }));
    await usuario.click(screen.getByRole("button", { name: "Archivar" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Campo El Bajo" })).not.toBeInTheDocument());

    await usuario.click(screen.getByRole("button", { name: "Ver archivados" }));
    const viejo = await campo("Campo Viejo");
    expect(within(viejo).getByText("Archivado")).toBeInTheDocument();
    expect(within(viejo).getByText("Lote Viejo")).toBeInTheDocument();
    expect(within(viejo).queryByRole("button", { name: /agregar lote/i })).not.toBeInTheDocument();
    await usuario.click(within(await campo("El Bajo")).getByRole("button", { name: "Desarchivar El Bajo" }));
    await waitFor(() => expect(estadoSimulada().campos.find((c) => c.nombre === "El Bajo")?.archivado).toBe(false));
  });

  it("no archiva un campo con un ciclo abierto o en preparación: lo dice", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Editar campo La Loma" }));
    await usuario.click(screen.getByRole("button", { name: "Archivar" }));
    expect(await screen.findByText("Cerrá los lotes de este campo antes de archivarlo.")).toBeInTheDocument();
    expect(estadoSimulada().campos.find((c) => c.nombre === "La Loma")?.archivado).toBe(false);
  });

  it("borra un campo sin lotes, con confirmación; un campo con lotes no ofrece borrar", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Nuevo campo" }));
    await usuario.type(screen.getByLabelText("Nombre del campo"), "Prueba");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await campo("Prueba");

    await usuario.click(screen.getByRole("button", { name: "Editar campo La Loma" }));
    expect(screen.queryByRole("button", { name: "Borrar" })).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cancelar" }));

    await usuario.click(screen.getByRole("button", { name: "Editar campo Prueba" }));
    await usuario.click(screen.getByRole("button", { name: "Borrar" }));
    expect(screen.getByRole("dialog", { name: "¿Borrar el campo Prueba?" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Borrar" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Campo Prueba" })).not.toBeInTheDocument());
  });
});

describe("lotes", () => {
  it("el dueño agrega un lote con ha limpias y de monte; el monte es opcional", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("El Bajo");
    await usuario.click(screen.getByRole("button", { name: "Agregar lote a El Bajo" }));
    await usuario.type(screen.getByLabelText("Nombre del lote"), "Lote 5");
    await usuario.type(screen.getByLabelText("Hectáreas limpias"), "95,5");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const bajo = await campo("El Bajo");
    const nuevo = (await within(bajo).findByText("Lote 5")).closest("li")!;
    expect(nuevo).toHaveTextContent("95,5 ha limpias");
    expect(nuevo).not.toHaveTextContent("monte");
    expect(estadoSimulada().lotes.find((l) => l.nombre === "Lote 5")).toMatchObject({ ha_limpias: "95.50", ha_monte: "0.00" });
  });

  it("valida lo escrito: nombre, ha que no son número y miles ambiguos; y lo que dice el backend (nombre repetido)", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("El Bajo");
    await usuario.click(screen.getByRole("button", { name: "Agregar lote a El Bajo" }));
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Escribí el nombre del lote.")).toBeInTheDocument();
    expect(screen.getByText("Escribí las ha limpias, por ejemplo 120 o 12,5.")).toBeInTheDocument();

    await usuario.type(screen.getByLabelText("Nombre del lote"), "lote 3");
    await usuario.type(screen.getByLabelText("Hectáreas limpias"), "1.000");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText(/son miles/)).toBeInTheDocument();

    await usuario.clear(screen.getByLabelText("Hectáreas limpias"));
    await usuario.type(screen.getByLabelText("Hectáreas limpias"), "10");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    expect(await screen.findByText("Ya hay un lote con ese nombre en este campo.")).toBeInTheDocument();
  });

  it("corrige las ha limpias con el ciclo abierto: el ciclo en curso las toma (RN-12)", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Editar lote Lote 1" }));
    expect(screen.getByText("El cambio vale para el ciclo en curso.")).toBeInTheDocument();
    const limpias = screen.getByLabelText("Hectáreas limpias");
    expect(limpias).toHaveValue("120");
    await usuario.clear(limpias);
    await usuario.type(limpias, "125,5");
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByText(/125,5 ha limpias · 30 ha de monte/)).toBeInTheDocument();
    const lote = estadoSimulada().lotes.find((l) => l.id === "lo-1")!;
    expect(lote.ha_limpias).toBe("125.50");
    expect(lote.ciclo?.ha_limpias).toBe("125.50");
  });

  it("sin cambios no pide nada al backend y cierra", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Editar lote Lote 1" }));
    await usuario.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(estadoSimulada().lotes.find((l) => l.id === "lo-1")?.ha_limpias).toBe("120.00");
  });

  it("borra un lote sin ciclo; uno con ciclo no ofrece borrar (RN-07)", async () => {
    const { usuario } = abrir("dueno", "/campos");
    await campo("La Loma");
    await usuario.click(screen.getByRole("button", { name: "Editar lote Lote 1" }));
    expect(screen.queryByRole("button", { name: "Borrar lote" })).not.toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Cancelar" }));

    await usuario.click(screen.getByRole("button", { name: "Editar lote Lote 3" }));
    await usuario.click(screen.getByRole("button", { name: "Borrar lote" }));
    expect(screen.getByRole("dialog", { name: "¿Borrar el lote Lote 3?" })).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Borrar" }));
    await waitFor(() => expect(screen.queryByText("Lote 3")).not.toBeInTheDocument());
    expect(estadoSimulada().lotes.some((l) => l.id === "lo-3")).toBe(false);
  });
});
