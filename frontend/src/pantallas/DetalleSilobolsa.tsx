import { Fragment, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorApi } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { useGranos } from "../api/granos";
import { useAnularSilobolsa, useSilobolsa } from "../api/silobolsas";
import type { Silobolsa } from "../api/tipos";
import { AvisoAnulada, DialogoAnularCarga } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { Dibujo } from "../ui/dibujos";
import { conRotulo, toneladas, useDonde, useNombreDeLote } from "../ui/silobolsas";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaLarga, momento } from "../util/fechas";
import { formatearSinCeros } from "../util/numeros";
import { silobolsaAnulada } from "./Historial";

// Detalle de una silobolsa y su anulación (RN-33, RN-09). No se edita: se anula y se vuelve a cargar.

export function DetalleSilobolsa() {
  const { id = "" } = useParams();
  const consulta = useSilobolsa(id);
  const volver = useVolver({ a: "/silobolsas", texto: "Silobolsas" });
  const donde = useDonde();
  const nombreDeLote = useNombreDeLote();
  const anulacion = useAnularSilobolsa();
  const [pidiendo, setPidiendo] = useState<Silobolsa | null>(null);
  // Después de anularla el backend ya no la da: se sigue mostrando lo que se vio, marcado como anulada.
  const [anulada, setAnulada] = useState<Silobolsa | null>(null);
  const noExiste = consulta.error instanceof ErrorApi && consulta.error.estado === 404;
  const s = anulada ?? pidiendo ?? (noExiste ? null : consulta.data ?? null);

  if (!s) {
    return (
      <>
        <Encabezado titulo="Silobolsa" volver={volver} />
        {consulta.isPending ? <Cargando /> : !noExiste && falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : (
          <section className="hoja">
            <p style={{ marginTop: 0 }}>No encontramos esa silobolsa. Puede estar anulada.</p>
            <Link className="boton" to="/silobolsas" style={{ display: "inline-flex", alignItems: "center" }}>Ver las silobolsas</Link>
          </section>
        )}
      </>
    );
  }

  return (
    <>
      <Encabezado titulo={s.nombre} detalle={`${s.cultivo.nombre} · ${donde(s)}`} volver={volver} />
      {anulada && <AvisoAnulada texto={silobolsaAnulada(anulada)} />}
      <section className="hoja" aria-label="Datos de la silobolsa">
        <div className="hoja__cabeza hoja__cabeza--dibujo">
          <p className="numero-grande">{toneladas(s.toneladas)}</p>
          <Dibujo nombre="silobolsas" />
        </div>
        <dl className="datos">
          <dt>Dónde está</dt><dd>{s.lote ? `${s.lote.campo} · ${s.lote.nombre}` : "En la casa"}</dd>
          <dt>Grano</dt><dd>{s.cultivo.nombre}</dd>
          {s.variedad && <><dt>Variedad</dt><dd>{s.variedad}</dd></>}
          {s.humedad && <><dt>Humedad</dt><dd>{formatearSinCeros(s.humedad)}%</dd></>}
          {s.lote_origen && <><dt>Salió del</dt><dd>{nombreDeLote(s.lote_origen)}</dd></>}
          {s.vacia && <><dt>Del stock</dt><dd>1 {s.vacia.nombre}</dd></>}
          <dt>Fecha</dt><dd>{fechaLarga(s.fecha)}</dd>
        </dl>
      </section>
      <section className="hoja" aria-label="Quién la cargó">
        <dl className="datos">
          <dt>Cargó</dt><dd>{s.creado_por.nombre ?? "Otra persona"}</dd>
          <dt>Cuándo</dt><dd>{momento(s.creado_en)}</dd>
          <dt>Desde</dt><dd>{s.origen === "bot" ? "WhatsApp" : "El panel"}</dd>
        </dl>
      </section>
      {!anulada && <Contenido id={s.id} />}
      {s.puede_anular && !anulada && (
        <button type="button" className="boton boton--peligro boton--ancho" onClick={() => setPidiendo(s)}>
          Anular silobolsa
        </button>
      )}
      {pidiendo && (
        <DialogoAnularCarga titulo={`¿Anular ${conRotulo(s.nombre)}?`} id={s.id} anulacion={anulacion}
          detalle={s.vacia ? "La vacía vuelve al stock." : undefined}
          alCerrar={() => setPidiendo(null)} alAnular={() => setAnulada(s)} />
      )}
    </>
  );
}

/** De qué lotes es el grano, si es de varios, y cómo sacarlo. */
function Contenido({ id }: { id: string }) {
  const origen = useOrigen();
  const lotes = useGranos().data?.silobolsas.find((b) => b.id === id)?.lotes ?? [];
  return (
    <section className="hoja" aria-label="El grano">
      {lotes.length > 1 && (
        <dl className="datos">
          {lotes.map((l, n) => <Fragment key={l.id ?? n}><dt>{l.nombre ? `Del ${l.nombre} (${l.campo})` : "Sin anotar de qué lote"}</dt><dd>{toneladas(l.toneladas)}</dd></Fragment>)}
        </dl>
      )}
      <Link className="boton boton--ancho" to={`/granos/sacar?silobolsa=${encodeURIComponent(id)}`} state={origen()}>Sacar grano</Link>
    </section>
  );
}
