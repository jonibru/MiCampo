import type { Calculadora, ResultadoMargen } from "../../api/tipos";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { conSigno, enPorciento } from "../../ui/margen";
import type { CuentaMargen } from "../../util/margen";
import { fraccion, redondo } from "../../util/fracciones";
import { formatearSinCeros, valorHa } from "../../util/numeros";

// Lo que comparten las cuentas de «¿Cuánto me deja?»: la tabla de los tres rindes, que solo se mira, y las dos solapas.

export type Solapa = "datos" | "a_mano";

/** Se abre en la cuenta que se muestra en la lista: con los datos del lote o, si les falta algo, la hecha a mano. */
export const solapaInicial = (c: Calculadora): Solapa => (!c.datos.resultado && c.guardada ? "a_mano" : "datos");

export function Solapas({ elegida, elegir }: { elegida: Solapa; elegir: (s: Solapa) => void }) {
  return (
    <div className="solapas" role="group" aria-label="Con qué hacer la cuenta">
      {([["datos", "Datos del lote"], ["a_mano", "Hecho a mano"]] as const).map(([s, texto]) => (
        <button key={s} type="button" className={`boton${elegida === s ? " boton--elegido" : ""}`} aria-pressed={elegida === s} onClick={() => elegir(s)}>{texto}</button>
      ))}
    </div>
  );
}

export interface FilaRinde {
  nombre: string;
  /** El rinde: escrito, o el casillero para ponerlo. */
  rinde: ReactNode;
  /** null: todavía no se puede calcular. */
  porHa: string | null;
  pct: string | null;
  total: string | null;
}

/** Como en todo el panel (29/12/2026): lo que deja por ha, con dos decimales; el total, sin centavos. */
const enteros = (n: string) => conSigno(redondo(fraccion(n), 0));
const conCentavos = (n: string) => `${n.startsWith("-") ? "−" : ""}${valorHa(n.replace("-", "")).replace("US$ ", "")}`;

/** Un renglón por rinde: los kilos, lo que deja por ha con el % chico al lado y el total en las ha. El normal, destacado. */
export function TablaDeRindes({ filas, ha, titulo }: { filas: FilaRinde[]; ha: string; titulo: string }) {
  const signo = (n: string | null) => (n?.startsWith("-") ? " negativo" : "");
  return (
    <table className="rindes" aria-labelledby={titulo}>
      <thead><tr><th scope="col">Rinde</th><th scope="col">kg/ha</th><th scope="col">US$/ha</th><th scope="col">US$ en {formatearSinCeros(ha)}{"\u00a0"}ha</th></tr></thead>
      <tbody>
        {filas.map((f, n) => (
          <tr key={f.nombre} className={n === 1 ? "rindes__normal" : undefined}>
            <th scope="row">{f.nombre}</th>
            <td>{f.rinde}</td>
            <td className={`rindes__deja${signo(f.porHa)}`}><b>{f.porHa === null ? "—" : conCentavos(f.porHa)}</b>{f.pct !== null && <> <small>{enPorciento(f.pct)}</small></>}</td>
            <td className={`rindes__total${signo(f.total)}`}>{f.total === null ? "—" : enteros(f.total)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const NOMBRES = ["Bajo", "Normal", "Bueno"];

export function TablaRindes({ resultado: r, cuenta, ha, nota }: { resultado: ResultadoMargen; cuenta: CuentaMargen | null; ha: string; nota?: string }) {
  return (
    <section className="hoja" aria-label="Los tres rindes">
      <h2 className="hoja__titulo" id="tabla-rindes">Si el rinde es</h2>
      <TablaDeRindes titulo="tabla-rindes" ha={ha}
        filas={r.escenarios.map((e, n) => ({ nombre: NOMBRES[n], rinde: formatearSinCeros(e.rinde), porHa: e.por_ha, pct: cuenta && cuenta.enPct(e.rinde), total: e.lote }))} />
      <dl className="datos"><dt>Para no perder</dt><dd>{r.para_no_perder === null ? "—" : `${formatearSinCeros(r.para_no_perder)} kg/ha`}</dd></dl>
      <p className="suave escenarios__pie">{r.para_no_perder === null && "Con estos números no hay rinde que alcance. "}El % es lo que deja sobre lo que ponés.{nota && ` ${nota}`}</p>
    </section>
  );
}

/** Las dos partes de Cuentas de rendimiento: la calculadora y lo que deja cada lote sembrado. */
export function PartesDeCuentas({ en }: { en: "cuentas" | "sembrados" }) {
  const { state } = useLocation();
  return (
    <nav className="solapas" aria-label="Cuentas de rendimiento">
      {([["cuentas", "/cuanto-me-deja", "Hacer cuentas"], ["sembrados", "/cuanto-me-deja/sembrados", "Lotes sembrados"]] as const).map(([k, a, texto]) => (
        <Link key={k} className={`boton${en === k ? " boton--elegido" : ""}`} to={a} replace state={state} aria-current={en === k ? "page" : undefined}>{texto}</Link>
      ))}
    </nav>
  );
}
