import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Calculadora, DatoQueFalta } from "../../api/tipos";
import { AvisoIncompletas } from "../../ui/gasto";
import { enumerar } from "../../ui/margen";
import { useOrigen } from "../../ui/volver";
import { fechaCorta } from "../../util/fechas";
import { formatearImporte, formatearSinCeros } from "../../util/numeros";
import { cuentaConDatos } from "../../util/margen";
import { TablaRindes } from "./partes";

// «Datos del lote» (26/12/2026; RF-47): la cuenta sin escribir nada, con las referencias del cultivo, el alquiler del campo y lo
// gastado en labores. Si falta algún dato no se muestra un margen: se dice cuál y se da el botón para cargarlo.

const DEL_CULTIVO: Partial<Record<DatoQueFalta, string>> = {
  precio: "el precio de venta", flete: "el flete y comisión", rindes: "los rindes", gasto_total: "el gasto total por ha", cosecha: "la cosecha",
};

export function DatosLote({ calculadora: c, esDueno }: { calculadora: Calculadora; esDueno: boolean }) {
  const r = c.datos.resultado;
  return (
    <div className="dos-columnas margen">
      {r ? <TablaRindes resultado={r} cuenta={cuentaConDatos(c)} ha={c.ha} nota="Los rindes son los de referencia." /> : <LoQueFalta c={c} esDueno={esDueno} />}
      <DeDondeSale c={c} esDueno={esDueno} />
    </div>
  );
}

const aValores = (cultivoId: string) => `/valores?ver=cultivos&cultivo=${encodeURIComponent(cultivoId)}`;

function LoQueFalta({ c, esDueno }: { c: Calculadora; esDueno: boolean }) {
  const origen = useOrigen();
  const cultivo = c.cultivo.nombre.toLowerCase(), pago = c.datos.alquiler?.cultivo;
  const delCultivo = c.datos.faltan.flatMap((f) => DEL_CULTIVO[f] ?? []);
  const falta = (clave: string, texto: string, a: string, boton: string) => (
    <li key={clave}>
      <p>{texto}</p>
      {esDueno && <Link className="boton boton--ancho" to={a} state={origen()}>{boton}</Link>}
    </li>
  );
  return (
    <section className="hoja" aria-label="Lo que falta">
      <h2 className="hoja__titulo">Para saber cuánto te deja</h2>
      <ul className="falta-datos">
        {delCultivo.length > 0 && falta("cultivo", `Falta ${enumerar(delCultivo)} de ${cultivo}.`, aValores(c.cultivo.id), `Cargar valores de ${cultivo}`)}
        {c.datos.faltan.includes("alquiler") && falta("alquiler", `Falta decir si ${c.lote.campo} es propio o alquilado en esta campaña.`,
          `/campos?alquiler=${encodeURIComponent(c.lote.campo_id)}&campana=${c.ciclo.campana}`, `Definir ${c.lote.campo}`)}
        {pago && c.datos.faltan.includes("precio_alquiler") && falta("precio", `Falta el precio de venta de ${pago.nombre.toLowerCase()}, con que se paga el alquiler.`,
          aValores(pago.id), `Cargar valores de ${pago.nombre.toLowerCase()}`)}
      </ul>
      {!esDueno && <p className="suave" style={{ marginBottom: 0 }}>Los carga el dueño.</p>}
    </section>
  );
}

function DeDondeSale({ c, esDueno }: { c: Calculadora; esDueno: boolean }) {
  const origen = useOrigen();
  const { datos: d } = c, a = d.alquiler;
  const renglon = (titulo: string, importe: string | null, detalle: string, nota?: ReactNode) => (
    <><dt>{titulo}{nota && <small className="datos__nota">{nota}</small>}</dt>
      <dd className="importes">{importe === null ? "Sin cargar" : <><span>{formatearImporte(importe, "USD")}</span> <small>{detalle}</small></>}</dd></>
  );
  const alquiler = a && a.modo !== "propio"
    && (a.modo === "alquilado_pct" ? `${formatearSinCeros(a.alquiler!)} % de lo cosechado` : `${formatearSinCeros(a.alquiler!)} kg de ${a.cultivo!.nombre.toLowerCase()} por ha`);
  return (
    <section className="hoja" aria-label="De dónde sale">
      <h2 className="hoja__titulo">De dónde sale</h2>
      <dl className="datos">
        {renglon("Precio de venta", c.precio, "por tonelada", d.precio_desde && `cargado el ${fechaCorta(d.precio_desde)}`)}
        {renglon("Flete y comisión", c.flete, "por tonelada")}
        {renglon("Ya gastado", c.gastado_ha, "por ha", "en las labores cargadas")}
        {!c.cerrado && renglon("Falta gastar", d.falta_gastar, "por ha", d.gasto_total !== null && `hasta ${formatearImporte(d.gasto_total, "USD")} de referencia`)}
        {renglon("Cosecha", d.cosecha, "por ha", "de referencia")}
        <dt>{c.lote.campo}</dt><dd>{!a ? "Sin definir" : alquiler ? "Alquilado" : "Propio"}
          {alquiler && <small className="datos__nota">{alquiler}</small>}{a?.usd_ha && <small className="datos__nota">son {formatearImporte(a.usd_ha, "USD")} por ha</small>}</dd>
      </dl>
      <AvisoIncompletas cantidad={c.incompletas} />
      {c.cerrado ? <p className="suave" style={{ marginBottom: 0 }}>Lote cerrado el {fechaCorta(c.cerrado)}. Quedan los valores de ese día. Es una estimación, no lo que se cosechó.</p> : (
        <>
          <p className="suave">Es una estimación: no cambia los costos ni el stock.</p>
          {esDueno && !d.faltan.some((f) => DEL_CULTIVO[f]) && <Link className="boton boton--ancho" to={aValores(c.cultivo.id)} state={origen()}>Cambiar valores de {c.cultivo.nombre.toLowerCase()}</Link>}
        </>
      )}
    </section>
  );
}
