import { useCampos } from "../api/campos";
import type { DeCampana, LoteDeSilobolsa, Silobolsa } from "../api/tipos";
import { formatearSinCeros } from "../util/numeros";

export const toneladas = (t: string) => `${formatearSinCeros(t)} t`;

/** Un total por grano y campaña: "Girasol 2026/27". Si no se sabe de qué lote salió, lo dice solo cuando hay otro del mismo grano. */
export function granoDe(t: { cultivo: { id: string; nombre: string }; campana: string | null }, todos: { cultivo: { id: string } }[]) {
  if (t.campana) return `${t.cultivo.nombre} ${t.campana}`;
  return todos.filter((x) => x.cultivo.id === t.cultivo.id).length > 1 ? `${t.cultivo.nombre}, sin campaña anotada` : t.cultivo.nombre;
}

/** El grano de una silobolsa o un acopio: "Girasol 2026/27". Las cargadas antes podrían tener de dos campañas. */
export const granosDe = (cultivo: string, campanas: DeCampana[]) => {
  const [primera, ...resto] = campanas.map((c) => c.campana);
  return primera ? [`${cultivo} ${primera}`, ...resto.map((c) => c ?? "sin campaña anotada")].join(" y ") : cultivo;
};

/** El nombre para una frase, como el bot: "Silobolsa 3" va tal cual y "La del fondo" es "Silobolsa La del fondo". */
export const conRotulo = (nombre: string) => (/^silo ?bolsa\b/i.test(nombre.trim()) ? nombre : `Silobolsa ${nombre}`);

/** Cómo se nombra un lote: solo, o con su campo si hay otro lote con el mismo nombre. */
export function useNombreDeLote() {
  const campos = useCampos(true);
  const nombres = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => l.nombre));
  return (l: LoteDeSilobolsa) => (nombres.filter((n) => n === l.nombre).length > 1 ? `${l.nombre} (${l.campo})` : l.nombre);
}

/** "en el Lote 5", "en Molino" o "en la casa". */
export function useDonde() {
  const nombre = useNombreDeLote();
  return (s: Silobolsa) => (s.lote ? `en ${/^lote\b/i.test(s.lote.nombre) ? "el " : ""}${nombre(s.lote)}` : "en la casa");
}
