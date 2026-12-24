/**
 * El camión de gasoil (pedido del 23/12/2026, con el dibujo elegido el 24/12): el tanque va lleno hasta donde quedan litros
 * a favor y se vacía de derecha a izquierda con cada entrega. `nivel`, de 0 a 100, lo calcula el backend contra lo que
 * había a favor en la última compra. Los litros van siempre escritos al lado: el dibujo solo acompaña.
 */
export function CamionGasoil({ nivel }: { nivel: number }) {
  const lleno = Math.min(100, Math.max(0, nivel));
  // Con un resto mínimo se dibuja un 4 %: menos que eso lo tapa la punta redonda del tanque y se vería vacío.
  const parte = { transform: `scaleX(${(lleno === 0 ? 0 : Math.max(4, lleno)) / 100})` };
  return (
    <svg className="camion" viewBox="0 9 96 49" role="img" aria-label={lleno === 0 ? "Camión de gasoil vacío" : `Camión de gasoil lleno al ${lleno} %`}>
      <path fill="#dbe5d5" d="M3 52Q46 48 94 52Q50 58 3 52Z" />
      <path fill="#143f30" d="M12 35H90V46H12Z M16 12H28V16H16Z M45 12H54V16H45Z" />
      {/* El tanque: el hueco, el gasoil que queda y, por afuera, la franja y los zunchos */}
      <clipPath id="camion-tanque"><path d={TANQUE} /></clipPath>
      <path className="camion__vacio" d={TANQUE} />
      <g clipPath="url(#camion-tanque)">
        <rect className="camion__gasoil" fill="#25583d" x="5" y="15" width="60" height="26" style={parte} />
        <rect className="camion__brillo" fill="#48865a" x="5" y="17" width="60" height="14" style={parte} />
        <path fill="#efb93f" d="M5 29H65V34H5Z" />
        <path fill="#bcd19f" d="M18 15H20V41H18Z M49 15H51V41H49Z" />
      </g>
      <path className="camion__borde" d={TANQUE} />
      <path fill="#efac31" d="M67 20H80L90 34H93V44H67Z" />
      <path fill="#ffd56a" d="M67 20H80L90 34H67Z" />
      <path fill="#153c32" d="M72 23H79L85 32H72Z M87 38H93V41H87Z M66 43H94V46H66Z" />
      {[19, 36, 76].map((x) => (
        <g key={x}>
          <circle fill="#142f28" cx={x} cy="46" r="7" />
          <circle fill="#b9ccae" cx={x} cy="46" r="3" />
        </g>
      ))}
    </svg>
  );
}

const TANQUE = "M5 27Q5 15 14 15H56Q65 15 65 27V36Q65 41 57 41H12Q5 41 5 35Z";
