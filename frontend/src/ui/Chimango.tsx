import { useId } from "react";

/** Una rueda del camión, que gira cuando anda. */
const Rueda = ({ x }: { x: number }) => (
  <g className="chimango__giro">
    <circle cx={x} cy="138" r="12" className="chimango__rueda" />
    <circle cx={x} cy="138" r="6.5" className="chimango__llanta" />
    <path d={`M${x - 5} 138h10M${x} 133v10`} className="chimango__rayo" />
  </g>
);

/**
 * La espera al abrir el panel (rediseño del 29/12/2026): el grano sube por el chimango y cae en la tolva de un camión; cuando se llena, el
 * camión se va y entra otro vacío. Es decorativo: lo que se anuncia es el texto de al lado. Con "reducir movimiento" queda quieto.
 */
export function Chimango() {
  const recorte = `tolva-${useId().replace(/:/g, "")}`;
  return (
    <svg className="chimango" viewBox="0 0 320 160" aria-hidden="true" focusable="false">
      <defs><clipPath id={recorte}><path d="M127 80L189 50L243 80L234 121H136Z" /></clipPath></defs>
      <path d="M0 150H320V154H0Z" className="chimango__suelo" />
      <g className="chimango__chorro">
        <path d="M189 48V122" className="chimango__caida" />
        <path d="M189 48V122" className="chimango__caida chimango__caida--grano" />
      </g>
      {/* El camión va en dos partes, las dos con el mismo movimiento: el grano cae entre el fondo de la tolva y su borde */}
      <g className="chimango__camion">
        <path d="M127 80H243L234 121H136Z" className="chimango__fondo" />
        <g clipPath={`url(#${recorte})`}><path d="M100 92Q150 82 189 60Q222 82 270 92V200H100Z" className="chimango__carga" /></g>
      </g>
      <g className="chimango__camion">
        <path d="M127 80L136 121H234L243 80" className="chimango__tolva" />
        <path d="M163 84L166 119M207 84L204 119" className="chimango__tolva chimango__tolva--costilla" />
        <path d="M130 122H300V130H130Z" className="chimango__chasis" />
        <path d="M250 130V88Q250 80 258 80H277Q283 80 286 85L296 104Q302 106 302 113V130Z" className="chimango__cabina" />
        <path d="M250 118H302V130H250Z" className="chimango__cabina--abajo" />
        <path d="M264 87H277Q280 87 281 90L288 104H264Z" className="chimango__vidrio" />
        <path d="M296 110h6v7h-6z" className="chimango__faro" />
        <Rueda x={152} /><Rueda x={180} /><Rueda x={274} />
      </g>
      {/* El chimango: patas, rueda, la batea con el grano, el tubo con el sinfín y la boca */}
      <path d="M80 106L100 138L122 76" className="chimango__pata" />
      <circle cx="100" cy="138" r="12" className="chimango__rueda" />
      <circle cx="100" cy="138" r="6" className="chimango__llanta" />
      <path d="M10 132Q30 112 52 132Z" className="chimango__monton" />
      <path d="M30 142L180 32" className="chimango__tubo chimango__tubo--borde" />
      <path d="M30 142L180 32" className="chimango__tubo" />
      <path d="M34 139L176 35" className="chimango__sinfin" />
      <path d="M172 24Q198 18 198 40V52H180V44Z" className="chimango__boca" />
      <path d="M6 130H54L46 150H14Z" className="chimango__batea" />
    </svg>
  );
}
