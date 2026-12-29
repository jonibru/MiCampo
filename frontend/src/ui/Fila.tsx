import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Dibujo, type NombreDibujo } from "./dibujos";
import { Icono, type NombreIcono } from "./iconos";
import type { Surco } from "./surco";
import { useOrigen } from "./volver";

/**
 * El renglón que lleva a otra pantalla, el mismo en todo el panel: qué es, su aclaración y, a la derecha, el dato. Va adentro de una lista
 * `.filas`. `etiqueta` es lo que lee el lector de pantalla, si lo escrito no alcanza.
 */
export function Fila({ a, titulo, detalle, dato, dibujo, icono, surco, etiqueta }: {
  etiqueta?: string; a: string; titulo: string; detalle?: ReactNode; dato?: ReactNode; dibujo?: NombreDibujo; icono?: NombreIcono; surco?: Surco;
}) {
  const origen = useOrigen();
  return (
    <li>
      <Link className="fila" to={a} state={origen()} aria-label={etiqueta}>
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
