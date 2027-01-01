import { useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { falloSinDatos } from "../../api/consultas";
import { comparteArchivos, useAnularOrden, useHacerOrden, useMandarPdf, useOrden } from "../../api/ordenes";
import type { Orden } from "../../api/tipos";
import { AvisoAnulada, DialogoAnularCarga } from "../../ui/AnularCarga";
import { Aviso, Cargando, Encabezado, useUnaVez } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { Dibujo } from "../../ui/dibujos";
import { ParaPagarLabor } from "../../ui/margen";
import { TablaTachadas, useDesdeArriba } from "../../ui/ordenes";
import { VentanaParaPulverizar } from "./VentanaParaPulverizar";
import { useVolver } from "../../ui/volver";
import { fechaLarga, momento } from "../../util/fechas";
import { formatearSinCeros } from "../../util/numeros";

// Una orden guardada: se copia para WhatsApp, se baja en PDF, se marca como hecha o se anula. No se edita: se anula y se
// hace otra (RN-09). "Marcar como hecha" carga la labor en el momento, con lo que dice la orden y fecha de hoy, sin otra
// pantalla (pedido del 23/12/2026); los avisos de stock se muestran después (RN-32). Los números de las tachadas son los
// del backend, los mismos del mensaje y del PDF.

export function DetalleOrden() {
  const { id = "" } = useParams();
  const { state } = useLocation();
  const consulta = useOrden(id);
  const volver = useVolver({ a: "/ordenes", texto: "Órdenes" });
  const anulacion = useAnularOrden();
  const hacer = useHacerOrden();
  const unaVez = useUnaVez();
  // La clave contra duplicados se guarda hasta que salga bien: si se cortó la señal, reintentar no la carga dos veces.
  const clave = useRef<string | null>(null);
  const marcar = () => void unaVez(async () => {
    clave.current ??= nuevaClave();
    try {
      await hacer.mutateAsync({ id, clave: clave.current });
      clave.current = null;
    } catch {
      // El error se muestra al lado del botón (hacer.error).
    }
  });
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
          <AvisoReintentar consulta={consulta} />
        ) : (
          <section className="hoja">
            <p style={{ marginTop: 0 }}>No encontramos esa orden. Puede estar anulada.</p>
            <Link className="boton" to="/ordenes">Ver las órdenes</Link>
          </section>
        )}
      </>
    );
  }

  // Lo que se acaba de marcar acá; si después se anula esa labor, ya no va.
  const recien = o.labor && hacer.data?.labor?.id === o.labor.id ? hacer.data : null;
  const deAca = { de: { a: `/ordenes/${o.id}`, texto: o.nombre, estado: state } };
  return (
    <>
      <Encabezado titulo={o.nombre} detalle={`${o.lote.nombre} · ${o.lote.campo}`} volver={volver} />
      {anulada && <AvisoAnulada texto={`Listo: anulaste la ${o.nombre}.`} />}
      <section className="hoja" aria-label="Datos de la orden">
        <div className="hoja__cabeza hoja__cabeza--dibujo">
          <div>
            {!anulada && <span className={`etiqueta${o.labor ? "" : " etiqueta--atencion"}`}>{o.labor ? "Hecha" : "Pendiente"}</span>}
            <h2 className="hoja__titulo">Pulverización</h2>
          </div>
          <Dibujo nombre="pulverizadora" />
        </div>
        <dl className="datos">
          <dt>Superficie</dt><dd>{formatearSinCeros(o.ha)} ha</dd>
          <dt>Equipo</dt><dd>{o.equipo.nombre}</dd>
          {o.tanque && <><dt>Tanque</dt><dd>{formatearSinCeros(o.tanque)} l</dd></>}
          {o.caldo && <><dt>Caldo</dt><dd>{formatearSinCeros(o.caldo)} l/ha</dd></>}
          <dt>Fecha</dt><dd>{fechaLarga(o.fecha)}</dd>
        </dl>
      </section>

      {!anulada && !o.labor && o.equipo.codigo === "mosquito" && <VentanaParaPulverizar id={o.id} />}

      <section className="hoja" aria-label="Qué va en cada tachada">
        <h2 className="hoja__titulo">Qué va en cada tachada</h2>
        <TablaTachadas tachadas={o.tachadas} />
        {!anulada && <Mandar orden={o} />}
      </section>

      {!anulada && o.para_pagar && (
        <section className="hoja" aria-label="Para pagar esta labor">
          <h2 className="hoja__titulo">Para pagar esta labor</h2>
          <ParaPagarLabor pago={o.para_pagar} />
        </section>
      )}

      {!anulada && (o.labor ? (
        <section className="hoja" aria-label="La labor">
          <h2 className="hoja__titulo">La labor</h2>
          {recien && <Aviso tipo="ok">Listo: se cargó la labor y se descontaron los productos.</Aviso>}
          {recien && recien.avisos.length > 0 && <Aviso tipo="atencion"><ul>{recien.avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
          <p style={{ margin: "0 0 0.75rem" }}>Se cargó con fecha {fechaLarga(o.labor.fecha).toLowerCase()}. Si la anulás, la orden vuelve a quedar pendiente.</p>
          <Link className="boton boton--ancho" to={`/labores/${o.labor.id}`} state={deAca}>Ver la labor</Link>
        </section>
      ) : (
        <section className="hoja" aria-label="Cuando el plaguero termine">
          <h2 className="hoja__titulo">Cuando el plaguero termine</h2>
          <p style={{ margin: "0 0 0.75rem" }}>Se carga la labor en {o.lote.nombre} con fecha de hoy y se descuentan los productos.</p>
          {hacer.isError && <Aviso tipo="error">{hacer.error.message}</Aviso>}
          <button type="button" className="boton boton--ancho" onClick={marcar} disabled={hacer.isPending}>{hacer.isPending ? "Cargando la labor…" : "Marcar como hecha"}</button>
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
        <div>
          <button type="button" className="anular" onClick={() => setPidiendo(o)}>Anular orden</button>
        </div>
      )}
      {pidiendo && (
        <DialogoAnularCarga titulo={`¿Anular la ${o.nombre}?`} id={o.id} anulacion={anulacion} alCerrar={() => setPidiendo(null)} alAnular={() => setAnulada(o)} />
      )}
    </>
  );
}

/** Copiar el texto, o compartir (en el celular) o bajar el PDF, para mandárselo al plaguero. */
function Mandar({ orden: o }: { orden: Orden }) {
  const [copia, setCopia] = useState<"lista" | "a mano" | null>(null);
  const pdf = useMandarPdf();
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
      <button type="button" className="boton" onClick={() => pdf.mutate(o)} disabled={pdf.isPending}>{pdf.isPending ? "Preparando…" : comparteArchivos() ? "Compartir PDF" : "Descargar PDF"}</button>
      {pdf.data === "otro toque" && <Aviso tipo="ok">El PDF está listo. Tocá de nuevo para compartirlo.</Aviso>}
      {pdf.isError && <Aviso tipo="error">{pdf.error.message}</Aviso>}
    </div>
  );
}
