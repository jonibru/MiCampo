import { useCampos } from "../api/campos";
import type { LoteDeSilobolsa, Silobolsa } from "../api/tipos";
import { formatearSinCeros } from "../util/numeros";

export const toneladas = (t: string) => `${formatearSinCeros(t)} t`;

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
