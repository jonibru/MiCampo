import { AVISO_PRONOSTICO, FUENTE_PRONOSTICO } from "../api/pronostico";
import type { FuentePronostico as Fuente } from "../api/tipos";

export function FuentePronostico({ fuente = FUENTE_PRONOSTICO, aviso = AVISO_PRONOSTICO }: {
  fuente?: Fuente;
  aviso?: string;
}) {
  return (
    <footer className="fuente-pronostico">
      <a href={fuente.url} target="_blank" rel="noreferrer">Powered by {fuente.nombre}</a>
      <p>{aviso}</p>
    </footer>
  );
}
