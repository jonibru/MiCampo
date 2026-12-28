import { falloSinDatos } from "../../api/consultas";
import { Fragment, useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ErrorApi } from "../../api/cliente";
import { useLabor } from "../../api/historial";
import { useAnularLabor } from "../../api/labores";
import type { AnulacionCarga, EdicionLabor, Equipo, Labor } from "../../api/tipos";
import { puedeVerCostos, useYo } from "../../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, useUnaVez } from "../../ui/comunes";
import { IvaAparte } from "../../ui/iva";
import { fechaLarga, momento } from "../../util/fechas";
import { formatearImporte, formatearSinCeros } from "../../util/numeros";
import { useVolver } from "../../ui/volver";
import { ETIQUETA_UNIDAD } from "./Insumos";

// Detalle de una labor, con Editar (28/12/2026), y su anulación (RF-13, RN-35), de cualquier
// fecha. El dueño abre también una anulada, con quién, cuándo y por qué (RF-38).

const EQUIPO: Record<Equipo, string> = { mosquito: "Mosquito", dron: "Dron", avion: "Avión" };

interface Anulacion {
  labor: Labor;
  motivo: string | null;
  cuando: string;
  /** Ya la había anulado otra persona u otro dispositivo: no se sabe quién ni por qué. */
  yaEstaba?: boolean;
}

export function DetalleLabor() {
  const { id = "" } = useParams();
  const consulta = useLabor(id);
  // Al encargado el backend ya no le da una labor anulada: se sigue mostrando lo que se vio, marcado como anulada.
  const [anulacion, setAnulacion] = useState<Anulacion | null>(null);
  const [pidiendo, setPidiendo] = useState(false);
  const volver = useVolver({ a: "/historial", texto: "Historial" });
  // Recién editada: los avisos que dejó guardar los cambios.
  const editada = (useLocation().state as { editada?: string[] } | null)?.editada;

  // Lo último que se vio de la labor: mientras se anula, se vuelve a pedir y puede no venir.
  const vista = useRef<Labor | null>(null);
  const noExiste = consulta.error instanceof ErrorApi && consulta.error.estado === 404;
  const traida = noExiste ? null : consulta.data?.labor ?? null;
  if (traida) vista.current = traida;
  const labor = anulacion?.labor ?? traida ?? (pidiendo ? vista.current : null);
  const registrada = consulta.data?.anulacion ?? null;
  if (!labor) {
    return (
      <>
        <Encabezado titulo="Labor" volver={volver} />
        {consulta.isPending ? <Cargando /> : !noExiste && falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : (
          <section className="hoja">
            <p style={{ marginTop: 0 }}>No encontramos esa labor. Puede estar anulada.</p>
            <Link className="boton" to="/historial?tipo=labor" state={{ de: volver }} style={{ display: "inline-flex", alignItems: "center" }}>Ver las labores</Link>
          </section>
        )}
      </>
    );
  }

  return (
    <>
      <Encabezado titulo={labor.tipo.nombre} detalle={fechaLarga(labor.fecha)} volver={volver} />
      {(anulacion || registrada) && <AnuladaAviso anulacion={anulacion} registrada={registrada} />}
      {editada && !anulacion && !registrada && <Aviso tipo="ok">Cambios guardados.</Aviso>}
      {editada && editada.length > 0 && !anulacion && !registrada && <Aviso tipo="atencion"><ul>{editada.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
      <Datos labor={labor} edicion={consulta.data?.edicion ?? null} />
      {labor.puede_anular && !anulacion && !registrada && (
        <div className="acciones">
          <Link className="boton boton--principal boton--ancho" to={`/labores/${encodeURIComponent(labor.id)}/editar`} replace state={{ de: volver }}>Editar labor</Link>
          <button type="button" className="boton boton--peligro boton--ancho" onClick={() => setPidiendo(true)}>
            Anular labor
          </button>
        </div>
      )}
      {pidiendo && (
        <DialogoAnular labor={labor} alCerrar={() => setPidiendo(false)}
          alAnular={(motivo, yaEstaba) => { setPidiendo(false); setAnulacion({ labor, motivo, cuando: new Date().toISOString(), yaEstaba }); }} />
      )}
    </>
  );
}

/** `anulacion` es la que se acaba de hacer desde acá; `registrada`, la que guardó el sistema (solo le llega al dueño). */
function AnuladaAviso({ anulacion, registrada }: { anulacion: Anulacion | null; registrada: AnulacionCarga | null }) {
  const yo = useYo();
  // Quién anuló y por qué: lo ve el dueño (RF-38).
  const datos = yo.data?.rol !== "dueno" ? null
    : registrada ? { quien: registrada.anulada_por.nombre ?? "Otra persona", cuando: registrada.anulada_en, motivo: registrada.motivo, origen: registrada.origen }
    : anulacion && !anulacion.yaEstaba ? { quien: yo.data.usuario.nombre, cuando: anulacion.cuando, motivo: anulacion.motivo, origen: "panel" } : null;
  return (
    <Aviso tipo="atencion">
      {anulacion?.yaEstaba ? "Esta labor ya estaba anulada." : "Anulada. El stock y el costo se revirtieron."}
      {datos && (
        <dl className="datos" style={{ marginTop: "0.5rem" }}>
          <dt>Anuló</dt><dd>{datos.quien}, {momento(datos.cuando).toLowerCase()}</dd>
          {(datos.origen === "bot" || datos.origen === "panel") && <><dt>Desde</dt><dd>{datos.origen === "bot" ? "WhatsApp" : "El panel"}</dd></>}
          <dt>Motivo</dt><dd>{datos.motivo ?? "Sin motivo"}</dd>
        </dl>
      )}
    </Aviso>
  );
}

/** Con qué se hizo. La carpida y "otra" no llevan máquina, y un dron o un avión sin marcar no se sabe de quién es. */
function hechaCon(l: Labor): string | null {
  if (l.contratado) return "Servicio contratado";
  if (l.personal_propio || l.temporales || l.tipo.codigo === "carpida" || l.tipo.codigo === "otra" || l.tipo.equipo === "dron" || l.tipo.equipo === "avion") return null;
  return "Máquina propia";
}

function Datos({ labor: l, edicion }: { labor: Labor; edicion: EdicionLabor | null }) {
  const yo = useYo();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const costos = verCostos ? l.costos : undefined;
  const t = l.temporales;
  const real = verCostos ? l.costo_real : null;
  const tcPesos = real?.moneda === "ARS" ? real.tipo_cambio : verCostos && t?.moneda === "ARS" ? t.tipo_cambio : null;
  // El precio con el que se costeó, que es el del día en que se cargó (RN-10), y no el de hoy.
  const porHa = costos?.precio_servicio_ha_usd ? `${formatearImporte(costos.precio_servicio_ha_usd, "USD")} por ha` : null;
  const servicio = costos?.costo_servicio_usd ? [porHa, formatearImporte(costos.costo_servicio_usd, "USD")] : costos && !l.personal_propio ? ["Sin valor cargado"] : null;
  return (
    <div className="tablero">
      <section className="hoja" aria-label="Datos de la labor">
        <dl className="datos">
          <dt>Lote</dt><dd>{l.lote.campo} · {l.lote.nombre}</dd>
          <dt>Hectáreas</dt><dd>{formatearSinCeros(l.ha)} ha{l.distancia_surcos_cm && `, a ${formatearSinCeros(l.distancia_surcos_cm)} cm`}</dd>
          {l.tipo.equipo && <><dt>Equipo</dt><dd>{EQUIPO[l.tipo.equipo]}</dd></>}
          {hechaCon(l) && <><dt>Hecha con</dt><dd>{hechaCon(l)}</dd></>}
          {l.notas && <><dt>Notas</dt><dd>{l.notas}</dd></>}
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
                <Fragment key={`${i.producto.id}-${i.cantidad_producto}`}>
                  <dt>{i.producto.nombre}</dt>
                  <dd>{i.dosis_ha && `${formatearSinCeros(i.dosis_ha)} ${ETIQUETA_UNIDAD[i.unidad_dosis]}/ha, `}{formatearSinCeros(i.cantidad_producto)} {u}
                    {verCostos && (
                      <span className="lista__secundario importes">
                        {i.precio_unitario_usd ? <span>a {formatearImporte(i.precio_unitario_usd, "USD")} por {u}</span> : <span>Sin precio cargado</span>}
                        {i.costo_usd && <span>{formatearImporte(i.costo_usd, "USD")}</span>}
                      </span>
                    )}
                  </dd>
                </Fragment>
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
              <dt>Costo por ha</dt><dd className="total">US$ {formatearSinCeros(costos.costo_total_ha_usd)}</dd>
              <dt className="datos__junto">Costo total</dt><dd className="datos__junto">US$ {formatearSinCeros(costos.costo_total_usd)}</dd>
              {servicio && <><dt>Servicio</dt><dd className="importes">{servicio.map((x) => x && <span key={x}>{x}</span>)}</dd></>}
              {l.insumos.length > 0 && Number(costos.costo_insumos_usd) > 0 && <><dt className={servicio ? "datos__junto" : undefined}>Insumos</dt><dd className={servicio ? "datos__junto" : undefined}>{formatearImporte(costos.costo_insumos_usd, "USD")}</dd></>}
              {/* Cargado en pesos: se ve también el original y el dólar usado (RN-01). En dólares, solo dólares. */}
              {real?.moneda === "ARS" && (
                <><dt>Dicho en pesos</dt><dd>$ {formatearSinCeros(real.importe)} {real.por === "ha" ? "por ha" : "en total"}</dd></>
              )}
              {tcPesos && <><dt>Dólar usado</dt><dd>$ {formatearSinCeros(tcPesos)}</dd></>}
            </dl>
          )}
          <IvaAparte iva={costos.iva} />
        </section>
      )}

      <section className="hoja" aria-label="Quién la cargó">
        <dl className="datos">
          <dt>Cargó</dt><dd>{(edicion?.cargada_por ?? l.creado_por).nombre ?? "Otra persona"}</dd>
          <dt>Cuándo</dt><dd>{momento(edicion?.cargada_en ?? l.creado_en)}</dd>
          <dt>Desde</dt><dd>{(edicion?.cargada_desde ?? l.origen) === "bot" ? "WhatsApp" : "El panel"}</dd>
          {edicion && <><dt>Editó</dt><dd>{l.creado_por.nombre ?? "Otra persona"}, {momento(l.creado_en).toLowerCase()}{l.origen === "bot" ? ", por WhatsApp" : ""}</dd></>}
        </dl>
        {edicion && edicion.cambios.length > 0 && (
          <>
            <h3 style={{ margin: "1.25rem 0 0" }}>Qué cambió</h3>
            <dl className="datos">
              {edicion.cambios.map((c) => (
                <Fragment key={c.dato}><dt>{c.dato}</dt><dd className="cambio">{c.antes && <del>{c.antes}</del>}<ins>{c.despues ?? "Se sacó"}</ins></dd></Fragment>
              ))}
            </dl>
          </>
        )}
      </section>
    </div>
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
      <p className="suave">No se borra. Se devuelve el stock y se revierte el costo. Si solo hay un dato mal, mejor editala.</p>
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
