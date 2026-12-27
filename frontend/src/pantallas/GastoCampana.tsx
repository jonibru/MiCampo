import { falloSinDatos } from "../api/consultas";
import { useParams } from "react-router-dom";
import { useGastoCampana } from "../api/gastos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { AvisoIncompletas, CostoGrande, GastoPorTipo, PendientesDeCosto, sinCostoTodavia } from "../ui/gasto";
import { IvaAparte } from "../ui/iva";
import { surcoDeCultivo } from "../ui/surco";
import { useOrigen, useVolver } from "../ui/volver";
import { formatearSinCeros } from "../util/numeros";
import { Fila, detalleIncompleto } from "./Gastos";

// Gasto de una campaña (RF-39): todos los ciclos de un grano en un año agrícola, por lote y por tipo de labor. No hay
// campaña sin grano: no se suman granos distintos (decisión del 15/12/2026). Solo para quien ve costos (RB-18).

export function GastoCampana() {
  const { cultivoId = "", campana = "" } = useParams();
  const yo = useYo();
  const volver = useVolver({ a: "/gastos", texto: "Gastos" });
  const origen = useOrigen();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const anio = /^\d{4}$/.test(campana) ? Number(campana) : null;
  const consulta = useGastoCampana(cultivoId, anio, verCostos);
  const g = consulta.data;

  if (yo.isPending) return <><Encabezado titulo="Campaña" volver={volver} /><Cargando /></>;
  if (!verCostos) {
    return <><Encabezado titulo="Campaña" volver={volver} /><Aviso tipo="atencion">No tenés permiso para ver costos. Pedile al dueño que te los habilite.</Aviso></>;
  }
  return (
    <>
      <Encabezado titulo={g?.nombre ?? "Campaña"} detalle="Todos los lotes de este grano" volver={volver} />
      {anio === null ? <Aviso tipo="error">La campaña es el año en que empieza, por ejemplo 2026 para la 2026/27.</Aviso>
        : consulta.isPending ? <Cargando />
        : falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : (
          <section className="hoja" aria-label={`Gasto ${consulta.data.nombre}`}>
            {(g?.ciclos ?? []).length === 0 ? (
              <p className="vacio" style={{ paddingBottom: 0 }}>No hay ciclos de {consulta.data.cultivo.nombre} en la campaña {consulta.data.campana}/{String(consulta.data.campana + 1).slice(2)}.</p>
            ) : (
              <>
                <CostoGrande porHa={consulta.data.total_ha_usd} total={consulta.data.total_usd} incompletas={consulta.data.incompletas} />
                {!sinCostoTodavia(consulta.data.total_usd, consulta.data.incompletas) && <p className="suave" style={{ marginTop: 0 }}>Por hectárea, sobre {formatearSinCeros(consulta.data.ha_limpias)} ha.</p>}
                <AvisoIncompletas cantidad={consulta.data.incompletas} />
                <IvaAparte iva={consulta.data.iva} />
                <h3 className="historial__fecha">Por lote</h3>
                <ul className="lista" aria-label="Gasto por lote">
                  {(g?.ciclos ?? []).map((c) => (
                    <Fila key={c.id} a={`/lotes/${encodeURIComponent(c.lote?.id ?? "")}`} estado={origen()} surco={surcoDeCultivo(consulta.data.cultivo.nombre)}
                      titulo={`${c.lote?.campo ?? ""} · ${c.lote?.nombre ?? ""}`} detalle={`${formatearSinCeros(c.ha_limpias)} ha${detalleIncompleto(c)}`}
                      usd={c.total_usd} porHa={c.total_ha_usd} incompletas={c.incompletas} />
                  ))}
                </ul>
                <GastoPorTipo lista={consulta.data.por_labor} />
                <PendientesDeCosto pendientes={(g?.ciclos ?? []).flatMap((c) => c.pendientes)} />
              </>
            )}
          </section>
        )}
    </>
  );
}
