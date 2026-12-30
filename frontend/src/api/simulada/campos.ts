// API simulada: configuración, campos y lotes (docs/api-panel.md, "Configuración" y "Campos y lotes"). Las reglas y
// los mensajes copian los del contrato.
import { http, HttpResponse } from "msw";
import type { Campo, Configuracion, Lote, Ubicacion, ZonaLluvia } from "../tipos";
import { formatearSinCeros, sumarTextos } from "../../util/numeros";
import { esObjeto, invalido, leerCuerpo, noExiste, quienDe, sinPermiso } from "./comun";
import { pronosticoSimulado } from "./pronostico";
import { idsDeZonas } from "./puntosLluvia";
import { CULTIVOS, TIPOS_LABOR, nuevoId, normalizarEscala, type CampoSim, type EstadoSim, type LoteSim, type UsuarioSim } from "./estado";

const SOLO_DUENO = "Solo el dueño puede crear, cambiar o borrar campos y lotes.";

export function configuracion(): Configuracion {
  return { cultivos: CULTIVOS, tipos_labor: TIPOS_LABOR };
}

const zonasDe = (estado: EstadoSim, ids: string[] = []): ZonaLluvia[] => ids.map((id) => ({ id, nombre: estado.puntos.find((p) => p.id === id)!.nombre }));

export function aLote(l: LoteSim, estado: EstadoSim): Lote {
  return {
    id: l.id, nombre: l.nombre, ha_limpias: l.ha_limpias, ha_monte: l.ha_monte,
    ha_totales: sumarTextos([l.ha_limpias, l.ha_monte]), ciclo: l.ciclo,
    zonas_lluvia: { propias: !!l.zonas?.length, zonas: zonasDe(estado, idsDeZonas(l, estado)) },
  };
}

function aCampo(estado: EstadoSim, c: CampoSim): Campo {
  const lotes = estado.lotes.filter((l) => l.campo_id === c.id).sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
  return { id: c.id, nombre: c.nombre, archivado: c.archivado, lotes: lotes.map((l) => aLote(l, estado)), zonas_lluvia: zonasDe(estado, c.zonas), ubicacion: c.ubicacion ?? null };
}

function nombreValido(valor: unknown): string | Response {
  if (typeof valor !== "string" || !valor.trim()) return invalido("Falta el nombre.", "nombre");
  return valor.trim();
}

/** Ha como texto: mismas reglas y mensajes del contrato. Devuelve el valor con dos decimales. */
function validarHa(valor: unknown, campo: string, faltante: string): string | Response {
  if (valor === undefined || valor === null || (typeof valor === "string" && !valor.trim())) return invalido(faltante, campo);
  if (typeof valor !== "string") return invalido('Las ha tienen que ir como texto, por ejemplo "12.5".', campo);
  const ha = normalizarEscala(valor, 2);
  if (ha === null) return invalido("Las ha tienen que ser un número.", campo);
  if (ha.startsWith("-")) return invalido("Las ha no pueden ser negativas.", campo);
  return ha;
}

/** Un punto en la Argentina, como preparar_ubicacion del backend. */
function ubicacionValida(v: unknown): Ubicacion | Response {
  if (!esObjeto(v) || typeof v.latitud !== "string" || typeof v.longitud !== "string") return invalido("Faltan la latitud y la longitud, como texto.", "ubicacion");
  const [lat, lon] = [v.latitud, v.longitud].map((x) => (x.trim() ? Number(x.replace(",", ".")) : NaN));
  if (!(lat >= -56 && lat <= -21 && lon >= -74 && lon <= -53)) return invalido("Ese punto no está en la Argentina. Fijate los números y los signos menos.", "ubicacion");
  return { latitud: String(Number(lat.toFixed(5))), longitud: String(Number(lon.toFixed(5))) };
}

export function handlersCampos(obtener: () => EstadoSim) {
  /** El usuario del pedido, o la respuesta de error. Con `soloDueno`, el encargado recibe 403. */
  function entrar(request: Request, soloDueno = false): { estado: EstadoSim; u: UsuarioSim } | Response {
    const estado = obtener();
    const u = quienDe(estado, request);
    if (u instanceof Response) return u;
    if (soloDueno && u.rol !== "dueno") return sinPermiso(SOLO_DUENO);
    return { estado, u };
  }

  return [
    http.get("*/api/configuracion", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      return HttpResponse.json(configuracion());
    }),

    http.get("*/api/campos", ({ request }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const conArchivados = new URL(request.url).searchParams.get("archivados") === "1";
      const campos = e.estado.campos
        .filter((c) => conArchivados || !c.archivado)
        .sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
      return HttpResponse.json({ campos: campos.map((c) => aCampo(e.estado, c)) });
    }),

    http.get("*/api/campos/:id/pronostico", ({ request, params }) => {
      const e = entrar(request);
      if (e instanceof Response) return e;
      const campo = e.estado.campos.find((c) => c.id === params.id);
      if (!campo) return noExiste("El campo no existe.");
      return HttpResponse.json(pronosticoSimulado(campo, e.estado.hoy));
    }),

    http.post("*/api/campos", async ({ request }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const cuerpo = await leerCuerpo(request);
      if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
      const nombre = nombreValido(cuerpo.nombre);
      if (nombre instanceof Response) return nombre;
      if (e.estado.campos.some((c) => c.nombre.toLowerCase() === nombre.toLowerCase())) return invalido("Ya hay un campo con ese nombre.", "nombre");
      const nuevo: CampoSim = { id: nuevoId(), nombre, archivado: false };
      e.estado.campos.push(nuevo);
      return HttpResponse.json(aCampo(e.estado, nuevo), { status: 201 });
    }),

    http.patch("*/api/campos/:id", async ({ request, params }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const c = e.estado.campos.find((x) => x.id === params.id);
      if (!c) return noExiste("El campo no existe.");
      const cuerpo = await leerCuerpo(request);
      if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
      const nombre = cuerpo.nombre === undefined && "ubicacion" in cuerpo ? c.nombre : nombreValido(cuerpo.nombre);
      if (nombre instanceof Response) return nombre;
      if (e.estado.campos.some((x) => x.id !== c.id && x.nombre.toLowerCase() === nombre.toLowerCase())) return invalido("Ya hay un campo con ese nombre.", "nombre");
      const ubicacion = cuerpo.ubicacion == null ? null : ubicacionValida(cuerpo.ubicacion);
      if (ubicacion instanceof Response) return ubicacion;
      if ("ubicacion" in cuerpo) c.ubicacion = ubicacion;
      c.nombre = nombre;
      return HttpResponse.json(aCampo(e.estado, c));
    }),

    http.post("*/api/campos/:id/archivar", ({ request, params }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const c = e.estado.campos.find((x) => x.id === params.id);
      if (!c) return noExiste("El campo no existe.");
      if (e.estado.lotes.some((l) => l.campo_id === c.id && l.ciclo)) {
        return invalido("Cerrá los lotes de este campo antes de archivarlo.", undefined, "ciclo_abierto");
      }
      c.archivado = true;
      return HttpResponse.json(aCampo(e.estado, c));
    }),

    http.post("*/api/campos/:id/desarchivar", ({ request, params }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const c = e.estado.campos.find((x) => x.id === params.id);
      if (!c) return noExiste("El campo no existe.");
      c.archivado = false;
      return HttpResponse.json(aCampo(e.estado, c));
    }),

    http.delete("*/api/campos/:id", ({ request, params }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const c = e.estado.campos.find((x) => x.id === params.id);
      if (!c) return noExiste("El campo no existe.");
      if (e.estado.lotes.some((l) => l.campo_id === c.id) || e.estado.alquileres.some((a) => a.campo_id === c.id)) return invalido("Este campo tiene lotes o alquiler cargado: no se puede borrar, pero lo podés archivar.", undefined, "en_uso");
      e.estado.campos = e.estado.campos.filter((x) => x.id !== c.id);
      return new HttpResponse(null, { status: 204 });
    }),

    http.post("*/api/lotes", async ({ request }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const cuerpo = await leerCuerpo(request);
      if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
      const nombre = nombreValido(cuerpo.nombre);
      if (nombre instanceof Response) return nombre;
      const campo = e.estado.campos.find((c) => c.id === cuerpo.campo_id);
      if (!campo) return invalido("El campo no existe.", "campo_id");
      if (e.estado.lotes.some((l) => l.campo_id === campo.id && l.nombre.toLowerCase() === nombre.toLowerCase())) {
        return invalido("Ya hay un lote con ese nombre en este campo.", "nombre");
      }
      const limpias = validarHa(cuerpo.ha_limpias, "ha_limpias", "Faltan las ha limpias.");
      if (limpias instanceof Response) return limpias;
      const monte = cuerpo.ha_monte === undefined || cuerpo.ha_monte === null ? "0.00" : validarHa(cuerpo.ha_monte, "ha_monte", "Faltan las ha de monte.");
      if (monte instanceof Response) return monte;
      const nuevo: LoteSim = { id: nuevoId(), campo_id: campo.id, nombre, ha_limpias: limpias, ha_monte: monte, ciclo: null, cerrados: [] };
      e.estado.lotes.push(nuevo);
      return HttpResponse.json(aLote(nuevo, e.estado), { status: 201 });
    }),

    http.patch("*/api/lotes/:id", async ({ request, params }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const l = e.estado.lotes.find((x) => x.id === params.id);
      if (!l) return noExiste("El lote no existe.");
      const cuerpo = await leerCuerpo(request);
      if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
      let nombre = l.nombre;
      if (cuerpo.nombre !== undefined) {
        const n = nombreValido(cuerpo.nombre);
        if (n instanceof Response) return n;
        if (e.estado.lotes.some((x) => x.id !== l.id && x.campo_id === l.campo_id && x.nombre.toLowerCase() === n.toLowerCase())) {
          return invalido("Ya hay un lote con ese nombre en este campo.", "nombre");
        }
        nombre = n;
      }
      let limpias = l.ha_limpias;
      if (cuerpo.ha_limpias !== undefined) {
        const h = validarHa(cuerpo.ha_limpias, "ha_limpias", "Faltan las ha limpias.");
        if (h instanceof Response) return h;
        limpias = h;
      }
      let monte = l.ha_monte;
      if (cuerpo.ha_monte !== undefined) {
        const h = validarHa(cuerpo.ha_monte, "ha_monte", "Faltan las ha de monte.");
        if (h instanceof Response) return h;
        monte = h;
      }
      // Si bajan las ha limpias, ninguna labor vigente del ciclo en curso puede quedar con más ha que las nuevas.
      if (l.ciclo && Number(limpias) < Number(l.ha_limpias)) {
        const ciclo = l.ciclo;
        const mayor = e.estado.labores.filter((x) => x.ciclo_id === ciclo.id && !x.anulada_en && Number(x.ha) > Number(limpias)).sort((a, b) => Number(b.ha) - Number(a.ha))[0];
        if (mayor) return invalido(`Hay labores de ${formatearSinCeros(mayor.ha)} ha en este ciclo: no podés bajar las ha limpias a ${formatearSinCeros(limpias)}.`, "ha_limpias");
      }
      if (cuerpo.zonas_lluvia !== undefined) {
        const ids = cuerpo.zonas_lluvia as string[];
        if (ids.length > 2) return invalido("Se pueden elegir hasta 2 zonas.", "zonas_lluvia");
        if (ids.some((id) => !e.estado.puntos.some((p) => p.id === id))) return invalido("Esa zona de lluvia no existe.", "zonas_lluvia");
        l.zonas = ids;
      }
      l.nombre = nombre;
      l.ha_monte = monte;
      // Las ha limpias valen para el ciclo en curso y los siguientes; los ciclos cerrados conservan las suyas (RN-12).
      l.ha_limpias = limpias;
      if (l.ciclo) l.ciclo = { ...l.ciclo, ha_limpias: limpias };
      return HttpResponse.json(aLote(l, e.estado));
    }),

    http.delete("*/api/lotes/:id", ({ request, params }) => {
      const e = entrar(request, true);
      if (e instanceof Response) return e;
      const l = e.estado.lotes.find((x) => x.id === params.id);
      if (!l) return noExiste("El lote no existe.");
      if (l.ciclo || l.cerrados.length) return invalido("Este lote ya tiene cargas: no se puede borrar.", undefined, "en_uso");
      e.estado.lotes = e.estado.lotes.filter((x) => x.id !== l.id);
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}

