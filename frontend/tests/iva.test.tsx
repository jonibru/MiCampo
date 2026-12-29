// IVA de insumos y gasoil (pedido del 26/12/2026): apagado no aparece nunca; prendido, va una vez al final de la compra y
// aparte del total en el gasto. 10,5% los fertilizantes, 21% el resto y el gasoil. Solo para quien ve costos (RB-18).
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { CombustibleSim, CompraSim, LaborSim } from "../src/api/simulada/estado";
import { ivaDeGasoil } from "../src/api/simulada/iva";
import { ivaDelGasoil } from "../src/ui/iva";
import { partirTexto, restarTextos } from "../src/util/numeros";
import { abrir } from "./abrir";
import { HOY, servidor } from "./preparar";

// Glifosato (pr-1, 21%) y Urea (pr-2, fertilizante, 10,5%). Tipo de cambio 1000.
const NOMBRE_NBSP = /\u00a0/g;
const texto = (e: Element) => e.textContent!.replace(NOMBRE_NBSP, " ");
const COMUN = { origen: "panel" as const, creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null };

const COMPRA: CompraSim = {
  id: "c1", fecha: HOY, moneda: "USD", proveedor: "Agro Sur", tipo_cambio: null, monto_ars: null, total_usd: "3900.00", ...COMUN,
  items: [
    { producto_id: "pr-1", cantidad: "500.000", precio_unitario: "4.2000", precio_unitario_usd: "4.2000", precio_de_referencia: false, referencia_anterior: "4.2000" },
    { producto_id: "pr-2", cantidad: "3000.000", precio_unitario: "0.6000", precio_unitario_usd: "0.6000", precio_de_referencia: false, referencia_anterior: null },
  ],
};
const GASOIL: CombustibleSim = {
  id: "g1", tipo: "compra", proveedor: "YPF", fecha: HOY, litros: "5000.00", moneda: "ARS", precio_litro: "2420.0000", importe_total: "12100000.00",
  tipo_cambio: "1000.0000", total_usd: "12100.00", precio_litro_usd: "2.4200", precio_con_iva: true, ...COMUN,
};
const LABOR: LaborSim = {
  id: "la-iva", fecha: HOY, lote_id: "lo-1", ciclo_id: "ci-1", tipo: "fertilizacion", ha: "100.00", distancia_surcos_cm: null, descripcion: null,
  contratado: true, personal_propio: false, temporales: null, costo_real: null, ...COMUN,
  insumos: [
    { producto_id: "pr-1", dosis_ha: "5.000", unidad_dosis: "l" as const, cantidad_producto: "500.000", precio_unitario: "4.2000", costo: "2100.00" },
    { producto_id: "pr-2", dosis_ha: "30.000", unidad_dosis: "kg" as const, cantidad_producto: "3000.000", precio_unitario: "0.6000", costo: "1800.00" },
  ],
  costos: { precio_servicio_ha_usd: "10.0000", costo_servicio_usd: "1000.00", costo_insumos_usd: "3900.00", costo_total_usd: "4900.00", costo_total_ha_usd: "49.00", costo_incompleto: false },
};

const prender = () => { estadoSimulada().establecimiento.muestra_iva = true; };
function cargar() {
  const e = estadoSimulada();
  e.compras.push(structuredClone(COMPRA));
  e.combustible.push(structuredClone(GASOIL));
  e.labores = [structuredClone(LABOR)];
}

const PANTALLAS: [string, () => Promise<unknown>][] = [
  ["/compras", () => screen.findAllByText(/3\.900/)],
  ["/compras/nueva", () => screen.findByText("Los precios son en")],
  ["/compras/nueva?que=gasoil", () => screen.findByText("El precio es en")],
  ["/gasoil", () => screen.findByText(/anotados/)],
  ["/lotes/lo-1", async () => {
    const r = within(await screen.findByRole("region", { name: "Gasto del lote" }));
    fireEvent.click(await r.findByRole("button", { name: /^US\$/ })); // el detalle está plegado
    await r.findByText("Insumos");
  }],
  ["/labores/la-iva", () => screen.findByRole("region", { name: "Costo" })],
  ["/gastos", () => screen.findByRole("region", { name: /^Gasto \d/ })],
  ["/gastos/campana/cu-1/2026", () => screen.findByRole("region", { name: /^Gasto Soja/ })],
  ["/gastos/periodo", () => screen.findByRole("region", { name: "Gasto del período" })],
  ["/historial", () => screen.findAllByText(/Glifosato/)],
];

describe("apagado o sin permiso", () => {
  it.each(PANTALLAS)("con el IVA apagado, %s no lo nombra", async (ruta, esperar) => {
    cargar();
    abrir("dueno", ruta);
    await esperar();
    expect(document.body.textContent).not.toMatch(/IVA/);
  });

  it("el encargado sin costos no lo ve aunque esté prendido, ni tiene el interruptor", async () => {
    cargar();
    prender();
    const { unmount } = abrir("encargado", "/compras");
    await screen.findByRole("list", { name: "Compras cargadas" });
    expect(document.body.textContent).not.toMatch(/IVA/);
    unmount();
    abrir("encargado", "/mas");
    await screen.findByRole("region", { name: "Configuración" });
    expect(screen.queryByRole("switch")).toBeNull();
  });
});

describe("el interruptor", () => {
  it("arranca apagado; al prenderlo queda y las compras pasan a mostrarlo", async () => {
    cargar();
    const { usuario } = abrir("dueno", "/mas");
    const llave = await screen.findByRole("switch", { name: /Mostrar IVA/ });
    expect(llave).toHaveAttribute("aria-checked", "false");
    await usuario.click(llave);
    await waitFor(() => expect(screen.getByRole("switch")).toBeEnabled());
    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "true");
    expect(estadoSimulada().establecimiento.muestra_iva).toBe(true);
    await usuario.click(screen.getByRole("link", { name: /Compras y gasoil/ }));
    expect(await screen.findByText("Costo total con IVA")).toBeInTheDocument();
  });

  it("si no se pudo guardar, vuelve a como estaba y lo dice", async () => {
    servidor.use(http.put("*/api/configuracion/iva", () => HttpResponse.json({ error: "sin_permiso", mensaje: "Solo el dueño puede prender o apagar el IVA." }, { status: 403 })));
    const { usuario } = abrir("dueno", "/mas");
    await usuario.click(await screen.findByRole("switch"));
    expect(await screen.findByText("Solo el dueño puede prender o apagar el IVA.")).toBeInTheDocument();
    expect(screen.getByRole("switch")).toHaveAttribute("aria-checked", "false");
  });
});

describe("compras", () => {
  beforeEach(prender);

  it("los últimos 30 días: cada alícuota aparte, una sola vez, y cada compra en un renglón", async () => {
    cargar();
    abrir("dueno", "/compras");
    const cierre = await screen.findByRole("region", { name: "Insumos, últimos 30 días" });
    expect(texto(cierre)).toBe("Insumos, últimos 30 díasCostoUS$ 3.900+ IVA 21%sobre US$ 2.100US$ 441+ IVA 10,5%sobre US$ 1.800US$ 189Costo total con IVAUS$ 4.530");
    const lista = texto(screen.getByRole("list", { name: "Compras cargadas" }));
    expect(lista).toContain("US$ 3.900 + IVA US$ 630 = US$ 4.530");
    expect(lista).toContain("$ 10.000.000 + IVA $ 2.100.000 = $ 12.100.000 (US$ 12.100)");
  });

  async function escribirCompra(usuario: ReturnType<typeof abrir>["usuario"], precio: string) {
    await usuario.click(await screen.findByRole("button", { name: "Agregar producto" }));
    await usuario.type(screen.getByLabelText("Buscar producto"), "glifo");
    await usuario.click(await screen.findByRole("button", { name: /^Glifosato 66%/ }));
    await usuario.type(within(screen.getByRole("group", { name: "Glifosato 66%" })).getByLabelText(/^Cantidad/), "100");
    await usuario.type(within(screen.getByRole("group", { name: "Glifosato 66%" })).getByLabelText(/^Precio por litro/), precio);
  }

  it("los insumos van sin IVA salvo que se diga; la revisión lo suma al final", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    expect(await screen.findByRole("button", { name: "Sin IVA", pressed: true })).toBeVisible();
    await escribirCompra(usuario, "10");
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    const revision = await screen.findByRole("region", { name: "Revisá antes de guardar" });
    // Con una sola alícuota no hace falta decir sobre cuánto.
    expect(texto(revision)).toContain("CostoUS$ 1.000+ IVA 21%US$ 210Costo total con IVAUS$ 1.210");
  });

  it("un precio con IVA incluido se guarda sin IVA y el total da lo que se pagó", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva");
    await escribirCompra(usuario, "12,10");
    // Los dos formularios quedan montados: el del gasoil también tiene su botón, escondido.
    await usuario.click(screen.getByRole("button", { name: "Con IVA incluido" }));
    await usuario.click(screen.getByRole("button", { name: "Revisar y guardar" }));
    const revision = await screen.findByRole("region", { name: "Revisá antes de guardar" });
    expect(texto(revision)).toContain("US$ 12,1 por litro con IVA: US$ 10 sin IVA");
    expect(texto(revision)).toContain("CostoUS$ 1.000+ IVA 21%US$ 210Costo total con IVAUS$ 1.210");
    await usuario.click(screen.getByRole("button", { name: "Guardar compra" }));
    expect(texto(await screen.findByText(/Listo: compra del/))).toContain("US$ 1.000 + IVA US$ 210 = US$ 1.210");
    expect(estadoSimulada().compras[0]).toMatchObject({ total_usd: "1000.00", items: [{ precio_unitario: "10.0000", precio_con_iva: "12.1000" }] });
    expect(estadoSimulada().productos.find((p) => p.id === "pr-1")!.precio).toBe("10.0000"); // la referencia, sin IVA (RN-04)
  });
});

describe("gasoil", () => {
  beforeEach(prender);

  it("trae el IVA adentro salvo que se diga, y se ve mientras se escribe", async () => {
    const { usuario } = abrir("dueno", "/compras/nueva?que=gasoil");
    await usuario.type(await screen.findByLabelText("Litros"), "5000");
    await usuario.type(screen.getByLabelText("Precio por litro"), "2420");
    const form = screen.getByRole("form", { name: "Cargar compra de gasoil" });
    expect(within(form).getByRole("button", { name: "Con IVA incluido", pressed: true })).toBeVisible();
    expect(texto(form)).toContain("Costo$ 10.000.000+ IVA 21%$ 2.100.000Costo total con IVA$ 12.100.000");
    await usuario.click(within(form).getByRole("button", { name: "Sin IVA" }));
    expect(texto(form)).toContain("Costo$ 12.100.000+ IVA 21%$ 2.541.000Costo total con IVA$ 14.641.000");
    await usuario.click(screen.getByRole("button", { name: "Guardar compra" }));
    await screen.findByText(/Listo: compra de/);
    expect(estadoSimulada().combustible[0]).toMatchObject({ precio_con_iva: false, importe_total: "12100000.00" });
  });

  it("el detalle lo separa y no hay IVA en lo que trajeron", async () => {
    cargar();
    estadoSimulada().combustible.push({ ...structuredClone(GASOIL), id: "g2", tipo: "entrega", litros: "100.00" });
    const { usuario } = abrir("dueno", "/gasoil");
    expect(texto(await screen.findByText(/anotados/))).toContain("con IVA anotados");
    await usuario.click(screen.getByRole("button", { name: /^Compraste 5\.000/ }));
    expect(texto(screen.getAllByRole("table")[0])).toMatch(/\$ 2\.420 con IVA.*Costo\$ 10\.000\.000IVA 21%\$ 2\.100\.000Total con IVA\$ 12\.100\.000Total en dólaresUS\$ 12\.100/);
    await usuario.click(screen.getByRole("button", { name: /^Te trajeron 100/ }));
    expect(screen.getAllByText(/IVA 21%/)).toHaveLength(1);
  });

  it("la cuenta que se ve al escribir es la misma que la del backend", () => {
    for (const total of ["12100000.00", "1000001.00", "0.01", "333.33"]) {
      for (const conIva of [true, false]) {
        const { costo_ars, total_ars, lineas } = ivaDelGasoil(total, "ARS", conIva);
        const espejo = ivaDeGasoil({ importe_total: total, total_usd: null, moneda: "ARS", precio_con_iva: conIva });
        expect({ costo_ars, total_ars, iva: lineas[0].iva_ars }).toEqual({ costo_ars: espejo.costo_ars, total_ars: espejo.total_ars, iva: espejo.lineas[0].iva_ars });
      }
    }
    expect([partirTexto("1", "3", 2), partirTexto("0.005", "1", 2), restarTextos("1", "0.25"), restarTextos("1", "-1")]).toEqual(["0.33", "0.01", "0.75", "2"]);
  });
});

describe("gastos", () => {
  beforeEach(() => { prender(); cargar(); });

  it.each(PANTALLAS.slice(4, 9))("en %s va aparte y el total no cambia", async (ruta, esperar) => {
    abrir("dueno", ruta);
    if (ruta.startsWith("/lotes")) await esperar();
    const aparte = await screen.findByRole("region", { name: "IVA" });
    expect(texto(aparte)).toBe("IVA de insumosUS$ 630IVA 21%sobre US$ 2.100US$ 441IVA 10,5%sobre US$ 1.800US$ 189Va aparte: no está sumado al total.");
    expect(screen.getAllByText(/4\.900/).length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toContain("5.530");
  });

  it("la compra del historial lo muestra al abrirla", async () => {
    const { usuario } = abrir("dueno", "/historial");
    await usuario.click(await screen.findByRole("button", { name: /^Compra, 2 productos/ }));
    expect(texto(screen.getByRole("table"))).toContain("CostoUS$ 3.900IVA 21%US$ 441IVA 10,5%US$ 189Total con IVAUS$ 4.530");
  });
});
