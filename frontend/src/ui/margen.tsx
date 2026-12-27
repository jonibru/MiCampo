import type { ParaPagar } from "../api/tipos";
import { formatearImporte, formatearSinCeros } from "../util/numeros";

// Piezas de «¿Cuánto me deja?» (mejoras de diciembre, punto 2) que también usa la orden del plaguero.

/** Como lo dice el backend a quien no ve los márgenes (RB-18). */
export const SIN_PERMISO_MARGEN = "No tenés permiso para ver los márgenes. Pedile al dueño que te los habilite.";

/** Un importe que puede ser pérdida: "−US$ 145,15". */
export const conSigno = (n: string, moneda = "") => `${n.startsWith("-") ? "−" : ""}${moneda}${formatearSinCeros(n.replace("-", ""))}`;

/** Cómo se nombra cada rinde en pantalla (pedido de Maxi, 24/12/2026): en la API el bajo es `malo`. */
export const NOMBRE_RINDE = { malo: "bajo", normal: "normal", bueno: "bueno" } as const;

/** "35 %", "−12 %". */
export const enPorciento = (n: string) => `${conSigno(n)}\u00a0%`;

export const enumerar = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} y ${xs.at(-1)}`);

/** Con cuántos kilos por ha se paga la labor de una orden, o qué precio falta para saberlo. El título lo pone cada pantalla. */
export function ParaPagarLabor({ pago: p }: { pago: ParaPagar }) {
  const costo = p.costo_ha !== null && `Son ${formatearImporte(p.costo_ha, "USD")} por ha, con los productos y la aplicación.`;
  return (
    <div className="para-pagar">
      {p.kg_ha !== null ? <p className="total">{formatearSinCeros(p.kg_ha)} kg/ha de {p.grano.toLowerCase()}</p>
        : <p>{p.falta.length > 0 ? `Para saberlo falta ${enumerar(p.falta)}.` : `Con el precio y el flete de ${p.grano.toLowerCase()} no hay rinde que alcance.`}</p>}
      {costo && <p className="suave">{costo}</p>}
    </div>
  );
}
