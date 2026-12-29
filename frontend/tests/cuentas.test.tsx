// Cuentas de rendimiento (27/12/2026): qué deja un cultivo, en un lote o en 100 ha. Los gastos no se suponen. Es un margen (RB-18).
import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { calcularMargen } from "../src/util/margen";
import { abrir } from "./abrir";
import { HOY } from "./preparar";

const RUTA = "/cuanto-me-deja";
type Usuario = ReturnType<typeof abrir>["usuario"];

function conPrecios() {
  const e = estadoSimulada();
  e.granos["cu-1"] = { precio: "300", flete: null };
  e.granos["cu-5"] = { precio: "180", flete: null };
  // Cargado, pero no se usa: las labores y los insumos de un cultivo no se suponen.
  e.referencias["cu-5"] = { malo: null, normal: null, bueno: null, cosecha: null, gasto_total: "120", vigente_desde: HOY };
  return e;
}
const listo = () => screen.findByRole("table", { name: /^Lo que deja/ });
const deja = () => [...document.querySelectorAll(".rindes__deja > b")].map((c) => c.textContent);
const totales = () => [...document.querySelectorAll(".rindes__total")].map((c) => c.textContent);
const GASTOS = "Labores e insumos en US$ por ha", COSECHA = "Cosecha en US$ por ha", FLETE = "Flete y comisión en US$ por tonelada";
async function poner(u: Usuario, etiqueta: string, valor: string) {
  await u.clear(screen.getByLabelText(etiqueta));
  await u.type(screen.getByLabelText(etiqueta), valor);
}

describe("el margen en %", () => {
  const base = { precio: "300", flete: "55", gastos: ["204.65"], cosecha: "45" };
  it("es lo que deja sobre lo que se pone: gastos, cosecha y alquiler", () => {
    expect(calcularMargen({ ...base, campo: "propio", alquiler: null }).enPct("2200")).toBe("116"); // 289,35 / 249,65
    expect(calcularMargen({ ...base, campo: "alquilado_kg", alquiler: "400" }).enPct("2200")).toBe("55"); // 191,35 / 347,65
    expect(calcularMargen({ ...base, campo: "alquilado_pct", alquiler: "20" }).enPct("2200")).toBe("51"); // 181,55 / 357,45
    expect(calcularMargen({ ...base, campo: "propio", alquiler: null }).enPct("0")).toBe("-100");
  });
  it("sin nada puesto no hay %", () => {
    expect(calcularMargen({ ...base, gastos: ["0"], cosecha: "0", campo: "propio", alquiler: null }).enPct("2200")).toBeNull();
  });
});

describe("la calculadora", () => {
  it("el cultivo trae su precio, sus rindes, la cosecha (60) y el flete (56), pero no las labores: sin ellas no hay cuenta", async () => {
    conPrecios();
    const { usuario } = abrir("dueno", RUTA);
    await listo();
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "cu-5");
    expect(screen.getByLabelText("Precio de venta en US$ por tonelada")).toHaveValue("180");
    expect(screen.getByLabelText("Rinde normal, en kilos por ha")).toHaveValue("1700");
    expect(screen.getByLabelText(GASTOS)).toHaveValue("");
    for (const cultivo of ["cu-1", "cu-6", "cu-7", "cu-5"]) {
      await usuario.selectOptions(screen.getByLabelText("Cultivo"), cultivo);
      expect(screen.getByLabelText(COSECHA)).toHaveValue("60");
      expect(screen.getByLabelText(FLETE)).toHaveValue("56");
    }
    expect(deja()).toEqual(["—", "—", "—"]);
    expect(screen.getByText("Para ver la cuenta, poné los gastos.")).toBeInTheDocument();
  });

  it("sorgo en un lote sin sembrar, con los gastos a mano: dice qué no incluye", async () => {
    const e = conPrecios();
    e.alquileres = [{ campo_id: e.lotes.find((l) => l.id === "lo-2")!.campo_id, campana: 2026, modo: "propio", alquiler: null, cultivo: null }];
    const { usuario } = abrir("dueno", RUTA);
    await listo();
    await usuario.selectOptions(screen.getByLabelText("Lote"), "lo-2");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "cu-5");
    await poner(usuario, GASTOS, "120");
    expect(deja()[1]).toBe("30,80"); // 1700 × 0,124 − 120 − 60
    expect(screen.queryByText(/^La cuenta no incluye/)).not.toBeInTheDocument();
    await usuario.clear(screen.getByLabelText(COSECHA));
    await usuario.clear(screen.getByLabelText(FLETE));
    // 1700 × 0,18 − 120
    expect(deja()[1]).toBe("186,00");
    expect(screen.getByText("La cuenta no incluye la cosecha y el flete.")).toBeInTheDocument();
    await poner(usuario, COSECHA, "45");
    await poner(usuario, FLETE, "50");
    expect(deja()[1]).toBe("56,00"); // 1700 × 0,13 − 165
    expect(document.querySelector(".rindes__normal small")).toHaveTextContent(/^34\s%$/);
    expect(totales()[1]).toBe("4.480"); // 80 ha
    expect(screen.queryByText(/^La cuenta no incluye/)).not.toBeInTheDocument();
    expect(e.granos["cu-5"].flete).toBeNull();
  });

  it("los números de un cultivo no pasan a otro", async () => {
    conPrecios();
    const { usuario } = abrir("dueno", RUTA);
    await listo();
    await poner(usuario, GASTOS, "200");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "cu-5");
    expect(screen.getByLabelText(GASTOS)).toHaveValue("");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "cu-1");
    expect(screen.getByLabelText(GASTOS)).toHaveValue("200");
  });

  it("un lote sembrado trae su cultivo y lo ya gastado; se puede pasar a mano, y con otro cultivo no se ofrece", async () => {
    const e = conPrecios();
    e.labores = e.labores.filter((l) => l.id === "la-1");
    Object.assign(e.labores[0].costos, { costo_servicio_usd: "12000.00", costo_insumos_usd: "0.00", costo_total_usd: "12000.00" });
    const { usuario } = abrir("dueno", RUTA);
    await listo();
    await usuario.selectOptions(screen.getByLabelText("Lote"), "lo-1");
    expect(screen.getByLabelText("Cultivo")).toHaveValue("cu-1");
    expect(screen.getByText("US$ 100,00 por ha")).toBeInTheDocument(); // 12.000 en 120 ha
    expect(deja()[1]).toBe("376,80"); // 2200 × 0,244 − 100 − 60
    expect(screen.getByText(/^La cuenta no incluye lo que falta gastar/)).toBeInTheDocument();
    await poner(usuario, "Falta gastar en US$ por ha", "60");
    expect(deja()[1]).toBe("316,80");
    await usuario.click(screen.getByRole("button", { name: "A mano" }));
    await poner(usuario, GASTOS, "300");
    expect(deja()[1]).toBe("176,80");
    await usuario.selectOptions(screen.getByLabelText("Cultivo"), "cu-5");
    expect(screen.queryByRole("button", { name: "Los del lote" })).not.toBeInTheDocument();
  });

  it("el alquiler viene del campo y se puede cambiar: en kilos de soja, en dólares o en %", async () => {
    const e = conPrecios();
    e.alquileres = [{ campo_id: e.lotes.find((l) => l.id === "lo-2")!.campo_id, campana: 2026, modo: "alquilado_kg", alquiler: "100", cultivo: { id: "cu-1", nombre: "Soja" } }];
    const { usuario } = abrir("dueno", `${RUTA}?lote=lo-2&cultivo=cu-5`);
    await listo();
    await poner(usuario, GASTOS, "20");
    expect(deja()[1]).toBe("100,80"); // 1700 × 0,124 − 80, menos 100 kg de soja a US$ 300
    const unidad = screen.getByLabelText("En qué se paga el alquiler");
    await usuario.selectOptions(unidad, "usd");
    await poner(usuario, "Alquiler", "50");
    expect(deja()[1]).toBe("80,80");
    await usuario.selectOptions(unidad, "pct");
    await poner(usuario, "Alquiler", "20");
    expect(deja()[1]).toBe("88,64"); // 1700 × 0,8 × 0,124 − 80
    await poner(usuario, "Alquiler", "120");
    expect(screen.getByRole("alert")).toHaveTextContent("No puede pasar del 100 %.");
  });
});

describe("cómo se llega y quién la ve", () => {
  it("desde un lote que todavía no está sembrado, con ese lote elegido", async () => {
    conPrecios();
    const { usuario } = abrir("dueno", "/lotes/lo-2");
    await usuario.click(await screen.findByRole("link", { name: "Cuentas de rendimiento" }));
    await listo();
    expect(screen.getByLabelText("Lote")).toHaveValue("lo-2");
  });
  it("un encargado sin permiso no la ve (RB-18)", async () => {
    estadoSimulada().establecimiento.visibilidad_encargado = "costos";
    abrir("encargado", RUTA);
    expect(await screen.findByText(/No tenés permiso para ver los márgenes/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Cultivo")).not.toBeInTheDocument();
  });
});
