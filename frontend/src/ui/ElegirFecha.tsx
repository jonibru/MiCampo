import { useState } from "react";
import { hoy, sumarDias } from "../util/fechas";

/** El paso "¿Cuándo?" de una carga: Hoy, Ayer u Otro día. `elegida` en null es hoy, que se calcula al guardar (RB-25). */
export function ElegirFecha({ titulo, id, etiqueta, elegida, poner, error }: {
  titulo: string; id: string; etiqueta: string; elegida: string | null; poner: (f: string | null) => void; error?: string;
}) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  const fecha = elegida ?? hoyAr;
  const [otroDia, setOtroDia] = useState(false);
  const boton = (texto: string, apretado: boolean, tocar: () => void) => (
    <button type="button" className={`boton boton--chico${apretado ? " boton--elegido" : ""}`} aria-pressed={apretado} onClick={tocar}>{texto}</button>
  );
  return (
    <fieldset className="hoja seccion">
      <legend className="seccion__titulo paso">{titulo}</legend>
      <div className="opciones">
        {boton("Hoy", !otroDia && fecha === hoyAr, () => { setOtroDia(false); poner(null); })}
        {boton("Ayer", !otroDia && fecha === ayer, () => { setOtroDia(false); poner(ayer); })}
        {boton("Otro día", otroDia, () => setOtroDia(true))}
      </div>
      {otroDia && (
        <div className="campo" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
          <label htmlFor={id}>{etiqueta}</label>
          <input id={id} type="date" value={fecha} max={hoyAr} onChange={(e) => poner(e.target.value)} aria-invalid={!!error} />
        </div>
      )}
      {error && <span className="campo__error" role="alert">{error}</span>}
    </fieldset>
  );
}
