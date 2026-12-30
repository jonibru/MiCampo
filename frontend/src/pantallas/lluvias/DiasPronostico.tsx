import type { ReactNode } from "react";
import type { DiaPronostico, FranjaPronostico, PronosticoLugar } from "../../api/tipos";
import { fechaCorta, fechaLarga, sumarDias } from "../../util/fechas";
import { formatearNumero, rangoLluvia } from "../../util/numeros";
import { DibujoCielo, FlechaViento, Gota, Punta, Solcito } from "./DibujoCielo";

// Los tres días del pronóstico y el detalle de uno cada 3 horas (muestra aprobada el 30/12/2026). Lo que no vino es "—", nunca 0.

const SIN_DATO = <span><span aria-hidden="true">—</span><span className="solo-lector">Sin dato</span></span>;

type Valor = number | string | null | undefined;

/** "16 km/h", o "—" sin la unidad si no vino. */
const con = (v: Valor, unidad: string) => (v == null ? SIN_DATO : `${v} ${unidad}`);

const grados = (v: Valor) => (v == null ? SIN_DATO : `${v}°`);

/** "21 a 28 °C", o uno solo si son iguales. */
function rango(a: Valor, b: Valor, unidad = ""): ReactNode {
  if (a == null || b == null) return SIN_DATO;
  return `${a === b ? a : `${a} a ${b}`}${unidad && ` ${unidad}`}`;
}

const conDecimal = (texto: string | null | undefined) => (texto == null ? null : formatearNumero(texto.includes(".") ? texto : `${texto}.0`));

const llueve = (mm: string | null) => Number(mm) > 0;

const PALABRA = ["Baja", "Media", "Buena", "Alta"];

const Puntos = ({ cuantos }: { cuantos: number }) => (
  <span className="puntos" aria-hidden="true">{PALABRA.map((_, n) => <i key={n} className={n < cuantos ? "puntos__si" : undefined} />)}</span>
);

function cuando(fecha: string, hoyAr: string): string {
  if (fecha === hoyAr) return "Hoy";
  return fecha === sumarDias(hoyAr, 1) ? "Mañana" : fechaCorta(fecha, fecha).split(" ")[1];
}

export function DiasPronostico({ dias, hoyAr, abrir }: { dias: DiaPronostico[]; hoyAr: string; abrir: (fecha: string) => void }) {
  return (
    <>
      <ul className="dias" aria-label="Pronóstico por día">
        {dias.map((d) => (
          <li key={d.fecha}>
            <button type="button" className={`dia${d.fecha === hoyAr ? " dia--hoy" : ""}`} data-dia={d.fecha} onClick={() => abrir(d.fecha)}>
              <time className="dia__fecha" dateTime={d.fecha}><b>{fechaCorta(d.fecha, d.fecha).split(" ")[0]}</b> <span>{cuando(d.fecha, hoyAr)}</span></time>
              <span className="dia__cielo">
                <DibujoCielo cielo={d.cielo} />
              </span>
              <span className="dia__noche">Noche {d.cielo_noche ? <DibujoCielo cielo={d.cielo_noche} /> : SIN_DATO}</span>
              <span className="dia__datos">
                <span className="dia__temp">
                  <span className="dia__max"><span className="solo-lector">Máxima </span>{grados(d.temp_max_c)}</span>{" "}
                  <span><span className="solo-lector">Mínima </span>{grados(d.temp_min_c)}</span>
                </span>
                <span className="dia__renglon">
                  <FlechaViento rumbo={d.viento_direccion} />
                  <span>
                    <span className="solo-lector">Viento </span>
                    {d.viento_max_kmh === null ? SIN_DATO : <span className="junto"><b>{d.viento_max_kmh}</b> km/h</span>} {d.viento_direccion}
                  </span>
                </span>
                <span className={`mm${llueve(d.lluvia_mm) ? " mm--si" : ""}`}>
                  <Gota /><span><span className="solo-lector">Lluvia </span>{rangoLluvia(d.lluvia_mm) ?? SIN_DATO}</span>
                </span>
                <span className="dia__renglon dia__renglon--prob"><span aria-hidden="true">Prob.</span><span className="solo-lector">Probabilidad </span>{con(d.prob_lluvia, "%")}</span>
                <span className="dia__renglon"><Solcito /><span>{d.horas_sol == null ? SIN_DATO : <b>{d.horas_sol} h</b>} de sol</span></span>
                <span className="dia__precision">
                  <Puntos cuantos={d.precision ?? 0} />
                  <span><span className="solo-lector">Precisión estimada: </span>{PALABRA[(d.precision ?? 0) - 1] ?? SIN_DATO}</span>
                </span>
              </span>
              <span className="dia__ver">Ver horas<Punta hacia="derecha" lado={15} /></span>
            </button>
          </li>
        ))}
      </ul>
      <p className="clave"><Puntos cuantos={3} /> Precisión estimada del pronóstico</p>
    </>
  );
}

const DELTA = {
  bueno: { clase: "bueno", texto: "Bueno" }, cuidado: { clase: "cuidado", texto: "Con cuidado" },
  alto: { clase: "malo", texto: "Malo: alto" }, bajo: { clase: "malo", texto: "Malo: bajo" },
};

type Limites = Extract<PronosticoLugar, { estado: "listo" }>["delta_t_limites"];

/** Un día cada 3 horas, en el lugar de los tres. Las franjas son las de ese día que no pasaron. */
export function DiaAbierto({ dia, dias, franjas, limites, ahora, abrir, volver }: {
  dia: DiaPronostico; dias: DiaPronostico[]; franjas: FranjaPronostico[]; limites: Limites; ahora: number;
  abrir: (fecha: string) => void; volver: () => void;
}) {
  return (
    <>
      <div className="dias-tira">
        <button type="button" className="boton" onClick={volver}><Punta hacia="izquierda" lado={16} />Volver</button>
        <div className="dias-tira__dias" role="group" aria-label="Día">
          {dias.map((d) => (
            <button key={d.fecha} type="button" aria-pressed={d.fecha === dia.fecha} onClick={() => abrir(d.fecha)}>{fechaCorta(d.fecha, d.fecha)}</button>
          ))}
        </div>
      </div>
      <div className="horas">
        <h3 tabIndex={-1}>
          <DibujoCielo cielo={dia.cielo} />
          <span>
            {fechaLarga(dia.fecha, dia.fecha)}{" "}
            <small>{rango(dia.temp_min_c, dia.temp_max_c, "°C")} · <span className="junto">{rangoLluvia(dia.lluvia_mm) ?? SIN_DATO}</span> · {con(dia.horas_sol, "h")} de sol</small>
          </span>
        </h3>
        {franjas.length === 0 ? <p className="horas__vacio">No está el pronóstico cada 3 horas. Probá de nuevo en un rato.</p> : (
          <ol aria-label="Pronóstico cada 3 horas">{franjas.map((f) => <Franja key={f.desde} franja={f} ahora={Date.parse(f.desde) <= ahora} />)}</ol>
        )}
      </div>
      <p className="clave">
        {limites && `Delta T: bueno de ${limites.minimo} a ${limites.bueno_hasta}, con cuidado de ${limites.bueno_hasta} a ${limites.maximo}, malo por debajo de ${limites.minimo} o por encima de ${limites.maximo}. `}
        — : sin dato.
      </p>
    </>
  );
}

/** Vienen en hora de la Argentina: la hora se lee del texto. */
const hora = (iso: string) => Number(iso.slice(11, 13));

function Franja({ franja: f, ahora }: { franja: FranjaPronostico; ahora: boolean }) {
  const delta = f.delta_t_estado ? DELTA[f.delta_t_estado] : undefined;
  return (
    <li className={`franja${llueve(f.lluvia_mm) ? " franja--llueve" : ""}`}>
      <h4>{f.cielo && <span className="franja__cielo"><DibujoCielo cielo={f.cielo} /></span>}<span>{hora(f.desde)} a {hora(f.hasta) || 24} h</span>{ahora && <small>Ahora</small>}</h4>
      <dl>
        <div className="franja__viento">
          <dt>Viento</dt>
          <dd><b>{con(f.viento_max_kmh, "km/h")} {f.viento_direccion}</b><span>Ráfagas {con(f.rafaga_max_kmh, "km/h")}</span></dd>
        </div>
        <div><dt>Delta T</dt><dd><b>{rango(conDecimal(f.delta_t_min), conDecimal(f.delta_t_max))}</b>{delta && <span className={`delta delta--${delta.clase}`}>{delta.texto}</span>}</dd></div>
        <div><dt>Humedad</dt><dd><b>{rango(f.humedad_min, f.humedad_max, "%")}</b></dd></div>
        <div><dt>Temperatura</dt><dd><b>{rango(f.temp_min_c, f.temp_max_c, "°C")}</b></dd></div>
        <div><dt>Precipitación</dt><dd><b>{rangoLluvia(f.lluvia_mm) ?? SIN_DATO}</b><span>Prob. {con(f.prob_lluvia, "%")}</span></dd></div>
      </dl>
    </li>
  );
}
