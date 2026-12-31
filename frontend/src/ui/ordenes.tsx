import { useEffect } from "react";
import type { EquipoOrden, FilaTachadas, Orden, Tachadas } from "../api/tipos";
import { formatearSinCeros } from "../util/numeros";

// Piezas de las órdenes para el plaguero (mejoras de diciembre, punto B).

export const EQUIPOS_ORDEN: { valor: EquipoOrden; texto: string }[] = [{ valor: "mosquito", texto: "Mosquito" }, { valor: "dron", texto: "Dron contratado" }];

/** Solo para el "Ej.:" en gris del casillero vacío: nunca se calcula con esto, un tanque equivocado da mal la mezcla. */
export const EJEMPLO: Record<EquipoOrden, { tanque: string; caldo: string }> = { mosquito: { tanque: "3000", caldo: "100" }, dron: { tanque: "40", caldo: "10" } };

/** Un número de la API para un campo que se edita: sin punto de miles y con coma. */
export const paraEscribir = (n: string) => n.replace(".", ",");

/** "3 tachadas". */
export function cuantasTachadas(o: Pick<Orden, "tachadas">): string {
  const t = o.tachadas;
  const n = t.grupos ? t.grupos.reduce((s, g) => s + g.cantidad, 0) : t.llenas + (t.ha_ultima ? 1 : 0);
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

/** Las columnas de la tabla, una por medida, y qué va en cada una. */
function columnasDe(t: Tachadas): { titulo: string; valor: (f: FilaTachadas) => string }[] {
  const total = { titulo: "Total", valor: (f: FilaTachadas) => f.total };
  if (t.dichas && t.grupos) return [...t.grupos.map((g, n) => ({ titulo: `De ${formatearSinCeros(g.ha)} ha`, valor: (f: FilaTachadas) => f.partes![n] })), total];
  return [
    ...(t.llenas > 0 ? [{ titulo: "Llena", valor: (f: FilaTachadas) => f.llena! }] : []),
    ...(t.ha_ultima !== null ? [{ titulo: t.llenas ? "Última" : "Tachada", valor: (f: FilaTachadas) => f.ultima! }] : []), total,
  ];
}

/** Cuántas tachadas son y qué va en cada una. */
export function TablaTachadas({ tachadas: t }: { tachadas: Tachadas }) {
  const [llenas, ultima] = t.resumen.split(" y ");
  const conAgua = t.con_agua !== false;
  const columnas = columnasDe(t);
  return (
    <>
      <p className="total tachadas__resumen"><span>{llenas}</span>{ultima && <> <span>y {ultima}</span></>}</p>
      <div className="tachadas__marco">
      <table className="tachadas" aria-label="Qué va en cada tachada">
        <thead><tr><th scope="col">Producto</th>{columnas.map((c) => <th key={c.titulo} scope="col">{c.titulo}</th>)}</tr></thead>
        <tbody>
          {t.filas.map((f, n) => {
            const agua = conAgua && n === t.filas.length - 1;
            return (
              <tr key={n}>
                <th scope="row">{f.nombre}{!agua && <small>{f.por_tachada ? `${formatearSinCeros(f.por_tachada)} ${f.unidad} por tachada${f.envases ? ` (${f.envases})` : ""}` : `${formatearSinCeros(f.dosis_ha)} ${f.unidad}/ha`}</small>}</th>
                {columnas.map((c) => <td key={c.titulo}>{formatearSinCeros(c.valor(f))} {f.unidad}</td>)}
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
      {!conAgua && <p className="suave tachadas__agua">Agua: hasta completar cada tachada.</p>}
    </>
  );
}
