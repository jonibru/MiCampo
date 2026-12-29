import { Link } from "react-router-dom";
import type { GastoPorLabor, Labor, PendienteGasto } from "../api/tipos";
import { fechaCorta, hoy } from "../util/fechas";
import { enTotal, formatearSinCeros, porHa } from "../util/numeros";
import { BarraDato } from "./BarraDato";
import { Fila } from "./Fila";
import { Icono } from "./iconos";
import { primeraMayuscula } from "./ordenes";
import { Plegable } from "./Plegable";
import { useOrigen } from "./volver";

// Partes que comparten todas las pantallas de gasto (RN-10, RN-15, RN-18, RF-39): el costo por ha en grande con el
// total debajo, el gasto por tipo de labor y lo que falta cargar. Solo se muestran a quien ve costos (RB-18).

/** Hay labores pero a todas les falta el valor: "US$ 0" parecería un costo real (RN-10, pedido del 23/12/2026). */
export function sinCostoTodavia(total: string, incompletas: number): boolean {
  return incompletas > 0 && Number(total) === 0;
}

/** El importe de un renglón, con su valor por ha debajo; si todavía no se puede saber, lo dice en vez de mostrar 0. */
export function ImporteGasto({ total, ha, incompletas = 0 }: { total: string; ha?: string | null; incompletas?: number }) {
  if (sinCostoTodavia(total, incompletas)) return <span className="falta">Sin costo todavía</span>;
  // Un cero real no se reparte: "US$ 0,00 por ha" no dice nada.
  return <>{enTotal(total)}{ha && Number(total) !== 0 && <small>{porHa(ha)}</small>}</>;
}

/** Lo que más se mira es cuánto cuesta cada hectárea: va primero y en grande; el total, abajo y más chico. */
export function CostoGrande({ ha, total, incompletas }: { ha: string | null; total: string; incompletas: number }) {
  if (sinCostoTodavia(total, incompletas)) return <p className="gasto__principal">Sin costo todavía</p>;
  return (
    <>
      {ha && <p className="gasto__principal">{porHa(ha)}</p>}
      <p className={ha ? "gasto__secundario" : "gasto__principal"}>{enTotal(total)} en total</p>
    </>
  );
}

/**
 * En qué se fue: lo que cuesta por ha cada tipo de labor, con su barra contra el que más cuesta. Con `labores` (en un lote), cada tipo se
 * abre y muestra las suyas, una por una (pedido del 29/12/2026).
 */
export function GastoPorTipo({ lista, labores }: { lista: GastoPorLabor[]; labores?: Labor[] }) {
  if (lista.length === 0) return null;
  const valor = (t: GastoPorLabor) => Number(t.total_ha_usd ?? t.total_usd);
  const mayor = Math.max(...lista.map(valor));
  return (
    <>
      <h3 className="historial__fecha" style={{ marginTop: "1rem" }}>Por tipo de labor</h3>
      <ul className="filas" aria-label="Gasto por tipo de labor">
        {lista.map((t) => {
          const falta = sinCostoTodavia(t.total_usd, t.incompletas);
          const cuantas = t.labores === 1 ? "1 labor" : `${t.labores} labores`;
          const barra = (
            <BarraDato titulo={t.nombre} valor={valor(t)} mayor={mayor}
              dato={falta ? "Sin costo todavía" : t.total_ha_usd ? porHa(t.total_ha_usd) : enTotal(t.total_usd)}
              nota={falta ? cuantas : <>{cuantas}{t.total_ha_usd && <> · {enTotal(t.total_usd)} en total</>}{t.incompletas > 0 && " · costo incompleto"}</>} />
          );
          const suyas = (labores ?? []).filter((l) => l.tipo.codigo === t.tipo_labor).sort((a, b) => a.fecha.localeCompare(b.fecha) || a.creado_en.localeCompare(b.creado_en));
          return <li key={t.tipo_labor}>{suyas.length === 0 ? barra : <Plegable cabeza={barra}><LaboresDelTipo tipo={t} labores={suyas} /></Plegable>}</li>;
        })}
      </ul>
    </>
  );
}

/** Las labores de un tipo: cuándo fue cada una, en cuántas ha y cuánto costó. Cada una lleva a su detalle. */
function LaboresDelTipo({ tipo: t, labores }: { tipo: GastoPorLabor; labores: Labor[] }) {
  const hoyAr = hoy();
  const partido = labores.length > 1 || labores[0].costos?.costo_total_ha_usd !== t.total_ha_usd;
  const lejos = t.labores - labores.length;
  return (
    <>
      <ul className="filas" aria-label={`Labores de ${t.nombre.toLowerCase()}`}>
        {labores.map((l) => {
          const c = l.costos;
          const falta = !c || sinCostoTodavia(c.costo_total_usd, Number(c.costo_incompleto));
          return (
            <Fila key={l.id} a={`/labores/${encodeURIComponent(l.id)}`} titulo={primeraMayuscula(fechaCorta(l.fecha, hoyAr))}
              detalle={`${l.tipo.nombre === t.nombre ? "" : `${l.tipo.nombre} · `}${formatearSinCeros(l.ha)} ha${!falta && c.costo_incompleto ? " · costo incompleto" : ""}`}
              dato={falta ? <span className="falta">Sin costo todavía</span> : <>{porHa(c.costo_total_ha_usd)}<small>{enTotal(c.costo_total_usd)} en total</small></>} />
          );
        })}
      </ul>
      {/* El de arriba se reparte en todo el lote: si una labor se hizo en una parte, los "por ha" no suman lo mismo. */}
      {partido && <p className="suave gasto__aclara">Acá, por ha trabajada. Arriba, todo junto repartido en las ha del lote.</p>}
      {lejos > 0 && <p className="suave gasto__aclara">{lejos === 1 ? "Falta 1, de hace más de un año: está" : `Faltan ${lejos}, de hace más de un año: están`} en el Historial.</p>}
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
