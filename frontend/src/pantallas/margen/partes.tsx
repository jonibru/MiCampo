import type { Calculadora, ResultadoMargen } from "../../api/tipos";
import { conSigno } from "../../ui/margen";
import { formatearSinCeros } from "../../util/numeros";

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

export function TablaRindes({ resultado: r, ha, nota }: { resultado: ResultadoMargen; ha: string; nota: string }) {
  const celda = (nombre: string, n: string) => <td key={nombre} className={n.startsWith("-") ? "negativo" : undefined}>{conSigno(n)}</td>;
  return (
    <section className="hoja" aria-label="Los tres rindes">
      <h2 className="hoja__titulo" id="tabla-rindes">Si el rinde es</h2>
      <table className="escenarios" aria-labelledby="tabla-rindes">
        <thead><tr>{["Malo", "Normal", "Bueno"].map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
        <tbody>
          <tr>{r.escenarios.map((e) => <td key={e.nombre}>{formatearSinCeros(e.rinde)}</td>)}</tr>
          <tr><td colSpan={3} className="escenarios__nota">{nota}</td></tr>
        </tbody>
        <tbody className="escenarios__por-ha">
          <tr><th scope="rowgroup" colSpan={3}>Te deja, en US$ por ha</th></tr>
          <tr>{r.escenarios.map((e) => celda(e.nombre, e.por_ha))}</tr>
        </tbody>
        <tbody>
          <tr><th scope="rowgroup" colSpan={3}>En las {formatearSinCeros(ha)} ha, en US$</th></tr>
          <tr>{r.escenarios.map((e) => celda(e.nombre, e.lote))}</tr>
        </tbody>
      </table>
      <dl className="datos"><dt>Para no perder</dt><dd>{r.para_no_perder === null ? "—" : `${formatearSinCeros(r.para_no_perder)} kg/ha`}</dd></dl>
      {r.para_no_perder === null && <p className="suave escenarios__pie">Con estos números no hay rinde que alcance.</p>}
    </section>
  );
}
