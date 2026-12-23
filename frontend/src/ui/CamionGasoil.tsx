/**
 * El camión de gasoil (pedido del 23/12/2026): el tanque va lleno hasta donde quedan litros a favor y se vacía con cada
 * entrega. `nivel`, de 0 a 100, lo calcula el backend contra lo que había a favor en la última compra. Los litros van
 * siempre escritos al lado: el dibujo solo acompaña.
 */
export function CamionGasoil({ nivel }: { nivel: number }) {
  const lleno = Math.min(100, Math.max(0, nivel));
  return (
    <svg className="camion" viewBox="0 0 320 128" role="img" aria-label={lleno === 0 ? "Camión de gasoil vacío" : `Camión de gasoil lleno al ${lleno} %`}>
      <path className="camion__suelo" d="M4 122h312" />
      {/* chasis y tapa del tanque */}
      <path className="camion__chasis" d="M14 88h290v10H14z" />
      <path className="camion__chasis" d="M96 8h36v12H96z" />
      {/* tanque: el hueco, el gasoil y el contorno con sus zunchos */}
      <clipPath id="camion-tanque"><rect x="10" y="18" width="212" height="70" rx="26" /></clipPath>
      <rect className="camion__hueco" x="10" y="18" width="212" height="70" rx="26" />
      <g clipPath="url(#camion-tanque)">
        <rect className="camion__gasoil" x="10" y="18" width="212" height="70" style={{ transform: `scaleY(${lleno / 100})` }} />
      </g>
      <path className="camion__zunchos" d="M66 19v68M116 19v68M166 19v68" />
      <rect className="camion__contorno" x="10" y="18" width="212" height="70" rx="26" />
      {/* cabina */}
      <path className="camion__cabina" d="M234 92V40a8 8 0 0 1 8-8h30a8 8 0 0 1 6.4 3.2L296 58h8a8 8 0 0 1 8 8v26z" />
      <path className="camion__vidrio" d="M248 44h20l12 17h-32z" />
      <path className="camion__luz" d="M304 72h8v9h-8z" />
      {[46, 82, 198, 274].map((x) => (
        <g key={x}>
          <circle className="camion__rueda" cx={x} cy="104" r="17" />
          <circle className="camion__llanta" cx={x} cy="104" r="7" />
        </g>
      ))}
    </svg>
  );
}
