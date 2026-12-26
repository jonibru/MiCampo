import type { Campo, CicloResumen, Labor, Lote } from "../api/tipos";
import { campanaDelCiclo } from "../util/ciclos";
import { fechaCorta, nombreCampana } from "../util/fechas";
import { sumarTextos } from "../util/numeros";
import { surcoDe, type Surco } from "./surco";

// Los lotes agrupados como se muestran en todo el panel: por cultivo, y "En preparación" lo que no tiene uno. Un lote sin
// ciclo también está en preparación: para quien carga es lo mismo (pedido del 24/12/2026).

export type LoteDeCampo = Lote & { campo: string };

export const lotesDe = (campos: Campo[]): LoteDeCampo[] => campos.flatMap((c) => c.lotes.map((l) => ({ ...l, campo: c.nombre })));

export function tieneCultivo<T extends Pick<Lote, "ciclo">>(l: T): l is T & { ciclo: CicloResumen } {
  return l.ciclo?.estado === "abierto";
}

/** Las siembras de esas labores, de la primera a la última: la lluvia del cultivo se cuenta desde la primera. */
export const siembrasDe = (labores: Labor[]): Labor[] =>
  labores.filter((l) => l.tipo.codigo === "siembra").sort((a, b) => a.fecha.localeCompare(b.fecha) || a.creado_en.localeCompare(b.creado_en));

/** "Soja", o "En preparación". */
export const cultivoDelLote = (l: Pick<Lote, "ciclo">): string => (tieneCultivo(l) ? l.ciclo.cultivo?.nombre ?? l.ciclo.nombre : "En preparación");

/** Cultivo y desde cuándo, o que todavía no se sembró. */
export function estadoDelLote(l: Pick<Lote, "ciclo">): string {
  return tieneCultivo(l) ? `${cultivoDelLote(l)} · desde ${fechaCorta(l.ciclo.fecha_inicio)}` : "En preparación";
}

export interface GrupoDeLotes {
  /** El id del cultivo; null es lo que está en preparación. */
  cultivo: string | null;
  nombre: string;
  surco: Surco;
  ha: string;
  lotes: LoteDeCampo[];
}

/** Las ha de cada cultivo, de más a menos, y al final lo que está en preparación. */
export function porCultivo(lotes: LoteDeCampo[]): GrupoDeLotes[] {
  const grupos = new Map<string, LoteDeCampo[]>();
  for (const l of lotes) grupos.set(cultivoDelLote(l), [...(grupos.get(cultivoDelLote(l)) ?? []), l]);
  return [...grupos]
    .map(([nombre, g]) => ({
      nombre, lotes: g, surco: surcoDe(g[0]), cultivo: tieneCultivo(g[0]) ? g[0].ciclo.cultivo?.id ?? null : null,
      ha: sumarTextos(g.map((l) => (tieneCultivo(l) ? l.ciclo.ha_limpias : l.ha_limpias))),
    }))
    .sort((a, b) => Number(a.surco === "preparacion") - Number(b.surco === "preparacion") || Number(b.ha) - Number(a.ha));
}

/** Los lotes que se pueden comparar entre sí: el mismo cultivo en la misma campaña. */
export interface GrupoComparable { cultivo: { id: string; nombre: string }; campana: number; nombre: string; lotes: LoteDeCampo[] }

/** La dirección de Comparar lotes con ese cultivo elegido y, si se viene de un lote, ese primero. */
export const aComparar = (g: { cultivo: { id: string }; campana: number }, lote?: string) =>
  `/analisis?${new URLSearchParams({ cultivo: g.cultivo.id, campana: String(g.campana), ...(lote && { lote }) })}`;

export function comparables(lotes: LoteDeCampo[]): GrupoComparable[] {
  const grupos = new Map<string, GrupoComparable>();
  for (const l of lotes) {
    if (!tieneCultivo(l) || !l.ciclo.cultivo) continue;
    const campana = campanaDelCiclo(l.ciclo);
    const clave = `${l.ciclo.cultivo.id}/${campana}`;
    const grupo = grupos.get(clave) ?? { cultivo: l.ciclo.cultivo, campana, nombre: `${l.ciclo.cultivo.nombre} ${nombreCampana(campana)}`, lotes: [] };
    grupo.lotes.push(l);
    grupos.set(clave, grupo);
  }
  return [...grupos.values()].sort((a, b) => b.lotes.length - a.lotes.length || a.nombre.localeCompare(b.nombre));
}
