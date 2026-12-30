import type { Ubicacion, ZonaLluvia } from "../tipos";
import { esObjeto, invalido } from "./comun";
import type { CampoSim, EstadoSim } from "./estado";

export function zonasDeUbicacion(campo: CampoSim, estado: EstadoSim): ZonaLluvia[] {
  if (campo.ubicacion) return [];
  return (campo.zonas ?? []).flatMap((id) => {
    const zona = estado.puntos.find((p) => p.id === id);
    return zona?.ubicacion ? [{ id, nombre: zona.nombre }] : [];
  });
}

/** Un punto en la Argentina, como preparar_ubicacion del backend. */
export function ubicacionValida(v: unknown): Ubicacion | Response | null {
  if (v == null) return null;
  if (!esObjeto(v) || typeof v.latitud !== "string" || typeof v.longitud !== "string") return invalido("Faltan la latitud y la longitud, como texto.", "ubicacion");
  const [lat, lon] = [v.latitud, v.longitud].map((x) => (x.trim() ? Number(x.replace(",", ".")) : NaN));
  if (!(lat >= -56 && lat <= -21 && lon >= -74 && lon <= -53)) return invalido("Ese punto no está en la Argentina. Fijate los números y los signos menos.", "ubicacion");
  return { latitud: String(Number(lat.toFixed(5))), longitud: String(Number(lon.toFixed(5))) };
}
