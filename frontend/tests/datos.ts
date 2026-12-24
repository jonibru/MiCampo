// Datos que se suman a la API simulada en los tests del rediseño del 24/12/2026.
import { vi } from "vitest";
import { estadoSimulada } from "../src/api/simulada/handlers";
import type { LaborSim, OrdenSim } from "../src/api/simulada/estado";
import { HOY } from "./preparar";

/** Una orden de 80 ha en el Lote 2 con glifosato a 2,5 l/ha: son 200 de los 500 l que hay. */
export function orden(cambios: Partial<OrdenSim> = {}): OrdenSim {
  const o: OrdenSim = {
    id: "or-1", numero: 1, fecha: HOY, lote_id: "lo-2", ha: "80", equipo: "mosquito", tanque: "3000", caldo: "100", insumos: [{ producto_id: "pr-1", dosis_ha: "2.5" }],
    labor_id: null, origen: "panel", creado_por: "u-dueno", creado_en: `${HOY}T10:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...cambios,
  };
  estadoSimulada().ordenes.push(o);
  return o;
}

/** La siembra de un lote, a US$ 45 por ha. */
export function siembra(lote_id: string, fecha: string, ha: string, cambios: Partial<LaborSim> = {}): LaborSim {
  const total = (45 * Number(ha)).toFixed(2);
  const l: LaborSim = {
    id: `la-siembra-${lote_id}-${fecha}`, fecha, lote_id, ciclo_id: estadoSimulada().lotes.find((x) => x.id === lote_id)!.ciclo!.id, tipo: "siembra", ha,
    distancia_surcos_cm: null, descripcion: null, contratado: false, personal_propio: false, temporales: null, costo_real: null, insumos: [],
    costos: { precio_servicio_ha_usd: "45.0000", costo_servicio_usd: total, costo_insumos_usd: "0.00", costo_total_usd: total, costo_total_ha_usd: "45.00", costo_incompleto: false },
    origen: "panel", creado_por: "u-dueno", creado_en: `${fecha}T19:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null, ...cambios,
  };
  estadoSimulada().labores.push(l);
  return l;
}

/** El Lote 2 pasa a tener soja de esta campaña, como el Lote 1, sembrada el 20/11: hay dos para comparar. */
export function sojaEnElLote2(): void {
  Object.assign(estadoSimulada().lotes.find((l) => l.id === "lo-2")!, {
    ciclo: { id: "ci-soja-2", estado: "abierto", nombre: "Soja 2026/27", cultivo: { id: "cu-1", nombre: "Soja" }, fecha_inicio: "2026-11-20", ha_limpias: "80.00" },
  });
  siembra("lo-2", "2026-11-20", "80.00");
}

/** Desde acá la pantalla es la de la compu. Se deshace con `vi.unstubAllGlobals()`. */
export function enLaCompu(): void {
  vi.stubGlobal("matchMedia", (media: string) => ({ media, matches: media.includes("min-width"), addEventListener() {}, removeEventListener() {} }));
}
