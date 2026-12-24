import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Dibujo, type NombreDibujo } from "./dibujos";
import { Icono, type NombreIcono } from "./iconos";
import type { Surco } from "./surco";
import { useOrigen } from "./volver";

/** Un renglón que lleva a otra pantalla: qué es, su aclaración y, a la derecha, el dato. Va adentro de una lista `.filas`. */
export function Fila({ a, titulo, detalle, dato, dibujo, icono, surco }: {
  a: string; titulo: string; detalle?: ReactNode; dato?: ReactNode; dibujo?: NombreDibujo; icono?: NombreIcono; surco?: Surco;
}) {
  const origen = useOrigen();
  return (
    <li>
      <Link className="fila" to={a} state={origen()}>
        {dibujo && <Dibujo nombre={dibujo} />}
        {icono && <span className="menu__circulo" data-icono={icono}><Icono nombre={icono} tamano={22} /></span>}
        {surco && <span className={`punto surco--${surco}`} aria-hidden="true" />}
        <span className="fila__textos"><b>{titulo}</b>{detalle && <small>{detalle}</small>}</span>
        {dato && <span className="fila__dato numero">{dato}</span>}
        <span className="flecha"><Icono nombre="seguir" /></span>
      </Link>
    </li>
  );
}
