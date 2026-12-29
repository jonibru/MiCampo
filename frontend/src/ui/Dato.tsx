import type { ReactNode } from "react";
import { ErrorApi } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { Aviso, Hueco } from "./comunes";

// Un dato de una pantalla que junta varios (Inicio, Lotes, Lluvias): cada uno espera y falla por su lado.

export interface Consulta { isPending: boolean; isError: boolean; error: Error | null; data: unknown; refetch: () => unknown }

/** Se quedó sin señal y no había nada guardado para mostrar. */
export const esSinConexion = (c: Consulta) => falloSinDatos(c) && c.error instanceof ErrorApi && c.error.codigo === "sin_conexion";

/**
 * El error de una consulta, con su botón para probar de nuevo. Es el único aviso de este tipo en el panel: `children` cambia el
 * mensaje, `alReintentar` vuelve a pedir varias a la vez y `sinBoton` es para lo que no existe, donde probar de nuevo no sirve.
 */
export function AvisoReintentar({ consulta, children, alReintentar, sinBoton = false }: {
  consulta?: Pick<Consulta, "error" | "refetch">; children?: ReactNode; alReintentar?: () => void; sinBoton?: boolean;
}) {
  return (
    <Aviso tipo="error">
      {children ?? consulta?.error?.message}{" "}
      {!sinBoton && <button type="button" className="boton boton--chico" onClick={() => (alReintentar ? alReintentar() : void consulta?.refetch())}>Reintentar</button>}
    </Aviso>
  );
}

/** Mientras llega queda su lugar marcado, para que la pantalla no salte. Sin señal, el aviso va una sola vez, arriba de todo. */
export function Dato({ consulta, alto = 3, children }: { consulta: Consulta; alto?: number; children: ReactNode }) {
  if (esSinConexion(consulta)) return <p className="suave" style={{ margin: 0 }}>Sin datos por ahora.</p>;
  if (falloSinDatos(consulta)) return <AvisoReintentar consulta={consulta} />;
  if (consulta.isPending) return <Hueco alto={alto} />;
  return <>{children}</>;
}
