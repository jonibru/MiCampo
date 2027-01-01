import type { ListaLluvias, ZonaLluvia } from "../api/tipos";
import { sumarDias } from "./fechas";
import { sumarTextos } from "./numeros";

// La lluvia de cada zona, día por día (RF-35). Es la única cuenta por zona del panel: la usan Inicio, Lluvias y el detalle
// de una zona. Los mm de una zona en un día son lo medido ahí más la lluvia general, sumados como texto: lo mismo que
// `comparar_zonas` en el backend. Las cargas anuladas no llegan en la respuesta.

export type Periodo = "ultima" | "30" | "90";
export const PERIODOS: { valor: Periodo; texto: string }[] = [
  { valor: "ultima", texto: "Última lluvia" }, { valor: "30", texto: "30 días" }, { valor: "90", texto: "90 días" },
];
export const leerPeriodo = (texto: string | null): Periodo => (texto === "30" || texto === "90" ? texto : "ultima");
/** El primer día del período, que incluye a hoy: 30 días son desde hoy menos 29. */
export const desdeDe = (periodo: Exclude<Periodo, "ultima">, hoyAr: string): string => sumarDias(hoyAr, 1 - Number(periodo));

export interface ZonaMedida extends ZonaLluvia {
  /** Los mm de cada día con dato, también los ceros. Un día que no está es que no se midió. */
  dias: Map<string, string>;
}

export interface LluviaPorZona {
  zonas: ZonaMedida[];
  /** Los días con dato en alguna de las zonas, del más nuevo al más viejo. */
  fechas: string[];
}

const masNuevas = (fechas: Iterable<string>): string[] => [...new Set(fechas)].sort().reverse();

export function lluviaPorZona(lluvias: ListaLluvias["lluvias"], zonas: ZonaLluvia[]): LluviaPorZona {
  const ids = new Set(zonas.map((z) => z.id));
  const generales = new Map<string, string[]>();
  const propias = new Map<string, Map<string, string[]>>();
  const sumar = (en: Map<string, string[]>, fecha: string, mm: string) => void en.set(fecha, [...(en.get(fecha) ?? []), mm]);
  for (const { fecha, mm, punto } of lluvias) {
    if (!punto) sumar(generales, fecha, mm);
    else if (ids.has(punto.id)) {
      if (!propias.has(punto.id)) propias.set(punto.id, new Map());
      sumar(propias.get(punto.id)!, fecha, mm);
    }
  }
  const medidas = zonas.map(({ id, nombre }) => {
    const suyas = propias.get(id) ?? new Map<string, string[]>();
    const dias = new Map(masNuevas([...generales.keys(), ...suyas.keys()])
      .map((f) => [f, sumarTextos([...(generales.get(f) ?? []), ...(suyas.get(f) ?? [])])]));
    return { id, nombre, dias };
  });
  return { zonas: medidas, fechas: masNuevas(medidas.flatMap((z) => [...z.dias.keys()])) };
}

/** El último día en que llovió en la zona: un cero posterior no lo reemplaza. */
export function ultimaLluvia(zona: ZonaMedida): { fecha: string; mm: string } | undefined {
  const fecha = masNuevas([...zona.dias].filter(([, mm]) => Number(mm) > 0).map(([f]) => f))[0];
  return fecha === undefined ? undefined : { fecha, mm: zona.dias.get(fecha)! };
}

export interface Acumulado {
  /** Null si no se midió ningún día: no es lo mismo que 0 mm. */
  mm: string | null;
  diasConLluvia: number;
  /** Los días en que otra zona tiene dato y esta no: el acumulado es parcial. */
  faltan: string[];
}

/** Lo que llovió en la zona desde un día, ese incluido. */
export function acumulado(zona: ZonaMedida, fechas: string[], desde: string): Acumulado {
  const suyos = [...zona.dias].filter(([f]) => f >= desde).map(([, mm]) => mm);
  return {
    mm: suyos.length ? sumarTextos(suyos) : null,
    diasConLluvia: suyos.filter((mm) => Number(mm) > 0).length,
    faltan: fechas.filter((f) => f >= desde && !zona.dias.has(f)),
  };
}

export const textoFaltan = (n: number): string => (n === 1 ? "Falta 1 medición" : `Faltan ${n} mediciones`);
