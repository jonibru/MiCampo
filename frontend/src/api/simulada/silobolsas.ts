// API simulada: silobolsas (docs/api-panel.md, "Silobolsas"; RN-33). Mismas reglas y mensajes que
// micampo/operaciones/silobolsas.py. Las toneladas van como texto, sin pasar por coma flotante.
import { http, HttpResponse } from "msw";
import type { ListaSilobolsas, LoteDeSilobolsa, Silobolsa } from "../tipos";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto } from "./decimal";
import { enBolsa } from "./granos";
import { costoDe } from "./usos";
import { CULTIVOS, nuevoId, normalizarEscala, type EstadoSim, type SilobolsaSim, type UsuarioSim } from "./estado";

const NO_EXISTE = "La silobolsa no existe o ya está anulada.";
const ESCALA = 5; // la base guarda kilos con 2 decimales

/** Sin mayúsculas, acentos ni espacios de más (app.normalizar). */
const normalizar = (t: string) => t.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim().replace(/\s+/g, " ");
const sinCeros = (t: string) => (t.includes(".") ? t.replace(/\.?0+$/, "") : t);
const visible = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim() : null);

export function aSilobolsa(estado: EstadoSim, s: SilobolsaSim, u: UsuarioSim): Silobolsa {
  const lote = (id: string | null): LoteDeSilobolsa | null => {
    const l = estado.lotes.find((x) => x.id === id);
    return l ? { id: l.id, nombre: l.nombre, campo: estado.campos.find((c) => c.id === l.campo_id)!.nombre } : null;
  };
  const cultivo = CULTIVOS.find((c) => c.id === s.cultivo_id)!;
  const vacia = estado.productos.find((p) => p.id === estado.usos.find((x) => x.silobolsa_id === s.id)?.producto_id);
  return {
    id: s.id, nombre: s.nombre, fecha: s.fecha, lote: lote(s.lote_id), cultivo: { id: cultivo.id, nombre: cultivo.nombre },
    toneladas: s.toneladas, variedad: s.variedad, humedad: s.humedad, lote_origen: lote(s.lote_origen_id),
    vacia: vacia ? { id: vacia.id, nombre: vacia.nombre } : null, origen: s.origen,
    creado_por: { id: s.creado_por, nombre: estado.usuarios[s.creado_por]?.nombre ?? null }, creado_en: s.creado_en,
    puede_anular: u.rol === "dueno" || s.creado_por === u.id,
  };
}

type Validada = Pick<SilobolsaSim, "fecha" | "nombre" | "lote_id" | "cultivo_id" | "toneladas" | "variedad" | "humedad" | "lote_origen_id"> & { vacia_id: string | null };

function validar(estado: EstadoSim, cuerpo: unknown): Validada | Response {
  if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
  const falta = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim());
  if (falta(cuerpo.fecha)) return invalido("Falta la fecha.", "fecha");
  const fecha = validarFecha(cuerpo.fecha, "fecha");
  if (fecha instanceof Response) return fecha;
  if (fecha > estado.hoy) return invalido("La fecha de la silobolsa no puede ser futura.", "fecha");
  const nombre = visible(cuerpo.nombre);
  if (!nombre) return invalido("Falta el nombre.", "nombre");
  if (nombre.length > 60) return invalido("El nombre no puede tener más de 60 letras.", "nombre");
  if (falta(cuerpo.cultivo_id)) return invalido("Elegí el grano.", "cultivo_id");
  const variedad = visible(cuerpo.variedad);
  if (variedad && variedad.length > 120) return invalido("La variedad no puede tener más de 120 letras.", "variedad");

  if (falta(cuerpo.toneladas)) return invalido("Falta la cantidad.", "toneladas");
  const t = typeof cuerpo.toneladas === "string" ? aBig(cuerpo.toneladas, ESCALA) : null;
  if (t === null) return invalido("La cantidad tiene que ser un número.", "toneladas");
  if (t < 0n) return invalido("La cantidad no puede ser negativa.", "toneladas");
  if (t === 0n) return invalido("La cantidad tiene que ser más que cero.", "toneladas");
  if (t > aBig("500", ESCALA)!) return invalido("Son más de 500 toneladas para una sola silobolsa. ¿No serán kilos?", "toneladas", "parecen_kilos");

  const humedad = falta(cuerpo.humedad) ? null : typeof cuerpo.humedad === "string" ? normalizarEscala(cuerpo.humedad, 1) : undefined;
  if (humedad === undefined || (humedad === null && !falta(cuerpo.humedad))) return invalido("La humedad tiene que ser un número.", "humedad");
  if (humedad?.startsWith("-")) return invalido("La humedad no puede ser negativa.", "humedad");
  if (humedad && aBig(humedad, 1)! >= 1000n) return invalido("La humedad tiene que ser menos de 100 %.", "humedad");

  if (!CULTIVOS.some((c) => c.id === cuerpo.cultivo_id)) return noExiste("El cultivo no existe.");
  for (const id of [cuerpo.lote_id, cuerpo.lote_origen_id]) if (!falta(id) && !estado.lotes.some((l) => l.id === id)) return noExiste("El lote no existe.");
  if (!falta(cuerpo.vacia_id) && !estado.productos.some((p) => p.id === cuerpo.vacia_id && p.categoria === "silobolsa")) return noExiste("Esa silobolsa vacía no existe.");
  if (estado.silobolsas.some((s) => !s.anulada_en && normalizar(s.nombre) === normalizar(nombre))) return invalido("Ya hay una silobolsa con ese nombre.", "nombre");
  return {
    fecha, nombre, variedad, humedad, toneladas: sinCeros(aTexto(t, ESCALA)), cultivo_id: String(cuerpo.cultivo_id),
    lote_id: falta(cuerpo.lote_id) ? null : String(cuerpo.lote_id), lote_origen_id: falta(cuerpo.lote_origen_id) ? null : String(cuerpo.lote_origen_id),
    vacia_id: falta(cuerpo.vacia_id) ? null : String(cuerpo.vacia_id),
  };
}

export function handlersSilobolsas(estado: () => EstadoSim) {
  const vigentes = () => estado().silobolsas.filter((s) => s.anulada_en === null);

  return [
    http.get("*/api/silobolsas", ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      // Con lo que tienen hoy: las que ya se vaciaron no van.
      const lista = vigentes().map((s) => ({ ...s, toneladas: sinCeros(aTexto(enBolsa(e, s), ESCALA)) })).filter((s) => s.toneladas !== "0").sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en) || b.id.localeCompare(a.id));
      const usados = new Set(lista.map((s) => /^silobolsa (\d{1,9})$/.exec(normalizar(s.nombre))?.[1]).filter(Boolean).map(Number));
      let n = 1;
      while (usados.has(n)) n++;
      const totales = CULTIVOS.map((c) => ({ c, suyas: lista.filter((s) => s.cultivo_id === c.id) })).filter((x) => x.suyas.length > 0)
        .map(({ c, suyas }) => ({ c, n: suyas.length, t: suyas.reduce((s, x) => s + aBig(x.toneladas, ESCALA)!, 0n) }))
        .sort((a, b) => (a.t === b.t ? a.c.nombre.localeCompare(b.c.nombre, "es") : a.t < b.t ? 1 : -1));
      return HttpResponse.json({
        nombre_sugerido: `Silobolsa ${n}`,
        totales: totales.map((x) => ({ cultivo: { id: x.c.id, nombre: x.c.nombre }, toneladas: sinCeros(aTexto(x.t, ESCALA)), silobolsas: x.n })),
        silobolsas: lista.map((s) => aSilobolsa(e, s, u)),
      } satisfies ListaSilobolsas);
    }),

    http.get("*/api/silobolsas/:id", ({ request, params }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const s = vigentes().find((x) => x.id === params.id);
      return s ? HttpResponse.json(aSilobolsa(e, { ...s, toneladas: sinCeros(aTexto(enBolsa(e, s), ESCALA)) }, u)) : noExiste(NO_EXISTE);
    }),

    http.post("*/api/silobolsas", async ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      // Clave contra duplicados: si ya se usó, no se carga de nuevo y se responde lo mismo que la primera vez.
      const clave = request.headers.get("Idempotency-Key");
      const yaCargada = clave ? e.claves[`${u.id}:${clave}`] : undefined;
      if (yaCargada) return HttpResponse.json(aSilobolsa(e, e.silobolsas.find((x) => x.id === yaCargada)!, u), { status: 201 });
      const v = validar(e, await leerCuerpo(request));
      if (v instanceof Response) return v;
      const { vacia_id, ...datos } = v;
      const nueva: SilobolsaSim = {
        id: nuevoId(), ...datos, origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
      };
      e.silobolsas.push(nueva);
      // La vacía sale del stock con su costo, como en app.cargar_silobolsa.
      if (vacia_id) {
        e.usos.push({
          id: nuevoId(), fecha: nueva.fecha, producto_id: vacia_id, cantidad: "1.000", costo_usd: costoDe(e.productos.find((p) => p.id === vacia_id)!, "1.000"),
          silobolsa_id: nueva.id, origen: "panel", creado_por: u.id, creado_en: nueva.creado_en, anulada_en: null, anulada_por: null, motivo_anulacion: null,
        });
      }
      if (clave) e.claves[`${u.id}:${clave}`] = nueva.id;
      return HttpResponse.json(aSilobolsa(e, nueva, u), { status: 201 });
    }),

    http.post("*/api/silobolsas/:id/anular", async ({ request, params }) => {
      const u = quienDe(estado(), request);
      if (u instanceof Response) return u;
      const s = vigentes().find((x) => x.id === params.id);
      if (!s) return noExiste(NO_EXISTE);
      if (u.rol !== "dueno" && s.creado_por !== u.id) return sinPermiso("Solo podés anular las silobolsas que cargaste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      s.anulada_en = horaArgentina();
      s.anulada_por = u.id;
      s.motivo_anulacion = motivo;
      const uso = estado().usos.find((x) => x.silobolsa_id === s.id);
      if (uso) Object.assign(uso, { anulada_en: s.anulada_en, anulada_por: s.anulada_por, motivo_anulacion: motivo });
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
