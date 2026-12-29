import { useId, useState, type ReactNode } from "react";
import { Icono } from "./iconos";

/** Algo que se abre ahí mismo al tocarlo: `cabeza` queda siempre a la vista y el detalle aparece debajo, sin mover la cabeza. */
export function Plegable({ cabeza, clase = "", children }: { cabeza: ReactNode; clase?: string; children: ReactNode }) {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  return (
    <>
      <button type="button" className={`plegable__boton ${clase}`.trim()} aria-expanded={abierto} aria-controls={id} onClick={() => setAbierto(!abierto)}>
        {cabeza}
        <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
      </button>
      <div id={id} className="plegable" data-abierto={abierto}>
        <div className="plegable__adentro">{abierto && <div className="plegable__detalle">{children}</div>}</div>
      </div>
    </>
  );
}
