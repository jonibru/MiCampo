import type { Lote } from "../api/tipos";
import { formatearSinCeros } from "../util/numeros";
import type { LoteDeCampo } from "./lotes";

/** Las ha que se trabajan: las del cultivo que tiene, o las limpias del lote. */
export const haDelLote = (l: Pick<Lote, "ciclo" | "ha_limpias">): string => l.ciclo?.ha_limpias ?? l.ha_limpias;

/** Elegir el lote en un solo renglón, con la lista del celular (26/12/2026): los lotes a la vista llenaban la pantalla. */
export function SelectorLote({ id, lotes, valor, poner, sinLote, error, cargando, ultimo }: {
  id: string; lotes: LoteDeCampo[]; valor: string; poner: (id: string) => void;
  /** Lo que dice cuando no hay ninguno elegido. */
  sinLote: string;
  error?: string; cargando?: boolean; ultimo?: boolean;
}) {
  const campos = [...new Set(lotes.map((l) => l.campo))];
  return (
    <div className="campo" style={ultimo ? { marginBottom: 0 } : undefined}>
      <label htmlFor={id}>Lote</label>
      <select id={id} value={valor} onChange={(e) => poner(e.target.value)} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined}>
        <option value="">{cargando ? "Cargando lotes…" : sinLote}</option>
        {campos.map((c) => (
          <optgroup key={c} label={c}>
            {lotes.filter((l) => l.campo === c).map((l) => (
              <option key={l.id} value={l.id}>{l.nombre}{l.ciclo?.cultivo && ` · ${l.ciclo.cultivo.nombre}`} · {formatearSinCeros(haDelLote(l))} ha</option>
            ))}
          </optgroup>
        ))}
      </select>
      {error && <span id={`${id}-error`} className="campo__error" role="alert">{error}</span>}
    </div>
  );
}
