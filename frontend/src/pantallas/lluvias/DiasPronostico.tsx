import { useId, useState, type ReactNode } from "react";
import type { DiaPronostico, FranjaPronostico, HoraPronostico, PronosticoLugar } from "../../api/tipos";
import { fechaCorta, fechaLarga, sumarDias } from "../../util/fechas";
import { formatearNumero, rangoLluvia } from "../../util/numeros";
import { useCompu } from "../../ui/pantalla";
import { DibujoCielo, FlechaViento, Solcito } from "./DibujoCielo";
import { GraficosDelDia } from "./GraficosDelDia";

// Una caja con los tres días en columnas y, al tocar uno, se despliega debajo su detalle cada 3 horas (30/12/2026). Lo que no vino es "—", nunca 0.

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

function cuando(fecha: string, hoyAr: string): string {
  if (fecha === hoyAr) return "Hoy";
  return fecha === sumarDias(hoyAr, 1) ? "Mañana" : "Pasado";
}

/** "Miércoles 30/12", o "Mié 30/12" donde no entra. */
function diaYFecha(fecha: string, largo: boolean): string {
  const [corto, numero] = fechaCorta(fecha, fecha).split(" ");
  return `${largo ? fechaLarga(fecha, fecha).split(" ")[0] : corto[0].toUpperCase() + corto.slice(1)} ${numero}`;
}

/** "8-22 km/h", como la lluvia. Sin el mínimo, solo el máximo. */
const conGuion = (min: Valor, max: Valor, unidad: string) => con(min != null && max != null && min !== max ? `${min}-${max}` : max, unidad);

export function DiasPronostico({ dias, horas = [], franjas, limites, hoyAr, ahora, abierto, abrir }: {
  dias: DiaPronostico[]; horas?: HoraPronostico[]; franjas: FranjaPronostico[]; limites: Limites; hoyAr: string; ahora: number;
  abierto: string | null; abrir: (fecha: string | null) => void;
}) {
  const id = useId();
  // En la compu los gráficos van en la columna de cada día; en el celular no entran y van en el detalle del que se toca.
  const compu = useCompu();
  const [conGraficos, mostrar] = useState(false);
  const graficos = (fecha: string) => conGraficos && <GraficosDelDia key={fecha} fecha={fecha} todas={horas} ahora={ahora} />;
  const boton = horas.length > 0 && (
    <button type="button" className="boton ver-graficos" aria-expanded={conGraficos} onClick={() => mostrar(!conGraficos)}>
      {conGraficos ? "Ocultar gráficos" : "Mostrar gráficos"}<Flechita />
    </button>
  );
  const dia = dias.find((d) => d.fecha === abierto);
  const viento = (d: DiaPronostico) => conGuion(d.viento_min_kmh, d.viento_max_kmh, "km/h");
  return (
    <>
      <ul className="columnas" aria-label="Pronóstico por día">
        {dias.map((d) => (
          <li key={d.fecha} className={`columna${d === dia ? " columna--abierta" : ""}`}>
            <button type="button" className="columna__dia" aria-expanded={d === dia} aria-controls={d === dia ? id : undefined} onClick={() => abrir(d === dia ? null : d.fecha)}>
              <time className="columna__titulo" dateTime={d.fecha}><b>{diaYFecha(d.fecha, compu)}</b> <span>{cuando(d.fecha, hoyAr)}</span></time>
              <span className="columna__cielo"><DibujoCielo cielo={d.cielo} /></span>
              <span className="columna__temp">
                <b><span className="solo-lector">Máxima </span>{grados(d.temp_max_c)}</b>{" "}
                <span><span className="solo-lector">Mínima </span>{grados(d.temp_min_c)}</span>
              </span>
              <span className="columna__renglones">
                {/* En el celular la flecha va arriba: al lado del rango no entra. */}
                {compu ? <Renglon nombre="Viento">{viento(d)} <FlechaViento rumbo={d.viento_direccion} /></Renglon>
                  : <Renglon nombre={<>Viento <FlechaViento rumbo={d.viento_direccion} /></>}>{viento(d)}</Renglon>}
                <Renglon nombre="Lluvia" detalle={con(d.prob_lluvia, "%")}>{rangoLluvia(d.lluvia_mm) ?? SIN_DATO}</Renglon>
                <Renglon nombre="Humedad">{conGuion(d.humedad_min, d.humedad_max, "%")}</Renglon>
                <Renglon nombre={<><Solcito /><span className="solo-lector">Horas de sol</span></>}>{con(d.horas_sol, "h")}</Renglon>
              </span>
              <span className="columna__ver">{d === dia ? "Cerrar" : "Ver horas"}<Flechita /></span>
            </button>
            {compu && graficos(d.fecha)}
          </li>
        ))}
      </ul>
      {compu && boton}
      {dia && (
        <section id={id} className="dia-abierto" aria-label={fechaLarga(dia.fecha, dia.fecha)}>
          <h3>{fechaLarga(dia.fecha, dia.fecha)}</h3>
          {!compu && boton}
          {!compu && graficos(dia.fecha)}
          <Franjas franjas={franjas.filter((f) => f.desde.startsWith(dia.fecha))} limites={limites} ahora={ahora} />
        </section>
      )}
    </>
  );
}

const Flechita = () => (
  <svg className="flechita" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M5 9l7 7 7-7" /></svg>
);

const Renglon = ({ nombre, detalle, children }: { nombre: ReactNode; detalle?: ReactNode; children: ReactNode }) => (
  <span><span className="columna__nombre">{nombre}</span>{" "}<span className="columna__valor"><b>{children}</b>{detalle && <>{" "}<span>{detalle}</span></>}</span></span>
);

const DELTA = {
  bueno: { clase: "bueno", texto: "Bueno" }, cuidado: { clase: "cuidado", texto: "Con cuidado" },
  alto: { clase: "malo", texto: "Malo: alto" }, bajo: { clase: "malo", texto: "Malo: bajo" },
};

type Limites = Extract<PronosticoLugar, { estado: "listo" }>["delta_t_limites"];

/** Las de un día que no pasaron. */
function Franjas({ franjas, limites, ahora }: { franjas: FranjaPronostico[]; limites: Limites; ahora: number }) {
  if (franjas.length === 0) return <p className="suave">No está el pronóstico cada 3 horas. Probá de nuevo en un rato.</p>;
  return (
    <>
      <ol className="franjas" aria-label="Pronóstico cada 3 horas">{franjas.map((f) => <Franja key={f.desde} franja={f} ahora={Date.parse(f.desde) <= ahora} />)}</ol>
      {limites && (
        <p className="clave">
          Delta T: bueno de {limites.minimo} a {limites.bueno_hasta}, con cuidado de {limites.bueno_hasta} a {limites.maximo}, malo por debajo de {limites.minimo} o por encima de {limites.maximo}.
        </p>
      )}
    </>
  );
}

/** Vienen en hora de la Argentina: la hora se lee del texto. */
const hora = (iso: string) => Number(iso.slice(11, 13));

function Franja({ franja: f, ahora }: { franja: FranjaPronostico; ahora: boolean }) {
  const delta = f.delta_t_estado ? DELTA[f.delta_t_estado] : undefined;
  return (
    <li className="franja">
      <h4><DibujoCielo cielo={f.cielo} /><span>{hora(f.desde)} a {hora(f.hasta) || 24} h</span>{ahora && <small>Ahora</small>}</h4>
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
