// Historial con filtros de la API simulada (docs/api-panel.md, "Historial"; RF-38, HU-19): como
// micampo/operaciones/historial.py (buscar_cargas), con los mismos permisos y mensajes.
import { http, HttpResponse } from "msw";
import type { AnulacionCarga, CargaHistorial, DetalleLaborApi, EdicionLabor, HistorialFiltrado, ListaPersonas, Lluvia, TipoCargaHistorial } from "../tipos";
import type { EstadoSim, LaborSim, LluviaSim, LoteSim, UsuarioSim } from "./estado";
import { cuentaEnLote } from "./puntosLluvia";
import { veCostos } from "./productos";
import { invalido, noExiste, periodo, quienDe, sinPermiso } from "./comun";
import { aCombustible } from "./combustible";
import { aCompra } from "./compras";
import { aDesmonte } from "./desmontes";
import { aGrano } from "./granos";
import { aLabor, cambiosDe } from "./labores";
import { aSilobolsa } from "./silobolsas";
import { aUso } from "./usos";

const TIPOS: TipoCargaHistorial[] = ["labor", "lluvia", "compra", "gasoil", "desmonte", "silobolsa", "uso", "grano"];
const SOLO_DUENO = "Quién cargó cada cosa lo ve solo el dueño.";

interface Fila {
  tipo: TipoCargaHistorial;
  id: string;
  fecha: string;
  creado_en: string;
  creado_por: string;
  lote_id: string | null;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
  incompleta: boolean;
  armar: () => CargaHistorial;
  /** Una lluvia: si cuenta para ese lote. */
  cuentaEn?: (lote: LoteSim) => boolean;
}

function anulacionDe(estado: EstadoSim, f: { anulada_en: string | null; anulada_por: string | null; motivo_anulacion: string | null }): AnulacionCarga | null {
  if (!f.anulada_en || !f.anulada_por) return null;
  return {
    anulada_en: f.anulada_en, anulada_por: { id: f.anulada_por, nombre: estado.usuarios[f.anulada_por]?.nombre ?? null },
    origen: "panel", motivo: f.motivo_anulacion,
  };
}

/** Una carga anulada no se vuelve a anular. */
const vista = <T extends { puede_anular: boolean }>(carga: T, anulada: boolean): T => (anulada ? { ...carga, puede_anular: false } : carga);

/** Quién la cargó primero y qué cambió la última edición; null si no se editó. */
function edicionDe(e: EstadoSim, l: LaborSim, u: UsuarioSim): EdicionLabor | null {
  const anterior = e.labores.find((x) => x.id === l.corrige_id);
  if (!anterior) return null;
  let primera = anterior;
  for (let x: LaborSim | undefined = anterior; x; x = e.labores.find((y) => y.id === x!.corrige_id)) primera = x;
  return {
    cargada_por: { id: primera.creado_por, nombre: e.usuarios[primera.creado_por]?.nombre ?? null }, cargada_en: primera.creado_en,
    cargada_desde: primera.origen, cambios: cambiosDe(e, anterior, l, u),
  };
}

export function handlersHistorial(obtener: () => EstadoSim, aLluvia: (l: LluviaSim, u: UsuarioSim) => Lluvia) {
  function filas(e: EstadoSim, u: UsuarioSim): Fila[] {
    const fila = (tipo: TipoCargaHistorial, x: Omit<Fila, "tipo" | "lote_id" | "incompleta" | "armar">, cuerpo: object, mas: Partial<Fila> = {}): Fila => ({
      tipo, id: x.id, fecha: x.fecha, creado_en: x.creado_en, creado_por: x.creado_por, anulada_en: x.anulada_en,
      anulada_por: x.anulada_por, motivo_anulacion: x.motivo_anulacion, lote_id: null, incompleta: false,
      armar: () => {
        const anulacion = anulacionDe(e, x);
        return { tipo, fecha: x.fecha, [tipo]: cuerpo, ...(anulacion ? { anulacion } : {}) } as unknown as CargaHistorial;
      },
      ...mas,
    });
    return [
      ...e.labores.map((l) => fila("labor", l, vista(aLabor(e, l, u), !!l.anulada_en), { lote_id: l.lote_id, incompleta: l.costos.costo_incompleto })),
      ...e.lluvias.map((l) => fila("lluvia", l, vista(aLluvia(l, u), !!l.anulada_en), { cuentaEn: (lote) => cuentaEnLote(l, lote, e) })),
      ...e.compras.map((c) => fila("compra", c, vista(aCompra(e, c, u), !!c.anulada_en))),
      ...e.combustible.map((c) => fila("gasoil", c, vista(aCombustible(e, c, u), !!c.anulada_en))),
      ...e.desmontes.map((d) => fila("desmonte", d, vista(aDesmonte(e, d, u), !!d.anulada_en), { lote_id: d.lote_id })),
      // Las que se armaron con una cosecha ya están en ella.
      ...e.silobolsas.filter((s) => s.toneladas !== "0").map((s) => fila("silobolsa", s, vista(aSilobolsa(e, s, u), !!s.anulada_en), { lote_id: s.lote_id })),
      ...e.usos.map((x) => fila("uso", x, vista(aUso(e, x, u), !!x.anulada_en))),
      ...e.movimientos.map((m) => fila("grano", m, vista(aGrano(e, m, u), !!m.anulada_en), { lote_id: m.lote_id })),
    ];
  }

  return [
    http.get("*/api/historial", ({ request }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const p = periodo(request, e.hoy, 30);
      if (p instanceof Response) return p;
      const q = new URL(request.url).searchParams;
      const tipo = q.get("tipo");
      const lote = q.get("lote");
      const persona = q.get("persona");
      const anuladas = q.get("anuladas") || "sin";
      const ver = q.get("ver");
      const limite = Number(q.get("limite") || 30);
      if (ver && ver !== "costo-incompleto") return invalido("Ese filtro no existe.", "ver");
      if (!Number.isInteger(limite) || limite < 1 || limite > 100) return invalido("El límite tiene que ser un número entre 1 y 100.", "limite");
      if (tipo && !TIPOS.includes(tipo as TipoCargaHistorial)) return invalido("Ese tipo de carga no existe.", "tipo");
      if (!["sin", "con", "solo"].includes(anuladas)) return invalido("Las anuladas van sin, con o solo.", "anuladas");
      if (persona && u.rol !== "dueno") return sinPermiso(SOLO_DUENO);
      if (anuladas !== "sin" && u.rol !== "dueno") return sinPermiso("Las cargas anuladas las ve solo el dueño.");
      if (ver && !veCostos(e, u)) return sinPermiso("No tenés permiso para ver costos.");
      const loteExiste = !lote || e.lotes.some((l) => l.id === lote);
      const lista = filas(e, u)
        .filter((f) => f.fecha >= p.desde && f.fecha <= p.hasta)
        .filter((f) => !tipo || f.tipo === tipo)
        .filter((f) => !persona || f.creado_por === persona)
        // Con un lote: sus labores, desmontes y silobolsas, y las lluvias que cuentan ahí.
        .filter((f) => loteExiste && (!lote || f.lote_id === lote || !!f.cuentaEn?.(e.lotes.find((l) => l.id === lote)!)))
        .filter((f) => anuladas === "con" || (anuladas === "solo") === (f.anulada_en !== null))
        .filter((f) => !ver || f.incompleta)
        .sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en) || b.id.localeCompare(a.id));
      const cursor = q.get("cursor");
      const desde = cursor ? lista.findIndex((f) => f.id === cursor) + 1 : 0;
      const pagina = lista.slice(desde, desde + limite);
      const cuerpo: HistorialFiltrado = {
        ...p, total: lista.length, cargas: pagina.map((f) => f.armar()),
        siguiente: desde + limite < lista.length ? pagina[pagina.length - 1].id : null,
      };
      return HttpResponse.json(cuerpo);
    }),

    http.get("*/api/historial/personas", ({ request }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      if (u.rol !== "dueno") return sinPermiso(SOLO_DUENO);
      const personas = Object.values(e.usuarios)
        .map((x) => ({ id: x.id, nombre: x.nombre, activa: x.activa }))
        .sort((a, b) => Number(b.activa) - Number(a.activa) || a.nombre.localeCompare(b.nombre, "es"));
      return HttpResponse.json({ personas } satisfies ListaPersonas);
    }),

    http.get("*/api/labores/:id", ({ request, params }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const l = e.labores.find((x) => x.id === params.id);
      if (!l || (l.anulada_en && u.rol !== "dueno")) return noExiste("La labor no existe o ya está anulada.");
      return HttpResponse.json({ labor: vista(aLabor(e, l, u), !!l.anulada_en), anulacion: anulacionDe(e, l), edicion: edicionDe(e, l, u) } satisfies DetalleLaborApi);
    }),
  ];
}
