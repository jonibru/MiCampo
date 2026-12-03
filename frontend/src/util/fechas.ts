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

/** "hoy", "ayer" o la fecha corta. */
export function fechaRelativa(fecha: string, referencia: string = hoy()): string {
  if (fecha === referencia) return "hoy";
  if (fecha === sumarDias(referencia, -1)) return "ayer";
  return fechaCorta(fecha, referencia);
}
