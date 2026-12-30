// Los números que se guardan como NUMERIC viajan como texto ("12.5") y nunca pasan por number de JavaScript:
// se formatean y se normalizan como texto, para no perder precisión (importes en NUMERIC, nunca float).

const DECIMAL = /^-?\d+(\.\d+)?$/;

/**
 * Lo que escribió la persona, listo para mandar: sin espacios y con punto decimal.
 * Devuelve null si no es un número escrito de forma válida ("12", "12,5", "12.5", ",5").
 * Las reglas (mínimos, máximos) las aplica el backend, que es la única fuente de las validaciones.
 */
export function normalizarNumero(texto: string): string | null {
  let t = texto.trim().replace(/\s+/g, "");
  if (t === "") return null;
  // "1.000" o "1.500": el panel muestra así los miles, pero el bot y el backend toman el punto como decimal. Es
  // ambiguo, así que se rechaza: nunca se guarda en silencio otro número del que la persona quiso decir.
  if (esAmbiguo(t)) return null;
  // Con coma decimal, los puntos son de miles ("1.234,5"); sin coma, el punto es decimal.
  if (t.includes(",")) {
    if (t.includes(".") && !/^-?\d{1,3}(\.\d{3})+,\d*$/.test(t)) return null;
    t = t.replace(/\./g, "").replace(",", ".");
  }
  if (t.startsWith(".")) t = "0" + t;
  if (t.startsWith("-.")) t = "-0" + t.slice(1);
  return DECIMAL.test(t) ? t : null;
}

/** Punto seguido de exactamente 3 cifras, sin coma ("1.000", "12.500", "1.234.567"): ¿miles o decimales? */
export function esAmbiguo(texto: string): boolean {
  return /^-?\d{1,3}(\.\d{3})+$/.test(texto.trim().replace(/\s+/g, ""));
}

/** Lo que escribió la persona, listo para mandar, o el mensaje para mostrar junto al dato. */
export function leerNumero(texto: string, error: string): { ok: string } | { error: string } {
  if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
  const n = normalizarNumero(texto);
  return n === null ? { error } : { ok: n };
}

/** Suma números escritos como texto ("25.0", "12.5"), exacta y sin pasar por number. Devuelve texto con punto. */
export function sumarTextos(valores: string[]): string {
  const validos = valores.filter((v) => DECIMAL.test(v));
  const escala = Math.max(0, ...validos.map((v) => (v.split(".")[1] ?? "").length));
  let total = 0n;
  for (const v of validos) {
    const negativo = v.startsWith("-");
    const [entero, decimales = ""] = (negativo ? v.slice(1) : v).split(".");
    const n = BigInt(entero + decimales.padEnd(escala, "0"));
    total += negativo ? -n : n;
  }
  const negativo = total < 0n;
  const digitos = (negativo ? -total : total).toString().padStart(escala + 1, "0");
  const texto = escala ? `${digitos.slice(0, -escala)}.${digitos.slice(-escala)}` : digitos;
  return (negativo ? "-" : "") + texto;
}

/**
 * Multiplica números escritos como texto (con punto), exacta y sin pasar por number, y redondea a `decimales`
 * (mitad hacia arriba). Devuelve null si alguno no es un número. Solo para mostrar: los costos los calcula la base.
 */
export function multiplicarTextos(valores: string[], decimales: number): string | null {
  if (valores.length === 0 || !valores.every((v) => DECIMAL.test(v))) return null;
  let producto = 1n;
  let escala = 0;
  let negativo = false;
  for (const v of valores) {
    const neg = v.startsWith("-");
    const [entero, dec = ""] = (neg ? v.slice(1) : v).split(".");
    producto *= BigInt(entero + dec);
    escala += dec.length;
    negativo = negativo !== neg;
  }
  let n: bigint;
  if (escala > decimales) {
    const div = 10n ** BigInt(escala - decimales);
    n = (producto * 2n + div) / (2n * div);
  } else {
    n = producto * 10n ** BigInt(decimales - escala);
  }
  const digitos = n.toString().padStart(decimales + 1, "0");
  const texto = decimales ? `${digitos.slice(0, -decimales)}.${digitos.slice(-decimales)}` : digitos;
  return (negativo && n !== 0n ? "-" : "") + texto;
}

/** a menos b, exacta. */
export const restarTextos = (a: string, b: string): string => sumarTextos([a, b.startsWith("-") ? b.slice(1) : `-${b}`]);

/** a ÷ b (positivos), con `decimales` y la mitad hacia arriba. Solo para mostrar, como `multiplicarTextos`. */
export function partirTexto(a: string, b: string, decimales: number): string {
  const entero = (v: string) => { const [e, d = ""] = v.split("."); return { n: BigInt(e + d), escala: d.length }; };
  const x = entero(a), y = entero(b);
  const num = x.n * 10n ** BigInt(decimales + y.escala), den = y.n * 10n ** BigInt(x.escala);
  const digitos = ((num * 2n + den) / (den * 2n)).toString().padStart(decimales + 1, "0");
  return decimales ? `${digitos.slice(0, -decimales)}.${digitos.slice(-decimales)}` : digitos;
}

/** "1234.5" → "1.234,5". Formato argentino, sin pasar por number. */
export function formatearNumero(texto: string): string {
  if (!DECIMAL.test(texto)) return texto;
  const negativo = texto.startsWith("-");
  const [entero, decimales] = (negativo ? texto.slice(1) : texto).split(".");
  const miles = entero.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return (negativo ? "-" : "") + miles + (decimales ? "," + decimales : "");
}

/** Ha e importes sin ceros de más: "120.00" → "120", "12.50" → "12,5", "45.0000" → "45". */
export function formatearSinCeros(texto: string): string {
  return formatearNumero(DECIMAL.test(texto) && texto.includes(".") ? texto.replace(/\.?0+$/, "") : texto);
}

/** Los mm sin ",0" de más: "25.0" → "25", "12.5" → "12,5". */
export function formatearMm(texto: string): string {
  const t = texto.replace(/\.0+$/, "");
  return formatearNumero(t === "-0" ? "0" : t);
}

/** Hasta cuántos mm llega cada rango del pronóstico. */
const RANGOS_MM = [0, 2, 5, 10, 20, 50];

/** La lluvia que se espera, en un rango (pedido del 30/12/2026): "12.4" → "10-20 mm". Null si no hay dato. */
export function rangoLluvia(texto: string | null | undefined): string | null {
  if (texto == null || !DECIMAL.test(texto) || Number(texto) < 0) return null;
  const mm = Number(texto);
  if (mm === 0) return "0 mm";
  const n = RANGOS_MM.findIndex((hasta) => mm <= hasta);
  return n < 0 ? "más de 50 mm" : `${RANGOS_MM[n - 1]}-${RANGOS_MM[n]} mm`;
}

/** Un importe con su moneda, sin ceros de más: "2050.0000" en pesos → "$ 2.050"; "1.2500" en dólares → "US$ 1,25". */
export function formatearImporte(texto: string, moneda: "ARS" | "USD"): string {
  return `${moneda === "USD" ? "US$" : "$"} ${formatearSinCeros(texto)}`;
}

/** Un valor por ha, siempre con dos decimales (29/12/2026): "82.1" → "US$ 82,10". Donde va suelto se usa `porHa`, que dice la unidad. */
export const valorHa = (texto: string, moneda: "ARS" | "USD" = "USD"): string =>
  `${moneda === "USD" ? "US$" : "$"} ${formatearNumero(multiplicarTextos([texto], 2) ?? texto)}`;

/** "US$ 82,10 por ha": un costo por ha lleva siempre escrito que es por ha, para no confundirlo con el total (29/12/2026). */
export const porHa = (texto: string, moneda: "ARS" | "USD" = "USD"): string => `${valorHa(texto, moneda)} por ha`;

/** Un total, sin centavos (29/12/2026): "18474.30" → "US$ 18.474". Si no llega a 1 van los centavos: "US$ 0" es solo un cero real. */
export function enTotal(texto: string, moneda: "ARS" | "USD" = "USD"): string {
  const entero = multiplicarTextos([texto], 0) ?? texto;
  return formatearImporte(Number(entero) === 0 && Number(texto) !== 0 ? texto : entero, moneda);
}
