import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useGastoEstablecimiento } from "../api/gastos";
import type { GastoCiclo, GastoEstablecimiento } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { Fila } from "../ui/Fila";
import { Plegable } from "../ui/Plegable";
import { AvisoIncompletas, CostoGrande, ImporteGasto, PendientesDeCosto, sinCostoTodavia } from "../ui/gasto";
import { IvaAparte } from "../ui/iva";
import { surcoDeCultivo } from "../ui/surco";
import { useVolver } from "../ui/volver";
import { campanaDeFecha, hoy, nombreCampana } from "../util/fechas";
import { enTotal, formatearSinCeros, sumarTextos } from "../util/numeros";

// Gasto del establecimiento (RN-15, RN-18, RF-39, HU-07, HU-08): todo lo gastado en un año agrícola (1/5 al 30/4).
// Lo usado de silobolsas, repuestos y otros también es del establecimiento, nunca de un lote (RN-15, RF-19; 27/12/2026).
// El gasoil no suma: el precio de cada labor ya lo incluye (decisión del 21/12/2026). Solo para quien ve costos (RB-18).

export function Gastos() {
  const yo = useYo();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const actual = campanaDeFecha(hoy());
  const [campana, setCampana] = useState<number | null>(null);
  const consulta = useGastoEstablecimiento(campana, verCostos);
  const mostrada = consulta.data?.campana ?? campana ?? actual;

  return (
    <>
      <Encabezado titulo="Gastos" detalle="Todo lo gastado en el año agrícola" volver={volver} />
      {yo.isPending ? <Cargando /> : !verCostos ? (
        <Aviso tipo="atencion">No tenés permiso para ver costos. Pedile al dueño que te los habilite.</Aviso>
      ) : (
        <>
          <nav className="campana" aria-label="Año agrícola">
            <button type="button" className="boton boton--chico" aria-label="Campaña anterior" onClick={() => setCampana(mostrada - 1)}>‹</button>
            <strong aria-live="polite">{nombreCampana(mostrada)}</strong>
            <button type="button" className="boton boton--chico" aria-label="Campaña siguiente" disabled={mostrada >= actual} onClick={() => setCampana(mostrada + 1)}>›</button>
          </nav>
          {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? (
            <AvisoReintentar consulta={consulta} />
          ) : <Resumen g={consulta.data} />}
          <Link className="boton boton--ancho" to="/gastos/periodo" state={{ de: { a: "/gastos", texto: "Gastos" } }}>Gasto por período</Link>
        </>
      )}
    </>
  );
}

function Resumen({ g }: { g: GastoEstablecimiento }) {
  const vacio = Number(g.total_usd) === 0 && g.campanas.length === 0 && g.en_preparacion.length === 0 && g.usos === 0;
  // El costo por ha es solo de los cultivos (24/12/2026): lo que no tiene sus ha en la cuenta va aparte y suma en el total.
  const cultivos = sumarTextos(g.campanas.map((c) => c.total_usd));
  const incompletas = g.campanas.reduce((n, c) => n + c.incompletas, 0);
  const aparte = g.en_preparacion.length > 0 || Number(g.desmontes_usd) > 0 || g.usos > 0;
  // La campaña en curso termina en el futuro: ahí el Historial va desde su inicio hasta hoy.
  const usos = `/historial?tipo=uso&desde=${g.desde}${g.hasta < hoy() ? `&hasta=${g.hasta}` : ""}`;
  const algunoSinPrecio = g.usos_sin_precio > 0 && Number(g.usos_usd) > 0;
  return (
    <section className="hoja" aria-label={`Gasto ${g.nombre}`}>
      {vacio ? (
        <p className="vacio" style={{ paddingBottom: 0 }}>No hay gastos cargados en la campaña {g.nombre}.</p>
      ) : (
        <>
          {g.campanas.length > 0 && (
            <>
              <CostoGrande ha={g.total_ha_usd} total={cultivos} incompletas={incompletas} />
              {!sinCostoTodavia(cultivos, incompletas) && <p className="suave" style={{ marginTop: 0 }}>Solo los cultivos, sobre {formatearSinCeros(g.ha)} ha.</p>}
            </>
          )}
          <AvisoIncompletas cantidad={g.incompletas} />
          {g.campanas.length > 0 && <ul className="filas" aria-label="Los cultivos">
            {g.campanas.map((c) => (
              <Fila key={c.cultivo.id} a={`/gastos/campana/${encodeURIComponent(c.cultivo.id)}/${c.campana}`}
                surco={surcoDeCultivo(c.cultivo.nombre)} titulo={c.nombre}
                detalle={`${formatearSinCeros(c.ha_limpias)} ha${detalleIncompleto(c)}`} dato={<ImporteGasto total={c.total_usd} ha={c.total_ha_usd} incompletas={c.incompletas} />} />
            ))}
          </ul>}
          {aparte && <>
          <h2 className="historial__fecha" style={{ marginTop: "1rem" }}>Aparte</h2>
          <ul className="filas" aria-label="Gastos aparte">
            {g.en_preparacion.length > 0 && <EnPreparacion ciclos={g.en_preparacion} />}
            {Number(g.desmontes_usd) > 0 && (
              <Fila a="/historial" titulo="Desmonte" detalle={`${formatearSinCeros(g.desmontes_ha)} ha`} dato={<ImporteGasto total={g.desmontes_usd} />} />
            )}
            {g.usos > 0 && (
              <Fila a={usos} titulo="Silobolsas, repuestos y otros"
                detalle={`${g.usos === 1 ? "1 uso" : `${g.usos} usos`}${algunoSinPrecio ? ` · ${g.usos_sin_precio} sin precio` : ""}`}
                dato={<ImporteGasto total={g.usos_usd} incompletas={g.usos_sin_precio} />} />
            )}
          </ul>
          {Number(g.total_usd) > Number(cultivos) && <dl className="datos" style={{ marginTop: "0.75rem" }}><dt>Total del establecimiento</dt><dd className="total">{enTotal(g.total_usd)}</dd></dl>}
          </>}
          <IvaAparte iva={g.iva} />
          <PendientesDeCosto pendientes={g.pendientes} />
        </>
      )}
    </section>
  );
}

/** " · costo incompleto" si suma solo una parte; sin ningún costo, ya lo dice el importe. */
export function detalleIncompleto(c: { total_usd: string; incompletas: number }): string {
  return c.incompletas > 0 && !sinCostoTodavia(c.total_usd, c.incompletas) ? " · costo incompleto" : "";
}

/** Lo gastado en los lotes sin cultivo: un renglón con el total, que se abre y los muestra de mayor a menor (pedido del 29/12/2026). */
function EnPreparacion({ ciclos }: { ciclos: GastoCiclo[] }) {
  const total = sumarTextos(ciclos.map((c) => c.total_usd));
  const incompletas = ciclos.reduce((n, c) => n + c.incompletas, 0);
  const orden = [...ciclos].sort((a, b) => Number(b.total_usd) - Number(a.total_usd));
  return (
    <li>
      <Plegable clase="fila" cabeza={<>
        <span className="punto surco--preparacion" aria-hidden="true" />
        <span className="fila__textos"><b>En preparación</b><small>{ciclos.length === 1 ? "1 lote" : `${ciclos.length} lotes`}{detalleIncompleto({ total_usd: total, incompletas })}</small></span>
        <span className="fila__dato numero"><ImporteGasto total={total} incompletas={incompletas} /></span>
      </>}>
        <ul className="filas" aria-label="Lotes en preparación">
          {orden.map((c) => (
            <Fila key={c.id} a={`/lotes/${encodeURIComponent(c.lote?.id ?? "")}`} titulo={c.lote?.nombre ?? ""} detalle={`${c.lote?.campo ?? ""}${detalleIncompleto(c)}`}
              dato={<ImporteGasto total={c.total_usd} ha={c.total_ha_usd} incompletas={c.incompletas} />} />
          ))}
        </ul>
      </Plegable>
    </li>
  );
}
