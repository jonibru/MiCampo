import { AVISO_PRONOSTICO, FUENTE_PRONOSTICO } from "../pronostico";
import type { DiaPronostico, FranjaPronostico, PronosticoLugar, PuntoLluvia } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { horaArgentina } from "./comun";
import type { CampoSim, EstadoSim } from "./estado";
import { zonasDeUbicacion } from "./ubicacion";

const EJEMPLOS: Omit<DiaPronostico, "fecha">[] = [
  { lluvia_mm: "12.4", prob_lluvia: 80, viento_max_kmh: 22, rafaga_max_kmh: 38, viento_direccion: "NE", temp_min_c: 21, temp_max_c: 34 },
  { lluvia_mm: "3.2", prob_lluvia: 45, viento_max_kmh: 16, rafaga_max_kmh: 27, viento_direccion: "E", temp_min_c: 20, temp_max_c: 30 },
  { lluvia_mm: "0", prob_lluvia: 5, viento_max_kmh: 12, rafaga_max_kmh: null, viento_direccion: "SE", temp_min_c: 18, temp_max_c: 28 },
];

/** Las 8 franjas de cada ejemplo: suman los mm del día, y su máximo de probabilidad, viento y ráfagas es el del día. */
const FRANJAS: { mm: string[]; prob: number[]; viento: number[]; rafaga: (number | null)[]; rumbo: string[] }[] = [
  {
    mm: ["0", "0", "0", "0", "0", "2.1", "7.8", "2.5"], prob: [5, 5, 10, 15, 35, 60, 80, 70],
    viento: [8, 9, 11, 14, 18, 22, 19, 12], rafaga: [14, 15, 18, 22, 29, 38, 34, 21], rumbo: ["N", "N", "N", "NNE", "NE", "NE", "NE", "ENE"],
  },
  {
    mm: ["2", "1.2", "0", "0", "0", "0", "0", "0"], prob: [45, 40, 20, 10, 10, 10, 5, 5],
    viento: [12, 10, 9, 11, 14, 16, 13, 9], rafaga: [20, 17, 15, 18, 23, 27, 22, 15], rumbo: ["ENE", "E", "E", "E", "E", "E", "ESE", "ESE"],
  },
  {
    mm: Array(8).fill("0"), prob: [5, 5, 0, 0, 0, 0, 5, 5],
    viento: [7, 6, 7, 9, 11, 12, 10, 7], rafaga: [12, 11, 12, 15, null, 19, 16, 12], rumbo: Array(8).fill("SE"),
  },
];
/** Cuánto va de la mínima a la máxima a las 0, 3, 6… 24 h. */
const CALOR = [0.3, 0.1, 0, 0.45, 0.85, 1, 0.7, 0.45, 0.3];

function franjasDe(fecha: string, i: number): FranjaPronostico[] {
  const { temp_min_c, temp_max_c } = EJEMPLOS[i];
  const grados = CALOR.map((c) => Math.round(temp_min_c! + (temp_max_c! - temp_min_c!) * c));
  const alas = (h: number) => (h === 24 ? `${sumarDias(fecha, 1)}T00` : `${fecha}T${String(h).padStart(2, "0")}`) + ":00:00-03:00";
  const f = FRANJAS[i];
  return f.mm.map((mm, n) => ({
    desde: alas(n * 3), hasta: alas(n * 3 + 3), lluvia_mm: mm, prob_lluvia: f.prob[n], viento_max_kmh: f.viento[n], rafaga_max_kmh: f.rafaga[n],
    viento_direccion: f.rumbo[n], temp_min_c: Math.min(grados[n], grados[n + 1]), temp_max_c: Math.max(grados[n], grados[n + 1]),
  }));
}

function ejemplo(deQue: { campo: { id: string; nombre: string } } | { zona: { id: string; nombre: string } }, estado: EstadoSim): PronosticoLugar {
  const dias = EJEMPLOS.map((dia, i) => ({ ...dia, fecha: sumarDias(estado.hoy, i) }));
  return {
    estado: "listo",
    ...deQue,
    actualizado_en: horaArgentina(),
    desactualizado: false,
    dias,
    franjas: dias.flatMap((d, i) => franjasDe(d.fecha, i)).filter((f) => Date.parse(f.hasta) > Date.now()),
    fuente: FUENTE_PRONOSTICO,
    aviso: AVISO_PRONOSTICO,
  };
}

export function pronosticoSimulado(campo: CampoSim, estado: EstadoSim): PronosticoLugar {
  if (!campo.ubicacion && !zonasDeUbicacion(campo, estado).length) return { estado: "sin_ubicacion" };
  return ejemplo({ campo: { id: campo.id, nombre: campo.nombre } }, estado);
}

export const pronosticoDeZona = (zona: PuntoLluvia, estado: EstadoSim): PronosticoLugar =>
  zona.ubicacion ? ejemplo({ zona: { id: zona.id, nombre: zona.nombre } }, estado) : { estado: "sin_ubicacion" };
