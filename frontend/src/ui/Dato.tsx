import type { ReactNode } from "react";
import { ErrorApi } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { Aviso } from "./comunes";

// Un dato de una pantalla que junta varios (Inicio, Lotes, Lluvias): cada uno espera y falla por su lado.

export interface Consulta { isPending: boolean; isError: boolean; error: Error | null; data: unknown; refetch: () => unknown }

/** Se quedó sin señal y no había nada guardado para mostrar. */
export const esSinConexion = (c: Consulta) => falloSinDatos(c) && c.error instanceof ErrorApi && c.error.codigo === "sin_conexion";

/** El error de una consulta, con su botón para probar de nuevo. */
export function AvisoReintentar({ consulta }: { consulta: Consulta }) {
  return (
    <Aviso tipo="error">
      {consulta.error!.message}{" "}
      <button type="button" className="boton boton--chico" onClick={() => void consulta.refetch()}>Reintentar</button>
    </Aviso>
  );
}

/** Mientras llega queda su lugar marcado, para que la pantalla no salte. Sin señal, el aviso va una sola vez, arriba de todo. */
export function Dato({ consulta, alto = 3, children }: { consulta: Consulta; alto?: number; children: ReactNode }) {
  if (esSinConexion(consulta)) return <p className="suave" style={{ margin: 0 }}>Sin datos por ahora.</p>;
  if (falloSinDatos(consulta)) return <AvisoReintentar consulta={consulta} />;
  if (consulta.isPending) {
    return (
      <span className="hueco" role="status">
        <span className="solo-lector">Cargando…</span>
        {Array.from({ length: alto }, (_, i) => <span key={i} aria-hidden="true" />)}
      </span>
    );
  }
  return <>{children}</>;
}
