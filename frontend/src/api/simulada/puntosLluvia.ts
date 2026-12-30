// API simulada: puntos de lluvia y mediciones por punto (docs/api-panel.md, "Puntos de lluvia"). Copia las reglas y los
// mensajes de operaciones/puntos_lluvia.py y operaciones/lluvias.py.
import { http, HttpResponse } from "msw";
import type { ListaLluvias, Lluvia, PuntoLluvia } from "../tipos";
import { pronosticoDeZona } from "./pronostico";
import { ubicacionValida } from "./ubicacion";
import { esObjeto, horaArgentina, invalido, leerCuerpo, noExiste, quienDe, sinPermiso } from "./comun";
import { deDecimos, nuevoId, type EstadoSim, type LluviaSim, type LoteSim, type UsuarioSim } from "./estado";

type Medicion = { punto_id: string | null; decimos: number };

/**
 * Los mm de un día, en décimos: general + (suma de los puntos / cantidad de puntos), como operaciones/lluvias.py. Cuentan
 * los puntos en uso, aunque no tengan dato, y los que lo tengan. Simplificado: no mira cuándo se agregó o archivó cada uno.
 */
function resumenDelDia(delDia: { punto_id?: string | null; decimos: number }[], puntos: PuntoLluvia[]): { decimos: number; puntos: number } {
  const suma = (l: typeof delDia) => l.reduce((s, x) => s + x.decimos, 0);
  const general = suma(delDia.filter((l) => !l.punto_id));
  const medidos = delDia.filter((l) => l.punto_id);
  if (!medidos.length) return { decimos: general, puntos: 0 };
  const n = puntos.filter((p) => !p.archivado || medidos.some((l) => l.punto_id === p.id)).length;
  return { decimos: general + Math.floor((2 * suma(medidos) + n) / (2 * n)), puntos: n };
}

export function mmPorDia(lluvias: LluviaSim[], puntos: PuntoLluvia[]): { fecha: string; decimos: number; puntos: number }[] {
  return [...new Set(lluvias.map((l) => l.fecha))].sort()
    .map((fecha) => ({ fecha, ...resumenDelDia(lluvias.filter((l) => l.fecha === fecha), puntos) }));
}

/** Las zonas que valen para un lote: las propias o las de su campo. */
export const idsDeZonas = (l: LoteSim, estado: EstadoSim): string[] => (l.zonas?.length ? l.zonas : estado.campos.find((c) => c.id === l.campo_id)?.zonas ?? []);

/** Si una lluvia cuenta para un lote: la general, la de sus zonas o todas si no tiene (lluvias_que_cuentan, simplificado). */
export function cuentaEnLote(l: LluviaSim, lote: LoteSim, estado: EstadoSim): boolean {
  const zonas = idsDeZonas(lote, estado);
  return !l.punto_id || zonas.length === 0 || zonas.includes(l.punto_id);
}

/** Los mm de cada día para cada grupo de zonas que usa algún lote (lluvia_de_zonas, simplificado como resumenDelDia). */
export function porZonas(lluvias: LluviaSim[], estado: EstadoSim): NonNullable<ListaLluvias["por_zonas"]> {
  const grupos = new Map(estado.lotes.map((l) => [...idsDeZonas(l, estado)].sort()).filter((g) => g.length).map((g) => [g.join(), g]));
  return [...grupos.values()].map((zonas) => {
    const puntos = estado.puntos.filter((p) => zonas.includes(p.id));
    return {
      zonas,
      dias: [...new Set(lluvias.map((l) => l.fecha))].sort().map((fecha) => {
        const delDia = lluvias.filter((l) => l.fecha === fecha);
        const midieron = delDia.some((l) => l.punto_id);
        const suyas = delDia.filter((l) => !l.punto_id || zonas.includes(l.punto_id));
        return { fecha, mm: deDecimos(resumenDelDia(suyas, puntos).decimos), sin_medir: midieron ? puntos.filter((p) => !suyas.some((l) => l.punto_id === p.id)).map((p) => p.nombre) : [] };
      }),
    };
  });
}

const plano = (t: string) => t.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
const mmTexto = (decimos: number) => deDecimos(decimos).replace(/\.0$/, "").replace(".", ",");

/** El aviso de una lluvia general: ese día ya hay algo cargado (avisos_lluvia). */
export function avisosGeneral(delDia: LluviaSim[], puntos: PuntoLluvia[]): string[] {
  const r = resumenDelDia(delDia, puntos);
  return delDia.length ? [`Ojo: ese día ya hay ${mmTexto(r.decimos)} mm cargados${r.puntos > 1 ? " (promedio de los puntos)" : ""}.`] : [];
}

export function handlersPuntosLluvia(
  obtener: () => EstadoSim,
  validarLluvia: (cuerpo: unknown) => { fecha: string; decimos: number } | Response,
  aLluvia: (l: LluviaSim, u: UsuarioSim) => Lluvia,
) {
  function nombreValido(valor: unknown, propio?: string): string | Response {
    if (typeof valor !== "string" || !valor.trim()) return invalido("Falta el nombre.", "nombre");
    if (plano(valor) === "general") return invalido("Ese nombre es para la lluvia general. Elegí otro.", "nombre");
    if (obtener().puntos.some((p) => p.id !== propio && plano(p.nombre) === plano(valor))) return invalido("Ya hay un punto de lluvia con ese nombre.", "nombre");
    return valor.trim();
  }

  function validar(cuerpo: unknown): { fecha: string; mediciones: Medicion[] } | Response {
    if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
    if (!Array.isArray(cuerpo.mediciones)) return invalido("El pedido no es válido.", "mediciones");
    if (!cuerpo.mediciones.length) return invalido("Escribí los mm de al menos un punto.", "mediciones");
    const mediciones: Medicion[] = [];
    let fecha = "";
    for (const [n, m] of (cuerpo.mediciones as { punto_id: string | null; mm: string }[]).entries()) {
      const punto = m.punto_id === null ? null : obtener().puntos.find((p) => p.id === m.punto_id);
      if (punto === undefined) return invalido("El punto de lluvia no existe.", `mediciones.${n}.punto_id`);
      if (punto?.archivado) return invalido(`El punto ${punto.nombre} está archivado.`, `mediciones.${n}.punto_id`);
      if (mediciones.some((x) => x.punto_id === m.punto_id)) return invalido("Hay un punto repetido.", "mediciones");
      if (m.mm.startsWith("-")) return invalido("Los mm no pueden ser negativos.", `mediciones.${n}.mm`);
      if (Number(m.mm) > 1000) return invalido("No puede haber más de 1000 mm en una lluvia.", `mediciones.${n}.mm`);
      const v = validarLluvia({ fecha: cuerpo.fecha, mm: m.mm });
      if (v instanceof Response) return v;
      fecha = v.fecha;
      mediciones.push({ punto_id: m.punto_id, decimos: v.decimos });
    }
    return { fecha, mediciones };
  }

  function avisos(fecha: string, mediciones: Medicion[]): string[] {
    const delDia = obtener().lluvias.filter((l) => !l.anulada_en && l.fecha === fecha);
    const suma = (id: string | null) => delDia.filter((l) => (l.punto_id ?? null) === id).reduce((s, l) => s + l.decimos, 0);
    const hay = (id: string | null) => delDia.some((l) => (l.punto_id ?? null) === id);
    const salida = mediciones.flatMap((m) => {
      if (m.punto_id === null) {
        return avisosGeneral(delDia, obtener().puntos);
      }
      const nombre = obtener().puntos.find((p) => p.id === m.punto_id)!.nombre;
      return [
        ...(hay(m.punto_id) ? [`Ojo: ese día ya hay ${mmTexto(suma(m.punto_id))} mm cargados en ${nombre}.`] : []),
        ...(hay(null) ? [`Ojo: ese día ya hay ${mmTexto(suma(null))} mm de lluvia general, que se suman a todos los puntos.`] : []),
      ];
    });
    return [...new Set(salida)];
  }

  /** Cómo queda el día con esas mediciones, además de lo que ya tenía. */
  const asiQueda = (fecha: string, nuevas: Medicion[]) => {
    const r = resumenDelDia([...obtener().lluvias.filter((l) => !l.anulada_en && l.fecha === fecha), ...nuevas], obtener().puntos);
    return { promedio_mm: deDecimos(r.decimos), puntos: r.puntos };
  };

  const respuestas = new Map<string, unknown>();       // por clave contra duplicados

  const cambiar = (cambio: (p: PuntoLluvia, cuerpo: unknown) => Response | void) =>
    async ({ request, params }: { request: Request; params: Record<string, unknown> }) => {
      const u = quienDe(obtener(), request);
      if (u instanceof Response) return u;
      if (u.rol !== "dueno") return sinPermiso("Solo el dueño puede cambiar un punto de lluvia.");
      const p = obtener().puntos.find((x) => x.id === params.id);
      if (!p) return noExiste("El punto de lluvia no existe.");
      return cambio(p, await leerCuerpo(request)) ?? HttpResponse.json(p);
    };

  return [
    http.get("*/api/puntos-lluvia", ({ request }) => {
      const u = quienDe(obtener(), request);
      if (u instanceof Response) return u;
      const todos = new URL(request.url).searchParams.get("archivados") === "1";
      return HttpResponse.json({ puntos: obtener().puntos.filter((p) => todos || !p.archivado).sort((a, b) => a.nombre.localeCompare(b.nombre, "es")) });
    }),
    http.post("*/api/puntos-lluvia", async ({ request }) => {
      const u = quienDe(obtener(), request);
      if (u instanceof Response) return u;
      const cuerpo = await leerCuerpo(request);
      const nombre = nombreValido(esObjeto(cuerpo) ? cuerpo.nombre : undefined);
      if (nombre instanceof Response) return nombre;
      const ubicacion = ubicacionValida(esObjeto(cuerpo) ? cuerpo.ubicacion : undefined);
      if (ubicacion instanceof Response) return ubicacion;
      if (ubicacion && u.rol !== "dueno") return sinPermiso("Solo el dueño puede cargar la ubicación de un punto de lluvia.");
      const p: PuntoLluvia = { id: nuevoId(), nombre, archivado: false, ubicacion };
      obtener().puntos.push(p);
      return HttpResponse.json(p, { status: 201 });
    }),
    http.get("*/api/puntos-lluvia/:id/pronostico", ({ request, params }) => {
      const u = quienDe(obtener(), request);
      if (u instanceof Response) return u;
      const zona = obtener().puntos.find((p) => p.id === params.id);
      return zona ? HttpResponse.json(pronosticoDeZona(zona, obtener())) : noExiste("El punto de lluvia no existe.");
    }),
    http.patch("*/api/puntos-lluvia/:id", cambiar((p, cuerpo) => {
      if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
      const nombre = "nombre" in cuerpo || !("ubicacion" in cuerpo) ? nombreValido(cuerpo.nombre, p.id) : p.nombre;
      if (nombre instanceof Response) return nombre;
      const ubicacion = ubicacionValida(cuerpo.ubicacion);
      if (ubicacion instanceof Response) return ubicacion;
      p.nombre = nombre;
      if ("ubicacion" in cuerpo) p.ubicacion = ubicacion;
    })),
    http.put("*/api/puntos-lluvia/:id/campos", cambiar((p, cuerpo) => {
      const ids = (cuerpo as { campos: string[] }).campos;
      const activos = obtener().campos.filter((c) => !c.archivado);
      const llena = activos.find((c) => ids.includes(c.id) && !c.zonas?.includes(p.id) && c.zonas?.length === 2);
      if (llena) return invalido(`${llena.nombre} ya tiene dos zonas: ${llena.zonas!.map((z) => obtener().puntos.find((x) => x.id === z)!.nombre).join(" y ")}. Sacale una primero.`, "campos");
      for (const c of activos) {
        const otras = (c.zonas ?? []).filter((z) => z !== p.id);
        if (ids.includes(c.id) !== !!c.zonas?.includes(p.id)) c.zonas = ids.includes(c.id) ? [...otras, p.id] : otras;
      }
    })),
    http.post("*/api/puntos-lluvia/:id/archivar", cambiar((p) => { p.archivado = true; })),
    http.post("*/api/puntos-lluvia/:id/desarchivar", cambiar((p) => { p.archivado = false; })),

    http.post("*/api/lluvias/mediciones/revisar", async ({ request }) => {
      const u = quienDe(obtener(), request);
      if (u instanceof Response) return u;
      const v = validar(await leerCuerpo(request));
      if (v instanceof Response) return v;
      return HttpResponse.json({
        fecha: v.fecha, mediciones: v.mediciones.map((m) => ({ punto_id: m.punto_id, mm: deDecimos(m.decimos) })),
        ...asiQueda(v.fecha, v.mediciones), avisos: avisos(v.fecha, v.mediciones),
      });
    }),
    http.post("*/api/lluvias/mediciones", async ({ request }) => {
      const u = quienDe(obtener(), request);
      if (u instanceof Response) return u;
      const clave = `${u.id}:${request.headers.get("Idempotency-Key")}`;
      if (respuestas.has(clave)) return HttpResponse.json(respuestas.get(clave) as object, { status: 201 });
      const v = validar(await leerCuerpo(request));
      if (v instanceof Response) return v;
      const nuevas = v.mediciones.map((m): LluviaSim => ({
        id: nuevoId(), fecha: v.fecha, decimos: m.decimos, punto_id: m.punto_id, origen: "panel", creado_por: u.id,
        creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
      }));
      obtener().lluvias.push(...nuevas);
      const r = { fecha: v.fecha, ...asiQueda(v.fecha, []), lluvias: nuevas.map((l) => aLluvia(l, u)) };
      if (request.headers.get("Idempotency-Key")) respuestas.set(clave, r);
      return HttpResponse.json(r, { status: 201 });
    }),
  ];
}
