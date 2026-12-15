import { useState } from "react";
import { useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ErrorApi } from "../api/cliente";
import { useHistorialLote } from "../api/lotes";
import type { CargaDeLote } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { surcoDe } from "../ui/surco";
import { useVolver } from "../ui/volver";
import { fechaCorta, fechaLarga, hoy } from "../util/fechas";
import { formatearMm, formatearSinCeros } from "../util/numeros";
import { ha } from "./Desmontes";
import { diaTitulo, ItemDesmonte, ItemLabor, ItemLluvia } from "./Historial";
import { estadoDelLote } from "./Lotes";

// Detalle de un lote (RF-44, F4): sus datos, el lugar del gasto (solo para quien ve costos, RB-18) y lo que se hizo,
// de lo más nuevo a lo más viejo. Las lluvias son del establecimiento: se muestran en el lote porque la lluvia es de todos.

export function DetalleLote() {
  const { id = "" } = useParams();
  const volver = useVolver({ a: "/lotes", texto: "Lotes" });
  const consulta = useHistorialLote(id);
  const consultas = useQueryClient();
  const yo = useYo();
  const [anulada, setAnulada] = useState<string | null>(null);
  const hoyAr = hoy();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  if (consulta.isPending) return <><Encabezado titulo="Lote" volver={volver} /><Cargando /></>;
  if (consulta.isError) {
    const noExiste = consulta.error instanceof ErrorApi && consulta.error.estado === 404;
    return (
      <>
        <Encabezado titulo="Lote" volver={volver} />
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          {!noExiste && <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>}
        </Aviso>
      </>
    );
  }

  const { lote, cargas } = consulta.data;
  const dias = new Map<string, CargaDeLote[]>();
  for (const c of cargas) dias.set(c.fecha, [...(dias.get(c.fecha) ?? []), c]);
  // Lo que se anula desde acá cambia lo que se ve: se vuelve a pedir en vez de sacar la fila a mano.
  const alAnular = (texto: string) => { setAnulada(texto); void consultas.invalidateQueries({ queryKey: ["lotes"] }); };

  return (
    <>
      <Encabezado titulo={lote.nombre} detalle={lote.campo} volver={volver} />

      <section className="hoja resumen-lote" aria-label="Datos del lote">
        <span className={`surco surco--${surcoDe(lote)}`} aria-hidden="true" />
        <dl className="datos">
          <dt>Hectáreas limpias</dt><dd>{formatearSinCeros(lote.ha_limpias)} ha</dd>
          {Number(lote.ha_monte) > 0 && <><dt>De monte</dt><dd>{formatearSinCeros(lote.ha_monte)} ha</dd></>}
          <dt>Ciclo</dt><dd>{lote.ciclo?.estado === "abierto" ? lote.ciclo.nombre : estadoDelLote(lote)}</dd>
          {lote.ciclo?.estado === "abierto" && <><dt>Desde</dt><dd>{fechaCorta(lote.ciclo.fecha_inicio, hoyAr)}</dd></>}
        </dl>
      </section>

      {verCostos && (
        <section className="hoja" aria-label="Gasto del lote">
          <h2 className="hoja__titulo">Gasto del lote</h2>
          <p className="suave" style={{ margin: 0 }}>Acá va a aparecer cuánto se lleva gastado en este lote.</p>
        </section>
      )}

      <section className="hoja" aria-label="Historial del lote">
        <h2 className="hoja__titulo">Lo que se hizo</h2>
        <p className="suave" style={{ marginTop: 0 }}>El último año. Incluye las lluvias, que se cargan por establecimiento.</p>
        {anulada && <AvisoAnulada texto={anulada} />}
        {cargas.length === 0 ? (
          <p className="vacio" style={{ paddingBottom: 0 }}>Este lote todavía no tiene cargas en el último año.</p>
        ) : (
          [...dias].map(([fecha, delDia]) => (
            <div key={fecha} className="historial__dia">
              <h3 className="historial__fecha">{diaTitulo(fecha, hoyAr)}</h3>
              <ul className="lista" aria-label={`Cargas del ${fechaLarga(fecha, hoyAr)}`}>
                {delDia.map((c) => {
                  switch (c.tipo) {
                    case "labor": return <ItemLabor key={`l-${c.labor.id}`} labor={c.labor} />;
                    case "lluvia": return <ItemLluvia key={`ll-${c.lluvia.id}`} lluvia={c.lluvia} alAnular={() => alAnular(`Listo: anulaste los ${formatearMm(c.lluvia.mm)} mm del ${fechaCorta(c.lluvia.fecha)}.`)} />;
                    case "desmonte": return <ItemDesmonte key={`d-${c.desmonte.id}`} desmonte={c.desmonte} alAnular={() => alAnular(`Listo: anulaste el desmonte de ${ha(c.desmonte.ha)} en ${c.desmonte.lote.nombre}. Las ha vuelven a ser de monte.`)} />;
                  }
                })}
              </ul>
            </div>
          ))
        )}
      </section>
    </>
  );
}
