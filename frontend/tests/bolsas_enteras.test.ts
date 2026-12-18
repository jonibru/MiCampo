// Bolsas enteras (decisión del 17/12/2026): la API simulada redondea para arriba como la base, así el panel se prueba
// con la misma regla.
import { describe, expect, it } from "vitest";
import "./preparar";

const pedir = (cuerpo: unknown) => fetch("http://localhost/api/compras/revisar", {
  method: "POST", headers: { Authorization: "Bearer sim-dueno", "Content-Type": "application/json" }, body: JSON.stringify(cuerpo),
});

describe("bolsas enteras en la simulada", () => {
  it("una compra de 10,5 bolsas se revisa como 11", async () => {
    const r = await pedir({ fecha: "2026-12-03", moneda: "USD", items: [{ catalogo_id: "cat-3", cantidad: "10.5", precio_unitario: "55" }] });
    expect(r.status).toBe(200);
    expect((await r.json()).items[0].cantidad).toBe("11.000");
  });

  it("lo que no va en bolsas no se redondea", async () => {
    const r = await pedir({ fecha: "2026-12-03", moneda: "USD", items: [{ catalogo_id: "cat-1", cantidad: "10.5", precio_unitario: "4" }] });
    expect((await r.json()).items[0].cantidad).toBe("10.500");
  });
});
