import type { ReactNode } from "react";
import type { Cielo } from "../../api/tipos";

// Dibujos propios del pronóstico (30/12/2026): figuras llenas, para que se reconozcan chicas sobre la franja celeste. Los colores
// salen de estilos.css: --sol, --gota y --borde-dibujo, que es el del fondo y separa la nube de lo que tapa.

const Nube = ({ color = "#fff" }: { color?: string }) => (
  <path d="M13 37a8.5 8.5 0 0 1-1-16.9A12 12 0 0 1 35 18.2 9.5 9.5 0 0 1 35.5 37z" fill={color} />
);

const NubeDelante = ({ y = 6, borde = 4 }: { y?: number; borde?: number }) => (
  <g transform={`translate(-2 ${y})`}>
    <g stroke="var(--borde-dibujo)" strokeWidth={borde}><Nube /></g>
    <Nube />
  </g>
);

function Sol({ x = 24, y = 24, r = 10.5, rayos = [0, 1, 2, 3, 4, 5, 6, 7] }: { x?: number; y?: number; r?: number; rayos?: number[] }) {
  const punta = (rayo: number, lejos: number) => {
    const angulo = (rayo * Math.PI) / 4;
    return `${(x + (r + lejos) * Math.cos(angulo)).toFixed(1)} ${(y + (r + lejos) * Math.sin(angulo)).toFixed(1)}`;
  };
  return (
    <>
      <circle cx={x} cy={y} r={r} fill="var(--sol)" />
      <path d={rayos.map((n) => `M${punta(n, 3.5)}L${punta(n, 8.5)}`).join("")} stroke="var(--sol)" strokeWidth="3.2" strokeLinecap="round" />
    </>
  );
}

const Luna = ({ donde }: { donde: string }) => (
  <path transform={donde} d="M29 6A18 18 0 1 0 42 31 15 15 0 0 1 29 6z" fill="#f3e7b3" />
);

const DIBUJOS: Record<Cielo, [string, ReactNode]> = {
  sol: ["Sol", <Sol />],
  solnube: ["Sol con nubes", <><Sol x={31} y={17} r={8} rayos={[0, 5, 6, 7]} /><NubeDelante borde={5} /></>],
  nube: ["Nublado", <><g transform="translate(9 -5) scale(.86)"><Nube color="#d3e8ef" /></g><NubeDelante y={5} /></>],
  lluvia: ["Lluvia", (
    <>
      <g transform="translate(0 -5)"><Nube /></g>
      <path d="M14 36l-3 8M24 36l-3 8M34 36l-3 8" stroke="var(--gota)" strokeWidth="4" strokeLinecap="round" />
    </>
  )],
  tormenta: ["Tormenta", (
    <>
      <g transform="translate(0 -5)"><Nube /></g>
      <path d="M12 36l-3 8M37 36l-3 8" stroke="var(--gota)" strokeWidth="4" strokeLinecap="round" />
      <path d="M26.5 25.5L17.5 37h5.5l-2.5 9.5L30.5 34h-6z" fill="var(--sol)" stroke="var(--borde-dibujo)" strokeWidth="2" strokeLinejoin="round" paintOrder="stroke" />
    </>
  )],
  luna: ["Noche despejada", <Luna donde="translate(0 1)" />],
  nubenoche: ["Noche nublada", <><Luna donde="translate(13 0) scale(.72)" /><NubeDelante /></>],
};

/** Sin dato, o con uno que este panel no conoce, no se dibuja nada. */
export function DibujoCielo({ cielo }: { cielo?: Cielo | null }) {
  const dibujo = cielo ? DIBUJOS[cielo] : undefined;
  if (!dibujo) return null;
  return <svg className="cielo" viewBox="0 0 48 48" fill="none" role="img" aria-label={dibujo[0]}>{dibujo[1]}</svg>;
}

export const Solcito = () => <svg className="solcito" width="19" height="19" viewBox="0 0 48 48" fill="none" aria-hidden="true"><Sol /></svg>;

export const Gota = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2c4 6 7 9 7 13a7 7 0 0 1-14 0c0-4 3-7 7-13z" /></svg>
);

const RUMBOS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"];

/** El rumbo dice de dónde viene el viento; la flecha apunta hacia dónde va. */
export function FlechaViento({ rumbo }: { rumbo: string | null }) {
  const n = RUMBOS.indexOf(rumbo ?? "");
  if (n < 0) return null;
  return (
    <svg className="flecha-viento" width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" style={{ rotate: `${(n * 22.5 + 180) % 360}deg` }}>
      <path d="M12 2l7 9h-4.5v11h-5V11H5z" />
    </svg>
  );
}

export const Punta = ({ hacia, lado }: { hacia: "izquierda" | "derecha"; lado: number }) => (
  <svg width={lado} height={lado} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={hacia === "derecha" ? "M9 5l7 7-7 7" : "M15 5l-7 7 7 7"} />
  </svg>
);
