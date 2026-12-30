import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import type { HoraPronostico } from "../../api/tipos";

// La temperatura, la probabilidad de lluvia y el viento de un día, hora por hora (pedidos del 30/12/2026). Son tres gráficos con
// las mismas horas, uno arriba del otro: así cada uno tiene su escala. Al pasar el cursor o tocar, una burbuja dice la hora y el valor.

type Serie = (number | null)[];

const HORAS = Array.from({ length: 24 }, (_, h) => h);
const MARCAS = [0, 6, 12, 18, 24];
const centro = (h: number) => ((h + 0.5) / 24) * 100;
const conocidos = (serie: Serie) => serie.filter((v) => v !== null);
// Contra los bordes, el número se corre para adentro.
const lado = (h: number) => (h < 2 ? "0" : h > 21 ? "-100%" : "-50%");

/** El valor de la hora mirada, pegado a su punto. Se ancla en proporción a la hora, así nunca se sale por los costados. */
const Burbuja = ({ h, y, valor, unidad }: { h: number; y: number; valor: number | null; unidad: string }) => (
  <span className="grafico__burbuja" style={{ left: `${centro(h)}%`, top: `${y}%`, translate: `-${centro(h).toFixed(1)}% calc(-100% - 0.5rem)` }}>
    {h} h · {valor === null ? "sin dato" : `${valor} ${unidad}`}
  </span>
);

/** Una marca del eje vertical. */
const Marca = ({ y, children }: { y: number; children: ReactNode }) => <span className="grafico__marca" style={{ top: `${y}%` }}>{children}</span>;

/** Una línea con su máximo y su mínimo. Donde falta una hora, se corta. `escala` es la de los tres días, para poder compararlos. */
function Linea({ clase, nombre, serie, escala, unidad = "", medida, mirada, burbuja }: {
  clase: string; nombre: string; serie: Serie; escala: number[]; unidad?: string; medida: string; mirada: number | null; burbuja: boolean;
}) {
  const valores = conocidos(serie);
  if (valores.length === 0) return null;
  const [piso, techo] = [Math.min(...escala), Math.max(...escala)];
  const [menor, mayor] = [Math.min(...valores), Math.max(...valores)];
  const alto = (v: number) => 100 - ((v - piso + 1) / (techo - piso + 2)) * 100;
  const camino = serie.map((v, h) => (v === null ? "" : `${h > 0 && serie[h - 1] !== null ? "L" : "M"}${centro(h).toFixed(2)} ${alto(v).toFixed(2)}`)).join("");
  const punto = (h: number, extra = "") => <i className={`grafico__punto ${extra}`} style={{ left: `${centro(h)}%`, top: `${alto(serie[h]!)}%` }} />;
  const marcado = (v: number, corrido: string) => {
    const h = serie.indexOf(v);
    return (
      <>
        {punto(h)}
        <span className="grafico__valor" style={{ left: `${centro(h)}%`, top: `${alto(v)}%`, translate: `${lado(h)} ${corrido}` }}>{v}{unidad}</span>
      </>
    );
  };
  return (
    <div className={`grafico__serie ${clase}`} data-serie={clase}>
      <p className="grafico__nombre">{nombre}</p>
      <div className="grafico__linea" aria-hidden="true">
        {[...new Set([techo, Math.round((piso + techo) / 2), piso])].map((v) => <Marca key={v} y={alto(v)}>{v}{unidad}</Marca>)}
        <svg viewBox="0 0 100 100" preserveAspectRatio="none"><path d={camino} vectorEffect="non-scaling-stroke" /></svg>
        {marcado(mayor, "-135%")}
        {menor !== mayor && marcado(menor, "35%")}
        {mirada !== null && serie[mirada] !== null && punto(mirada, "grafico__punto--mirado")}
        {burbuja && mirada !== null && <Burbuja h={mirada} y={serie[mirada] === null ? 50 : alto(serie[mirada])} valor={serie[mirada]} unidad={medida} />}
      </div>
    </div>
  );
}

export function GraficosDelDia({ fecha, todas, ahora }: { fecha: string; todas: HoraPronostico[]; ahora: number }) {
  const [mirada, mirar] = useState<number | null>(null);
  // Qué gráfico se está mirando; con las flechas, los tres.
  const [elegida, elegir] = useState<string | null>(null);
  const zona = useRef<HTMLDivElement>(null);
  // Con el dedo la burbuja queda puesta: se va al tocar afuera.
  useEffect(() => {
    if (mirada === null) return;
    const afuera = (e: Event) => { if (!zona.current?.contains(e.target as Node)) mirar(null); };
    document.addEventListener("pointerdown", afuera);
    return () => document.removeEventListener("pointerdown", afuera);
  }, [mirada]);
  const conBurbuja = (serie: string) => elegida === null || elegida === serie;
  const porHora = new Map(todas.filter((h) => h.hora.startsWith(fecha)).map((h) => [Number(h.hora.slice(11, 13)), h]));
  const serie = (de: (h: HoraPronostico) => number | null | undefined): Serie => HORAS.map((h) => { const dato = porHora.get(h); return (dato && de(dato)) ?? null; });
  const escala = (de: (h: HoraPronostico) => number | null | undefined) => todas.map(de).filter((v) => v != null);
  const temps = serie((h) => h.temp_c);
  const probs = serie((h) => h.prob_lluvia);
  const vientos = serie((h) => h.viento_kmh);
  const [hayTemp, hayProb, hayViento] = [temps, probs, vientos].map(conocidos);
  if (hayTemp.length + hayProb.length + hayViento.length === 0) return <p className="suave">No están los datos por hora de este día.</p>;

  const probMax = Math.max(...hayProb, 0);
  const horaProb = probs.indexOf(probMax);
  const aEstaHora = (ahora - Date.parse(`${fecha}T00:00:00-03:00`)) / 36e5;
  const resumen = [
    hayTemp.length && `temperatura de ${Math.min(...hayTemp)} a ${Math.max(...hayTemp)} grados, máxima a las ${temps.indexOf(Math.max(...hayTemp))} h`,
    hayProb.length && `probabilidad de lluvia de hasta ${probMax} %${probMax > 0 ? `, a las ${horaProb} h` : ""}`,
    hayViento.length && `viento de ${Math.min(...hayViento)} a ${Math.max(...hayViento)} km/h, máximo a las ${vientos.indexOf(Math.max(...hayViento))} h`,
  ].filter(Boolean).join("; ");

  const alPuntero = (e: PointerEvent<HTMLDivElement>) => {
    const caja = e.currentTarget.getBoundingClientRect();
    const serie = (e.target as Element).closest<HTMLElement>("[data-serie]")?.dataset.serie;
    if (serie) elegir(serie);
    if (caja.width > 0) mirar(Math.min(23, Math.max(0, Math.floor(((e.clientX - caja.left) / caja.width) * 24))));
  };
  const alTeclado = (e: KeyboardEvent) => {
    const paso = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!paso) return;
    e.preventDefault();
    elegir(null);
    mirar(Math.min(23, Math.max(0, mirada === null ? 12 : mirada + paso)));
  };
  const leer = (v: number | null, unidad: string) => <span>{v === null ? "—" : `${v} ${unidad}`}</span>;

  return (
    <div className="grafico">
      <p className="solo-lector" role="status">
        {mirada !== null && (
          <><b>{mirada} h</b> {leer(temps[mirada], "°C")} {leer(probs[mirada], "%")} {hayViento.length > 0 && leer(vientos[mirada], "km/h")}</>
        )}
      </p>
      <div ref={zona} className="grafico__zona" tabIndex={0} role="group" onPointerMove={alPuntero} onPointerDown={alPuntero}
        onPointerLeave={(e) => { if (e.pointerType === "mouse") mirar(null); }} onPointerCancel={() => mirar(null)}
        onKeyDown={alTeclado} onBlur={() => mirar(null)} aria-label={`Por hora: ${resumen}. Con las flechas se lee cada hora.`}>
        <Linea clase="grafico__serie--temp" nombre="Temperatura" serie={temps} escala={escala((h) => h.temp_c)} unidad="°" medida="°C" mirada={mirada}
          burbuja={conBurbuja("grafico__serie--temp")} />
        <div className="grafico__serie grafico__serie--lluvia" data-serie="grafico__serie--lluvia">
          <p className="grafico__nombre">Prob. de lluvia</p>
          <div className="grafico__lluvia" aria-hidden="true">
            {[100, 50, 0].map((v) => <Marca key={v} y={100 - v}>{v} %</Marca>)}
            {probs.map((p, h) => <i key={h} style={{ height: `${p ?? 0}%` }} className={h === mirada ? "grafico__mirada" : undefined} />)}
            {probMax > 0 && <span className="grafico__valor" style={{ left: `${centro(horaProb)}%`, top: `${100 - probMax}%`, translate: `${lado(horaProb)} -110%` }}>{probMax} %</span>}
            {mirada !== null && conBurbuja("grafico__serie--lluvia") && <Burbuja h={mirada} y={100 - (probs[mirada] ?? 50)} valor={probs[mirada]} unidad="%" />}
          </div>
        </div>
        <Linea clase="grafico__serie--viento" nombre="Viento (km/h)" serie={vientos} escala={escala((h) => h.viento_kmh)} medida="km/h"
          mirada={mirada} burbuja={conBurbuja("grafico__serie--viento")} />
        {mirada === null && aEstaHora >= 0 && aEstaHora < 24 && (
          <>
            <i className="grafico__ahora" style={{ left: `${(aEstaHora / 24) * 100}%` }} />
            {/* A la madrugada se corre, para no pisar "Temperatura". */}
            <span className="grafico__es-ahora" aria-hidden="true" style={{ left: `clamp(45%, ${(aEstaHora / 24) * 100}%, 92%)` }}>Ahora</span>
          </>
        )}
        {mirada !== null && <i className="grafico__guia" style={{ left: `${centro(mirada)}%` }} />}
      </div>
      <div className="grafico__horas" aria-hidden="true">{MARCAS.map((h) => <span key={h} style={{ left: `${(h / 24) * 100}%`, translate: h === 0 ? "0" : h === 24 ? "-100%" : "-50%" }}>{h}{h === 24 && " h"}</span>)}</div>
    </div>
  );
}
