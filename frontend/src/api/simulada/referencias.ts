// API simulada: referencias por cultivo y alquiler de cada campo (docs/api-panel.md; 26/12/2026). Mismas reglas y mensajes que
// micampo/operaciones/referencias.py. Los ve quien ve todo y los cambia solo el dueño (RB-18).
import { http, HttpResponse } from "msw";
import type { Alquileres, ReferenciaCultivo, Referencias } from "../tipos";
import { esObjeto, invalido, leerCuerpo, noExiste, quienDe, sinPermiso } from "./comun";
import { CULTIVOS, type EstadoSim } from "./estado";
import { campanaDe } from "./gastos";
import { alquilerDe, masQueCero, MAXIMO_IMPORTE, numeroDe, rindesDe, vacio, veTodo } from "./proyecciones";

const SIN_PERMISO = "No tenés permiso para ver estos valores. Pedile al dueño que te los habilite.";

/** Lo predeterminado: malo, normal y bueno en kg por ha, y para esos cultivos, la cosecha y el flete y comisión. */
const RINDES: Record<string, [string, string, string]> = {
  "cu-1": ["1500", "2200", "3000"], "cu-2": ["3500", "4500", "6000"], "cu-3": ["800", "1200", "2000"],
  "cu-4": ["1300", "1900", "2500"], "cu-5": ["1200", "1700", "2300"],
};
const COSECHA = "60", FLETE = "56";

/** Lo que rige hoy de un cultivo: lo cargado o, si falta, lo predeterminado. */
export function referenciaDe(estado: EstadoSim, { id, nombre }: { id: string; nombre: string }): ReferenciaCultivo {
  const r = estado.referencias[id], g = estado.granos[id], predeterminado = id in RINDES;
  const [malo, normal, bueno] = (r?.malo ? [r.malo, r.normal, r.bueno] : RINDES[id]) ?? [null, null, null];
  return {
    cultivo: { id, nombre }, malo, normal, bueno, cosecha: r?.cosecha ?? (predeterminado ? COSECHA : null),
    precio: g?.precio ?? null, precio_desde: g?.precio ? (g.precio_desde ?? estado.hoy) : null, flete: g?.flete ?? (predeterminado ? FLETE : null),
    gasto_total: r?.gasto_total ?? null, vigente_desde: r?.vigente_desde ?? null,
  };
}

const referenciasDe = (estado: EstadoSim): Referencias => ({ cultivos: CULTIVOS.map((c) => referenciaDe(estado, c)) });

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
      const precio = vacio(d.precio) ? null : masQueCero(numeroDe(d, "precio", "el precio de venta", MAXIMO_IMPORTE, 4), "precio", "El precio de venta");
      if (precio instanceof Response) return precio;
      const flete = vacio(d.flete) ? null : numeroDe(d, "flete", "el flete y comisión", MAXIMO_IMPORTE, 4);
      if (flete instanceof Response) return flete;
      const id = String(params.id);
      const cultivo = CULTIVOS.find((c) => c.id === id);
      if (!cultivo) return noExiste("Ese cultivo no existe.");
      const antes = referenciaDe(estado, cultivo), nuevo = flete ?? (id in RINDES ? FLETE : null);
      if (precio === null && antes.precio !== null) return invalido("Falta el precio de venta.", "precio");
      if (nuevo === null && antes.flete !== null) return invalido("Falta el flete y comisión. Si no pagás, poné 0.", "flete");
      estado.granos[id] = { precio, flete: nuevo, precio_desde: precio === antes.precio ? (antes.precio_desde ?? estado.hoy) : estado.hoy };
      estado.referencias[id] = { ...rindes, cosecha, gasto_total, vigente_desde: estado.hoy };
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
