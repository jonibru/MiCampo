import { useParams } from "react-router-dom";
import { falloSinDatos } from "../../api/consultas";
import { useCalculadoras } from "../../api/proyecciones";
import type { Calculadora } from "../../api/tipos";
import { puedeVerTodo, useYo } from "../../sesion";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import { AvisoIncompletas } from "../../ui/gasto";
import { conSigno, SIN_PERMISO_MARGEN } from "../../ui/margen";
import { useDesdeArriba } from "../../ui/ordenes";
import { useVolver } from "../../ui/volver";
import { fechaCorta, hoy } from "../../util/fechas";
import { formatearImporte, formatearSinCeros } from "../../util/numeros";

// La cuenta que se había guardado de un lote que ya se cerró (pedido del 24/12/2026): se mira y no se cambia. El precio y el
// flete son los que regían el día del cierre, así que un precio nuevo del grano no la mueve. Solo para quien ve todo (RB-18).

export function CuentaCerrada() {
  const { ciclo = "" } = useParams();
  const yo = useYo();
  const volver = useVolver({ a: "/cuanto-me-deja", texto: "Todos los lotes" });
  const veTodo = !!yo.data && puedeVerTodo(yo.data);
  const consulta = useCalculadoras(veTodo);
  const c = consulta.data?.cerrados?.find((x) => x.ciclo.id === ciclo);
  useDesdeArriba();
  return (
    <>
      <Encabezado titulo="¿Cuánto me deja?" detalle={c ? `${c.lote.nombre} · ${c.ciclo.nombre} · ${formatearSinCeros(c.ha)} ha` : undefined} volver={volver} />
      {!veTodo ? (
        <Aviso tipo="atencion">{SIN_PERMISO_MARGEN}</Aviso>
      ) : consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : !c?.guardada || !c.resultado ? (
        <section className="hoja"><p style={{ margin: 0 }}>No hay una cuenta guardada de ese lote cerrado.</p></section>
      ) : <Cuenta c={c} g={c.guardada} r={c.resultado} />}
    </>
  );
}

function Cuenta({ c, g, r }: { c: Calculadora; g: NonNullable<Calculadora["guardada"]>; r: NonNullable<Calculadora["resultado"]> }) {
  const usd = (n: string | null) => formatearImporte(n ?? "0", "USD");
  const celda = (n: string) => <td key={n} className={n.startsWith("-") ? "negativo" : undefined}>{conSigno(n)}</td>;
  return (
    <div className="dos-columnas margen">
      <section className="hoja" aria-label="Los tres rindes">
        <h2 className="hoja__titulo" id="margen-rindes">Si el rinde es</h2>
        <table className="escenarios" aria-labelledby="margen-rindes">
          <thead><tr>{["Malo", "Normal", "Bueno"].map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
          <tbody>
            <tr>{r.escenarios.map((e) => <td key={e.nombre}>{formatearSinCeros(e.rinde)}</td>)}</tr>
            <tr><td colSpan={3} className="escenarios__nota">kilos por ha</td></tr>
          </tbody>
          <tbody className="escenarios__por-ha">
            <tr><th scope="rowgroup" colSpan={3}>Te deja, en US$ por ha</th></tr>
            <tr>{r.escenarios.map((e) => celda(e.por_ha))}</tr>
          </tbody>
          <tbody>
            <tr><th scope="rowgroup" colSpan={3}>En las {formatearSinCeros(c.ha)} ha, en US$</th></tr>
            <tr>{r.escenarios.map((e) => celda(e.lote))}</tr>
          </tbody>
        </table>
        <dl className="datos"><dt>Para no perder</dt><dd>{r.para_no_perder === null ? "—" : `${formatearSinCeros(r.para_no_perder)} kg/ha`}</dd></dl>
      </section>
      <section className="hoja" aria-label="Los números de la cuenta">
        <h2 className="hoja__titulo">Los números</h2>
        <p className="suave" style={{ marginTop: 0 }}>Lote cerrado el {fechaCorta(c.cerrado!, hoy())}. Quedan los precios de ese día.</p>
        <dl className="datos">
          <dt>Precio de venta</dt><dd className="importes"><span>{usd(c.precio)}</span> <small>por tonelada</small></dd>
          <dt>Flete y comisión</dt><dd className="importes"><span>{usd(c.flete)}</span> <small>por tonelada</small></dd>
          {g.gastos_a_mano !== null ? <><dt>Gasto, puesto a mano</dt><dd className="importes"><span>{usd(g.gastos_a_mano)}</span> <small>por ha</small></dd></> : (
            <><dt>Gastado en labores</dt><dd className="importes"><span>{usd(c.gastado_ha)}</span> <small>por ha</small></dd><dt>Faltaba gastar</dt><dd className="importes"><span>{usd(g.falta_gastar)}</span> <small>por ha</small></dd></>
          )}
          <dt>Cosecha</dt><dd className="importes"><span>{usd(g.cosecha)}</span> <small>por ha</small></dd>
          <dt>Campo</dt>
          <dd>{g.campo === "propio" ? "Propio" : `Alquilado, ${formatearSinCeros(g.alquiler ?? "0")} ${g.campo === "alquilado_kg" ? "kg por ha" : "%"}`}</dd>
        </dl>
        {g.gastos_a_mano === null && <AvisoIncompletas cantidad={c.incompletas} />}
        {c.cargado_despues && <Aviso tipo="atencion">Después de guardarla se cargaron {usd(c.cargado_despues)} por ha: pueden estar también en lo que faltaba gastar.</Aviso>}
        <p className="suave" style={{ marginBottom: 0 }}>Es la estimación que guardaste, no lo que se cosechó.</p>
      </section>
    </div>
  );
}
