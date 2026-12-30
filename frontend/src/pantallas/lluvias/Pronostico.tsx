import { useEffect, useState, type CSSProperties } from "react";
import { useCampos } from "../../api/campos";
import { quienesLaUsan, usePuntosLluvia } from "../../api/lluvias";
import { usePronostico, type Lugar } from "../../api/pronostico";
import type { DiaPronostico, FranjaPronostico } from "../../api/tipos";
import { useYo } from "../../sesion";
import { Cargando } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { FuentePronostico } from "../../ui/FuentePronostico";
import { Icono } from "../../ui/iconos";
import { origenUbicacion } from "../../ui/Ubicacion";
import { fechaCorta, momento } from "../../util/fechas";
import { formatearMm } from "../../util/numeros";
import { AgregarLugar, CargarUbicacion, SeleccionarZona } from "./DialogosPronostico";

const UN_DIA = 24 * 60 * 60_000;
const SIN_DATO = <><span aria-hidden="true">—</span><span className="solo-lector">Sin dato</span></>;

/** El de un campo o, si se la elige, el de una zona de lluvia (pedido del 30/12/2026). Mirar una zona no cambia nada. */
export function Pronostico({ hoyAr }: { hoyAr: string }) {
  const campos = useCampos();
  const zonas = usePuntosLluvia();
  const esDueno = useYo().data?.rol === "dueno";
  const lista = campos.data?.campos ?? [];
  const [elegido, elegir] = useState<Lugar | null>(null);
  const [cada3, setCada3] = useState(false);
  const [abierto, abrir] = useState<{ que: "zonas" | "lugares" } | { que: "ubicacion"; lugar: Lugar } | null>(null);
  // Si la zona elegida se archivó, se vuelve al pronóstico por campo.
  const zona = elegido?.tipo === "zona" ? zonas.data?.puntos.find((z) => z.id === elegido.id) : undefined;
  const campo = zona ? undefined : lista.find((c) => elegido?.tipo === "campo" && c.id === elegido.id) ?? lista[0];
  const lugar: Lugar | undefined = zona ? { tipo: "zona", id: zona.id } : campo && { tipo: "campo", id: campo.id };
  const origen = campo && origenUbicacion(campo);
  const consulta = usePronostico(lugar);
  const dato = consulta.data;
  const listo = dato?.estado === "listo" ? dato : undefined;

  // Con la pantalla abierta y sin conexión, lo que está en memoria también vence, y las franjas que pasan se van.
  const [marca, marcar] = useState(0);
  const ahora = Math.max(Date.now(), marca);
  const vence = listo ? Date.parse(listo.actualizado_en) + UN_DIA : 0;
  const vigente = vence > ahora;
  const dias = listo && vigente ? listo.dias.filter((dia) => dia.fecha >= hoyAr) : [];
  const franjas = listo && vigente ? (listo.franjas ?? []).filter((f) => Date.parse(f.hasta) > ahora) : [];
  const corte = franjas.length ? Math.min(vence, Date.parse(franjas[0].hasta)) : vence;
  useEffect(() => {
    const espera = corte - Date.now();
    if (!(espera > 0)) return;
    const reloj = setTimeout(() => marcar(corte), espera);
    const alVolver = () => marcar(Date.now());             // con el celular dormido, el reloj de arriba se atrasa
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      clearTimeout(reloj);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [corte]);

  let contenido;
  if (!zona && campos.isError && !campos.data) {
    contenido = <AvisoReintentar consulta={campos} />;
  } else if ((!zona && campos.isPending) || (lugar && consulta.isPending && !consulta.isPaused)) {
    contenido = <Cargando />;
  } else if (!lugar) {
    contenido = <p className="suave">Todavía no hay campos cargados.</p>;
  } else if (dato?.estado === "sin_ubicacion") {
    contenido = <p className="suave">Falta la ubicación {zona ? "de la zona" : "del campo"}.{!esDueno && " Pedile al dueño que la cargue."}</p>;
  } else if (listo && dias.length > 0) {
    contenido = (
      <>
        <div className="pronostico__modo" role="group" aria-label="Cómo ver el pronóstico">
          {[{ texto: "Por día", valor: false }, { texto: "Cada 3 horas", valor: true }].map((o) => (
            <button key={o.texto} type="button" className={`boton${cada3 === o.valor ? " boton--elegido" : ""}`} aria-pressed={cada3 === o.valor}
              onClick={() => setCada3(o.valor)}>{o.texto}</button>
          ))}
        </div>
        {!cada3 ? <DiasPronostico dias={dias} />
          : franjas.length > 0 ? <FranjasPronostico franjas={franjas} ahora={ahora} />
            : <p className="suave">No está el pronóstico cada 3 horas. Probá de nuevo en un rato.</p>}
        <div className="pronostico__estado">
          <span>Actualizado <time dateTime={listo.actualizado_en}>{momento(listo.actualizado_en, hoyAr).toLowerCase()}</time></span>
          {(listo.desactualizado || consulta.isError || consulta.isPaused)
            && <span className="etiqueta etiqueta--atencion">Desactualizado</span>}
        </div>
      </>
    );
  } else {
    contenido = <p className="suave">Pronóstico no disponible. Probá de nuevo en un rato.</p>;
  }

  return (
    <>
      <section className="hoja ancho pronostico firme" aria-labelledby="titulo-pronostico">
        <div className="pronostico__cabecera">
          <h2 id="titulo-pronostico" className="hoja__titulo"><Icono nombre="lluvia" /> Pronóstico</h2>
          {!zona && (lista.length > 1 ? (
            <label className="pronostico__campo">
              <span className="pronostico__rotulo">Campo</span>
              <select value={campo?.id} onChange={(e) => elegir({ tipo: "campo", id: e.target.value })}>
                {lista.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
              </select>
            </label>
          ) : campo && <span className="pronostico__campo">{campo.nombre}</span>)}
        </div>

        <div className="pronostico__acciones">
          <button type="button" className="boton boton--principal boton--texto" onClick={() => abrir({ que: "zonas" })}>Seleccionar zona</button>
        </div>

        {zona && (
          <div className="pronostico__zona">
            <div>
              <p className="lista__principal">Zona {zona.nombre}</p>
              {campos.data && <p className="lista__secundario">{quienesLaUsan(lista, zona.id) || "Sin campos ni lotes"}</p>}
            </div>
            {lista.length > 0 && <button type="button" className="boton boton--chico" onClick={() => elegir(null)}>Ver por campo</button>}
          </div>
        )}
        {origen && <p className="suave">{origen}</p>}
        {contenido}
        <FuentePronostico fuente={listo?.fuente} aviso={listo?.aviso} />
      </section>
      {abierto?.que === "zonas" && (
        <SeleccionarZona elegida={zona?.id} esDueno={esDueno} alCerrar={() => abrir(null)}
          elegir={(z) => { elegir({ tipo: "zona", id: z.id }); abrir(null); }}
          ubicar={(z) => abrir({ que: "ubicacion", lugar: { tipo: "zona", id: z.id } })}
          agregar={() => abrir({ que: "lugares" })} />
      )}
      {abierto?.que === "lugares" && <AgregarLugar elegir={(l) => abrir({ que: "ubicacion", lugar: l })} alCerrar={() => abrir(null)} />}
      {abierto?.que === "ubicacion" && (
        <CargarUbicacion lugar={abierto.lugar} alCerrar={() => abrir(null)} alGuardar={(l) => { elegir(l); abrir(null); }} />
      )}
    </>
  );
}

const hora = (iso: string) => Number(iso.slice(11, 13));

/** Una tabla por día. Vienen en hora de la Argentina: la fecha y la hora se leen del texto. */
function FranjasPronostico({ franjas, ahora }: { franjas: FranjaPronostico[]; ahora: number }) {
  const fechas = [...new Set(franjas.map((f) => f.desde.slice(0, 10)))];
  return (
    <div className="franjas" role="group" aria-label="Pronóstico cada 3 horas">
      {fechas.map((fecha) => (
        <table key={fecha}>
          <caption><time dateTime={fecha}>{fechaCorta(fecha, fecha)}</time></caption>
          <thead><tr><th scope="col">Hora</th><th scope="col">Lluvia</th><th scope="col">Viento km/h</th><th scope="col">Temp. °C</th></tr></thead>
          <tbody>
            {franjas.filter((f) => f.desde.startsWith(fecha)).map((f) => (
              <tr key={f.desde} className={Number(f.lluvia_mm) > 0 ? "franjas__llueve" : undefined}>
                <th scope="row">
                  {hora(f.desde)} a {hora(f.hasta) || 24}
                  {Date.parse(f.desde) <= ahora && <small>ahora</small>}
                </th>
                <td>
                  <span><strong>{f.lluvia_mm === null ? SIN_DATO : formatearMm(f.lluvia_mm)}</strong> mm</span>
                  <small><span className="solo-lector">Probabilidad: </span>{f.prob_lluvia ?? SIN_DATO} %</small>
                </td>
                <td>
                  <span><strong>{f.viento_max_kmh ?? SIN_DATO}</strong> {f.viento_direccion && <strong>{f.viento_direccion}</strong>}</span>
                  <small>Ráfagas {f.rafaga_max_kmh ?? SIN_DATO}</small>
                </td>
                <td>{f.temp_min_c ?? SIN_DATO} a {f.temp_max_c ?? SIN_DATO}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ))}
    </div>
  );
}

function DiasPronostico({ dias }: { dias: DiaPronostico[] }) {
  return (
    <ul className="pronostico__dias" aria-label="Pronóstico por día">
      {dias.map((dia) => (
        <li key={dia.fecha}>
          <time dateTime={dia.fecha}>{fechaCorta(dia.fecha, dia.fecha)}</time>
          <p className="pronostico__mm">{dia.lluvia_mm === null ? SIN_DATO : <><strong>{formatearMm(dia.lluvia_mm)}</strong> mm</>}</p>
          <p className="pronostico__prob">
            <span className="solo-lector">Probabilidad de lluvia: </span>
            {dia.prob_lluvia === null ? SIN_DATO : (
              <>
                <span className="medidor medidor--lluvia" aria-hidden="true" style={{ "--parte": `${dia.prob_lluvia}%` } as CSSProperties}><span /></span>
                {dia.prob_lluvia} %
              </>
            )}
          </p>
          <p className="pronostico__viento">
            <span>Viento</span>
            <span><strong>{dia.viento_max_kmh ?? SIN_DATO}</strong> km/h {dia.viento_direccion && <strong>{dia.viento_direccion}</strong>}</span>
            <span>Ráfagas <strong>{dia.rafaga_max_kmh ?? SIN_DATO}</strong></span>
          </p>
        </li>
      ))}
    </ul>
  );
}
