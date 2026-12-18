import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAnularDesmonte, useDesmontes } from "../api/desmontes";
import type { Desmonte } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada, DialogoAnularCarga } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, fechaRelativa } from "../util/fechas";
import { formatearImporte, formatearSinCeros } from "../util/numeros";

// Desmontes (RF-02, RN-18): los del último año. Un desmonte pasa ha de monte a limpias en el lote y su costo va al
// establecimiento, no al lote. Se carga en /desmontes/nuevo; anularlo devuelve las ha a monte.

export const ha = (h: string) => `${formatearSinCeros(h)} ha`;

/** "US$ 2.000 por ha · US$ 30.000 en total": lo que dijo la persona y lo que suma, en dólares. Vacío sin permiso (RB-18). */
export function costoDe(d: Desmonte): string | null {
  if (!d.costo || d.costo_usd === undefined) return null;
  const partes: string[] = [];
  if (d.costo.por === "ha") partes.push(`${formatearImporte(d.costo.importe, d.costo.moneda)} por ha`);
  else if (d.costo.moneda === "ARS") partes.push(formatearImporte(d.costo.importe, "ARS"));
  partes.push(`US$ ${formatearSinCeros(d.costo_usd)} en total`);
  return partes.join(" · ");
}

export function Desmontes() {
  const consulta = useDesmontes();
  const volver = useVolver({ a: "/historial", texto: "Historial" });
  const origen = useOrigen();
  const yo = useYo();
  const [aAnular, setAAnular] = useState<Desmonte | null>(null);
  const [anulado, setAnulado] = useState<Desmonte | null>(null);
  const anulacion = useAnularDesmonte();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  return (
    <>
      <Encabezado titulo="Desmontes" volver={volver} />
      <section className="hoja">
        <Link className="boton boton--principal" style={{ marginBottom: "0.5rem" }} to="/desmontes/nuevo" state={origen()}>
          Cargar desmonte
        </Link>

        {consulta.isPending ? (
          <Cargando />
        ) : falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : (
          <>
            {anulado && <AvisoAnulada texto={`Listo: anulaste el desmonte de ${ha(anulado.ha)} en ${anulado.lote.nombre}. Las ha vuelven a ser de monte.`} />}
            {consulta.data.desmontes.length === 0 ? (
              <p className="vacio">No hay desmontes cargados en el último año.</p>
            ) : (
              <>
                <p className="total">
                  Último año: {ha(consulta.data.ha)}
                  {verCostos && consulta.data.costo_usd !== undefined && <> · US$ {formatearSinCeros(consulta.data.costo_usd)}</>}
                </p>
                <ul className="lista" aria-label="Desmontes cargados">
                  {consulta.data.desmontes.map((d) => (
                    <li key={d.id} className="lista__item">
                      <div>
                        <div className="lista__principal">{ha(d.ha)} · {fechaRelativa(d.fecha)}</div>
                        <div className="lista__secundario">{d.lote.campo} · {d.lote.nombre}</div>
                        {verCostos && costoDe(d) && <div className="lista__secundario">{costoDe(d)}</div>}
                        <div className="lista__secundario">{d.creado_por.nombre ?? "otra persona"} · {d.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
                      </div>
                      {d.puede_anular && (
                        <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAAnular(d)}
                          aria-label={`Anular el desmonte de ${ha(d.ha)} en ${d.lote.nombre}, del ${fechaCorta(d.fecha)}`}>
                          Anular
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
      </section>
      {aAnular && (
        <DialogoAnularCarga titulo={`¿Anular el desmonte de ${ha(aAnular.ha)} en ${aAnular.lote.nombre}?`} id={aAnular.id} anulacion={anulacion}
          detalle="Las ha vuelven a ser de monte." alCerrar={() => setAAnular(null)} alAnular={() => setAnulado(aAnular)} />
      )}
    </>
  );
}
