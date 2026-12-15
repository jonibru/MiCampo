import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ErrorApi } from "../api/cliente";
import { useGastoLote } from "../api/gastos";
import { useHistorialLote } from "../api/lotes";
import type { CargaDeLote, PendienteGasto } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { surcoDe } from "../ui/surco";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, fechaLarga, hoy } from "../util/fechas";
import { formatearImporte, formatearMm, formatearSinCeros, sumarTextos } from "../util/numeros";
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
        <GastoDelLote id={lote.id} />
      )}

      <section className="hoja" aria-label="Historial del lote">
        <h2 className="hoja__titulo">Lo que se hizo</h2>
        <p className="suave" style={{ marginTop: 0 }}>El último año, con las lluvias.</p>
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

/** Cuánto se lleva gastado en el ciclo del lote (RN-10, RN-18). Solo para quien ve costos: el backend lo exige (RB-18). */
function GastoDelLote({ id }: { id: string }) {
  const consulta = useGastoLote(id, true);
  const ciclo = consulta.data?.ciclos[0];
  return (
    <section className="hoja" aria-label="Gasto del lote">
      <h2 className="hoja__titulo">Gasto del lote</h2>
      {consulta.isPending ? (
        <Cargando />
      ) : consulta.isError ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : !ciclo ? (
        <p className="suave" style={{ margin: 0 }}>Todavía no hay labores en este lote, así que no hay gasto para mostrar.</p>
      ) : (
        <>
          <p className="suave" style={{ marginTop: 0 }}>{ciclo.estado === "cerrado" ? `Último ciclo: ${ciclo.nombre}` : ciclo.estado === "abierto" ? ciclo.nombre : "Ciclo en preparación"}</p>
          {/* Lo que más se mira es cuánto cuesta cada hectárea: va primero y en grande; el total, abajo y más chico. */}
          {ciclo.total_ha_usd && <p className="gasto__principal">{formatearImporte(ciclo.total_ha_usd, "USD")} por ha</p>}
          <p className={ciclo.total_ha_usd ? "gasto__secundario" : "gasto__principal"}>Total: {formatearImporte(ciclo.total_usd, "USD")}</p>
          {ciclo.incompletas > 0 && (
            <p>
              <span className="etiqueta etiqueta--atencion">
                {ciclo.incompletas === 1 ? "1 labor con costo incompleto" : `${ciclo.incompletas} labores con costo incompleto`}
              </span>{" "}
              <span className="suave">El total puede ser mayor.</span>
            </p>
          )}
          <dl className="datos">
            <dt>Servicios</dt><dd>{formatearImporte(ciclo.servicios_usd, "USD")}</dd>
            <dt>Insumos</dt><dd>{formatearImporte(ciclo.insumos_usd, "USD")}</dd>
          </dl>
          {ciclo.por_labor.length > 0 && (
            <>
              <h3 className="historial__fecha" style={{ marginTop: "1rem" }}>Por tipo de labor</h3>
              <ul className="lista" aria-label="Gasto por tipo de labor">
                {ciclo.por_labor.map((t) => (
                  <li key={t.tipo_labor} className="lista__item">
                    <div>
                      <div className="lista__principal">{t.nombre}</div>
                      <div className="lista__secundario">{t.labores === 1 ? "1 labor" : `${t.labores} labores`}{t.incompletas > 0 && " · costo incompleto"}</div>
                    </div>
                    <div className="gasto__importe">
                      <strong>{formatearImporte(t.total_usd, "USD")}</strong>
                      {t.total_ha_usd && <span className="lista__secundario">{formatearImporte(t.total_ha_usd, "USD")} por ha</span>}
                    </div>
                  </li>
                ))}
              </ul>
            </>
          )}
          <PendientesDeCosto pendientes={ciclo.pendientes} />
          {ciclo.desmontes.length > 0 && (
            <p className="suave" style={{ marginBottom: 0 }}>
              Aparte, no suma al lote: desmonte de {formatearSinCeros(sumarTextos(ciclo.desmontes.map((d) => d.ha)))} ha por{" "}
              {formatearImporte(sumarTextos(ciclo.desmontes.map((d) => d.costo_usd)), "USD")}. Es un costo del establecimiento.
            </p>
          )}
        </>
      )}
    </section>
  );
}

/** A dónde se va a cargar lo que falta: el valor de referencia de una labor, o el precio de un producto. */
export function dondeSeCarga(falta: string): { a: string; texto: string } | null {
  if (/^el valor de referencia|^el pago por día/.test(falta)) return { a: "/valores", texto: "Cargar el valor" };
  if (/^el precio de/.test(falta)) return { a: "/productos", texto: "Cargar el precio" };
  return null;
}

/** Las labores con el costo incompleto y qué le falta a cada una, con el atajo a la pantalla donde se completa. */
export function PendientesDeCosto({ pendientes }: { pendientes: PendienteGasto[] }) {
  const origen = useOrigen();
  const hoyAr = hoy();
  if (pendientes.length === 0) return null;
  return (
    <section aria-label="Lo que falta cargar" style={{ marginTop: "1rem" }}>
      <h3 className="historial__fecha">Lo que falta cargar</h3>
      <ul className="lista" aria-label="Labores con el costo incompleto">
        {pendientes.map((p) => (
          <li key={p.labor_id} className="lista__item pendiente">
            <div>
              <div className="lista__principal">{p.tipo_labor} · {p.lote.nombre} · {fechaCorta(p.fecha, hoyAr)}</div>
              <ul className="pendiente__falta">
                {p.falta.map((f) => {
                  const donde = dondeSeCarga(f);
                  return (
                    <li key={f} className="lista__secundario">
                      Falta {f}
                      {donde && <>{" · "}<Link to={donde.a} state={origen()}>{donde.texto}</Link></>}
                    </li>
                  );
                })}
              </ul>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
