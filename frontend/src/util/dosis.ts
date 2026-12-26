import type { Labor, UnidadProducto } from "../api/tipos";
import { porHa } from "./cobertura";

// La dosis con la que se usó un producto la última vez: la proponen Stock y Calcular aplicación (26/12/2026).

export const masRecientes = (labores: Labor[]): Labor[] =>
  [...labores].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en));

export const sinCeros = (t: string) => (t.includes(".") ? t.replace(/\.?0+$/, "") : t);

/**
 * En la unidad del producto por ha; null si no se usó en esas labores (de la más nueva a la más vieja). La de una semilla
 * se guarda como se dijo (bolsas, kilos o semillas): se saca de las bolsas que se usaron.
 */
export function ultimaDosis(recientes: Labor[], producto: { producto_id: string | null; unidad: UnidadProducto }): string | null {
  for (const l of recientes) {
    const uso = l.insumos.find((i) => i.producto.id === producto.producto_id);
    const dosis = uso && ((producto.unidad !== "bolsa" && uso.dosis_ha) || porHa(uso.cantidad_producto, l.ha));
    if (dosis) return sinCeros(dosis);
  }
  return null;
}
