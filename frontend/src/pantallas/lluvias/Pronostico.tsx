import { useEffect, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useCampos } from "../../api/campos";
import { usePronostico } from "../../api/pronostico";
import type { DiaPronostico } from "../../api/tipos";
import { useYo } from "../../sesion";
import { Cargando } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { FuentePronostico } from "../../ui/FuentePronostico";
import { Icono } from "../../ui/iconos";
import { fechaCorta, momento } from "../../util/fechas";
import { formatearMm } from "../../util/numeros";

const UN_DIA = 24 * 60 * 60_000;
const SIN_DATO = <><span aria-hidden="true">—</span><span className="solo-lector">Sin dato</span></>;

export function Pronostico({ hoyAr }: { hoyAr: string }) {
  const campos = useCampos();
  const esDueno = useYo().data?.rol === "dueno";
  const lista = campos.data?.campos ?? [];
  const [elegido, elegir] = useState("");
  const campo = lista.find((c) => c.id === elegido) ?? lista[0];
  const consulta = usePronostico(campo?.id);
  const dato = consulta.data;
  const listo = dato?.estado === "listo" ? dato : undefined;
  const vence = listo ? Date.parse(listo.actualizado_en) + UN_DIA : 0;
  const [vencido, marcarVencido] = useState(0);

  // Un dato en memoria también vence si se deja la pantalla abierta sin conexión.
  useEffect(() => {
    const espera = vence - Date.now();
    if (!(espera > 0)) return;
    const reloj = setTimeout(() => marcarVencido(vence), espera);
    return () => clearTimeout(reloj);
  }, [vence]);

  const dias = listo && vence !== vencido && vence > Date.now()
    ? listo.dias.filter((dia) => dia.fecha >= hoyAr)
    : [];

  let contenido;
  if (campos.isError && !campos.data) {
    contenido = <AvisoReintentar consulta={campos} />;
  } else if (campos.isPending || (campo && consulta.isPending && !consulta.isPaused)) {
    contenido = <Cargando />;
  } else if (!campo) {
    contenido = <p className="suave">Todavía no hay campos cargados.</p>;
  } else if (dato?.estado === "sin_ubicacion") {
    contenido = (
      <>
        <p className="suave">{esDueno ? "Falta la ubicación del campo." : "Falta la ubicación del campo. Pedile al dueño que la cargue."}</p>
        {esDueno && <Link className="boton" to="/campos">Cargar la ubicación</Link>}
      </>
    );
  } else if (listo && dias.length > 0) {
    contenido = (
      <>
        <TablaPronostico dias={dias} />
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
    <section className="hoja ancho pronostico" aria-labelledby="titulo-pronostico">
      <div className="pronostico__cabecera">
        <h2 id="titulo-pronostico" className="hoja__titulo"><Icono nombre="lluvia" /> Pronóstico</h2>
        {lista.length > 1 ? (
          <label className="pronostico__campo">
            <span className="pronostico__rotulo">Campo</span>
            <select value={campo?.id} onChange={(e) => elegir(e.target.value)}>
              {lista.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
            </select>
          </label>
        ) : campo && <span className="pronostico__campo">{campo.nombre}</span>}
      </div>

      {contenido}
      <FuentePronostico fuente={listo?.fuente} aviso={listo?.aviso} />
    </section>
  );
}

function TablaPronostico({ dias }: { dias: DiaPronostico[] }) {
  return (
    <table className="pronostico__tabla" aria-label="Pronóstico por día">
      <thead>
        <tr>
          <td />
          {dias.map((dia) => (
            <th key={dia.fecha} scope="col"><time dateTime={dia.fecha}>{fechaCorta(dia.fecha, dia.fecha)}</time></th>
          ))}
        </tr>
      </thead>
      <tbody>
        <tr className="pronostico__lluvia">
          <th scope="row">Lluvia <span className="pronostico__unidad">(mm)</span></th>
          {dias.map((dia) => (
            <td key={dia.fecha}>{dia.lluvia_mm === null ? SIN_DATO : <strong>{formatearMm(dia.lluvia_mm)}</strong>}</td>
          ))}
        </tr>
        <tr>
          <th scope="row">Prob. lluvia</th>
          {dias.map((dia) => (
            <td key={dia.fecha}>{dia.prob_lluvia === null ? SIN_DATO : (
              <>
                {dia.prob_lluvia} %
                <span className="medidor medidor--lluvia" aria-hidden="true" style={{ "--parte": `${dia.prob_lluvia}%` } as CSSProperties}><span /></span>
              </>
            )}</td>
          ))}
        </tr>
        <tr>
          <th scope="row">Viento <span className="pronostico__unidad">(km/h)</span></th>
          {dias.map((dia) => (
            <td key={dia.fecha}>{dia.viento_max_kmh ?? SIN_DATO}{dia.viento_direccion && <> <strong>{dia.viento_direccion}</strong></>}</td>
          ))}
        </tr>
        <tr>
          <th scope="row">Ráfagas <span className="pronostico__unidad">(km/h)</span></th>
          {dias.map((dia) => <td key={dia.fecha}>{dia.rafaga_max_kmh ?? SIN_DATO}</td>)}
        </tr>
      </tbody>
    </table>
  );
}
