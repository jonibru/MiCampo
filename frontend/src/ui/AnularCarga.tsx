import { useEffect, useRef, useState } from "react";
import type { AnulacionCarga, OrigenAnulacion } from "../api/tipos";
import { momento } from "../util/fechas";
import { Aviso, Dialogo, useUnaVez } from "./comunes";

/** " · por WhatsApp" o " · en el panel". El administrador ya va en el nombre (RF-42). */
export function desdeDonde(origen: OrigenAnulacion | null): string {
  return origen === "bot" ? " · por WhatsApp" : origen === "panel" ? " · en el panel" : "";
}

/** Los renglones de una carga anulada: quién, cuándo y por qué (RF-38). Solo le llegan al dueño. */
export function FilasAnulacion({ anulacion: a }: { anulacion?: AnulacionCarga }) {
  if (!a) return null;
  return (
    <>
      <tr><th scope="row">Anuló</th><td>{a.anulada_por.nombre ?? "otra persona"}{desdeDonde(a.origen)}</td></tr>
      <tr><th scope="row">Se anuló</th><td>{momento(a.anulada_en)}</td></tr>
      <tr><th scope="row">Motivo</th><td>{a.motivo ?? "Sin motivo"}</td></tr>
    </>
  );
}

/** Una anulación en curso: lo que necesita el diálogo de cualquier mutación `{ id, motivo }` (RF-13, RN-09). */
interface Anulacion {
  isPending: boolean;
  isError: boolean;
  error: Error | null;
  mutateAsync: (v: { id: string; motivo: string | null }) => Promise<unknown>;
}

/**
 * "¿Anular …?" con un motivo opcional. No se borra: queda registrada como anulada, con quién y cuándo. Lo usan las
 * cargas de gasoil y de desmonte; las lluvias tienen el suyo (Lluvias.tsx).
 */
export function DialogoAnularCarga({ titulo, id, anulacion, alCerrar, alAnular, detalle }: {
  titulo: string;
  id: string;
  anulacion: Anulacion;
  alCerrar: () => void;
  alAnular?: () => void;
  /** Lo que además pasa al anular, si no es obvio (por ejemplo, "las ha vuelven a ser de monte"). */
  detalle?: string;
}) {
  const [motivo, setMotivo] = useState("");
  const unaVez = useUnaVez();

  const confirmar = () =>
    unaVez(async () => {
      try {
        // Un motivo en blanco va nulo, nunca vacío.
        await anulacion.mutateAsync({ id, motivo: motivo.trim() || null });
        alAnular?.();
        alCerrar();
      } catch {
        /* el error se muestra abajo */
      }
    });

  return (
    <Dialogo titulo={titulo} alCerrar={alCerrar} bloqueado={anulacion.isPending}>
      <p className="suave">No se borra: queda registrada como anulada, con quién y cuándo.{detalle ? ` ${detalle}` : ""}</p>
      {anulacion.isError && <Aviso tipo="error">{anulacion.error?.message}</Aviso>}
      <div className="campo">
        <label htmlFor="motivo-anular">Motivo (opcional)</label>
        <input id="motivo-anular" value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Por ejemplo: estaba repetida" />
      </div>
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar} disabled={anulacion.isPending}>Volver</button>
        <button type="button" className="boton boton--principal boton--peligro" onClick={() => void confirmar()} disabled={anulacion.isPending}>
          {anulacion.isPending ? "Anulando…" : "Anular"}
        </button>
      </div>
    </Dialogo>
  );
}

/** "Listo: anulaste …": la fila anulada desaparece de la lista, y sin este aviso no se sabe si se anuló. */
export function AvisoAnulada({ texto }: { texto: string }) {
  const ref = useRef<HTMLDivElement>(null);
  // Puede quedar fuera de la vista si se anuló desde abajo de la lista.
  useEffect(() => ref.current?.scrollIntoView?.({ block: "nearest" }), [texto]);
  return (
    <div ref={ref}>
      <Aviso tipo="ok">{texto}</Aviso>
    </div>
  );
}
