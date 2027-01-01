// Fechas locales de Argentina (America/Argentina/Buenos_Aires), en formato AAAA-MM-DD, sin depender de la zona
// horaria del celular. La fecha que vale es la que elige la persona; "hoy" lo decide igual el backend al guardar.

export const ZONA = "America/Argentina/Buenos_Aires";

const partes = new Intl.DateTimeFormat("en-CA", { timeZone: ZONA, year: "numeric", month: "2-digit", day: "2-digit" });

/** Hoy en Argentina, como AAAA-MM-DD. */
export function hoy(ahora: Date = new Date()): string {
  return partes.format(ahora); // en-CA da AAAA-MM-DD
}

/** Suma (o resta) días a una fecha AAAA-MM-DD. Se hace en UTC para no tropezar con cambios de hora. */
export function sumarDias(fecha: string, dias: number): string {
  const [a, m, d] = fecha.split("-").map(Number);
  const f = new Date(Date.UTC(a, m - 1, d + dias));
  return f.toISOString().slice(0, 10);
}

const DIAS = ["dom", "lun", "mar", "mié", "jue", "vie", "sáb"];

/** "mar 2/12" (y el año si no es el actual): corto y legible en el celular. */
export function fechaCorta(fecha: string, referencia: string = hoy()): string {
  const [a, m, d] = fecha.split("-").map(Number);
  const dia = DIAS[new Date(Date.UTC(a, m - 1, d)).getUTCDay()];
  const anio = a === Number(referencia.slice(0, 4)) ? "" : `/${a}`;
  return `${dia} ${d}/${m}${anio}`;
}

const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];

/** "2026-12" de una fecha AAAA-MM-DD. */
export function mesDe(fecha: string): string {
  return fecha.slice(0, 7);
}

/** Suma (o resta) meses a un mes AAAA-MM. */
export function sumarMeses(mes: string, meses: number): string {
  const [a, m] = mes.split("-").map(Number);
  const total = a * 12 + (m - 1) + meses;
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, "0")}`;
}

/** El mismo día, unos meses antes; si ese mes es más corto, su último día (31/8 menos 6 es 28/2). */
export function mesesAntes(fecha: string, meses: number): string {
  const mes = sumarMeses(mesDe(fecha), -meses);
  const mismoDia = `${mes}-${fecha.slice(8)}`;
  const ultimo = limitesDelMes(mes).hasta;
  return mismoDia > ultimo ? ultimo : mismoDia;
}

/** Primer y último día de un mes AAAA-MM. */
export function limitesDelMes(mes: string): { desde: string; hasta: string } {
  const desde = `${mes}-01`;
  return { desde, hasta: sumarDias(`${sumarMeses(mes, 1)}-01`, -1) };
}

/** "diciembre 2026". */
export function nombreMes(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return `${MESES[m - 1]} ${a}`;
}

/**
 * Las semanas del mes, de lunes a domingo, como en los calendarios de Argentina. Los huecos antes del 1 y después
 * del último día van en null.
 */
export function semanasDelMes(mes: string): (string | null)[][] {
  const { desde, hasta } = limitesDelMes(mes);
  const [a, m] = mes.split("-").map(Number);
  const corrimiento = (new Date(Date.UTC(a, m - 1, 1)).getUTCDay() + 6) % 7; // lunes = 0
  const dias: (string | null)[] = Array(corrimiento).fill(null);
  for (let f = desde; f <= hasta; f = sumarDias(f, 1)) dias.push(f);
  while (dias.length % 7) dias.push(null);
  const semanas: (string | null)[][] = [];
  for (let i = 0; i < dias.length; i += 7) semanas.push(dias.slice(i, i + 7));
  return semanas;
}

/** "hoy", "ayer" o la fecha corta. */
export function fechaRelativa(fecha: string, referencia: string = hoy()): string {
  if (fecha === referencia) return "hoy";
  if (fecha === sumarDias(referencia, -1)) return "ayer";
  return fechaCorta(fecha, referencia);
}

/** "Hoy", "Ayer" o "Hace 17 días". */
export function haceCuanto(fecha: string, referencia: string = hoy()): string {
  const dias = Math.round((Date.parse(referencia) - Date.parse(fecha)) / 86_400_000);
  return dias === 0 ? "Hoy" : dias === 1 ? "Ayer" : `Hace ${dias} días`;
}

const DIAS_LARGOS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];

/** "Jueves 3 de diciembre" (y el año si no es el actual). */
export function fechaLarga(fecha: string, referencia: string = hoy()): string {
  const [a, m, d] = fecha.split("-").map(Number);
  const dia = DIAS_LARGOS[new Date(Date.UTC(a, m - 1, d)).getUTCDay()];
  const anio = a === Number(referencia.slice(0, 4)) ? "" : ` de ${a}`;
  return `${dia[0].toUpperCase()}${dia.slice(1)} ${d} de ${MESES[m - 1]}${anio}`;
}

const reloj = new Intl.DateTimeFormat("es-AR", { timeZone: ZONA, hour: "2-digit", minute: "2-digit", hour12: false });

/** Un momento (ISO con zona) como "hoy, 14:20", "ayer, 19:42" o "mar 1/12, 08:05", en hora de Argentina. */
export function momento(iso: string, referencia: string = hoy()): string {
  const instante = new Date(iso);
  const dia = fechaRelativa(hoy(instante), referencia);
  return `${dia[0].toUpperCase()}${dia.slice(1)}, ${reloj.format(instante)}`;
}

/** El año agrícola va del 1/5 al 30/4: la campaña es el año en que empieza (2026 es la 2026/27). */
export function campanaDeFecha(fecha: string): number {
  return Number(fecha.slice(5, 7)) >= 5 ? Number(fecha.slice(0, 4)) : Number(fecha.slice(0, 4)) - 1;
}

/** "2026/27" para la campaña 2026. */
export function nombreCampana(campana: number): string {
  return `${campana}/${String(campana + 1).slice(2)}`;
}
