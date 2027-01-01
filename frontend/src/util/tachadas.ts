// Qué va en cada tachada, mientras se arma la orden del plaguero (mejoras de diciembre, punto B). Es la misma cuenta que
// backend/micampo/operaciones/tachadas.py, con fracciones exactas y redondeo recién al final; las dos se prueban con los
// mismos casos (backend/tests/unit/casos_tachadas.json). Una vez guardada la orden, los números son los del backend.
import type { Tachadas } from "../api/tipos";
import { dividido, fraccion, mas, menos, por, redondo, sinCeros, type Fraccion } from "./fracciones";
import { formatearSinCeros, multiplicarTextos, sumarTextos } from "./numeros";

/** Lo escrito, redondeado como lo guarda la base; null si no es un número mayor que cero. */
function comoLaBase(texto: string, decimales: number): string | null {
  const t = multiplicarTextos([texto], decimales);
  return t === null || t.startsWith("-") || /^[0.]+$/.test(t) ? null : sinCeros(t);
}

const cuantas = (n: number, ha: string) => `${n} ${n === 1 ? "tachada" : "tachadas"} de ${formatearSinCeros(ha)} ha`;
const mayorQue = (a: Fraccion, b: Fraccion) => menos(a, b)[0] > 0n;
const CERO: Fraccion = [0n, 1n];
export const MAX_TACHADAS = 200;
const MAX_MEDIDAS = 4;

/** Cuántas tachadas y de cuántas ha, como se escriben; vacío lo que no se dijo. */
export interface TachadaPedida { cantidad: string; ha: string }

/**
 * Las ha de cada tachada, igual que `repartir` del backend. Una puede venir a medias: solo las ha son las que entren y una con
 * el resto; solo la cantidad, iguales con lo que queda. Devuelve null si algún número no sirve.
 */
export function repartir(ha: string, pedidas: TachadaPedida[]): string[] | { error: string } | null {
  const total = comoLaBase(ha, 2);
  if (total === null) return null;
  const fijas: string[] = [];
  let abierta: { n: number | null; cada: string | null } | null = null;
  for (const p of pedidas) {
    const cada = p.ha ? comoLaBase(p.ha, 2) : null;
    const n = p.cantidad ? Number(p.cantidad) : null;
    if ((p.ha && cada === null) || (n !== null && (!Number.isInteger(n) || n <= 0))) return null;
    if (n !== null && n > MAX_TACHADAS) return { error: `Una orden lleva hasta ${MAX_TACHADAS} tachadas.` };
    if (n !== null && cada !== null) fijas.push(...Array<string>(n).fill(cada));
    else if (abierta) return { error: "No queda claro cuántas tachadas son y de cuántas ha." };
    else abierta = { n, cada };
  }
  const suma = fijas.reduce<Fraccion>((s, f) => mas(s, fraccion(f)), CERO);
  const resto = menos(fraccion(total), suma);
  if (abierta && resto[0] > 0n) {
    if (abierta.cada === null) {
      const n = abierta.n ?? 1;
      fijas.push(...Array<string>(n).fill(redondo(dividido(resto, [BigInt(n), 1n]), 4)));
    } else {
      const entran = dividido(resto, fraccion(abierta.cada));
      const enteras = Number(entran[0] / entran[1]);
      if (fijas.length + enteras > MAX_TACHADAS) return { error: `Una orden lleva hasta ${MAX_TACHADAS} tachadas.` };
      const queda = menos(resto, por([BigInt(enteras), 1n], fraccion(abierta.cada)));
      fijas.push(...Array<string>(enteras).fill(abierta.cada), ...(queda[0] > 0n ? [redondo(queda, 2)] : []));
    }
  } else if (abierta || mayorQue([resto[0] < 0n ? -resto[0] : resto[0], resto[1]], [BigInt(fijas.length), 100n])) {
    return { error: `Las tachadas suman ${formatearSinCeros(redondo(suma, 2))} ha y la orden es de ${formatearSinCeros(total)}.` };
  }
  if (fijas.length > MAX_TACHADAS) return { error: `Una orden lleva hasta ${MAX_TACHADAS} tachadas.` };
  if (new Set(fijas).size > MAX_MEDIDAS) return { error: `Las tachadas pueden ser de hasta ${MAX_MEDIDAS} medidas distintas.` };
  return fijas;
}

const laMayor = (tachadas: string[]) => tachadas.reduce((m, t) => (Number(t) > Number(m) ? t : m));

/**
 * El tanque y el caldo con las tachadas dichas, igual que el backend: el caldo dicho tiene que entrar; si no se dijo, va el de
 * siempre si entra y, si no, null: es el tanque lleno en la más grande.
 */
export function litrosConTachadas(
  tachadas: string[], dicho: { tanque: string | null; caldo: string | null }, cargado?: { tanque: string | null; caldo: string | null } | null,
): { tanque: string | null; caldo: string | null } | { error: string } {
  const tanque = dicho.tanque ?? cargado?.tanque ?? null;
  const mayor = laMayor(tachadas);
  const llevan = (caldo: string) => por(fraccion(caldo), fraccion(mayor));
  if (dicho.caldo && tanque && mayorQue(llevan(dicho.caldo), por(fraccion(tanque), [101n, 100n]))) {
    return { error: `En una tachada de ${formatearSinCeros(mayor)} ha van ${formatearSinCeros(redondo(llevan(dicho.caldo), 2))} litros de caldo y el tanque es de ${formatearSinCeros(tanque)}.` };
  }
  const deSiempre = cargado?.caldo && (!tanque || !mayorQue(llevan(cargado.caldo), fraccion(tanque))) ? cargado.caldo : null;
  return { tanque, caldo: dicho.caldo ?? deSiempre };
}

/** Va la dosis por ha o, con `por_tachada`, lo que lleva cada una («30 kilos por tachada»), que es igual en todas. */
export interface ProductoDeTachada { nombre: string; unidad: string; dosis_ha: string; por_tachada?: string | null }

/** La dosis por ha que resulta de lo dicho por tachada: el total ÷ las ha, como la guarda la base. */
export function dosisQueResulta(porTachada: string, cuantas: number, ha: string): string {
  const d = redondo(dividido(por(fraccion(porTachada), [BigInt(cuantas), 1n]), fraccion(ha)), 4);
  return d === "0" ? "0.0001" : d;
}

/**
 * Los números van como texto con punto. Devuelve null si alguno no sirve (no es un número o no es mayor que cero) y el
 * motivo si los productos no entran en el caldo. `tachadas`: las ha de cada una, si se dijeron; ahí pueden faltar el tanque y el
 * caldo, y sin ninguno de los dos no hay renglón del agua.
 */
export function calcularTachadas(
  ha: string, tanque: string | null, caldo: string | null, productos: ProductoDeTachada[], tachadas?: string[] | null,
): Tachadas | { error: string } | null {
  const h = comoLaBase(ha, 2), t = tanque && comoLaBase(tanque, 2), c = caldo && comoLaBase(caldo, 2);
  const dosis = productos.map((p) => comoLaBase(p.por_tachada ?? p.dosis_ha, 4));
  const fijo = (n: number) => productos[n].por_tachada != null;
  const suma = (fijos: boolean) => sumarTextos(productos.flatMap((p, n) => (p.unidad === "l" && fijo(n) === fijos ? [dosis[n]!] : [])));
  if (h === null || dosis.includes(null) || (!tachadas && (!t || !c)) || (tanque && !t) || (caldo && !c)) return null;

  const mayor = tachadas ? laMayor(tachadas) : null;
  const elCaldo = c ? fraccion(c) : t ? dividido(fraccion(t), fraccion(mayor!)) : null;
  const liquidos = suma(false), fijos = fraccion(suma(true));
  const agua = elCaldo && menos(elCaldo, fraccion(liquidos));
  if (agua && agua[0] < 0n) {
    const suman = `Los productos suman ${formatearSinCeros(multiplicarTextos([liquidos], 3)!)} litros por ha`;
    return {
      error: c ? `${suman} y el caldo es de ${formatearSinCeros(c)}. Revisá las dosis o el caldo.`
        : `${suman}: en una tachada de ${formatearSinCeros(mayor!)} ha no entran en el tanque de ${formatearSinCeros(t!)} litros.`,
    };
  }

  let medidas: { n: number; cada: Fraccion }[];
  let llena: number | null = 0, ultima: number | null;
  if (tachadas) {
    medidas = [...new Set(tachadas)].map((m) => ({ n: tachadas.filter((x) => x === m).length, cada: fraccion(m) }));
    ultima = medidas.length > 1 ? 1 : null;
  } else {
    const porTachada = dividido(fraccion(t!), fraccion(c!));
    const entran = dividido(fraccion(h), porTachada);
    const llenas = entran[0] / entran[1];
    const resto = menos(fraccion(h), por([llenas, 1n], porTachada));
    const hayUltima = redondo(resto, 2) !== "0" || llenas === 0n; // un resto que se lee como 0 ha no es otra tachada
    medidas = [...(llenas > 0n ? [{ n: Number(llenas), cada: porTachada }] : []), ...(hayUltima ? [{ n: 1, cada: resto }] : [])];
    llena = llenas > 0n ? 0 : null;
    ultima = hayUltima ? medidas.length - 1 : null;
  }
  const grupos = medidas.map((m) => ({ cantidad: m.n, ha: redondo(m.cada, 2) }));
  const cantidad = medidas.reduce((s, m) => s + m.n, 0);
  for (const m of elCaldo && fijos[0] > 0n ? medidas : []) {
    const llevan = mas(por(fraccion(liquidos), m.cada), fijos), entra = por(elCaldo!, m.cada);
    if (mayorQue(llevan, entra)) {
      return { error: `En una tachada de ${formatearSinCeros(redondo(m.cada, 2))} ha los productos suman ${formatearSinCeros(redondo(llevan, 3))} litros y no entran: lleva ${formatearSinCeros(redondo(entra, 3))} litros en total.` };
    }
  }

  const fila = (nombre: string, unidad: string, dosis_ha: string, porHa: Fraccion, decimales: number, igual: Fraccion = CERO) => {
    const partes = medidas.map((m) => redondo(mas(por(porHa, m.cada), igual), decimales));
    return {
      nombre, unidad, dosis_ha, partes,
      llena: llena === null ? null : partes[llena], ultima: ultima === null ? null : partes[ultima], total: redondo(mas(por(porHa, fraccion(h)), por(igual, [BigInt(cantidad), 1n])), decimales),
    };
  };
  const [primero, ...otros] = grupos.map((g, n) => (n === 0 ? cuantas(g.cantidad, g.ha) : `${g.cantidad} de ${formatearSinCeros(g.ha)} ha`));
  return {
    resumen: otros.length === 0 ? primero : `${[primero, ...otros.slice(0, -1)].join(", ")} y ${otros[otros.length - 1]}`,
    dichas: !!tachadas, con_agua: !!agua, grupos,
    llenas: llena === null ? 0 : grupos[llena].cantidad, ha_llena: llena === null ? null : grupos[llena].ha, ha_ultima: ultima === null ? null : grupos[ultima].ha,
    filas: [
      ...productos.map((p, i) => (fijo(i)
        ? { ...fila(p.nombre, p.unidad, dosisQueResulta(dosis[i]!, cantidad, h), CERO, 3, fraccion(dosis[i]!)), por_tachada: dosis[i]! }
        : fila(p.nombre, p.unidad, dosis[i]!, fraccion(dosis[i]!), 3))),
      ...(agua ? [fila("Agua", "l", redondo(menos(agua, dividido(por(fijos, [BigInt(cantidad), 1n]), fraccion(h))), 1), agua, 1, [-fijos[0], fijos[1]])] : []),
    ],
  };
}

/** El caldo por ha con que quedó la cuenta: el dicho o, si no, el tanque lleno en la tachada más grande. */
export function caldoDe(tanque: string | null, caldo: string | null, tachadas?: string[] | null): string | null {
  return caldo ?? (tanque && tachadas ? redondo(dividido(fraccion(tanque), fraccion(laMayor(tachadas))), 2) : null);
}
