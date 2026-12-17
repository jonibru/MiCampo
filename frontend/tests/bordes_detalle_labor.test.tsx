// Casos borde de la carga en una pantalla y del detalle de labor (tester, commit f666bcf). it.fails = error reproducido.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { abrir, revisarYGuardar } from "./abrir";
import { servidor } from "./preparar";

type Usuario = ReturnType<typeof abrir>["usuario"];

/** Una carpida vieja, de antes del 17/12/2026: ya no se carga con temporales, pero se sigue leyendo (RN-10). */
async function carpidaVieja(usuario: Usuario, personas: number, dias: string, pago: string) {
  estadoSimulada().valores["servicio:carpida"] = { valor: "5.0000", vigente_desde: estadoSimulada().hoy };
  await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }));
  await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Carpida manual");
  await revisarYGuardar(usuario);
  await screen.findByText(/^Listo: carpida/);
  const l = estadoSimulada().labores.at(-1)!;
  l.temporales = { personas, dias, pago_dia: pago, moneda: "ARS", tipo_cambio: "1000.0000", costo_usd: "50.00" };
  return l.id;
}

describe("formulario: errores del backend que no tienen dónde mostrarse", () => {
  // Contrato (docs/api-panel.md, revisar): "Pesos sin ninguna cotización" → 422 con campo costo_real.moneda.
  // FormLabor solo pinta costo_real.importe: el error se guarda pero no se ve y la persona no sabe por qué no guarda.
  it("pesos sin tipo de cambio cargado: el mensaje 'Todavía no hay tipo de cambio cargado.' se ve", async () => {
    servidor.use(http.post("*/api/labores/revisar", () =>
      HttpResponse.json({ error: "validacion", mensaje: "Todavía no hay tipo de cambio cargado.", campo: "costo_real.moneda" }, { status: 422 })));
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 2" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Fertilización");
    await usuario.click(screen.getByLabelText("Contraté el servicio"));
    await usuario.type(screen.getByLabelText("Cuánto costó (opcional)"), "15000");
    await usuario.click(screen.getByRole("button", { name: "Pesos" }));
    await revisarYGuardar(usuario);
    expect(await screen.findByText("Todavía no hay tipo de cambio cargado.", {}, { timeout: 1500 })).toBeInTheDocument();
  });
});

describe("revisión antes de guardar", () => {
  // Contrato: "Insumos: siempre la dosis por ha y la cantidad total (RN-13, la confirmación muestra las dos)".
  it("la pantalla de revisión muestra la dosis por ha además del total", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    await usuario.click(await screen.findByRole("button", { name: "La Loma · Lote 1" }));
    await usuario.selectOptions(screen.getByLabelText("¿Qué se hizo?"), "Pulverización");
    await usuario.click(screen.getByRole("button", { name: "Agregar insumo" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
    await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
    await usuario.type(screen.getByLabelText("Dosis por ha de Glifosato 66%"), "2");
    await revisarYGuardar(usuario);
    await screen.findByRole("button", { name: "Guardar igual" });
    expect(within(screen.getByRole("list", { name: "Insumos de la labor" })).getByText(/2 l\/ha/)).toBeInTheDocument();
  });
});

describe("detalle: temporales de una labor vieja", () => {
  it("1 día se escribe en singular ('1 persona, 1 día'), no '1 días'", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    const id = await carpidaVieja(usuario, 1, "1.00", "20000.0000");
    cleanup();
    abrir("dueno", `/labores/${id}`);
    const dd = await screen.findByText(/^1 persona, 1 d/); // hoy dice "1 persona, 1 días"
    expect(dd).toHaveTextContent(/^1 persona, 1 día$/);
  });

  it("el encargado sin costos ve personas y días, pero no el pago por día que dijo el dueño (RB-18)", async () => {
    const { usuario } = abrir("dueno", "/labores/nueva");
    const id = await carpidaVieja(usuario, 3, "2.00", "25000.0000");
    cleanup();
    abrir("encargado", `/labores/${id}`);
    expect(await screen.findByText("3 personas, 2 días")).toBeInTheDocument();
    expect(screen.queryByText("Pago por día")).not.toBeInTheDocument();
    expect(document.body).not.toHaveTextContent("$");
  });
});

describe("detalle: anulación", () => {
  it("doble toque en Anular: un solo pedido", async () => {
    let pedidos = 0;
    servidor.events.on("request:start", ({ request }) => { if (request.url.endsWith("/anular")) pedidos++; });
    const { usuario } = abrir("dueno", "/labores/la-2");
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    const b = within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" });
    fireEvent.click(b);
    fireEvent.click(b);
    await screen.findByText(/^Anulada\./);
    expect(pedidos).toBe(1);
  });

  // Anulada desde otro dispositivo (o el 204 se perdió y se reintenta): el 404 invalida la lista, la labor deja de
  // estar, el diálogo desaparece con su mensaje y la pantalla dice "No encontramos esa labor", sin decir que está anulada.
  it("si ya estaba anulada, lo dice en vez de 'No encontramos esa labor'", async () => {
    servidor.use(http.post("*/api/labores/:id/anular", () => {
      const l = estadoSimulada().labores.find((x) => x.id === "la-2")!;
      l.anulada_en = new Date().toISOString();
      l.anulada_por = "u-dueno";
      return HttpResponse.json({ error: "no_existe", mensaje: "La labor no existe o ya está anulada." }, { status: 404 });
    }));
    const { usuario } = abrir("dueno", "/labores/la-2");
    await usuario.click(await screen.findByRole("button", { name: "Anular labor" }));
    await usuario.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Anular" }));
    await new Promise((r) => setTimeout(r, 300));
    expect(screen.queryByText("No encontramos esa labor entre las de los últimos 30 días.")).not.toBeInTheDocument();
    expect(screen.getByText(/anulada/i)).toBeInTheDocument();
  });
});
