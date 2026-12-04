import type { Moneda } from "../api/tipos";

/** Pesos o US$, como dos botones. Nunca pide tipo de cambio: en pesos se usa el actual (RN-01, RN-16). */
export function ElegirMoneda({ moneda, poner, etiqueta = "Moneda" }: { moneda: Moneda; poner: (m: Moneda) => void; etiqueta?: string }) {
  return (
    <div className="opciones" role="group" aria-label={etiqueta}>
      {(["ARS", "USD"] as const).map((m) => (
        <button key={m} type="button" className={`boton boton--chico${moneda === m ? " boton--elegido" : ""}`} aria-pressed={moneda === m} onClick={() => poner(m)}>
          {m === "ARS" ? "Pesos" : "US$"}
        </button>
      ))}
    </div>
  );
}
