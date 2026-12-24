import type { UnidadInsumo, UnidadProducto } from "../api/tipos";

// ¿Para cuántas ha alcanza lo que hay? (pedido del 24/12/2026). Es una cuenta para decidir: no carga nada ni mueve el
// stock. Va con enteros, sin pasar por number: siempre redondea para el lado seguro (las ha para abajo, lo que falta
// para arriba, y las bolsas de a una entera).

/** Un número escrito con punto, como fracción de enteros. null si no es un número. */
function fraccion(texto: string): [bigint, bigint] | null {
  if (!/^-?\d+(\.\d+)?$/.test(texto)) return null;
  const [entero, dec = ""] = texto.replace("-", "").split(".");
  const n = BigInt(entero + dec);
  return [texto.startsWith("-") ? -n : n, 10n ** BigInt(dec.length)];
}

const arriba = (n: bigint, d: bigint) => (n + d - 1n) / d;

/** n/d como texto con `decimales`, para abajo o para arriba. Solo positivos. */
function decimal(n: bigint, d: bigint, decimales: number, haciaArriba: boolean): string {
  const escala = 10n ** BigInt(decimales);
  const digitos = (haciaArriba ? arriba(n * escala, d) : (n * escala) / d).toString().padStart(decimales + 1, "0");
  return decimales ? `${digitos.slice(0, -decimales)}.${digitos.slice(-decimales)}` : digitos;
}

export interface Insumo {
  /** Lo que hay, en la unidad del producto. */
  tenes: string;
  unidad: UnidadProducto;
  /** Cuánto va por ha, y en qué: las semillas se pueden decir en bolsas, kilos o semillas por ha. */
  dosis: string;
  por: UnidadInsumo;
  /** Lo que trae una bolsa, en kilos o en semillas según cómo se diga la dosis. */
  contenido?: string | null;
}

export interface Cobertura {
  /** Para cuántas ha da lo que hay, con un decimal. */
  alcanza: string;
  /** Lo que lleva hacer todas las ha. */
  necesita: string;
  /** Lo que falta para hacerlas; "0" si alcanza. */
  falta: string;
}

/** null si falta un dato o no es un número mayor que cero (lo que hay puede ser cero). */
export function cobertura(i: Insumo, ha: string): Cobertura | null {
  const tenes = fraccion(i.tenes), dosis = fraccion(i.dosis), sup = fraccion(ha);
  const contenido = i.por === i.unidad ? ([1n, 1n] as [bigint, bigint]) : fraccion(i.contenido ?? "");
  if (!tenes || !dosis || !sup || !contenido || tenes[0] < 0n || dosis[0] <= 0n || sup[0] <= 0n || contenido[0] <= 0n) return null;
  // Lo que se va por ha, en la unidad del producto: dosis / contenido.
  const n = dosis[0] * contenido[1], d = dosis[1] * contenido[0];
  const decimales = i.unidad === "bolsa" || i.unidad === "unidad" ? 0 : 2;
  const necesitaN = sup[0] * n, necesitaD = sup[1] * d;
  // Lo que falta, sobre un mismo denominador.
  const faltaN = necesitaN * tenes[1] - tenes[0] * necesitaD, faltaD = necesitaD * tenes[1];
  return {
    alcanza: decimal(tenes[0] * d, tenes[1] * n, 1, false),
    necesita: decimal(necesitaN, necesitaD, decimales, true),
    falta: faltaN <= 0n ? "0" : decimal(faltaN, faltaD, decimales, true),
  };
}

/** Lo que se usó por ha, con dos decimales, para proponer la dosis de la última vez. null si no se puede. */
export function porHa(cantidad: string, ha: string): string | null {
  const c = fraccion(cantidad), h = fraccion(ha);
  if (!c || !h || c[0] <= 0n || h[0] <= 0n) return null;
  // Redondeo común: es una propuesta que se puede corregir.
  const n = c[0] * h[1] * 100n, d = c[1] * h[0];
  const texto = ((n * 2n + d) / (2n * d)).toString().padStart(3, "0");
  return texto === "000" ? null : `${texto.slice(0, -2)}.${texto.slice(-2)}`.replace(/\.?0+$/, "");
}
