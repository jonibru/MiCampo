import type { ReactNode } from "react";
import type { Cielo } from "../../api/tipos";

// Los dibujos del cielo (30/12/2026), de línea como los íconos del panel: la nube es la misma de "Lluvias". El sol va en
// amarillo oscuro y las gotas en el azul de la lluvia; los colores salen de estilos.css.

const NUBE = "M9 23a5 5 0 0 1-.4-10A7.5 7.5 0 0 1 23 14.6 4.3 4.3 0 0 1 22.6 23z";
const Nube = ({ donde }: { donde?: string }) => <path transform={donde} d={NUBE} />;
const Sol = () => (
  <g className="cielo__sol">
    <circle cx="16" cy="16" r="5" />
    <path d="M16 4.5v3M16 24.5v3M4.5 16h3M24.5 16h3M7.9 7.9L10 10M22 22l2.1 2.1M7.9 24.1L10 22M22 10l2.1-2.1" />
  </g>
);
const LUNA = "M20.5 6.5a10 10 0 1 0 5.8 13.6 8.4 8.4 0 0 1-5.8-13.6z";

const DIBUJOS: Record<Cielo, [string, ReactNode]> = {
  sol: ["Sol", <Sol />],
  solnube: ["Sol con nubes", (
    <>
      <path className="cielo__sol" d="M15.6 10.2a4.6 4.6 0 0 1 8.6 3.6M20 3v2.4M28.5 11.6h-2.4M26.2 5.4l-1.7 1.7M13.8 5.4l1.7 1.7" />
      <Nube donde="translate(-1.5 4)" />
    </>
  )],
  nube: ["Nublado", <><path d="M15 8.4a6 6 0 0 1 11.3 2.1 3.9 3.9 0 0 1 .7 7.1" /><Nube donde="translate(-2 3.5)" /></>],
  lluvia: ["Lluvia", <><Nube donde="translate(0 -3)" /><path className="cielo__gotas" d="M11 23.5l-1.6 4M16.5 23.5l-1.6 4M22 23.5l-1.6 4" /></>],
  tormenta: ["Tormenta", <><Nube donde="translate(0 -3)" /><path className="cielo__sol" d="M17 21.5l-3 4h4l-3 4" /><path className="cielo__gotas" d="M10 23.5l-1.4 3.5M23 23.5l-1.4 3.5" /></>],
  luna: ["Noche despejada", <path d={LUNA} />],
  nubenoche: ["Noche nublada", <><path d="M18.6 9.6a6.3 6.3 0 0 1 4.6-5.8 5.4 5.4 0 0 0 5 7.8 6 6 0 0 1-2.4 2.6" /><Nube donde="translate(-1.5 4)" /></>],
};

/** Sin dato, o con uno que este panel no conoce, no se dibuja nada. */
export function DibujoCielo({ cielo }: { cielo?: Cielo | null }) {
  const dibujo = cielo ? DIBUJOS[cielo] : undefined;
  if (!dibujo) return null;
  return (
    <svg className="cielo" viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" role="img" aria-label={dibujo[0]}>
      {dibujo[1]}
    </svg>
  );
}

export const Solcito = () => (
  <svg className="solcito" width="20" height="20" viewBox="4 4 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><Sol /></svg>
);

const RUMBOS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"];

/** El rumbo dice de dónde viene el viento; la flecha apunta hacia dónde va. */
export function FlechaViento({ rumbo }: { rumbo: string | null }) {
  const n = RUMBOS.indexOf(rumbo ?? "");
  if (n < 0) return null;
  return (
    <svg className="flecha-viento" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"
      role="img" aria-label={`del ${rumbo}`} style={{ rotate: `${(n * 22.5 + 180) % 360}deg` }}>
      <path d="M12 21V4M5.5 10.5L12 4l6.5 6.5" />
    </svg>
  );
}
