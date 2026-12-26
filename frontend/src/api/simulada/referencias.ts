// API simulada: referencias por cultivo y alquiler de cada campo (docs/api-panel.md; 26/12/2026). Mismas reglas y mensajes que
// micampo/operaciones/referencias.py. Los ve quien ve todo y los cambia solo el dueño (RB-18).
import { http, HttpResponse } from "msw";
import type { Alquileres, ReferenciaCultivo, Referencias } from "../tipos";
import { esObjeto, invalido, leerCuerpo, noExiste, quienDe, sinPermiso } from "./comun";
import { CULTIVOS, type EstadoSim } from "./estado";
import { campanaDe } from "./gastos";
import { alquilerDe, MAXIMO_IMPORTE, numeroDe, rindesDe, vacio, veTodo } from "./proyecciones";

const SIN_PERMISO = "No tenés permiso para ver estos valores. Pedile al dueño que te los habilite.";

/** kg por ha, de arranque: malo, normal y bueno. */
const RINDES: Record<string, [string, string, string]> = {
  "cu-1": ["1500", "2200", "3000"], "cu-2": ["3500", "4500", "6000"], "cu-3": ["800", "1200", "2000"],
  "cu-4": ["1300", "1900", "2500"], "cu-5": ["1200", "1700", "2300"],
};

function referenciasDe(estado: EstadoSim): Referencias {
  return {
    cultivos: CULTIVOS.map(({ id, nombre }): ReferenciaCultivo => {
      const r = estado.referencias[id];
      const [malo, normal, bueno] = (r?.malo ? [r.malo, r.normal, r.bueno] : RINDES[id]) ?? [null, null, null];
      return { cultivo: { id, nombre }, malo, normal, bueno, cosecha: r?.cosecha ?? null, gasto_total: r?.gasto_total ?? null, vigente_desde: r?.vigente_desde ?? null };
    }),
  };
}

const alquileresDe = (estado: EstadoSim): Alquileres => ({ campana: campanaDe(estado.hoy), alquileres: estado.alquileres });

export function handlersReferencias(obtener: () => EstadoSim) {
  function ver(request: Request, cuerpo: (estado: EstadoSim) => Referencias | Alquileres) {
    const estado = obtener();
    const u = quienDe(estado, request);
    if (u instanceof Response) return u;
    return veTodo(estado, u) ? HttpResponse.json(cuerpo(estado)) : sinPermiso(SIN_PERMISO);
  }

  /** El cuerpo de un cambio, que solo hace el dueño. */
  async function cambio(request: Request, soloDueno: string): Promise<{ estado: EstadoSim; d: Record<string, unknown> } | Response> {
    const estado = obtener();
    const u = quienDe(estado, request);
    if (u instanceof Response) return u;
    const d = await leerCuerpo(request);
    if (!esObjeto(d)) return invalido("El pedido no es válido.");
    return u.rol === "dueno" ? { estado, d } : sinPermiso(soloDueno);
  }

  return [
    http.get("*/api/referencias", ({ request }) => ver(request, referenciasDe)),
    http.get("*/api/alquileres", ({ request }) => ver(request, alquileresDe)),

    http.put("*/api/referencias/:id", async ({ request, params }) => {
      const e = await cambio(request, "Solo el dueño puede cambiar los valores de referencia.");
      if (e instanceof Response) return e;
      const { estado, d } = e;
      const rindes = ["malo", "normal", "bueno"].every((k) => vacio(d[k])) ? { malo: null, normal: null, bueno: null } : rindesDe(d);
      if (rindes instanceof Response) return rindes;
      const cosecha = vacio(d.cosecha) ? null : numeroDe(d, "cosecha", "la cosecha", MAXIMO_IMPORTE, 4);
      if (cosecha instanceof Response) return cosecha;
      const gasto_total = vacio(d.gasto_total) ? null : numeroDe(d, "gasto_total", "el gasto total", MAXIMO_IMPORTE, 4);
      if (gasto_total instanceof Response) return gasto_total;
      if (rindes.malo === null && cosecha === null && gasto_total === null) return invalido("No hay ningún valor para guardar.");
      if (!CULTIVOS.some((c) => c.id === params.id)) return noExiste("Ese cultivo no existe.");
      estado.referencias[String(params.id)] = { ...rindes, cosecha, gasto_total, vigente_desde: estado.hoy };
      return HttpResponse.json(referenciasDe(estado));
    }),

    http.put("*/api/campos/:id/alquiler", async ({ request, params }) => {
      const e = await cambio(request, "Solo el dueño puede cambiar el alquiler de un campo.");
      if (e instanceof Response) return e;
      const { estado, d: { campana, modo, ...d } } = e;
      if (typeof campana !== "number" || !Number.isInteger(campana) || campana < 2000 || campana > 2100) return invalido("Esa campaña no existe.", "campana");
      if (modo !== "propio" && modo !== "alquilado_kg" && modo !== "alquilado_pct") return invalido("Elegí si el campo es propio o alquilado.", "modo");
      const alquiler = modo === "propio" ? null : alquilerDe(d, modo);
      if (alquiler instanceof Response) return alquiler;
      if (modo === "alquilado_kg" && vacio(d.cultivo_id)) return invalido("Elegí en qué grano se paga.", "cultivo_id");
      const grano = modo === "alquilado_kg" ? CULTIVOS.find((c) => c.id === d.cultivo_id) : null;
      if (grano === undefined) return invalido("Ese cultivo no existe.", "cultivo_id");
      const campo_id = String(params.id);
      if (!estado.campos.some((c) => c.id === campo_id)) return noExiste("El campo no existe.");
      estado.alquileres = [
        ...estado.alquileres.filter((a) => a.campo_id !== campo_id || a.campana !== campana),
        { campo_id, campana, modo, alquiler, cultivo: grano && { id: grano.id, nombre: grano.nombre } },
      ];
      return HttpResponse.json(alquileresDe(estado));
    }),
  ];
}
