import { Link } from "react-router-dom";
import type { GastoPorLabor, PendienteGasto } from "../api/tipos";
import { fechaCorta, hoy } from "../util/fechas";
import { formatearImporte } from "../util/numeros";
import { BarraDato } from "./BarraDato";
import { Icono } from "./iconos";
import { useOrigen } from "./volver";

// Partes que comparten todas las pantallas de gasto (RN-10, RN-15, RN-18, RF-39): el costo por ha en grande con el
// total debajo, el gasto por tipo de labor y lo que falta cargar. Solo se muestran a quien ve costos (RB-18).

/** Hay labores pero a todas les falta el valor: "US$ 0" parecería un costo real (RN-10, pedido del 23/12/2026). */
export function sinCostoTodavia(total: string, incompletas: number): boolean {
  return incompletas > 0 && Number(total) === 0;
}

/** El importe de un renglón, con su valor por ha debajo; si todavía no se puede saber, lo dice en vez de mostrar 0. */
export function ImporteGasto({ total, porHa, incompletas = 0 }: { total: string; porHa?: string | null; incompletas?: number }) {
  if (sinCostoTodavia(total, incompletas)) return <span className="gasto__importe gasto__importe--falta">Sin costo todavía</span>;
  return (
    <span className="gasto__importe">
      <strong>{formatearImporte(total, "USD")}</strong>
      {porHa && <span className="lista__secundario">{formatearImporte(porHa, "USD")} por ha</span>}
    </span>
  );
}

/** Lo que más se mira es cuánto cuesta cada hectárea: va primero y en grande; el total, abajo y más chico. */
export function CostoGrande({ porHa, total, incompletas }: { porHa: string | null; total: string; incompletas: number }) {
  if (sinCostoTodavia(total, incompletas)) return <p className="gasto__principal">Sin costo todavía</p>;
  return (
    <>
      {porHa && <p className="gasto__principal">{formatearImporte(porHa, "USD")} por ha</p>}
      <p className={porHa ? "gasto__secundario" : "gasto__principal"}>Total: {formatearImporte(total, "USD")}</p>
    </>
  );
}

/** En qué se fue: lo que cuesta por ha cada tipo de labor, con su barra contra el que más cuesta. */
export function GastoPorTipo({ lista }: { lista: GastoPorLabor[] }) {
  if (lista.length === 0) return null;
  const valor = (t: GastoPorLabor) => Number(t.total_ha_usd ?? t.total_usd);
  const mayor = Math.max(...lista.map(valor));
  return (
    <>
      <h3 className="historial__fecha" style={{ marginTop: "1rem" }}>Por tipo de labor</h3>
      <ul className="filas" aria-label="Gasto por tipo de labor">
        {lista.map((t) => {
          const falta = sinCostoTodavia(t.total_usd, t.incompletas);
          const labores = t.labores === 1 ? "1 labor" : `${t.labores} labores`;
          return (
            <li key={t.tipo_labor}>
              <BarraDato titulo={t.nombre} valor={valor(t)} mayor={mayor}
                dato={falta ? "Sin costo todavía" : t.total_ha_usd ? `${formatearImporte(t.total_ha_usd, "USD")} por ha` : formatearImporte(t.total_usd, "USD")}
                nota={falta ? labores : <>{t.total_ha_usd && <>{formatearImporte(t.total_usd, "USD")} · </>}{labores}{t.incompletas > 0 && " · costo incompleto"}</>} />
            </li>
          );
        })}
      </ul>
    </>
  );
}

/** Aviso de cuántas labores tienen el costo incompleto: el total puede ser mayor. */
export function AvisoIncompletas({ cantidad }: { cantidad: number }) {
  if (cantidad === 0) return null;
  return (
    <p>
      <span className="etiqueta etiqueta--atencion">{cantidad === 1 ? "1 labor con costo incompleto" : `${cantidad} labores con costo incompleto`}</span>{" "}
      <span className="suave">El total puede ser mayor.</span>
    </p>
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
                      {donde && <Link className="pendiente__enlace" to={donde.a} state={origen()}>{donde.texto}<Icono nombre="seguir" tamano={20} /></Link>}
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
