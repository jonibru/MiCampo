import { useId, useState, type ReactNode } from "react";
import { Icono, type NombreIcono } from "./iconos";

// La fila de una carga en las listas que se amplían: el Historial y el Gasoil.

export const quien = (c: { creado_por: { nombre: string | null }; origen: string }) =>
  `${c.creado_por.nombre ?? "otra persona"} · ${c.origen === "bot" ? "por WhatsApp" : "en el panel"}`;

/** Una fila que se amplía al tocarla: el resumen siempre a la vista (con un dato a la derecha, si lleva) y el detalle abajo. */
export function Ampliable({ icono, titulo, resumen, derecha, etiqueta, anulada = false, children }: {
  icono?: NombreIcono; titulo: string; resumen?: ReactNode; derecha?: ReactNode; etiqueta: string; anulada?: boolean; children: ReactNode;
}) {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  return (
    <li className={`carga${icono ? "" : " carga--sin-icono"}`} data-abierto={abierto} data-anulada={anulada || undefined}>
      <button type="button" className="carga__boton" aria-expanded={abierto} aria-controls={id} aria-label={anulada ? `${etiqueta}, anulada` : etiqueta}
        onClick={() => setAbierto(!abierto)}>
        {icono && <span className="menu__circulo menu__circulo--claro" data-icono={icono}><Icono nombre={icono} tamano={22} /></span>}
        <span className="carga__textos">
          <span className="lista__principal">{titulo}</span>
          {anulada && <span><span className="etiqueta etiqueta--alerta">Anulada</span></span>}
          {resumen && <span className="carga__donde">{resumen}</span>}
        </span>
        {derecha && <span className="carga__derecha">{derecha}</span>}
        <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
      </button>
      <div id={id} className="plegable" data-abierto={abierto}>
        <div className="plegable__adentro">
          {abierto && <div className="carga__detalle">{children}</div>}
        </div>
      </div>
    </li>
  );
}
