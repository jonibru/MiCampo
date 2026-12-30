import { AVISO_PRONOSTICO, FUENTE_PRONOSTICO } from "../pronostico";
import type { DiaPronostico, PronosticoCampo } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { horaArgentina } from "./comun";
import type { CampoSim, EstadoSim } from "./estado";
import { zonasDeUbicacion } from "./ubicacion";

const EJEMPLOS: Omit<DiaPronostico, "fecha">[] = [
  { lluvia_mm: "12.4", prob_lluvia: 80, viento_max_kmh: 22, rafaga_max_kmh: 38, viento_direccion: "NE", temp_min_c: 21, temp_max_c: 34 },
  { lluvia_mm: "3.2", prob_lluvia: 45, viento_max_kmh: 16, rafaga_max_kmh: 27, viento_direccion: "E", temp_min_c: 20, temp_max_c: 30 },
  { lluvia_mm: "0", prob_lluvia: 5, viento_max_kmh: 12, rafaga_max_kmh: null, viento_direccion: "SE", temp_min_c: 18, temp_max_c: 28 },
];

export function pronosticoSimulado(campo: CampoSim, estado: EstadoSim): PronosticoCampo {
  if (!campo.ubicacion && !zonasDeUbicacion(campo, estado).length) return { estado: "sin_ubicacion" };
  return {
    estado: "listo",
    campo: { id: campo.id, nombre: campo.nombre },
    actualizado_en: horaArgentina(),
    desactualizado: false,
    dias: EJEMPLOS.map((dia, i) => ({ ...dia, fecha: sumarDias(estado.hoy, i) })),
    fuente: FUENTE_PRONOSTICO,
    aviso: AVISO_PRONOSTICO,
  };
}
