import { useEffect } from "react";
import type { EquipoOrden, Orden, Tachadas } from "../api/tipos";
import { formatearSinCeros } from "../util/numeros";

// Piezas de las órdenes para el plaguero (mejoras de diciembre, punto B).

export const EQUIPOS_ORDEN: { valor: EquipoOrden; texto: string }[] = [{ valor: "mosquito", texto: "Mosquito" }, { valor: "dron", texto: "Dron contratado" }];

/** Solo para el "Ej.:" en gris del casillero vacío: nunca se calcula con esto, un tanque equivocado da mal la mezcla. */
export const EJEMPLO: Record<EquipoOrden, { tanque: string; caldo: string }> = { mosquito: { tanque: "3000", caldo: "100" }, dron: { tanque: "40", caldo: "10" } };

/** Un número de la API para un campo que se edita: sin punto de miles y con coma. */
export const paraEscribir = (n: string) => n.replace(".", ",");

/** "3 tachadas": las llenas y, si hay, la última. */
export function cuantasTachadas(o: Pick<Orden, "tachadas">): string {
  const n = o.tachadas.llenas + (o.tachadas.ha_ultima ? 1 : 0);
  return `${n} ${n === 1 ? "tachada" : "tachadas"}`;
}

export const primeraMayuscula = (t: string) => t[0].toUpperCase() + t.slice(1);

/** Las pantallas de una orden son largas: al pasar de una a otra se empieza por arriba, no donde estaba el botón. */
export function useDesdeArriba() {
  useEffect(() => { document.documentElement.scrollTop = 0; }, []);
}

/** Un número con su unidad adentro del casillero. `aclaracion` completa el nombre para quien usa lector de pantalla. */
export function CampoNumero({ id, etiqueta, aclaracion, unidad, valor, poner, error, ayuda, descripto, ejemplo, ultimo, enfocar }: {
  id: string; etiqueta: string; aclaracion?: string; unidad: string; valor: string; poner: (t: string) => void; error?: string; ayuda?: string;
  /** El id de una ayuda que comparte con otro campo. */
  descripto?: string;
  ejemplo?: string; ultimo?: boolean;
  /** Para escribir apenas aparece. */
  enfocar?: boolean;
}) {
  return (
    <div className="campo" style={ultimo ? { marginBottom: 0 } : undefined}>
      <label htmlFor={id}>{etiqueta}{aclaracion && <span className="solo-lector"> {aclaracion}</span>}</label>
      <div className="con-unidad">
        <input id={id} className="campo__numero" inputMode="decimal" autoComplete="off" autoFocus={enfocar} placeholder={ejemplo && `Ej.: ${ejemplo}`} value={valor} onChange={(e) => poner(e.target.value)}
          aria-invalid={!!error} aria-describedby={[descripto, ayuda && `${id}-ayuda`, error && `${id}-error`].filter(Boolean).join(" ") || undefined} />
        <span className="con-unidad__texto" aria-hidden="true">{unidad}</span>
      </div>
      {ayuda && <span id={`${id}-ayuda`} className="campo__ayuda">{ayuda}</span>}
      {error && <span id={`${id}-error`} className="campo__error" role="alert">{error}</span>}
    </div>
  );
}

/** Cuántas tachadas son y qué va en cada una. Sin llenas, o sin una última, esa columna no va. */
export function TablaTachadas({ tachadas: t }: { tachadas: Tachadas }) {
  const [llenas, ultima] = t.resumen.split(" y ");
  const columnas = ([["llena", "Llena"], ["ultima", t.llenas ? "Última" : "Tachada"], ["total", "Total"]] as const).filter(([c]) => t.filas[0][c] !== null);
  return (
    <>
      <p className="total tachadas__resumen"><span>{llenas}</span>{ultima && <> <span>y {ultima}</span></>}</p>
      <table className="tachadas" aria-label="Qué va en cada tachada">
        <thead><tr><th scope="col">Producto</th>{columnas.map(([c, titulo]) => <th key={c} scope="col">{titulo}</th>)}</tr></thead>
        <tbody>
          {t.filas.map((f, n) => {
            const agua = n === t.filas.length - 1;
            return (
              <tr key={n}>
                <th scope="row">{f.nombre}{!agua && <small>{formatearSinCeros(f.dosis_ha)} {f.unidad}/ha</small>}</th>
                {columnas.map(([c]) => <td key={c}>{formatearSinCeros(f[c]!)} {f.unidad}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
