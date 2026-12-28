import { useCallback, useSyncExternalStore } from "react";
import { useQueryClient, type Query } from "@tanstack/react-query";
import { esDemasiados, esTransitorio } from "../api/consultas";
import { momentoRestaurado } from "../api/guardado";
import { hoy, ZONA } from "../util/fechas";

/**
 * La línea de arriba cuando lo que se ve no es lo último (pedido del 17/12/2026): al abrir, con lo guardado en el
 * celular, "Datos del 17/12 18:30 · actualizando…", que desaparece sola cuando llega lo nuevo; sin señal, en
 * amarillo y con Reintentar. Igual si se pasó el tope de pedidos y los reintentos no alcanzaron. Mira solo lo que está en pantalla.
 */
export function DatosGuardados() {
  const consultas = useQueryClient();
  const suscribir = useCallback((avisar: () => void) => consultas.getQueryCache().subscribe(avisar), [consultas]);
  // Un texto, para que React compare por valor y no vuelva a dibujar con cada respuesta.
  const estado = useSyncExternalStore(suscribir, () => calcular(consultas.getQueryCache().getAll()));
  if (!estado) return null;
  const [tipo, desde] = estado.split("|");
  const cuando = deCuando(Number(desde));
  if (tipo !== "actualizando") {
    return (
      <div className="datos-guardados datos-guardados--sin-conexion" role="status">
        <span>{tipo === "sin_conexion" ? "Sin conexión." : "No se pudo actualizar."} Datos {cuando}.</span>
        <button type="button" className="boton boton--chico" onClick={() => void consultas.refetchQueries({ type: "active" })}>
          Reintentar
        </button>
      </div>
    );
  }
  return <div className="datos-guardados" role="status">Datos {cuando} · actualizando…</div>;
}

/** "sin_conexion|<ms>", "sin_actualizar|<ms>", "actualizando|<ms>" o "" (no hay nada que avisar). */
function calcular(todas: Query[]): string {
  const restaurado = momentoRestaurado();
  let sinConexion = false;
  let sinActualizar = false;
  let desde = Infinity;
  for (const q of todas) {
    if (q.getObserversCount() === 0 || q.state.data === undefined) continue;
    const fallo = q.state.status === "error" && esTransitorio(q.state.error);
    const demasiados = q.state.status === "error" && esDemasiados(q.state.error);
    // Sin señal, TanStack no intenta: deja el pedido en pausa hasta que vuelva.
    const enPausa = q.state.fetchStatus === "paused";
    const vieja = q.state.dataUpdatedAt < restaurado && q.state.fetchStatus === "fetching";
    if (fallo || enPausa) sinConexion = true;
    if (demasiados) sinActualizar = true;
    if (fallo || demasiados || enPausa || vieja) desde = Math.min(desde, q.state.dataUpdatedAt);
  }
  if (desde === Infinity) return "";
  return `${sinConexion ? "sin_conexion" : sinActualizar ? "sin_actualizar" : "actualizando"}|${desde}`;
}

const hora = new Intl.DateTimeFormat("es-AR", { timeZone: ZONA, hour: "2-digit", minute: "2-digit", hour12: false });

/** "de hoy 18:30" o "del 17/12 18:30", en hora de Argentina. */
function deCuando(ms: number): string {
  const instante = new Date(ms);
  const dia = hoy(instante);
  if (dia === hoy()) return `de hoy ${hora.format(instante)}`;
  return `del ${Number(dia.slice(8, 10))}/${Number(dia.slice(5, 7))} ${hora.format(instante)}`;
}
