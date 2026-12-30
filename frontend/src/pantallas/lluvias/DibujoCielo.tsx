import { useId, type ReactNode } from "react";
import type { Cielo } from "../../api/tipos";

// Dibujos propios del pronóstico (30/12/2026), sobre la banda azul: volumen con un degradado suave y trazos finos. --borde-dibujo
// es el color del fondo y separa la nube de lo que tapa.

const NUBE = "M12 35.5a7.6 7.6 0 0 1-.7-15.2 7.9 7.9 0 0 1 7.6-5.6 11 11 0 0 1 18.6 5.2 7.9 7.9 0 0 1-.9 15.6z";

function Nube({ pintura, donde }: { pintura: string; donde?: string }) {
  return <path transform={donde} d={NUBE} fill={pintura} stroke="var(--borde-dibujo)" strokeWidth="3" paintOrder="stroke" />;
}

function Sol({ x = 24, y = 24, r = 8.5, pintura }: { x?: number; y?: number; r?: number; pintura: string }) {
  const rayos = Array.from({ length: 12 }, (_, n) => {
    const angulo = (n * Math.PI) / 6;
    const punta = (lejos: number) => `${(x + (r + lejos) * Math.cos(angulo)).toFixed(1)} ${(y + (r + lejos) * Math.sin(angulo)).toFixed(1)}`;
    return `M${punta(3.2)}L${punta(n % 2 ? 6 : 8)}`;
  });
  return (
    <>
      <circle cx={x} cy={y} r={r} fill={pintura} />
      <path d={rayos.join("")} stroke="#f7c65a" strokeWidth="1.6" strokeLinecap="round" />
    </>
  );
}

const Luna = ({ donde, pintura }: { donde?: string; pintura: string }) => (
  <path transform={donde} d="M27.5 9.5A15 15 0 1 0 39.5 29 12.8 12.8 0 0 1 27.5 9.5z" fill={pintura} />
);

const GOTAS = "M15 38l-2.2 5.5M22 38l-3.4 8M29 38l-2.2 5.5M36 38l-3.4 8";
const Lluvia = ({ d = GOTAS }: { d?: string }) => <path d={d} stroke="var(--gota)" strokeWidth="2" strokeLinecap="round" />;

type Pinturas = Record<"nube" | "gris" | "sol" | "luna", string>;

const DIBUJOS: Record<Cielo, [string, (p: Pinturas) => ReactNode]> = {
  sol: ["Sol", (p) => <Sol pintura={p.sol} />],
  solnube: ["Sol con nubes", (p) => <><Sol x={31} y={17} r={7} pintura={p.sol} /><Nube donde="translate(-3 6)" pintura={p.nube} /></>],
  nube: ["Nublado", (p) => <><Nube donde="translate(14 0) scale(.78)" pintura={p.gris} /><Nube donde="translate(-3 5)" pintura={p.nube} /></>],
  lluvia: ["Lluvia", (p) => <><Nube donde="translate(0 -3)" pintura={p.nube} /><Lluvia /></>],
  tormenta: ["Tormenta", (p) => (
    <>
      <Nube donde="translate(0 -3)" pintura={p.gris} />
      <Lluvia d="M14 38l-2.2 5.5M36.5 38l-2.2 5.5" />
      <path d="M26 28l-6.5 9.5h4.6L22 46l7.8-10.8h-4.9L27.6 28z" fill={p.sol} />
    </>
  )],
  luna: ["Noche despejada", (p) => <Luna pintura={p.luna} />],
  nubenoche: ["Noche nublada", (p) => <><Luna donde="translate(12 -3) scale(.8)" pintura={p.luna} /><Nube donde="translate(-3 6)" pintura={p.nube} /></>],
};

const DEGRADADOS = { nube: ["#ffffff", "#c3d3dc"], gris: ["#c2d0d9", "#8fa5b2"], sol: ["#ffd978", "#f0a429"], luna: ["#f4efdc", "#cfc9ad"] };

/** Sin dato, o con uno que este panel no conoce, no se dibuja nada. */
export function DibujoCielo({ cielo }: { cielo?: Cielo | null }) {
  const id = useId();
  const dibujo = cielo ? DIBUJOS[cielo] : undefined;
  if (!dibujo) return null;
  const de = (que: string) => `${id}-${que}`;
  return (
    <svg className="cielo" viewBox="0 0 48 48" fill="none" role="img" aria-label={dibujo[0]}>
      <defs>
        {Object.entries(DEGRADADOS).map(([que, [arriba, abajo]]) => (
          <linearGradient key={que} id={de(que)} x1="0" y1="0" x2="0" y2="1"><stop offset=".25" stopColor={arriba} /><stop offset="1" stopColor={abajo} /></linearGradient>
        ))}
      </defs>
      {dibujo[1]({ nube: `url(#${de("nube")})`, gris: `url(#${de("gris")})`, sol: `url(#${de("sol")})`, luna: `url(#${de("luna")})` })}
    </svg>
  );
}

export const Solcito = () => (
  <svg className="solcito" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <circle cx="12" cy="12" r="4.2" /><path d="M12 2v2.4M12 19.6V22M2 12h2.4M19.6 12H22M4.9 4.9l1.7 1.7M17.4 17.4l1.7 1.7M4.9 19.1l1.7-1.7M17.4 6.6l1.7-1.7" />
  </svg>
);

export const Gota = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 2c4 6 7 9 7 13a7 7 0 0 1-14 0c0-4 3-7 7-13z" /></svg>
);

const RUMBOS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"];

/** El rumbo dice de dónde viene el viento; la flecha apunta hacia dónde va. */
export function FlechaViento({ rumbo }: { rumbo: string | null }) {
  const n = RUMBOS.indexOf(rumbo ?? "");
  if (n < 0) return null;
  return (
    <svg className="flecha-viento" width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" style={{ rotate: `${(n * 22.5 + 180) % 360}deg` }}>
      <path d="M12 2.5l7 18-7-4.2-7 4.2z" />
    </svg>
  );
}

export const Punta = ({ hacia, lado }: { hacia: "izquierda" | "derecha"; lado: number }) => (
  <svg width={lado} height={lado} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={hacia === "derecha" ? "M9 5l7 7-7 7" : "M15 5l-7 7 7 7"} />
  </svg>
);
