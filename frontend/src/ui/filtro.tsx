import { useLocation, useNavigate, useSearchParams } from "react-router-dom";

// Filtro de una lista que se abre desde una alerta de Inicio (crítica del 15/12; decisión del 17/12/2026: la lista
// filtrada, con un aviso de qué se ve y "Ver todos"). Va en la dirección (?ver=…) para que sobreviva a recargar.

/** El filtro pedido, si es uno de los válidos y está permitido; y cómo sacarlo sin perder el orden elegido, lo buscado ni el origen de "Volver". */
export function useFiltro<T extends string>(validos: readonly T[], permitido = true): [T | null, () => void] {
  const [parametros] = useSearchParams();
  const { pathname, state } = useLocation();
  const navegar = useNavigate();
  const pedido = parametros.get("ver");
  const filtro = permitido && pedido && (validos as readonly string[]).includes(pedido) ? (pedido as T) : null;
  const quedan = new URLSearchParams([...parametros].filter(([clave]) => clave === "orden" || clave === "buscar")).toString();
  return [filtro, () => navegar(pathname + (quedan && `?${quedan}`), { replace: true, state })];
}

/** El aviso arriba de una lista filtrada. */
export function FiltroActivo({ texto, alQuitar }: { texto: string; alQuitar: () => void }) {
  return (
    <div className="filtro" role="status">
      <span>{texto}</span>
      <button type="button" className="boton boton--chico" onClick={alQuitar}>Ver todos</button>
    </div>
  );
}
