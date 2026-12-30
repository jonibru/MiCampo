import { AVISO_PRONOSTICO, FUENTE_PRONOSTICO } from "../api/pronostico";
import type { FuentePronostico as Fuente } from "../api/tipos";
import { useCompu } from "./pantalla";

export function FuentePronostico({ fuente = FUENTE_PRONOSTICO, aviso = AVISO_PRONOSTICO }: {
  fuente?: Fuente;
  aviso?: string;
}) {
  const compu = useCompu();
  return (
    <footer className="fuente-pronostico">
      <a href={fuente.url} target="_blank" rel="noreferrer">Powered by {fuente.nombre}</a>
      {/* En el celular va plegado, para que no ocupe tanto (pedido del 30/12/2026). */}
      {compu ? <p>{aviso}</p> : (
        <details>
          <summary>Puede fallar</summary>
          <p>{aviso}</p>
        </details>
      )}
    </footer>
  );
}
