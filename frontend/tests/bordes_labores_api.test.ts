// Casos borde de la API simulada de labores, contra docs/api-panel.md y el diseño. xfail strict = error reproducido.
import { describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import { stockDe } from "../src/api/simulada/productos";

async function pedir(token: string, ruta: string, cuerpo?: unknown, extra: Record<string, string> = {}, metodo?: string) {
  const r = await fetch(`http://localhost${ruta}`, {
    method: metodo ?? (cuerpo !== undefined ? "POST" : "GET"),
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json", ...extra },
    body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
  });
  const texto = await r.text();
  return { estado: r.status, cuerpo: texto ? JSON.parse(texto) : null };
}
const D = "sim-dueno";
const E = "sim-encargado";
const base = { lote_id: "lo-1", fecha: "2026-12-03", tipo: "disco", ha: "10", insumos: [] as unknown[] };
const claves = (o: unknown, acc: string[] = []): string[] => {
  if (Array.isArray(o)) o.forEach((x) => claves(x, acc));
  else if (o && typeof o === "object") for (const [k, v] of Object.entries(o)) { acc.push(k); claves(v, acc); }
  return acc;
};
const hoyS = () => estadoSimulada().hoy;

describe("plata", () => {
  it("semillas/ha de maíz (80000 semillas por bolsa): 80000 semillas/ha x 80 ha = 80 bolsas, US$ 14.400 (RN-13)", async () => {
    const r = await pedir(D, "/api/labores/revisar", {
      lote_id: "lo-2", fecha: hoyS(), tipo: "siembra", ha: "80", cultivo_id: "cu-2",
      insumos: [{ catalogo_id: "cat-4", dosis_ha: "80000", unidad: "semilla" }],
    });
    expect(r.estado).toBe(200);
    expect(r.cuerpo.insumos[0]).toMatchObject({ cantidad_producto: "80.000", costo_usd: "14400.00" });
  });

  it("semillas/ha en soja (sin semillas por bolsa) se rechaza; kg/ha y bolsas/ha dan la misma cantidad", async () => {
    const m = { lote_id: "lo-1", fecha: hoyS(), tipo: "siembra", ha: "120", cultivo_id: "cu-1" };
    const a = await pedir(D, "/api/labores/revisar", { ...m, insumos: [{ catalogo_id: "cat-3", dosis_ha: "1000", unidad: "semilla" }] });
    expect(a.estado).toBe(422);
    const kg = await pedir(D, "/api/labores/revisar", { ...m, insumos: [{ catalogo_id: "cat-3", dosis_ha: "60", unidad: "kg" }] });
    const bolsa = await pedir(D, "/api/labores/revisar", { ...m, insumos: [{ catalogo_id: "cat-3", dosis_ha: "1.5", unidad: "bolsa" }] });
    expect(kg.cuerpo.insumos[0].cantidad_producto).toBe(bolsa.cuerpo.insumos[0].cantidad_producto);
  });

  it("importes en pesos con el tipo de cambio actual: total y por ha, redondeo a centavos (RN-01, RN-16)", async () => {
    // La simulada tiene un tipo de cambio fijo de 1000.
    const m = { ...base, tipo: "fertilizacion", ha: "80", contratado: true };
    const a = await pedir(D, "/api/labores/revisar", { ...m, costo_real: { importe: "30000", por: "total", moneda: "ARS" } });
    expect(a.cuerpo.costos.costo_servicio_usd).toBe("30.00");
    const b = await pedir(D, "/api/labores/revisar", { ...m, costo_real: { importe: "1000", por: "ha", moneda: "ARS", tipo_cambio: null } });
    expect(b.cuerpo.costos).toMatchObject({ costo_servicio_usd: "80.00", precio_servicio_ha_usd: "1.0000" });
    const c = await pedir(D, "/api/labores/revisar", { ...m, ha: "3", costo_real: { importe: "333", por: "total", moneda: "ARS" } });
    expect(c.cuerpo.costos.costo_servicio_usd).toBe("0.33");
  });

  it("un tipo de cambio dicho se rechaza, en pesos o en dólares; un importe negativo también", async () => {
    const m = { ...base, tipo: "fertilizacion", contratado: true };
    for (const tipo_cambio of ["1200", "0", "-5"]) {
      for (const moneda of ["ARS", "USD"]) {
        const r = await pedir(D, "/api/labores/revisar", { ...m, costo_real: { importe: "10", por: "ha", moneda, tipo_cambio } });
        expect(r.estado).toBe(422);
        expect(r.cuerpo).toMatchObject({ mensaje: "El tipo de cambio no se carga: se usa el actual.", campo: "costo_real.tipo_cambio" });
      }
    }
    expect((await pedir(D, "/api/labores/revisar", { ...m, costo_real: { importe: "-1", por: "ha", moneda: "USD", tipo_cambio: null } })).estado).toBe(422);
  });

  it("guardada en pesos, la labor muestra el original y el tipo de cambio que se usó", async () => {
    const r = await pedir(D, "/api/labores", { ...base, tipo: "fertilizacion", ha: "80", contratado: true, costo_real: { importe: "30000", por: "total", moneda: "ARS" } },
      { "Idempotency-Key": "pesos-1" });
    expect(r.estado).toBe(201);
    expect(r.cuerpo.costo_real).toEqual({ importe: "30000", por: "total", moneda: "ARS", tipo_cambio: "1000.0000" });
  });

  it("números como número de JSON (no texto) se rechazan: ha, dosis, importe", async () => {
    expect((await pedir(D, "/api/labores/revisar", { ...base, ha: 10 })).estado).toBe(422);
    expect((await pedir(D, "/api/labores/revisar", { ...base, tipo: "pulverizacion_mosquito", insumos: [{ producto_id: "pr-1", dosis_ha: 2, unidad: "l" }] })).estado).toBe(422);
    expect((await pedir(D, "/api/labores/revisar", { ...base, tipo: "fertilizacion", contratado: true, costo_real: { importe: 5, por: "ha", moneda: "USD" } })).estado).toBe(422);
  });

  it("cantidades extremas: gigante no rompe la aritmética; diminuta se rechaza; 'NaN' e 'Infinity' se rechazan", async () => {
    const g = await pedir(D, "/api/labores/revisar", { ...base, tipo: "pulverizacion_mosquito", insumos: [{ producto_id: "pr-1", cantidad: "99999999999999999", unidad: "l" }] });
    expect(g.estado).toBe(200);
    expect(g.cuerpo.costos.costo_insumos_usd).toBe("419999999999999995.80");
    const c = await pedir(D, "/api/labores/revisar", { ...base, ha: "0.01", tipo: "pulverizacion_mosquito", insumos: [{ producto_id: "pr-1", dosis_ha: "0.0001", unidad: "l" }] });
    expect(c.estado).toBe(422);
    for (const x of ["NaN", "Infinity", "1e3", "0x10", "--5", ""]) {
      expect((await pedir(D, "/api/labores/revisar", { ...base, ha: x })).estado).toBe(422);
    }
  });

  it("el mismo producto dos veces en una labor: el stock corre, avisa una sola vez y descuenta lo de las dos líneas", async () => {
    const insumos = [{ producto_id: "pr-1", cantidad: "150", unidad: "l" }, { producto_id: "pr-1", cantidad: "100", unidad: "l" }];
    const r = await pedir(D, "/api/labores/revisar", { ...base, tipo: "pulverizacion_mosquito", insumos });
    expect(r.cuerpo.avisos.filter((a: string) => a.includes("stock"))).toEqual(["Ojo: el stock de Glifosato 66% queda en -50 l."]);
    expect(r.cuerpo.insumos.map((i: { stock_despues: string }) => i.stock_despues)).toEqual(["50.000", "-50.000"]);
  });

  it("el mismo producto del catálogo dos veces en una labor copia UN solo producto al establecimiento (RF-03, RN-09)", async () => {
    const insumos = [{ catalogo_id: "cat-2", cantidad: "10", unidad: "l" }, { catalogo_id: "cat-2", cantidad: "5", unidad: "l" }];
    const r = await pedir(D, "/api/labores", { ...base, tipo: "pulverizacion_mosquito", insumos }, { "Idempotency-Key": "k-cat" });
    expect(r.estado).toBe(201);
    expect(estadoSimulada().productos.filter((p) => p.catalogo_id === "cat-2")).toHaveLength(1);
  });

  it("RN-10: cambiar el valor de referencia no toca el costo de las labores ya cargadas", async () => {
    const antes = await pedir(D, "/api/labores");
    await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "servicio_labor", tipo_labor: "pulverizacion_mosquito", valor: "99" }] });
    const despues = await pedir(D, "/api/labores");
    expect(despues.cuerpo.labores[0].costos).toEqual(antes.cuerpo.labores[0].costos);
  });

  it("RN-29: un valor cargado hoy rige desde hoy; una labor de ayer cargada hoy usa el valor vigente ayer", async () => {
    await pedir(D, "/api/valores-referencia", { valores: [{ concepto: "servicio_labor", tipo_labor: "pulverizacion_mosquito", valor: "20" }] });
    const ayer = new Date(`${hoyS()}T12:00:00Z`);
    ayer.setUTCDate(ayer.getUTCDate() - 1);
    const r = await pedir(D, "/api/labores/revisar", { ...base, fecha: ayer.toISOString().slice(0, 10), tipo: "pulverizacion_mosquito" });
    expect(r.cuerpo.costos.precio_servicio_ha_usd).toBe("12.0000");
  });
});

describe("duplicados", () => {
  it("misma Idempotency-Key dos veces: una labor, el stock baja una vez, misma respuesta", async () => {
    const cuerpo = { ...base, tipo: "pulverizacion_mosquito", insumos: [{ producto_id: "pr-1", cantidad: "10", unidad: "l" }] };
    const a = await pedir(D, "/api/labores", cuerpo, { "Idempotency-Key": "k1" });
    const b = await pedir(D, "/api/labores", cuerpo, { "Idempotency-Key": "k1" });
    expect([a.estado, b.estado]).toEqual([201, 201]);
    expect(b.cuerpo.id).toBe(a.cuerpo.id);
    expect(estadoSimulada().labores).toHaveLength(3);
    expect(stockDe(estadoSimulada(), estadoSimulada().productos[0])).toBe(190_000n);
  });

  it("la misma clave de otra persona no se pisa con la mía", async () => {
    const a = await pedir(D, "/api/labores", base, { "Idempotency-Key": "k2" });
    const b = await pedir(E, "/api/labores", base, { "Idempotency-Key": "k2" });
    expect(b.cuerpo.id).not.toBe(a.cuerpo.id);
  });

  it("un pedido rechazado no consume la clave: reintentar corregido guarda", async () => {
    const mal = await pedir(D, "/api/labores", { ...base, ha: "0" }, { "Idempotency-Key": "k3" });
    expect(mal.estado).toBe(422);
    const bien = await pedir(D, "/api/labores", base, { "Idempotency-Key": "k3" });
    expect(bien.estado).toBe(201);
  });
});

describe("ciclos (RN-02)", () => {
  it("cerrar y luego cargar una labor anterior al cierre: se rechaza con ciclo_cerrado; anular una del ciclo cerrado también", async () => {
    const h = hoyS();
    expect((await pedir(E, "/api/lotes/lo-1/cerrar", { fecha: h })).estado).toBe(200);
    const r = await pedir(D, "/api/labores", { ...base, fecha: sumar(h, -1) });
    expect(r.estado).toBe(422);
    expect(r.cuerpo.codigo).toBe("ciclo_cerrado");
    const a = await pedir(D, "/api/labores/la-1/anular", { motivo: null });
    expect(a.estado).toBe(422);
    expect(a.cuerpo.codigo).toBe("ciclo_cerrado");
    expect(stockDe(estadoSimulada(), estadoSimulada().productos[0])).toBe(200_000n); // el stock no se devuelve
  });

  it("cerrar dos veces da 'sin ciclo abierto'", async () => {
    await pedir(D, "/api/lotes/lo-1/cerrar", { fecha: hoyS() });
    const r = await pedir(D, "/api/lotes/lo-1/cerrar", { fecha: hoyS() });
    expect(r.cuerpo.mensaje).toBe("El lote no tiene un ciclo abierto para cerrar.");
  });

  it("cerrar con fecha futura o mal escrita se rechaza", async () => {
    expect((await pedir(D, "/api/lotes/lo-1/cerrar", { fecha: sumar(hoyS(), 1) })).cuerpo.mensaje).toBe("La fecha de cierre no puede ser futura.");
    expect((await pedir(D, "/api/lotes/lo-1/cerrar", { fecha: "2026-02-30" })).estado).toBe(422);
  });

  // Decidido el 4/12/2026: se puede cerrar un ciclo en preparación (como app.cerrar_lote), así un lote preparado y
  // no sembrado no queda trabado.
  it("cerrar un lote con el ciclo solo en preparación se puede", async () => {
    const r = await pedir(D, "/api/lotes/lo-2/cerrar", { fecha: hoyS() });
    expect(r.estado).toBe(200);
    expect(estadoSimulada().lotes.find((l) => l.id === "lo-2")?.ciclo).toBeNull();
  });

  // Decidido el 4/12/2026 (RN-02): una labor con la fecha del cierre va al ciclo siguiente.
  it("labor el mismo día del cierre: va al ciclo nuevo, que empieza en preparación ese día", async () => {
    const h = hoyS();
    await pedir(D, "/api/lotes/lo-1/cerrar", { fecha: h });
    const r = await pedir(D, "/api/labores", { ...base, fecha: h });
    expect(r.estado).toBe(201);
    expect(r.cuerpo.ciclo).toMatchObject({ estado: "en_preparacion" });
    const lote = estadoSimulada().lotes.find((l) => l.id === "lo-1")!;
    expect(lote.cerrados).toHaveLength(1);
    expect(lote.ciclo).toMatchObject({ estado: "en_preparacion", fecha_inicio: h });
    expect(r.cuerpo.ciclo.id).toBe(lote.ciclo!.id);
    expect(r.cuerpo.ciclo.id).not.toBe(lote.cerrados[0].id);
  });

  it("siembra sobre ciclo en preparación abre el ciclo; un ciclo con otro cultivo abierto pide cerrarlo", async () => {
    const ok = await pedir(D, "/api/labores", { lote_id: "lo-2", fecha: hoyS(), tipo: "siembra", ha: "80", cultivo_id: "cu-2", insumos: [] }, { "Idempotency-Key": "s1" });
    expect(ok.estado).toBe(201);
    expect(ok.cuerpo.ciclo).toMatchObject({ estado: "abierto" });
    const otro = await pedir(D, "/api/labores/revisar", { lote_id: "lo-2", fecha: hoyS(), tipo: "siembra", ha: "80", cultivo_id: "cu-1", insumos: [] });
    expect(otro.cuerpo.codigo).toBe("otro_ciclo_abierto");
  });
});

describe("permisos y aislamiento (RB-18)", () => {
  it("sin sesión: 401 en revisar, guardar, anular y cerrar", async () => {
    for (const [ruta, c] of [["/api/labores/revisar", base], ["/api/labores", base], ["/api/labores/la-1/anular", {}], ["/api/lotes/lo-1/cerrar", { fecha: hoyS() }]] as const) {
      expect((await pedir("token-falso", ruta, c)).estado).toBe(401);
    }
  });

  it("encargado sin costos: ninguna respuesta de labores ni de productos trae importes; de productos, solo el precio de referencia", async () => {
    const insumos = [{ producto_id: "pr-2", cantidad: "10", unidad: "kg" }, { catalogo_id: "cat-2", cantidad: "1", unidad: "l" }];
    const rev = await pedir(E, "/api/labores/revisar", { ...base, tipo: "pulverizacion_mosquito", insumos });
    const gu = await pedir(E, "/api/labores", { ...base, tipo: "pulverizacion_mosquito", insumos }, { "Idempotency-Key": "e1" });
    const li = await pedir(E, "/api/labores");
    const bu = await pedir(E, "/api/productos/buscar?texto=urea");
    const nu = await pedir(E, "/api/productos", { nombre: "Producto X", categoria: "otro", unidad: "l" });
    for (const r of [rev, gu, li]) {
      expect(claves(r.cuerpo).filter((k) => /costo|precio|importe|usd/i.test(k))).toEqual([]);
    }
    // El precio de referencia de cada producto sí lo ve (HU-08; decisión del 14/12/2026); ningún otro importe.
    for (const r of [bu, nu]) {
      expect(claves(r.cuerpo).filter((k) => /costo|precio|importe|usd/i.test(k) && k !== "precio_usd" && k !== "precio_pendiente")).toEqual([]);
    }
    for (const a of rev.cuerpo.avisos as string[]) expect(a).not.toMatch(/US\$|\d+[.,]\d{2}\b/);
  });

  it("encargado sin costos: los temporales de otra labor no traen pago, moneda, tipo de cambio ni costo (RB-18)", async () => {
    const t = { personas: 2, dias: "1", pago_dia: "7500", moneda: "ARS" };
    await pedir(D, "/api/labores", { ...base, tipo: "carpida", temporales: t }, { "Idempotency-Key": "t1" });
    const li = await pedir(E, "/api/labores");
    for (const k of ["pago_dia", "moneda", "tipo_cambio", "costo_usd"]) expect(claves(li.cuerpo)).not.toContain(k);
  });

  it("encargado: anula lo suyo, no lo ajeno; dueño anula lo ajeno; anular dos veces da 404", async () => {
    const mia = await pedir(E, "/api/labores", base, { "Idempotency-Key": "e2" });
    expect((await pedir(E, "/api/labores/la-1/anular", { motivo: null })).estado).toBe(403);
    expect((await pedir(E, `/api/labores/${mia.cuerpo.id}/anular`, { motivo: null })).estado).toBe(204);
    expect((await pedir(E, `/api/labores/${mia.cuerpo.id}/anular`, { motivo: null })).estado).toBe(404);
    expect((await pedir(D, "/api/labores/la-2/anular", { motivo: 5 })).estado).toBe(422);
    expect((await pedir(D, "/api/labores/la-2/anular", { motivo: null })).estado).toBe(204);
  });

  it("un encargado sin costos no fija precios al crear un producto (RN-30)", async () => {
    const r = await pedir(E, "/api/productos", { nombre: "Producto Y", categoria: "otro", unidad: "l", precio_usd: "9" });
    expect(r.estado).toBe(403);
    expect(estadoSimulada().productos.some((p) => p.nombre === "Producto Y")).toBe(false);
    // Sin precio sí puede agregarlo: queda pendiente para el dueño.
    expect((await pedir(E, "/api/productos", { nombre: "Producto Y", categoria: "otro", unidad: "l" })).estado).toBe(201);
  });

  it("nombres de producto: mayúsculas y espacios de más son duplicados", async () => {
    expect((await pedir(D, "/api/productos", { nombre: "  GLIFOSATO 66%  ", categoria: "herbicida", unidad: "l" })).estado).toBe(422);
    expect((await pedir(D, "/api/productos", { nombre: "Urea Granulada", categoria: "fertilizante", unidad: "kg" })).estado).toBe(422);
  });

  it("nombres de producto: 'Ureá granulada' (tilde) es duplicado de 'Urea granulada' (RN-09)", async () => {
    expect((await pedir(D, "/api/productos", { nombre: "Ureá granulada", categoria: "fertilizante", unidad: "kg" })).estado).toBe(422);
  });

  it("productos y lotes inexistentes o de otro establecimiento no se distinguen", async () => {
    expect((await pedir(D, "/api/labores/revisar", { ...base, tipo: "pulverizacion_mosquito", insumos: [{ producto_id: "ajeno", cantidad: "1", unidad: "l" }] })).cuerpo.mensaje).toBe("El producto no existe.");
    expect((await pedir(D, "/api/lotes/ajeno/cerrar", { fecha: hoyS() })).estado).toBe(404);
    expect((await pedir(D, "/api/labores/ajena/anular", {})).estado).toBe(404);
  });
});

function sumar(f: string, d: number) {
  const x = new Date(`${f}T12:00:00Z`);
  x.setUTCDate(x.getUTCDate() + d);
  return x.toISOString().slice(0, 10);
}

describe("temporales por día y por persona (RN-17, RF-27)", () => {
  const carpida = { ...base, tipo: "carpida", ha: "10" };

  it("costo = personas × días × pago por día, en pesos con el tipo de cambio actual", async () => {
    const r = await pedir(D, "/api/labores/revisar", { ...carpida, temporales: { personas: 3, dias: "2", pago_dia: "30000" } });
    expect(r.estado).toBe(200);
    expect(r.cuerpo.costos.costo_servicio_usd).toBe("180.00"); // 3 × 2 × 30000 / 1000
    // Solo en pesos (decisión del 4/12/2026).
    const usd = await pedir(D, "/api/labores/revisar", { ...carpida, temporales: { personas: 3, dias: "1.5", pago_dia: "25", moneda: "USD" } });
    expect(usd).toMatchObject({ estado: 422, cuerpo: { campo: "temporales.moneda", mensaje: "El pago de los temporales va en pesos." } });
  });

  it("sin pago dicho usa el de referencia vigente a la fecha de la labor, ya en US$", async () => {
    // Referencia de la simulada: 30000 pesos al cambio de 1000 = US$ 30 por día.
    const r = await pedir(D, "/api/labores/revisar", { ...carpida, temporales: { personas: 2, dias: "3", pago_dia: null } });
    expect(r.cuerpo.costos).toMatchObject({ costo_servicio_usd: "180.00", costo_incompleto: false });
    delete estadoSimulada().valores.pago_dia_temporal;
    const sin = await pedir(D, "/api/labores/revisar", { ...carpida, temporales: { personas: 2, dias: "3" } });
    expect(sin.cuerpo.costos.costo_incompleto).toBe(true);
    expect(sin.cuerpo.avisos).toContain("La labor queda con costo incompleto: falta el pago por día de referencia de los temporales.");
  });

  it("rechaza tipo de cambio, moneda inválida, pago negativo y los campos por hora no cuentan", async () => {
    const casos: [unknown, string, string][] = [
      [{ personas: 3, dias: "2", pago_dia: "30000", moneda: "ARS", tipo_cambio: "1200" }, "temporales.tipo_cambio", "El tipo de cambio no se carga: se usa el actual."],
      [{ personas: 3, dias: "2", pago_dia: "30000", moneda: "EUR" }, "temporales.moneda", "Elegí la moneda del pago."],
      [{ personas: 3, dias: "2", pago_dia: "-1" }, "temporales.pago_dia", "El pago por día tiene que ser un número, de 0 en adelante."],
      [{ personas: 3, dias: "2", pago_dia: 30000 }, "temporales.pago_dia", "El pago por día tiene que ser un número, de 0 en adelante."],
    ];
    for (const [temporales, campo, mensaje] of casos) {
      const r = await pedir(D, "/api/labores/revisar", { ...carpida, temporales });
      expect(r.estado).toBe(422);
      expect(r.cuerpo).toMatchObject({ campo, mensaje });
    }
  });

  it("guardada: muestra lo dicho al dueño; al encargado sin costos solo personas y días (RB-18)", async () => {
    const g = await pedir(D, "/api/labores", { ...carpida, temporales: { personas: 3, dias: "2", pago_dia: "30000", moneda: "ARS" } }, { "Idempotency-Key": "temp-1" });
    expect(g.estado).toBe(201);
    expect(g.cuerpo.temporales).toEqual({ personas: 3, dias: "2.00", pago_dia: "30000.0000", moneda: "ARS", tipo_cambio: "1000.0000", costo_usd: "180.00" });
    const lista = await pedir(E, `/api/labores?desde=${hoyS()}&hasta=${hoyS()}`, undefined, {}, "GET");
    const suya = lista.cuerpo.labores.find((l: { id: string }) => l.id === g.cuerpo.id);
    expect(suya.temporales).toEqual({ personas: 3, dias: "2.00" });
  });
});
