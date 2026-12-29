import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { falloSinDatos } from "../api/consultas";
import { useCosechaDelLote } from "../api/granos";
import type { FaltaDelMargen, ResultadoLote } from "../api/tipos";
import { AvisoReintentar } from "../ui/Dato";
import { toneladas } from "../ui/silobolsas";
import { useOrigen } from "../ui/volver";
import { formatearImporte, formatearSinCeros, partirTexto, porHa } from "../util/numeros";

// Cómo le fue al lote (RF-14, RN-20, RN-22): el rinde, a dónde fue el grano y cuánto dejó, con lo que se lleva cada cosa en
// % de lo que entra (pedido del 28/12/2026). El margen, solo para quien ve todo (RB-18).

const FALTA: Record<FaltaDelMargen, string> = {
  precio: "el precio del grano", flete: "el flete", cosecha: "lo que cuesta cosechar", alquiler: "si el campo es propio o alquilado", precio_alquiler: "el precio del grano del alquiler",
};

export function CosechaDelLote({ id, sembrado, verMargen }: { id: string; sembrado: boolean; verMargen: boolean }) {
  const consulta = useCosechaDelLote(id);
  const origen = useOrigen();
  const r = consulta.data?.resultado;
  // Un lote sin sembrar y sin cosechas no tiene nada para mostrar acá.
  if (consulta.isPending || (!falloSinDatos(consulta) && !r && !sembrado)) return null;
  return (
    <section className="hoja" aria-label="Cosecha">
      <h2 className="hoja__titulo">Cosecha</h2>
      {falloSinDatos(consulta) ? <AvisoReintentar consulta={consulta} /> : r ? <Resultado r={r} loteId={id} verMargen={verMargen} /> : <p className="suave" style={{ marginTop: 0 }}>Todavía sin cosecha cargada.</p>}
      {sembrado && <Link className="boton" to={`/cosecha/nueva?lote=${encodeURIComponent(id)}`} state={origen()}>Cargar cosecha</Link>}
    </section>
  );
}

function Resultado({ r, loteId, verMargen }: { r: ResultadoLote; loteId: string; verMargen: boolean }) {
  const origen = useOrigen();
  return (
    <>
      <p className="suave" style={{ marginTop: 0 }}>{r.ciclo.nombre}</p>
      {r.rinde && <p className="numero-grande">{formatearSinCeros(r.rinde)} <small>kg por ha</small></p>}
      <dl className="datos">
        <dt>Cosechado</dt><dd>{toneladas(r.cosechado)}</dd>
        {Number(r.guardado) !== 0 && <><dt>Guardado</dt><dd>{toneladas(r.guardado)}</dd></>}
        {Number(r.vendido) > 0 && (
          <><dt>Vendido</dt><dd>{toneladas(r.vendido)}{Number(r.vendido_sin_precio) > 0 && <span className="datos__nota">{toneladas(r.vendido_sin_precio)} sin precio todavía</span>}</dd></>
        )}
        {Number(r.alquiler) > 0 && <><dt>Al dueño del campo</dt><dd>{toneladas(r.alquiler)}</dd></>}
        {Number(r.ajustado ?? 0) > 0 && <><dt>Consumo o pérdida</dt><dd>{toneladas(r.ajustado!)}</dd></>}
        {verMargen && r.precio_promedio_t && <><dt>Precio de lo vendido</dt><dd>{formatearImporte(r.precio_promedio_t, "USD")} por t</dd></>}
      </dl>
      {verMargen && r.margen && <Margen m={r.margen} referencia={r.precio_referencia_t ?? null} />}
      {verMargen && !r.margen && r.faltan.length > 0 && (
        <p className="suave">
          Para saber cuánto dejó falta {r.faltan.map((f) => FALTA[f]).join(", ").replace(/, ([^,]*)$/, " y $1")}.{" "}
          <Link to={`/cuanto-me-deja/${encodeURIComponent(loteId)}`} state={origen()}>Completarlo</Link>
        </p>
      )}
    </>
  );
}

/** Lo que entra y lo que se lleva cada cosa, hasta lo que queda. El color dice si dejó o perdió; el número va escrito. */
function Margen({ m, referencia }: { m: NonNullable<ResultadoLote["margen"]>; referencia: string | null }) {
  const pierde = m.queda.startsWith("-");
  // El % es solo para mostrar: no se guarda ni se suma.
  const parte = (v: string) => (Number(m.entra) > 0 ? (Math.abs(Number(v)) / Number(m.entra)) * 100 : 0);
  const renglones = [
    { rotulo: "Entra", valor: m.entra }, { rotulo: "Alquiler", valor: m.alquiler }, { rotulo: "Labores e insumos", valor: m.gastos },
    { rotulo: "Cosecha", valor: m.cosecha }, { rotulo: "Flete y comisión", valor: m.flete },
  ].filter((x) => Number(x.valor) !== 0);
  const redondo = (v: string) => formatearImporte(partirTexto(v.replace("-", ""), "1", 0), "USD");
  return (
    <div role="group" aria-label="Cuánto dejó">
      <h3 className="hoja__titulo" style={{ marginTop: "1.25rem" }}>{m.estimado ? "Cuánto dejaría" : "Cuánto dejó"}</h3>
      {renglones.map((x, n) => (
        <div key={x.rotulo} className="barra-dato">
          <span className="barra-dato__cabeza"><span>{x.rotulo}</span><span className="numero">{n > 0 && "− "}{redondo(x.valor)}{n > 0 && <small> · {porciento(parte(x.valor))}</small>}</span></span>
          <span className="medidor" aria-hidden="true"><span style={{ "--parte": `${Math.min(100, parte(x.valor))}%`, "--surco": n > 0 ? "var(--texto-suave)" : undefined } as CSSProperties} /></span>
        </div>
      ))}
      <div className="barra-dato">
        <span className="barra-dato__cabeza"><strong>{pierde ? "Pierde" : "Queda"}</strong><strong className="numero">{redondo(m.queda)} · {porciento(parte(m.queda))}</strong></span>
        <span className="medidor" aria-hidden="true"><span style={{ "--parte": `${Math.min(100, parte(m.queda))}%`, "--surco": pierde ? "var(--rojo)" : undefined } as CSSProperties} /></span>
        <small>{pierde ? "− " : ""}{porHa(m.queda_ha.replace("-", ""))}. Los % son sobre lo que entra.</small>
      </div>
      {m.estimado && <p className="suave" style={{ marginBottom: "0.75rem" }}>Es estimado: {referencia ? `lo que falta vender va a ${formatearImporte(referencia, "USD")} por t` : "falta vender"} y pueden faltar gastos.</p>}
    </div>
  );
}

const porciento = (n: number) => `${formatearSinCeros(n.toFixed(0))}%`;
