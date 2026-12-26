import { useState } from "react";
import type { ResultadoProducto } from "../../api/tipos";
import { Aviso, Dialogo } from "../../ui/comunes";
import { BuscadorProducto, ETIQUETA_UNIDAD } from "../labores/Insumos";

/** Lo que se pulveriza va en litros o en kilos; una semilla o lo que va por unidad no entra en una orden. */
export const enLitrosOKilos = (p: Pick<ResultadoProducto, "unidad">) => p.unidad === "l" || p.unidad === "kg";
const NO_VA = (p: ResultadoProducto) => `${p.nombre} se cuenta en ${ETIQUETA_UNIDAD[p.unidad]}: en una orden van productos en litros o en kilos.`;

/** Un producto que no está en la lista del establecimiento: se busca en el catálogo o se da de alta. Al tocarlo, entra. */
export function BuscarInsumo({ soloOrden, yaEsta, alElegir, alCerrar }: {
  /** Solo lo que puede ir en una orden para el plaguero. */
  soloOrden: boolean;
  yaEsta: (p: ResultadoProducto) => boolean;
  alElegir: (p: ResultadoProducto) => void;
  alCerrar: () => void;
}) {
  const [noVa, setNoVa] = useState<string | null>(null);
  // Mientras se da de alta un producto, los botones son los de esa alta.
  const [creando, setCreando] = useState(false);
  // Cambia para empezar la búsqueda de nuevo.
  const [busqueda, setBusqueda] = useState(0);
  const sirve = (p: ResultadoProducto) => !soloOrden || enLitrosOKilos(p);

  function elegir(p: ResultadoProducto) {
    if (sirve(p)) return alElegir(p);
    setCreando(false);
    setNoVa(NO_VA(p));
    setBusqueda(busqueda + 1);
  }

  return (
    <Dialogo titulo="Buscar un producto" alCerrar={alCerrar}>
      {noVa && <Aviso tipo="atencion">{noVa}</Aviso>}
      <BuscadorProducto key={busqueda} admite={(p) => sirve(p) && !yaEsta(p)} alElegir={elegir} alCrearNuevo={setCreando}
        porQueNo={(p) => (sirve(p) ? `${p.nombre} ya está puesto.` : NO_VA(p))} />
      {!creando && <div className="botones dialogo__botones"><button type="button" className="boton" onClick={alCerrar}>Cancelar</button></div>}
    </Dialogo>
  );
}
