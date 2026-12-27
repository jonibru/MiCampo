// API simulada: la calculadora de margen, «¿Cuánto me deja?» (docs/api-panel.md; mejoras de diciembre, punto 2). Mismas reglas y
// mensajes que micampo/operaciones/proyecciones.py. La ve quien ve todo y la guarda solo el dueño (RB-18).
import { http, HttpResponse } from "msw";
import type { Calculadora, DatosDelLote, ListaCalculadoras, ParaPagar, ProyeccionGuardada, ReferenciaCultivo, ResultadoMargen } from "../tipos";
import { fraccion, mas, menos, por, redondo, sinCeros } from "../../util/fracciones";
import { NOMBRE_RINDE } from "../../ui/margen";
import { calcularMargen, pagoDeLabor } from "../../util/margen";
import { esObjeto, invalido, leerCuerpo, noExiste, quienDe, sinPermiso } from "./comun";
import { valorA, normalizarEscala, type EstadoSim, type LoteSim, type OrdenSim, type UsuarioSim } from "./estado";
import { campanaDe, gastoActual, gastoDelCiclo } from "./gastos";
import { referenciaDe } from "./referencias";

const SIN_PERMISO = "No tenés permiso para ver los márgenes. Pedile al dueño que te los habilite.";
const SIN_CULTIVO = "Este lote todavía no tiene cultivo: se le pone al cargar la siembra.";
export const MAXIMO_RINDE = 100_000, MAXIMO_IMPORTE = 9_999_999;

export const veTodo = (estado: EstadoSim, u: UsuarioSim) => u.rol === "dueno" || estado.establecimiento.visibilidad_encargado === "todo";
export const vacio = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim());

/** Con los datos del lote: las referencias del cultivo y el alquiler del campo. En un lote cerrado ya no falta gastar nada. */
function datosDe(estado: EstadoSim, lote: LoteSim, r: ReferenciaCultivo, campana: number, gastado: string, ha: string, cerrado: boolean): DatosDelLote {
  const a = estado.alquileres.find((x) => x.campo_id === lote.campo_id && x.campana === campana) ?? null;
  const resta = r.gasto_total === null ? null : redondo(menos(fraccion(r.gasto_total), fraccion(gastado)), 4);
  const falta_gastar = cerrado ? "0" : resta === null ? null : resta.startsWith("-") ? "0" : sinCeros(resta);
  const otroGrano = a?.modo === "alquilado_kg" && a.cultivo!.id !== r.cultivo.id ? a : null;
  const precioOtro = otroGrano && referenciaDe(estado, otroGrano.cultivo!).precio;
  const usd = precioOtro ? por(por(fraccion(otroGrano!.alquiler!), fraccion(precioOtro)), [1n, 1000n]) : null;
  const faltan = ([
    ["precio", r.precio], ["flete", r.flete], ["rindes", r.normal], ["gasto_total", falta_gastar], ["cosecha", r.cosecha], ["alquiler", a],
    ["precio_alquiler", !otroGrano || usd],
  ] as const).flatMap(([clave, esta]) => (esta ? [] : [clave]));
  let resultado: ResultadoMargen | null = null;
  if (faltan.length === 0) {
    const cuenta = calcularMargen({
      precio: r.precio!, flete: r.flete!, gastos: [gastado, falta_gastar!, ...(usd ? [redondo(usd, 9)] : [])], cosecha: r.cosecha!,
      campo: otroGrano ? "propio" : a!.modo, alquiler: otroGrano ? null : a!.alquiler,
    });
    resultado = resultadoDe(cuenta, { malo: r.malo!, normal: r.normal!, bueno: r.bueno! }, ha);
  }
  return {
    faltan, precio_desde: r.precio_desde, malo: r.malo, normal: r.normal, bueno: r.bueno, gasto_total: r.gasto_total, falta_gastar, cosecha: r.cosecha,
    alquiler: a && { modo: a.modo, alquiler: a.alquiler, cultivo: a.cultivo, usd_ha: usd && redondo(usd, 2) }, resultado,
  };
}

const resultadoDe = (cuenta: ReturnType<typeof calcularMargen>, rindes: Record<"malo" | "normal" | "bueno", string>, ha: string): ResultadoMargen => ({
  escenarios: (["malo", "normal", "bueno"] as const).map((nombre) => ({ nombre, rinde: rindes[nombre], por_ha: cuenta.porHa(rindes[nombre]), lote: cuenta.delLote(rindes[nombre], ha) })),
  para_no_perder: cuenta.paraNoPerder(),
});

/** La del ciclo en curso, o la de uno cerrado con los valores de ese día; null si no tiene cultivo. */
function calculadoraDe(estado: EstadoSim, lote: LoteSim, cerrado?: LoteSim["cerrados"][number]): Calculadora | null {
  const gasto = cerrado ? gastoDelCiclo(estado, lote, cerrado.id) : gastoActual(estado, lote);
  if (!gasto?.cultivo) return null;
  const r = cerrado?.referencia ?? referenciaDe(estado, gasto.cultivo);
  const guardada = estado.proyecciones[gasto.id];
  const { gastado_al_guardar, ...puesta } = guardada ?? { gastado_al_guardar: null };
  const gastado = sinCeros(gasto.total_ha_usd ?? "0");
  const nuevo = guardada && Number(guardada.falta_gastar) > 0 ? redondo(mas(fraccion(gastado), fraccion(`-${gastado_al_guardar}`)), 2) : null;
  let resultado: Calculadora["resultado"] = null;
  if (guardada) {
    const { precio, flete, gastos_a_mano, falta_gastar, cosecha, campo, alquiler } = guardada;
    resultado = resultadoDe(calcularMargen({ precio, flete, gastos: gastos_a_mano !== null ? [gastos_a_mano] : [gastado, falta_gastar!], cosecha, campo, alquiler }), guardada, gasto.ha_limpias);
  }
  const campana = gasto.campana ?? campanaDe(estado.hoy);
  return {
    lote: { ...gasto.lote!, campo_id: lote.campo_id }, ciclo: { id: gasto.id, nombre: gasto.nombre, campana }, cerrado: gasto.fecha_cierre, cultivo: gasto.cultivo,
    ha: sinCeros(gasto.ha_limpias), gastado_ha: gastado, incompletas: gasto.incompletas, precio: r.precio, flete: r.flete,
    datos: datosDe(estado, lote, r, campana, gastado, gasto.ha_limpias, !!cerrado), guardada: guardada ? (puesta as ProyeccionGuardada) : null,
    cargado_despues: nuevo !== null && Number(nuevo) > 0 ? nuevo : null, resultado,
  };
}

/** Un número del pedido, revisado y sin ceros de más, o el error con su campo. */
export function numeroDe(d: Record<string, unknown>, campo: string, nombre: string, maximo: number, decimales: number): string | Response {
  const v = d[campo], Nombre = nombre[0].toUpperCase() + nombre.slice(1), genero = nombre.startsWith("la ") ? "negativa" : "negativo";
  if (vacio(v)) return invalido(`Falta ${nombre}.`, campo);
  if (typeof v !== "string") return invalido(`${Nombre} tiene que ir como texto, por ejemplo "12.5".`, campo);
  const n = normalizarEscala(v, decimales);
  if (n === null) return invalido(`${Nombre} tiene que ser un número.`, campo);
  if (n.startsWith("-")) return invalido(`${Nombre} no puede ser ${genero}.`, campo);
  if (Number(n) > maximo) return invalido(`${Nombre} es demasiado grande.`, campo);
  return sinCeros(n);
}

export const masQueCero = (n: string | Response, campo: string, nombre: string) => (n === "0" ? invalido(`${nombre} tiene que ser más que cero.`, campo) : n);

/** Los tres rindes, de menor a mayor. */
export function rindesDe(d: Record<string, unknown>): { malo: string; normal: string; bueno: string } | Response {
  const rindes: string[] = [];
  for (const nombre of ["malo", "normal", "bueno"] as const) {
    const n = numeroDe(d, nombre, `el rinde ${NOMBRE_RINDE[nombre]}`, MAXIMO_RINDE, 2);
    if (n instanceof Response) return n;
    rindes.push(n);
  }
  const [malo, normal, bueno] = rindes;
  if (Number(malo) > Number(normal)) return invalido("El rinde bajo no puede ser más que el normal.", "malo");
  if (Number(bueno) < Number(normal)) return invalido("El rinde bueno no puede ser menos que el normal.", "bueno");
  return { malo, normal, bueno };
}

/** Lo que se paga por un campo alquilado: kilos por ha o %. */
export function alquilerDe(d: Record<string, unknown>, modo: "alquilado_kg" | "alquilado_pct"): string | Response {
  const a = masQueCero(numeroDe(d, "alquiler", "el alquiler", MAXIMO_RINDE, 2), "alquiler", "El alquiler");
  return modo === "alquilado_pct" && Number(a) > 100 ? invalido("El alquiler no puede pasar del 100 %.", "alquiler") : a;
}

/** Los números del pedido, revisados y sin ceros de más, o el error con su campo. */
function preparar(d: Record<string, unknown>): ProyeccionGuardada | Response {
  const numero = (campo: string, nombre: string, maximo: number, decimales: number) => numeroDe(d, campo, nombre, maximo, decimales);
  const oCero = (campo: string, nombre: string, ayuda: string) => (vacio(d[campo]) ? invalido(`Falta ${nombre}. ${ayuda}, poné 0.`, campo) : numero(campo, nombre, MAXIMO_IMPORTE, 4));

  const rindes = rindesDe(d);
  if (rindes instanceof Response) return rindes;
  const precio = masQueCero(numero("precio", "el precio de venta", MAXIMO_IMPORTE, 4), "precio", "El precio de venta");
  if (precio instanceof Response) return precio;
  const flete = oCero("flete", "el flete y comisión", "Si no pagás");
  if (flete instanceof Response) return flete;
  const aMano = !vacio(d.gastos_a_mano);
  const gasto = aMano ? numero("gastos_a_mano", "el gasto por ha", MAXIMO_IMPORTE, 4) : oCero("falta_gastar", "lo que queda por gastar", "Si no queda nada");
  if (gasto instanceof Response) return gasto;
  const cosecha = oCero("cosecha", "la cosecha", "Si no cuesta nada");
  if (cosecha instanceof Response) return cosecha;
  const campo = d.campo;
  if (campo !== "propio" && campo !== "alquilado_kg" && campo !== "alquilado_pct") return invalido("Elegí si el campo es propio o alquilado.", "campo");
  let alquiler: string | null = null;
  if (campo !== "propio") {
    const a = alquilerDe(d, campo);
    if (a instanceof Response) return a;
    alquiler = a;
  }
  return { ...rindes, precio, flete, falta_gastar: aMano ? null : gasto, gastos_a_mano: aMano ? gasto : null, cosecha, campo, alquiler };
}

/** Con cuántos kilos por ha se paga una orden pendiente; null si la persona no ve márgenes o el lote no tiene cultivo. */
export function paraPagar(estado: EstadoSim, o: OrdenSim, u: UsuarioSim): ParaPagar | null {
  const c = veTodo(estado, u) ? calculadoraDe(estado, estado.lotes.find((l) => l.id === o.lote_id)!) : null;
  if (!c) return null;
  return pagoDeLabor(c, o.equipo, valorA(estado, `servicio:pulverizacion_${o.equipo}`, estado.hoy), o.insumos.map((i) => {
    const p = estado.productos.find((x) => x.id === i.producto_id)!;
    return { nombre: p.nombre, dosis_ha: i.dosis_ha, precio: p.precio };
  }));
}

export function handlersProyecciones(obtener: () => EstadoSim) {
  /** El usuario del pedido si ve todo; si no, 403 (RB-18). */
  function entrar(request: Request): { estado: EstadoSim; u: UsuarioSim } | Response {
    const estado = obtener();
    const u = quienDe(estado, request);
    if (u instanceof Response) return u;
    return veTodo(estado, u) ? { estado, u } : sinPermiso(SIN_PERMISO);
  }

  return [
    http.get("*/api/proyecciones", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const campos = new Map(e.estado.campos.filter((c) => !c.archivado).map((c) => [c.id, c.nombre]));
      const lotes = e.estado.lotes.filter((l) => campos.has(l.campo_id))
        .sort((a, b) => campos.get(a.campo_id)!.localeCompare(campos.get(b.campo_id)!, "es") || a.nombre.localeCompare(b.nombre, "es"));
      const con = lotes.flatMap((l) => calculadoraDe(e.estado, l) ?? []);
      return HttpResponse.json({
        lotes: con.sort((a, b) => a.cultivo.nombre.localeCompare(b.cultivo.nombre, "es") || b.ciclo.nombre.localeCompare(a.ciclo.nombre)),
        sin_cultivo: lotes.filter((l) => !l.ciclo?.cultivo).map((l) => ({ id: l.id, nombre: l.nombre, campo: campos.get(l.campo_id)! })),
        cerrados: e.estado.lotes.flatMap((l) => l.cerrados.flatMap((x) => calculadoraDe(e.estado, l, x) ?? []))
          .filter((c) => c.datos.resultado ?? c.resultado)
          .sort((a, b) => b.cerrado!.localeCompare(a.cerrado!) || a.lote.nombre.localeCompare(b.lote.nombre, "es")),
      } satisfies ListaCalculadoras);
    }),

    http.get("*/api/lotes/:id/proyeccion", ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const lote = e.estado.lotes.find((l) => l.id === params.id);
      return lote ? HttpResponse.json(calculadoraDe(e.estado, lote)) : noExiste("El lote no existe.");
    }),

    http.put("*/api/lotes/:id/proyeccion", async ({ request, params }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      const cuerpo = await leerCuerpo(request);
      if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
      if (vacio(cuerpo.ciclo_id)) return invalido("Falta la campaña.", "ciclo_id");
      const d = preparar(cuerpo);
      if (d instanceof Response) return d;
      if (u.rol !== "dueno") return sinPermiso("Solo el dueño puede guardar la calculadora.");
      const lote = estado.lotes.find((l) => l.id === params.id);
      if (!lote) return noExiste("El lote no existe.");
      const gasto = gastoActual(estado, lote);
      if (!gasto?.cultivo) return invalido(SIN_CULTIVO, undefined, "sin_cultivo");
      if (gasto.id !== cuerpo.ciclo_id) return invalido("El cultivo que estabas mirando ya no es el que tiene el lote. Volvé a entrar.", "ciclo_id", "otro_ciclo");
      estado.proyecciones[gasto.id] = { ...d, gastado_al_guardar: d.gastos_a_mano === null ? sinCeros(gasto.total_ha_usd ?? "0") : null };
      return HttpResponse.json(calculadoraDe(estado, lote));
    }),
  ];
}
