import { falloSinDatos } from "../../api/consultas";
import { useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorApi } from "../../api/cliente";
import { useAnularLabor, useLabores } from "../../api/labores";
import type { Equipo, Labor } from "../../api/tipos";
import { puedeVerCostos, useYo } from "../../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, useUnaVez } from "../../ui/comunes";
import { fechaLarga, momento } from "../../util/fechas";
import { formatearSinCeros } from "../../util/numeros";
import { useVolver } from "../../ui/volver";
import { ETIQUETA_UNIDAD } from "./Insumos";

// Detalle de una labor y su anulación (RF-13, RN-35; docs/prototipos/actividad.dc.html). Por ahora sale de la lista
// de los últimos 30 días: el detalle de una actividad más vieja llega con la API de Historial.

const EQUIPO: Record<Equipo, string> = { mosquito: "Mosquito", dron: "Dron", avion: "Avión" };

interface Anulacion {
  labor: Labor;
  motivo: string | null;
  cuando: string;
  /** Ya la había anulado otra persona u otro dispositivo: no se sabe quién ni por qué. */
  yaEstaba?: boolean;
}

export function DetalleLabor() {
  const { id } = useParams();
  const consulta = useLabores();
  // Una vez anulada, la labor ya no viene en la lista: se sigue mostrando lo que se vio, marcado como anulada.
  const [anulacion, setAnulacion] = useState<Anulacion | null>(null);
  const [pidiendo, setPidiendo] = useState(false);
  const volver = useVolver({ a: "/historial", texto: "Historial" });

  // Lo último que se vio de la labor: mientras se anula, la lista se vuelve a pedir y ya no la trae.
  const vista = useRef<Labor | null>(null);
  const enLista = consulta.data?.labores.find((l) => l.id === id);
  if (enLista) vista.current = enLista;
  const labor = anulacion?.labor ?? enLista ?? (pidiendo ? vista.current : null);
  if (!labor) {
    return (
      <>
        <Encabezado titulo="Labor" volver={volver} />
        {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : (
          <section className="hoja">
            <p style={{ marginTop: 0 }}>No encontramos esa labor entre las de los últimos 30 días.</p>
            <Link className="boton" to="/labores" state={{ de: volver }} style={{ display: "inline-flex", alignItems: "center" }}>Ver las labores</Link>
          </section>
        )}
      </>
    );
  }

  return (
    <>
      <Encabezado titulo={labor.tipo.nombre} detalle={fechaLarga(labor.fecha)} volver={volver} />
      {anulacion && <AnuladaAviso anulacion={anulacion} />}
      <Datos labor={labor} />
      {labor.puede_anular && !anulacion && (
        <button type="button" className="boton boton--peligro" style={{ width: "100%", background: "var(--blanco)" }} onClick={() => setPidiendo(true)}>
          Anular labor
        </button>
      )}
      {pidiendo && (
        <DialogoAnular labor={labor} alCerrar={() => setPidiendo(false)}
          alAnular={(motivo, yaEstaba) => { setPidiendo(false); setAnulacion({ labor, motivo, cuando: new Date().toISOString(), yaEstaba }); }} />
      )}
    </>
  );
}

function AnuladaAviso({ anulacion }: { anulacion: Anulacion }) {
  const yo = useYo();
  if (anulacion.yaEstaba) return <Aviso tipo="atencion">Esta labor ya estaba anulada.</Aviso>;
  return (
    <Aviso tipo="atencion">
      Anulada. El stock y el costo se revirtieron.
      {/* Quién anuló y por qué: lo ve el dueño (RF-38). */}
      {yo.data?.rol === "dueno" && (
        <dl className="datos" style={{ marginTop: "0.5rem" }}>
          <dt>Anuló</dt><dd>{yo.data.usuario.nombre}, {momento(anulacion.cuando).toLowerCase()}</dd>
          <dt>Motivo</dt><dd>{anulacion.motivo ?? "Sin motivo"}</dd>
        </dl>
      )}
    </Aviso>
  );
}

function Datos({ labor: l }: { labor: Labor }) {
  const yo = useYo();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const costos = verCostos ? l.costos : undefined;
  const t = l.temporales;
  const real = verCostos ? l.costo_real : null;
  const tcPesos = real?.moneda === "ARS" ? real.tipo_cambio : verCostos && t?.moneda === "ARS" ? t.tipo_cambio : null;
  return (
    <>
      <section className="hoja" aria-label="Datos de la labor">
        <dl className="datos">
          <dt>Lote</dt><dd>{l.lote.campo} · {l.lote.nombre}</dd>
          <dt>Hectáreas</dt><dd>{formatearSinCeros(l.ha)} ha{l.distancia_surcos_cm && `, a ${formatearSinCeros(l.distancia_surcos_cm)} cm`}</dd>
          {l.tipo.equipo && <><dt>Equipo</dt><dd>{EQUIPO[l.tipo.equipo]}</dd></>}
          {l.descripcion && <><dt>Qué se hizo</dt><dd>{l.descripcion}</dd></>}
          {l.personal_propio && <><dt>Hecha por</dt><dd>Personal propio</dd></>}
          {t && <><dt>Temporales</dt><dd>{t.personas} {t.personas === 1 ? "persona" : "personas"}, {formatearSinCeros(t.dias)} {Number(t.dias) === 1 ? "día" : "días"}</dd></>}
          {t && verCostos && t.pago_dia && <><dt>Pago por día</dt><dd>$ {formatearSinCeros(t.pago_dia)}</dd></>}
        </dl>
      </section>

      {l.insumos.length > 0 && (
        <section className="hoja" aria-label="Insumos">
          <h2>Insumos</h2>
          <dl className="datos">
            {l.insumos.map((i) => {
              const u = ETIQUETA_UNIDAD[i.producto.unidad];
              return (
                <div key={`${i.producto.id}-${i.cantidad_producto}`} style={{ display: "contents" }}>
                  <dt>{i.producto.nombre}</dt>
                  <dd>{i.dosis_ha && `${formatearSinCeros(i.dosis_ha)} ${u}/ha, `}{formatearSinCeros(i.cantidad_producto)} {u}</dd>
                </div>
              );
            })}
          </dl>
        </section>
      )}

      {costos && (
        <section className="hoja" aria-label="Costo">
          {costos.costo_incompleto && <p style={{ marginTop: 0 }}><span className="etiqueta etiqueta--atencion">Costo incompleto</span></p>}
          {!(costos.costo_incompleto && Number(costos.costo_total_usd) === 0) && (
            <dl className="datos">
              <dt>Costo por hectárea</dt><dd className="total">US$ {formatearSinCeros(costos.costo_total_ha_usd)}</dd>
              <dt>Total</dt><dd>US$ {formatearSinCeros(costos.costo_total_usd)}</dd>
              {/* Cargado en pesos: se ve también el original y el dólar usado (RN-01). En dólares, solo dólares. */}
              {real?.moneda === "ARS" && (
                <><dt>Dicho en pesos</dt><dd>$ {formatearSinCeros(real.importe)} {real.por === "ha" ? "por ha" : "en total"}</dd></>
              )}
              {tcPesos && <><dt>Dólar usado</dt><dd>$ {formatearSinCeros(tcPesos)}</dd></>}
            </dl>
          )}
        </section>
      )}

      <section className="hoja" aria-label="Quién la cargó">
        <dl className="datos">
          <dt>Cargó</dt><dd>{l.creado_por.nombre ?? "Otra persona"}</dd>
          <dt>Cuándo</dt><dd>{momento(l.creado_en)}</dd>
          <dt>Desde</dt><dd>{l.origen === "bot" ? "WhatsApp" : "El panel"}</dd>
        </dl>
      </section>
    </>
  );
}

function DialogoAnular({ labor, alCerrar, alAnular }: { labor: Labor; alCerrar: () => void; alAnular: (motivo: string | null, yaEstaba?: boolean) => void }) {
  const [motivo, setMotivo] = useState("");
  const anular = useAnularLabor();
  const unaVez = useUnaVez();

  const confirmar = () =>
    unaVez(async () => {
      // Un motivo en blanco va nulo, nunca vacío.
      const m = motivo.trim() || null;
      try {
        await anular.mutateAsync({ id: labor.id, motivo: m });
        alAnular(m);
      } catch (err) {
        // 404: ya estaba anulada (desde otro dispositivo, o se perdió la respuesta y se reintentó).
        if (err instanceof ErrorApi && err.estado === 404) alAnular(m, true);
        /* otro error se muestra abajo */
      }
    });

  return (
    <Dialogo titulo="¿Anular esta labor?" alCerrar={alCerrar} bloqueado={anular.isPending}>
      <p className="suave">No se borra. Se devuelve el stock y se revierte el costo. Para corregirla, volvé a cargarla.</p>
      {anular.isError && <Aviso tipo="error">{anular.error.message}</Aviso>}
      <div className="campo">
        <label htmlFor="motivo-anular-labor">Motivo (opcional)</label>
        <input id="motivo-anular-labor" value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Por ejemplo: me equivoqué de lote" />
      </div>
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar} disabled={anular.isPending}>Volver</button>
        <button type="button" className="boton boton--principal boton--peligro" onClick={() => void confirmar()} disabled={anular.isPending}>
          {anular.isPending ? "Anulando…" : "Anular"}
        </button>
      </div>
    </Dialogo>
  );
}
