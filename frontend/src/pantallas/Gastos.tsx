import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useGastoEstablecimiento } from "../api/gastos";
import type { GastoCiclo, GastoEstablecimiento } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { AvisoIncompletas, CostoGrande, ImporteGasto, PendientesDeCosto, sinCostoTodavia } from "../ui/gasto";
import { Icono } from "../ui/iconos";
import { IvaAparte } from "../ui/iva";
import { surcoDeCultivo, type Surco } from "../ui/surco";
import { useOrigen, useVolver } from "../ui/volver";
import { campanaDeFecha, hoy, nombreCampana } from "../util/fechas";
import { formatearImporte, formatearSinCeros, sumarTextos } from "../util/numeros";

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
            <Aviso tipo="error">
              {consulta.error.message}{" "}
              <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
            </Aviso>
          ) : <Resumen g={consulta.data} />}
          <Link className="boton boton--ancho" to="/gastos/periodo" state={{ de: { a: "/gastos", texto: "Gastos" } }}>Gasto por período</Link>
        </>
      )}
    </>
  );
}

function Resumen({ g }: { g: GastoEstablecimiento }) {
  const origen = useOrigen();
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
              <CostoGrande porHa={g.total_ha_usd} total={cultivos} incompletas={incompletas} />
              {!sinCostoTodavia(cultivos, incompletas) && <p className="suave" style={{ marginTop: 0 }}>Solo los cultivos, sobre {formatearSinCeros(g.ha)} ha.</p>}
            </>
          )}
          <AvisoIncompletas cantidad={g.incompletas} />
          {g.campanas.length > 0 && <ul className="lista" aria-label="Los cultivos">
            {g.campanas.map((c) => (
              <Fila key={c.cultivo.id} a={`/gastos/campana/${encodeURIComponent(c.cultivo.id)}/${c.campana}`} estado={origen()}
                surco={surcoDeCultivo(c.cultivo.nombre)} titulo={c.nombre}
                detalle={`${formatearSinCeros(c.ha_limpias)} ha${detalleIncompleto(c)}`} usd={c.total_usd} porHa={c.total_ha_usd} incompletas={c.incompletas} />
            ))}
          </ul>}
          {aparte && <>
          <h2 className="historial__fecha" style={{ marginTop: "1rem" }}>Aparte</h2>
          <ul className="lista" aria-label="Gastos aparte">
            {g.en_preparacion.map((c: GastoCiclo) => (
              <Fila key={c.id} a={`/lotes/${encodeURIComponent(c.lote?.id ?? "")}`} estado={origen()} surco="preparacion"
                titulo={`En preparación · ${c.lote?.nombre ?? ""}`} detalle={c.lote?.campo ?? ""} usd={c.total_usd} porHa={c.total_ha_usd} incompletas={c.incompletas} />
            ))}
            {Number(g.desmontes_usd) > 0 && (
              <Fila a="/historial" estado={origen()} titulo="Desmonte" detalle={`${formatearSinCeros(g.desmontes_ha)} ha`} usd={g.desmontes_usd} />
            )}
            {g.usos > 0 && (
              <Fila a={usos} estado={origen()} titulo="Silobolsas, repuestos y otros"
                detalle={`${g.usos === 1 ? "1 uso" : `${g.usos} usos`}${algunoSinPrecio ? ` · ${g.usos_sin_precio} sin precio` : ""}`}
                usd={g.usos_usd} incompletas={g.usos_sin_precio} />
            )}
          </ul>
          {Number(g.total_usd) > Number(cultivos) && <dl className="datos" style={{ marginTop: "0.75rem" }}><dt>Total del establecimiento</dt><dd className="total">{formatearImporte(g.total_usd, "USD")}</dd></dl>}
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

/** Un renglón del gasto: el color de su cultivo, qué es, cuánto fue y a dónde lleva. */
export function Fila({ a, estado, surco, titulo, detalle, usd, porHa, incompletas }: {
  a: string; estado: unknown; surco?: Surco; titulo: string; detalle: string; usd: string; porHa?: string | null; incompletas?: number;
}) {
  return (
    <li>
      <Link className="gasto__fila" to={a} state={estado}>
        {surco && <span className={`punto surco--${surco}`} aria-hidden="true" />}
        <span className="gasto__textos">
          <span className="lista__principal">{titulo}</span>
          <span className="lista__secundario">{detalle}</span>
        </span>
        <ImporteGasto total={usd} porHa={porHa} incompletas={incompletas} />
        <span className="flecha"><Icono nombre="seguir" tamano={22} /></span>
      </Link>
    </li>
  );
}
