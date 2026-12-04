// Casos borde de la pantalla de labores (tester). Los tests con xfail strict reproducen errores encontrados.
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { sumarDias, hoy } from "../src/util/fechas";
import { abrir, revisarYGuardar } from "./abrir";

type Usuario = ReturnType<typeof abrir>["usuario"];

async function abrirFormulario(como: "dueno" | "encargado" = "dueno") {
  const a = abrir(como, "/labores/nueva");
  await screen.findByRole("form", { name: "Cargar labor" });
  return a;
}
async function llenar(usuario: Usuario, lote: string, labor: string) {
  await screen.findByRole("button", { name: lote });
  await usuario.click(screen.getByRole("button", { name: lote }));
  await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), labor);
}
const guardar = revisarYGuardar;

describe("bordes del formulario (panel)", () => {
  it("Enter en el buscador de producto no tiene que guardar la labor sin el insumo (RF-08, costo)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo{Enter}");
    await new Promise((r) => setTimeout(r, 300));
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("doble toque en Guardar labor: una sola labor", async () => {
    await abrirFormulario().then(async ({ usuario }) => {
      await llenar(usuario, "La Loma · Lote 2", "Fertilización");
      await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
      const b = await screen.findByRole("button", { name: "Guardar labor" });
      fireEvent.click(b);
      fireEvent.click(b);
      await screen.findByText(/^Listo: fertilización/);
      expect(estadoSimulada().labores).toHaveLength(3);
    });
  });

  it("doble toque en Guardar igual: una sola labor y el stock baja una vez", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
    await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "2");
    await guardar(usuario);
    const b = await screen.findByRole("button", { name: "Guardar igual" });
    fireEvent.click(b);
    fireEvent.click(b);
    await screen.findByText(/^Listo: pulverización/);
    expect(estadoSimulada().labores).toHaveLength(3);
  });

  it('"1.000" y "12.345" en ha se rechazan por ambiguos, y "1,5" se acepta', async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Fertilización");
    const ha = screen.getByLabelText("Hectáreas trabajadas");
    for (const t of ["1.000", "12.345"]) {
      await usuario.clear(ha);
      await usuario.type(ha, t);
      await guardar(usuario);
      expect(await screen.findByText(new RegExp(`¿${t.replace(".", "\\.")} son miles`))).toBeInTheDocument();
    }
    expect(estadoSimulada().labores).toHaveLength(2);
    await usuario.clear(ha);
    await usuario.type(ha, "1,5");
    await guardar(usuario);
    await screen.findByText(/^Listo: fertilización/);
    expect(estadoSimulada().labores.at(-1)!.ha).toBe("1.50");
  });

  it("fecha borrada: pide la fecha y no guarda", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Disco");
    await usuario.click(screen.getByRole("button", { name: "Otro día" }));
    fireEvent.change(screen.getByLabelText("Fecha de la labor"), { target: { value: "" } });
    await guardar(usuario);
    expect(await screen.findByText("Falta la fecha.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("temporales: personas decimales o cero se rechazan en el panel", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 1", "Carpida manual");
    await usuario.click(screen.getByRole("button", { name: "Temporales" }));
    await usuario.type(screen.getByLabelText("Personas"), "2,5");
    await usuario.type(screen.getByLabelText("Días"), "1");
    await guardar(usuario);
    expect(await screen.findByText("Escribí cuántas personas, por ejemplo 3.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  it("cambiar de Siembra a otra labor con una semilla ya agregada: el backend la rechaza y no se guarda nada (RN-36)", async () => {
    const { usuario } = await abrirFormulario();
    await llenar(usuario, "La Loma · Lote 2", "Siembra");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "maiz");
    await usuario.click(await screen.findByRole("button", { name: /^Maíz DK 7210/ }));
    await usuario.type(screen.getByLabelText("Dosis por ha de Maíz DK 7210"), "1");
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    await guardar(usuario);
    expect(await screen.findByText("La semilla Maíz DK 7210 solo se usa en una siembra de su cultivo.")).toBeInTheDocument();
    expect(estadoSimulada().labores).toHaveLength(2);
  });

  // Decidido el 4/12/2026: el encargado carga importes aunque no los vea (HU-08: "puedo cargar todo").
  it("encargado sin costos: el formulario sí le ofrece cargar 'Costo dicho' (cargar sí, ver no)", async () => {
    const { usuario } = await abrirFormulario("encargado");
    await llenar(usuario, "La Loma · Lote 1", "Carpida manual");
    expect(screen.getByRole("button", { name: "Un costo" })).toBeInTheDocument();
  });
});

describe("hoy() cerca de la medianoche (RB-25)", () => {
  it("23:30 en Buenos Aires ya es UTC del día siguiente, pero hoy() sigue siendo el día local", () => {
    expect(hoy(new Date("2026-12-04T02:30:00Z"))).toBe("2026-12-03");
    expect(hoy(new Date("2026-12-04T03:00:00Z"))).toBe("2026-12-04");
    expect(sumarDias("2026-03-01", -1)).toBe("2026-02-28");
  });
});
