// Estado en memoria de la API simulada: imita al backend para desarrollar y testear el panel sin él.
// Las reglas y los mensajes copian los de micampo/operaciones (bot y panel usan las mismas).
import { hoy, sumarDias } from "../../util/fechas";
import type { Origen, Rol, Visibilidad } from "../tipos";

export interface UsuarioSim {
  id: string;
  nombre: string;
  rol: Rol;
  activa: boolean;
}

export interface LluviaSim {
  id: string;
  fecha: string;
  /** Décimos de mm, entero: evita la coma flotante también en la simulación. */
  decimos: number;
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

export interface EstadoSim {
  establecimiento: { id: string; nombre: string; visibilidad_encargado: Visibilidad };
  usuarios: Record<string, UsuarioSim>;
  /** token → id de usuario */
  tokens: Record<string, string>;
  lluvias: LluviaSim[];
  /** "usuario:clave" → id de la carga: la clave contra duplicados (Idempotency-Key). */
  claves: Record<string, string>;
  hoy: string;
}

export const CUENTAS_PRUEBA: Record<string, string> = {
  "dueno@prueba.com": "sim-dueno",
  "encargado@prueba.com": "sim-encargado",
  "baja@prueba.com": "sim-baja",
};

let siguiente = 1;
export function nuevoId(): string {
  return `00000000-0000-4000-8000-${String(siguiente++).padStart(12, "0")}`;
}

export function estadoInicial(fechaHoy: string = hoy(), conLluvias = true): EstadoSim {
  const estado: EstadoSim = {
    establecimiento: { id: "est-1", nombre: "La Esperanza", visibilidad_encargado: "sin_costos" },
    usuarios: {
      "u-dueno": { id: "u-dueno", nombre: "Juan Pérez", rol: "dueno", activa: true },
      "u-encargado": { id: "u-encargado", nombre: "Pedro Gómez", rol: "encargado", activa: true },
      "u-baja": { id: "u-baja", nombre: "Ana Baja", rol: "encargado", activa: false },
    },
    tokens: { "sim-dueno": "u-dueno", "sim-encargado": "u-encargado", "sim-baja": "u-baja" },
    lluvias: [],
    claves: {},
    hoy: fechaHoy,
  };
  if (conLluvias) {
    const lluvia = (dias: number, decimos: number, origen: Origen, por: string): LluviaSim => ({
      id: nuevoId(), fecha: sumarDias(fechaHoy, -dias), decimos, origen, creado_por: por,
      creado_en: `${sumarDias(fechaHoy, -dias)}T20:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    estado.lluvias.push(lluvia(1, 250, "bot", "u-dueno"), lluvia(6, 125, "panel", "u-encargado"), lluvia(20, 400, "bot", "u-dueno"));
  }
  return estado;
}

// --- Números como texto <-> décimos enteros ---------------------------------------------------------------------

/** Como normalizar_mm del backend: un decimal, redondeo hacia arriba en la mitad. null si no es un número. */
export function aDecimos(texto: unknown): number | null {
  const t = String(texto ?? "").trim().replace(",", ".");
  const m = /^(-?)(\d+)(?:\.(\d*))?$/.exec(t) ?? /^(-?)()\.(\d+)$/.exec(t);
  if (!m) return null;
  const [, signo, entero, frac = ""] = m;
  let decimos = Number(entero || "0") * 10 + Number(frac[0] ?? "0");
  if (Number(frac[1] ?? "0") >= 5) decimos += 1;
  return signo ? -decimos : decimos;
}

export function deDecimos(decimos: number): string {
  const negativo = decimos < 0;
  const a = Math.abs(decimos);
  return `${negativo ? "-" : ""}${Math.floor(a / 10)}.${a % 10}`;
}
