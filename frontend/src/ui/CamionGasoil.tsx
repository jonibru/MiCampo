/**
 * El camión de gasoil (pedido del 23/12/2026): casi todo tanque, que va lleno hasta donde quedan litros a favor y se vacía
 * de derecha a izquierda con cada entrega. `nivel`, de 0 a 100, lo calcula el backend contra lo que había a favor en la
 * última compra. Los litros van siempre escritos al lado: el dibujo solo acompaña.
 */
export function CamionGasoil({ nivel }: { nivel: number }) {
  const lleno = Math.min(100, Math.max(0, nivel));
  // Con un resto mínimo se dibuja un 4 %: menos que eso lo tapa la punta redonda del tanque y se vería vacío.
  const ancho = lleno === 0 ? 0 : Math.max(4, lleno);
  return (
    <svg className="camion" viewBox="0 0 440 116" role="img" aria-label={lleno === 0 ? "Camión de gasoil vacío" : `Camión de gasoil lleno al ${lleno} %`}>
      <path className="camion__suelo" d="M4 112h432" />
      <path className="camion__chasis" d="M330 86h80v7h-80z" />
      <path className="camion__chasis" d="M92 5h28v10H92zM224 5h28v10h-28z" />
      {/* tanque: el hueco, el gasoil y el contorno con sus zunchos */}
      <clipPath id="camion-tanque"><rect x="6" y="12" width="340" height="78" rx="30" /></clipPath>
      <rect className="camion__hueco" x="6" y="12" width="340" height="78" rx="30" />
      <g clipPath="url(#camion-tanque)">
        <rect className="camion__gasoil" x="6" y="12" width="340" height="78" style={{ transform: `scaleX(${ancho / 100})` }} />
      </g>
      <path className="camion__zunchos" d="M74 13v76M142 13v76M210 13v76M278 13v76" />
      <rect className="camion__contorno" x="6" y="12" width="340" height="78" rx="30" />
      {/* cabina */}
      <path className="camion__cabina" d="M354 93V41a8 8 0 0 1 8-8h27a8 8 0 0 1 6.6 3.5L411 60h13a8 8 0 0 1 8 8v25z" />
      <path className="camion__vidrio" d="M366 44h20l11 16h-31z" />
      <path className="camion__luz" d="M424 74h8v9h-8z" />
      {[52, 82, 112, 326, 398].map((x) => (
        <g key={x}>
          <circle className="camion__rueda" cx={x} cy="98" r="13" />
          <circle className="camion__llanta" cx={x} cy="98" r="5" />
        </g>
      ))}
    </svg>
  );
}
