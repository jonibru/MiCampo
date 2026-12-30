import { useState, type KeyboardEvent, type PointerEvent } from "react";
import type { HoraPronostico } from "../../api/tipos";

// La temperatura y la probabilidad de lluvia de un día, hora por hora (pedido del 30/12/2026). Son dos gráficos con las mismas
// horas, uno arriba del otro: así cada uno tiene su escala. Al pasar el dedo o el cursor se lee la hora.

const HORAS = Array.from({ length: 24 }, (_, h) => h);
const MARCAS = [0, 6, 12, 18, 24];
const centro = (h: number) => ((h + 0.5) / 24) * 100;

/** Los tramos de la línea: donde falta una hora, se corta. */
function tramos(temps: (number | null)[], alto: (t: number) => number): string {
  return temps.map((t, h) => (t === null ? "" : `${h > 0 && temps[h - 1] !== null ? "L" : "M"}${centro(h).toFixed(2)} ${alto(t).toFixed(2)}`)).join("");
}

/** `escala`: la temperatura más baja y la más alta de los tres días, para poder compararlos. */
export function GraficoDelDia({ horas, escala: [piso, techo], ahora }: { horas: HoraPronostico[]; escala: [number, number]; ahora: number }) {
  const [mirada, mirar] = useState<number | null>(null);
  const porHora = new Map(horas.map((h) => [Number(h.hora.slice(11, 13)), h]));
  const temps = HORAS.map((h) => porHora.get(h)?.temp_c ?? null);
  const probs = HORAS.map((h) => porHora.get(h)?.prob_lluvia ?? null);
  const hay = temps.filter((t) => t !== null);
  const conProb = probs.filter((p) => p !== null);
  if (hay.length === 0 && conProb.length === 0) return null;

  const [frio, calor] = [Math.min(...hay), Math.max(...hay)];
  const alto = (t: number) => 100 - ((t - piso + 1) / (techo - piso + 2)) * 100;
  const horaMax = temps.indexOf(calor);
  const horaMin = temps.indexOf(frio);
  const probMax = Math.max(...conProb, 0);
  const inicio = horas.length ? Date.parse(`${horas[0].hora.slice(0, 10)}T00:00:00-03:00`) : 0;
  const aEstaHora = (ahora - inicio) / 36e5;
  const dato = mirada === null ? undefined : porHora.get(mirada);

  const alPuntero = (e: PointerEvent<HTMLDivElement>) => {
    const caja = e.currentTarget.getBoundingClientRect();
    if (caja.width > 0) mirar(Math.min(23, Math.max(0, Math.floor(((e.clientX - caja.left) / caja.width) * 24))));
  };
  const alTeclado = (e: KeyboardEvent) => {
    const paso = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!paso) return;
    e.preventDefault();
    mirar(Math.min(23, Math.max(0, mirada === null ? 12 : mirada + paso)));
  };
  const punto = (h: number, clase = "") => <i className={`grafico__punto ${clase}`} style={{ left: `${centro(h)}%`, top: `${alto(temps[h]!)}%` }} />;
  // Contra los bordes, el número se corre para adentro.
  const lado = (h: number) => (h < 2 ? "0" : h > 21 ? "-100%" : "-50%");

  return (
    <div className="grafico">
      <p className="grafico__lectura" role="status">
        {mirada !== null && (
          <>
            <b>{mirada} h</b>
            <span>{dato?.temp_c ?? "—"}{dato?.temp_c != null && " °C"}</span>
            <span>Lluvia {dato?.prob_lluvia ?? "—"}{dato?.prob_lluvia != null && " %"}</span>
          </>
        )}
      </p>
      <div className="grafico__zona" tabIndex={0} role="group" onPointerMove={alPuntero} onPointerDown={alPuntero} onPointerLeave={() => mirar(null)}
        onKeyDown={alTeclado} onBlur={() => mirar(null)}
        aria-label={`Por hora: ${hay.length ? `temperatura de ${frio} a ${calor} grados, máxima a las ${horaMax} h. ` : ""}Probabilidad de lluvia de hasta ${probMax} %${probMax > 0 ? `, a las ${probs.indexOf(probMax)} h` : ""}. Con las flechas se lee cada hora.`}>
        {hay.length > 0 && (
          <>
            <p className="grafico__nombre grafico__nombre--temp">Temperatura</p>
            <div className="grafico__temp" aria-hidden="true">
              <svg viewBox="0 0 100 100" preserveAspectRatio="none"><path d={tramos(temps, alto)} vectorEffect="non-scaling-stroke" /></svg>
              {punto(horaMax)}
              <span className="grafico__valor" style={{ left: `${centro(horaMax)}%`, top: `${alto(calor)}%`, translate: `${lado(horaMax)} -135%` }}>{calor}°</span>
              {frio !== calor && (
                <>
                  {punto(horaMin)}
                  <span className="grafico__valor" style={{ left: `${centro(horaMin)}%`, top: `${alto(frio)}%`, translate: `${lado(horaMin)} 35%` }}>{frio}°</span>
                </>
              )}
              {mirada !== null && temps[mirada] !== null && punto(mirada, "grafico__punto--mirado")}
            </div>
          </>
        )}
        <p className="grafico__nombre grafico__nombre--lluvia">Prob. de lluvia</p>
        <div className="grafico__lluvia" aria-hidden="true">
          {probs.map((p, h) => <i key={h} style={{ height: `${p ?? 0}%` }} className={h === mirada ? "grafico__mirada" : undefined} />)}
          {probMax > 0 && <span className="grafico__valor" style={{ left: `${centro(probs.indexOf(probMax))}%`, top: `${100 - probMax}%`, translate: `${lado(probs.indexOf(probMax))} -110%` }}>{probMax} %</span>}
        </div>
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
