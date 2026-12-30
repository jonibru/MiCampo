import { AVISO_PRONOSTICO, FUENTE_PRONOSTICO } from "../pronostico";
import type { Cielo, DiaPronostico, FranjaPronostico, HoraPronostico, PronosticoLugar, PuntoLluvia } from "../tipos";
import { sumarDias } from "../../util/fechas";
import { horaArgentina } from "./comun";
import type { CampoSim, EstadoSim } from "./estado";
import { zonasDeUbicacion } from "./ubicacion";

const EJEMPLOS: Omit<DiaPronostico, "fecha">[] = [
  {
    lluvia_mm: "12.4", prob_lluvia: 80, viento_min_kmh: 8, viento_max_kmh: 22, rafaga_max_kmh: 38, viento_direccion: "NE", temp_min_c: 21, temp_max_c: 34, humedad_min: 38, humedad_max: 95,
    cielo: "tormenta", cielo_noche: "lluvia", horas_sol: 8,
  },
  {
    lluvia_mm: "3.2", prob_lluvia: 45, viento_min_kmh: 9, viento_max_kmh: 16, rafaga_max_kmh: 27, viento_direccion: "E", temp_min_c: 20, temp_max_c: 30, humedad_min: 55, humedad_max: 97,
    cielo: "lluvia", cielo_noche: "nubenoche", horas_sol: 7,
  },
  {
    lluvia_mm: "0", prob_lluvia: 5, viento_min_kmh: 6, viento_max_kmh: 12, rafaga_max_kmh: null, viento_direccion: "SE", temp_min_c: 18, temp_max_c: 28, humedad_min: 33, humedad_max: 80,
    cielo: "sol", cielo_noche: "luna", horas_sol: 13,
  },
];

type Delta = [string, string, NonNullable<FranjaPronostico["delta_t_estado"]>];

/** Las 8 franjas de cada ejemplo: suman los mm del día, y su máximo de probabilidad, viento y ráfagas es el del día. El Delta T es el
 *  que calcula el backend con esa temperatura y esa humedad. */
const FRANJAS: {
  mm: string[]; prob: number[]; viento: number[]; rafaga: (number | null)[]; rumbo: string[]; cielo: Cielo[];
  humedad: ([number, number] | null)[]; delta: (Delta | null)[];
}[] = [
  {
    mm: ["0", "0", "0", "0", "0", "2.1", "7.8", "2.5"], prob: [5, 5, 10, 15, 35, 60, 80, 70],
    viento: [8, 9, 11, 14, 18, 22, 19, 12], rafaga: [14, 15, 18, 22, 29, 38, 34, 21], rumbo: ["N", "N", "N", "NNE", "NE", "NE", "NE", "ENE"],
    cielo: ["luna", "luna", "sol", "solnube", "nube", "lluvia", "tormenta", "lluvia"],
    humedad: [[78, 82], [82, 84], [62, 84], [45, 62], [38, 45], [38, 55], [55, 92], [92, 95]],
    delta: [
      ["2.2", "2.9", "bueno"], ["1.9", "2.2", "bajo"], ["1.9", "5.4", "bajo"], ["5.4", "9.3", "cuidado"],
      ["9.3", "11.2", "alto"], ["7", "11.2", "alto"], ["1.1", "7", "bajo"], ["0.6", "1.1", "bajo"],
    ],
  },
  {
    mm: ["2", "1.2", "0", "0", "0", "0", "0", "0"], prob: [45, 40, 20, 10, 10, 10, 5, 5],
    viento: [12, 10, 9, 11, 14, 16, 13, 9], rafaga: [20, 17, 15, 18, 23, 27, 22, 15], rumbo: ["ENE", "E", "E", "E", "E", "E", "ESE", "ESE"],
    cielo: ["lluvia", "lluvia", "nube", "solnube", "solnube", "solnube", "solnube", "nubenoche"],
    humedad: [[97, 97], [92, 97], [74, 92], [60, 74], [55, 60], [55, 62], [62, 72], [72, 80]],
    delta: [
      ["0.3", "0.4", "bajo"], ["0.3", "0.9", "bajo"], ["0.9", "3.4", "bajo"], ["3.4", "6", "bueno"],
      ["6", "7", "bueno"], ["5.4", "7", "bueno"], ["3.7", "5.4", "bueno"], ["2.5", "3.7", "bueno"],
    ],
  },
  {
    mm: Array(8).fill("0"), prob: [5, 5, 0, 0, 0, 0, 5, 5],
    viento: [7, 6, 7, 9, 11, 12, 10, 7], rafaga: [12, 11, 12, 15, null, 19, 16, 12], rumbo: Array(8).fill("SE"),
    cielo: ["luna", "luna", "sol", "sol", "sol", "sol", "sol", "luna"],
    humedad: [[70, 75], [75, 80], [52, 80], [36, 52], null, [33, 45], [45, 60], [60, 68]],
    delta: [
      ["2.8", "3.6", "bueno"], ["2.2", "2.8", "bueno"], ["2.2", "6.4", "bueno"], ["6.4", "9.9", "cuidado"],
      null, ["7.9", "10.7", "alto"], ["5.2", "7.9", "bueno"], ["3.9", "5.2", "bueno"],
    ],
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
    cielo: f.cielo[n], humedad_min: f.humedad[n]?.[0] ?? null, humedad_max: f.humedad[n]?.[1] ?? null,
    delta_t_min: f.delta[n]?.[0] ?? null, delta_t_max: f.delta[n]?.[1] ?? null, delta_t_estado: f.delta[n]?.[2] ?? null,
  }));
}

/** Las 24 horas, a tono con las franjas: la temperatura va de una punta a la otra y cada franja reparte su lluvia. */
function horasDe(fecha: string, i: number): HoraPronostico[] {
  const { temp_min_c, temp_max_c } = EJEMPLOS[i];
  return Array.from({ length: 24 }, (_, h) => {
    const n = Math.floor(h / 3);
    const calor = CALOR[n] + ((CALOR[n + 1] - CALOR[n]) * (h % 3)) / 3;
    const { prob: probs, viento } = FRANJAS[i];
    const prob = probs[n];
    const vecino = viento[n + (h % 3) - 1] ?? viento[n];
    return {
      hora: `${fecha}T${String(h).padStart(2, "0")}:00:00-03:00`, temp_c: Math.round(temp_min_c! + (temp_max_c! - temp_min_c!) * calor),
      prob_lluvia: h % 3 === 1 ? prob : Math.round(prob * 0.85), lluvia_mm: (Number(FRANJAS[i].mm[n]) / 3).toFixed(1),
      viento_kmh: Math.min(viento[n], Math.round((viento[n] + vecino) / 2)),
    };
  });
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
    horas: dias.flatMap((d, i) => horasDe(d.fecha, i)),
    delta_t_limites: { minimo: 2, bueno_hasta: 8, maximo: 10 },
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
