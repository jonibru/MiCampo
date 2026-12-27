import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { useCampos } from "../api/campos";
import { ErrorApi } from "../api/cliente";
import { useGastoPeriodo } from "../api/gastos";
import type { GastoPeriodo as Periodo } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { AvisoIncompletas, CostoGrande, GastoPorTipo, PendientesDeCosto, sinCostoTodavia } from "../ui/gasto";
import { IvaAparte } from "../ui/iva";
import { useVolver } from "../ui/volver";
import { fechaCorta, hoy } from "../util/fechas";
import { formatearImporte, formatearSinCeros, sumarTextos } from "../util/numeros";

// Gasto de un período (RN-15, RN-18, HU-07, HU-08): lo gastado entre dos fechas, de todo el establecimiento o de un
// lote. Con un lote, el desmonte va aparte y no suma; sin lote suma, igual que lo usado de
// silobolsas, repuestos y otros (RF-19). El gasoil no suma nunca (21/12/2026). Solo con costos (RB-18).

export function GastoPeriodo() {
  const yo = useYo();
  const volver = useVolver({ a: "/gastos", texto: "Gastos" });
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const hoyAr = hoy();
  const [desde, setDesde] = useState(`${hoyAr.slice(0, 8)}01`);
  const [hasta, setHasta] = useState("");
  const [loteId, setLoteId] = useState("");
  const campos = useCampos(false);
  const consulta = useGastoPeriodo({ desde, hasta, loteId: loteId || undefined }, verCostos);
  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => ({ id: l.id, texto: `${c.nombre} · ${l.nombre}` })));
  const error = consulta.error instanceof ErrorApi ? consulta.error : null;
  const errorEn = (campo: string) => error?.campo === campo ? error.message : null;
  // Un error sin campo propio en el formulario se muestra arriba, nunca se pierde.
  const errorGeneral = falloSinDatos(consulta) && !["desde", "hasta", "lote_id"].includes(error?.campo ?? "") ? consulta.error.message : null;

  return (
    <>
      <Encabezado titulo="Gasto por período" detalle="Lo gastado entre dos fechas" volver={volver} />
      {yo.isPending ? <Cargando /> : !verCostos ? (
        <Aviso tipo="atencion">No tenés permiso para ver costos. Pedile al dueño que te los habilite.</Aviso>
      ) : (
        <>
          <form className="hoja" aria-label="Período" onSubmit={(e) => e.preventDefault()} noValidate>
            <div className="campo">
              <label htmlFor="gasto-desde">Desde</label>
              <input id="gasto-desde" type="date" value={desde} max={hoyAr} onChange={(e) => setDesde(e.target.value)}
                aria-invalid={!!errorEn("desde")} aria-describedby={errorEn("desde") ? "gasto-desde-error" : undefined} />
              {errorEn("desde") && <span id="gasto-desde-error" className="campo__error" role="alert">{errorEn("desde")}</span>}
            </div>
            <div className="campo">
              <label htmlFor="gasto-hasta">Hasta (vacío: hoy)</label>
              <input id="gasto-hasta" type="date" value={hasta} max={hoyAr} onChange={(e) => setHasta(e.target.value)}
                aria-invalid={!!errorEn("hasta")} aria-describedby={errorEn("hasta") ? "gasto-hasta-error" : undefined} />
              {errorEn("hasta") && <span id="gasto-hasta-error" className="campo__error" role="alert">{errorEn("hasta")}</span>}
            </div>
            <div className="campo" style={{ marginBottom: 0 }}>
              <label htmlFor="gasto-lote">Lote</label>
              <select id="gasto-lote" value={loteId} onChange={(e) => setLoteId(e.target.value)} aria-invalid={!!errorEn("lote_id")}>
                <option value="">Todo el establecimiento</option>
                {lotes.map((l) => <option key={l.id} value={l.id}>{l.texto}</option>)}
              </select>
              {errorEn("lote_id") && <span className="campo__error" role="alert">{errorEn("lote_id")}</span>}
            </div>
          </form>
          {errorGeneral && <Aviso tipo="error">{errorGeneral}</Aviso>}
          {desde === "" ? <p className="vacio">Elegí desde qué fecha.</p>
            : consulta.isPending ? <Cargando />
            : consulta.isSuccess ? <Resultado g={consulta.data} hoyAr={hoyAr} /> : null}
        </>
      )}
    </>
  );
}

/** "US$ 400", "US$ 400 (1 sin precio)" o, si ninguno tenía precio, "Sin precio todavía". */
function usado(g: Periodo): string {
  if (g.usos_sin_precio === g.usos) return "Sin precio todavía";
  return `${formatearImporte(g.usos_usd, "USD")}${g.usos_sin_precio > 0 ? ` (${g.usos_sin_precio} sin precio)` : ""}`;
}

function Resultado({ g, hoyAr }: { g: Periodo; hoyAr: string }) {
  const sinLote = g.lote === null;
  const vacio = Number(g.total_usd) === 0 && g.labores === 0 && g.desmontes.length === 0 && g.usos === 0;
  return (
    <section className="hoja" aria-label="Gasto del período">
      <p className="suave" style={{ marginTop: 0 }}>
        Del {fechaCorta(g.desde, hoyAr)} al {fechaCorta(g.hasta, hoyAr)} · {g.lote ? `${g.lote.campo} · ${g.lote.nombre}` : "todo el establecimiento"}
      </p>
      {vacio ? <p className="vacio" style={{ paddingBottom: 0 }}>No hay gastos en ese período.</p> : (
        <>
          <CostoGrande porHa={g.total_ha_usd} total={g.total_usd} incompletas={g.incompletas} />
          {!sinCostoTodavia(g.total_usd, g.incompletas) && <p className="suave" style={{ marginTop: 0 }}>Por hectárea, sobre {formatearSinCeros(g.ha)} ha limpias actuales.</p>}
          <AvisoIncompletas cantidad={g.incompletas} />
          {!sinCostoTodavia(g.total_usd, g.incompletas) && <dl className="datos">
            <dt>Servicios</dt><dd>{formatearImporte(g.servicios_usd, "USD")}</dd>
            <dt>Insumos</dt><dd>{formatearImporte(g.insumos_usd, "USD")}</dd>
            {sinLote && Number(g.desmontes_usd) > 0 && <><dt>Desmontes</dt><dd>{formatearImporte(g.desmontes_usd, "USD")}</dd></>}
            {g.usos > 0 && <><dt>Silobolsas, repuestos y otros</dt><dd>{usado(g)}</dd></>}
          </dl>}
          <IvaAparte iva={g.iva} />
          <GastoPorTipo lista={g.por_labor} />
          <PendientesDeCosto pendientes={g.pendientes} />
          {!sinLote && g.desmontes.length > 0 && (
            <p className="suave" style={{ marginBottom: 0 }}>
              Aparte, no suma al lote: {g.desmontes.length === 1 ? "1 desmonte" : `${g.desmontes.length} desmontes`} por{" "}
              {formatearImporte(sumarTextos(g.desmontes.map((d) => d.costo_usd)), "USD")}. Es un costo del establecimiento.
            </p>
          )}
        </>
      )}
    </section>
  );
}
