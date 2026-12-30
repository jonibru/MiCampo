import { useId, useState, type ReactNode } from "react";
import type { Campo, Ubicacion } from "../api/tipos";

export const FORMATO_UBICACION = "Van la latitud y la longitud, por ejemplo -27.56853, -61.13742.";

export function textoUbicacion(punto?: Ubicacion | null): string {
  return punto ? `${punto.latitud}, ${punto.longitud}` : "";
}

export function origenUbicacion(campo: Campo): string | null {
  if (campo.ubicacion) return "Ubicación propia";
  const zonas = campo.ubicacion_heredada_de ?? [];
  if (zonas.length === 0) return null;
  const nombres = zonas.map((z) => z.nombre).join(" y ");
  return zonas.length === 1 ? `Ubicación heredada de ${nombres}` : `Ubicación heredada del punto medio entre ${nombres}`;
}

/** Coordenadas como las copia Google Maps. Null si está vacío, undefined si no son dos números. */
export function leerPunto(texto: string): Ubicacion | null | undefined {
  if (!texto.trim()) return null;
  const m = /^\(?\s*(-?\d+(?:[.,]\d+)?)(?:\s*[,;]\s*|\s+)(-?\d+(?:[.,]\d+)?)\s*\)?$/.exec(texto.trim().replace(/[−–]/g, "-"));
  return m ? { latitud: m[1].replace(",", "."), longitud: m[2].replace(",", ".") } : undefined;
}

export function CampoUbicacion({ rotulo = "Ubicación (opcional)", valor, cambiar, error, children }: {
  rotulo?: string;
  valor: string; cambiar: (v: string) => void; error?: string; children: ReactNode;
}) {
  const id = useId();
  const [buscando, setBuscando] = useState(false);
  const [fallo, setFallo] = useState(false);
  function usarLaMia() {
    setBuscando(true);
    setFallo(false);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => { cambiar(`${coords.latitude.toFixed(5)}, ${coords.longitude.toFixed(5)}`); setBuscando(false); },
      () => { setFallo(true); setBuscando(false); },
      { enableHighAccuracy: true, timeout: 20_000, maximumAge: 60_000 },
    );
  }
  return (
    <div className="campo">
      <label htmlFor={id}>{rotulo}</label>
      <input id={id} value={valor} onChange={(e) => cambiar(e.target.value)} autoComplete="off" placeholder="-27.56853, -61.13742"
        aria-invalid={!!error} aria-describedby={error ? `${id}-error` : `${id}-ayuda`} />
      {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
      {"geolocation" in navigator && (
        <button type="button" className="boton boton--chico" onClick={usarLaMia} disabled={buscando}>{buscando ? "Buscando…" : "Usar mi ubicación"}</button>
      )}
      {fallo && <span className="campo__error" role="alert">No se pudo obtener tu ubicación. Fijate que el celular la tenga prendida y permitida.</span>}
      <span id={`${id}-ayuda`} className="campo__ayuda">{children}</span>
    </div>
  );
}
