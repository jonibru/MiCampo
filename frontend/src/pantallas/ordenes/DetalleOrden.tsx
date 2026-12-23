import { useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ErrorApi } from "../../api/cliente";
import { falloSinDatos } from "../../api/consultas";
import { useAnularOrden, useBajarPdf, useOrden } from "../../api/ordenes";
import type { Orden } from "../../api/tipos";
import { AvisoAnulada, DialogoAnularCarga } from "../../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import { TablaTachadas, useDesdeArriba } from "../../ui/ordenes";
import { useVolver } from "../../ui/volver";
import { fechaLarga, momento } from "../../util/fechas";
import { formatearSinCeros } from "../../util/numeros";

// Una orden guardada: se copia para WhatsApp, se baja en PDF, se marca como hecha o se anula. No se edita: se anula y se
// hace otra (RN-09). Los números de las tachadas son los del backend, los mismos del mensaje y del PDF.

export function DetalleOrden() {
  const { id = "" } = useParams();
  const { state } = useLocation();
  const consulta = useOrden(id);
  const volver = useVolver({ a: "/ordenes", texto: "Órdenes" });
  const anulacion = useAnularOrden();
  const [pidiendo, setPidiendo] = useState<Orden | null>(null);
  // Después de anularla el backend ya no la da: se sigue mostrando lo que se vio, marcada como anulada.
  const [anulada, setAnulada] = useState<Orden | null>(null);
  const noExiste = consulta.error instanceof ErrorApi && consulta.error.estado === 404;
  const o = anulada ?? pidiendo ?? (noExiste ? null : consulta.data ?? null);
  useDesdeArriba();

  if (!o) {
    return (
      <>
        <Encabezado titulo="Orden" volver={volver} />
        {consulta.isPending ? <Cargando /> : !noExiste && falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : (
          <section className="hoja">
            <p style={{ marginTop: 0 }}>No encontramos esa orden. Puede estar anulada.</p>
            <Link className="boton" to="/ordenes">Ver las órdenes</Link>
          </section>
        )}
      </>
    );
  }

  const deAca = { de: { a: `/ordenes/${o.id}`, texto: o.nombre, estado: state } };
  return (
    <>
      <Encabezado titulo={o.nombre} detalle={`${o.lote.nombre} · ${o.lote.campo}`} volver={volver} />
      {anulada && <AvisoAnulada texto={`Listo: anulaste la ${o.nombre}.`} />}
      <section className="hoja" aria-label="Datos de la orden">
        <div className="hoja__cabeza">
          <h2 className="hoja__titulo">Pulverización</h2>
          {!anulada && <span className={`etiqueta${o.labor ? "" : " etiqueta--atencion"}`}>{o.labor ? "Hecha" : "Pendiente"}</span>}
        </div>
        <dl className="datos">
          <dt>Superficie</dt><dd>{formatearSinCeros(o.ha)} ha</dd>
          <dt>Equipo</dt><dd>{o.equipo.nombre}</dd>
          <dt>Tanque</dt><dd>{formatearSinCeros(o.tanque)} l</dd>
          <dt>Caldo</dt><dd>{formatearSinCeros(o.caldo)} l/ha</dd>
          <dt>Fecha</dt><dd>{fechaLarga(o.fecha)}</dd>
        </dl>
      </section>

      <section className="hoja" aria-label="Qué va en cada tachada">
        <h2 className="hoja__titulo">Qué va en cada tachada</h2>
        <TablaTachadas tachadas={o.tachadas} />
        {!anulada && <Mandar orden={o} />}
      </section>

      {!anulada && (o.labor ? (
        <section className="hoja" aria-label="La labor">
          <h2 className="hoja__titulo">La labor</h2>
          <p style={{ margin: "0 0 0.75rem" }}>Se cargó con fecha {fechaLarga(o.labor.fecha).toLowerCase()}. Si la anulás, la orden vuelve a quedar pendiente.</p>
          <Link className="boton boton--ancho" to={`/labores/${o.labor.id}`} state={deAca}>Ver la labor</Link>
        </section>
      ) : (
        <section className="hoja" aria-label="Cuando el plaguero termine">
          <h2 className="hoja__titulo">Cuando el plaguero termine</h2>
          <p style={{ margin: "0 0 0.75rem" }}>Se carga la labor en {o.lote.nombre} y se descuentan los productos.</p>
          <Link className="boton boton--ancho" to={`/ordenes/${o.id}/hecha`} state={deAca}>Marcar como hecha</Link>
        </section>
      ))}

      <section className="hoja" aria-label="Quién la cargó">
        <dl className="datos">
          <dt>Cargó</dt><dd>{o.creado_por.nombre ?? "Otra persona"}</dd>
          <dt>Cuándo</dt><dd>{momento(o.creado_en)}</dd>
          <dt>Desde</dt><dd>{o.origen === "bot" ? "WhatsApp" : "El panel"}</dd>
        </dl>
      </section>
      {o.puede_anular && !anulada && (
        <button type="button" className="boton boton--peligro boton--ancho" onClick={() => setPidiendo(o)}>Anular orden</button>
      )}
      {pidiendo && (
        <DialogoAnularCarga titulo={`¿Anular la ${o.nombre}?`} id={o.id} anulacion={anulacion} alCerrar={() => setPidiendo(null)} alAnular={() => setAnulada(o)} />
      )}
    </>
  );
}

/** Copiar el texto o bajar el PDF, para mandárselo al plaguero. */
function Mandar({ orden: o }: { orden: Orden }) {
  const [copia, setCopia] = useState<"lista" | "a mano" | null>(null);
  const pdf = useBajarPdf();
  async function copiar() {
    try {
      await navigator.clipboard.writeText(o.texto_whatsapp);
      setCopia("lista");
    } catch {
      setCopia("a mano"); // un navegador que no deja, o el panel abierto sin https
    }
  }
  return (
    <div className="pila">
      <button type="button" className="boton boton--principal" onClick={() => void copiar()}>Copiar para WhatsApp</button>
      {copia === "lista" && <Aviso tipo="ok">Copiado. Pegalo en el chat del plaguero.</Aviso>}
      {copia === "a mano" && (
        <div className="campo">
          <label htmlFor="orden-texto">No se pudo copiar solo. Copialo de acá:</label>
          <textarea id="orden-texto" readOnly rows={8} value={o.texto_whatsapp} onFocus={(e) => e.target.select()} />
        </div>
      )}
      <button type="button" className="boton" onClick={() => pdf.mutate(o)} disabled={pdf.isPending}>{pdf.isPending ? "Bajando…" : "Descargar PDF"}</button>
      {pdf.isError && <Aviso tipo="error">{pdf.error.message}</Aviso>}
    </div>
  );
}
