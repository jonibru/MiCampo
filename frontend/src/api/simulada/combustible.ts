// API simulada: combustible (docs/api-panel.md, "Combustible"; RF-45, RN-01, RN-16). Solo gasoil: ni
// costo ni stock, con el precio opcional. Mismos mensajes que el backend; los importes no pasan por coma flotante.
import { http, HttpResponse } from "msw";
import type { Combustible, ListaCombustible, Moneda } from "../tipos";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, periodo, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { TC_SIM, nuevoId, normalizarEscala, type CombustibleSim, type EstadoSim, type UsuarioSim } from "./estado";
import { veCostos } from "./productos";

const TC = aBig(TC_SIM, 4)!;

interface Revisado {
  fecha: string;
  litros: string; // 2 decimales
  moneda: Moneda;
  precio_litro: string | null; // 4 decimales
  importe_total: string | null; // 2 decimales
}

/** _datos_combustible: el pedido validado, con sus mismos mensajes. */
function validar(estado: EstadoSim, cuerpo: unknown): Revisado | Response {
  if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
  if (cuerpo.tipo_cambio !== undefined && cuerpo.tipo_cambio !== null) return invalido("El tipo de cambio no se carga: se usa el actual.", "tipo_cambio");

  if (cuerpo.fecha === undefined || cuerpo.fecha === null || cuerpo.fecha === "") return invalido("Falta la fecha.", "fecha");
  const fecha = validarFecha(cuerpo.fecha, "fecha");
  if (fecha instanceof Response) return fecha;
  if (fecha > estado.hoy) return invalido("La fecha de la carga no puede ser futura.", "fecha");

  const textoLitros = typeof cuerpo.litros === "string" ? cuerpo.litros.trim() : cuerpo.litros;
  if (textoLitros === undefined || textoLitros === null || textoLitros === "") return invalido("Faltan los litros.", "litros");
  const litros = typeof textoLitros === "string" ? normalizarEscala(textoLitros, 2) : null;
  if (litros === null) return invalido("Los litros tienen que ser un número.", "litros");
  if (aBig(litros, 2)! <= 0n) return invalido("Los litros tienen que ser más que cero.", "litros");

  const moneda = cuerpo.moneda === undefined || cuerpo.moneda === null ? "ARS" : cuerpo.moneda;
  if (moneda !== "ARS" && moneda !== "USD") return invalido("Elegí la moneda del precio.", "moneda");

  const hayLitro = cuerpo.precio_litro !== undefined && cuerpo.precio_litro !== null && cuerpo.precio_litro !== "";
  const hayTotal = cuerpo.importe_total !== undefined && cuerpo.importe_total !== null && cuerpo.importe_total !== "";
  if (!hayLitro && !hayTotal) return { fecha, litros, moneda, precio_litro: null, importe_total: null };
  if (hayLitro && hayTotal) return invalido("Va el precio por litro o el total, no los dos.", "precio_litro");
  if (hayLitro) {
    const p = typeof cuerpo.precio_litro === "string" ? normalizarEscala(cuerpo.precio_litro, 4) : null;
    if (p === null || aBig(p, 4)! <= 0n) return invalido("El precio por litro tiene que ser más que cero.", "precio_litro");
    return { fecha, litros, moneda, precio_litro: p, importe_total: null };
  }
  const t = typeof cuerpo.importe_total === "string" ? normalizarEscala(cuerpo.importe_total, 2) : null;
  if (t === null || aBig(t, 2)! <= 0n) return invalido("El total tiene que ser más que cero.", "importe_total");
  return { fecha, litros, moneda, precio_litro: null, importe_total: t };
}

/** La carga como la ve esa persona: sin importes si no ve costos (RB-18). */
export function aCombustible(estado: EstadoSim, c: CombustibleSim, u: UsuarioSim): Combustible {
  const base: Combustible = {
    id: c.id,
    fecha: c.fecha,
    litros: c.litros,
    origen: c.origen,
    creado_por: { id: c.creado_por, nombre: estado.usuarios[c.creado_por]?.nombre ?? "?" },
    creado_en: c.creado_en,
    // El dueño anula cualquiera; el encargado, solo las suyas (app.reglas_carga).
    puede_anular: u.rol === "dueno" || c.creado_por === u.id,
  };
  if (!veCostos(estado, u)) return base;
  return {
    ...base,
    moneda: c.moneda, precio_litro: c.precio_litro, importe_total: c.importe_total, tipo_cambio: c.tipo_cambio,
    total_usd: c.total_usd, precio_litro_usd: c.precio_litro_usd,
  };
}

export function handlersCombustible(estado: () => EstadoSim) {
  const vigentes = () => estado().combustible.filter((c) => c.anulada_en === null);

  return [
    http.get("*/api/combustible", ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const p = periodo(request, e.hoy, 30);
      if (p instanceof Response) return p;
      const lista = vigentes()
        .filter((c) => c.fecha >= p.desde && c.fecha <= p.hasta)
        .sort((a, b) => (a.fecha === b.fecha ? b.creado_en.localeCompare(a.creado_en) : b.fecha.localeCompare(a.fecha)));
      const cuerpo: ListaCombustible = {
        ...p,
        litros: aTexto(lista.reduce((s, c) => s + aBig(c.litros, 2)!, 0n), 2),
        cargas: lista.map((c) => aCombustible(e, c, u)),
      };
      if (veCostos(e, u)) cuerpo.total_usd = aTexto(lista.reduce((s, c) => s + (c.total_usd === null ? 0n : aBig(c.total_usd, 2)!), 0n), 2);
      return HttpResponse.json(cuerpo);
    }),

    http.post("*/api/combustible/revisar", async ({ request }) => {
      const u = quienDe(estado(), request);
      if (u instanceof Response) return u;
      const v = validar(estado(), await leerCuerpo(request));
      if (v instanceof Response) return v;
      return HttpResponse.json(v);
    }),

    http.post("*/api/combustible", async ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      // Clave contra duplicados: si ya se usó, no se carga de nuevo y se responde lo mismo que la primera vez.
      const clave = request.headers.get("Idempotency-Key");
      const yaCargada = clave ? e.claves[`${u.id}:${clave}`] : undefined;
      if (yaCargada) return HttpResponse.json(aCombustible(e, e.combustible.find((x) => x.id === yaCargada)!, u), { status: 201 });
      const v = validar(e, await leerCuerpo(request));
      if (v instanceof Response) return v;

      const litros = aBig(v.litros, 2)!;
      // El total (2 decimales) y el precio por litro (4): el dicho y el calculado, en la moneda de la carga.
      const importes = () => {
        if (v.importe_total === null && v.precio_litro === null) return { precio_litro: null, importe_total: null, tipo_cambio: null, total_usd: null, precio_litro_usd: null };
        const total = v.importe_total !== null ? aBig(v.importe_total, 2)! : mulDiv(litros, aBig(v.precio_litro!, 4)!, pot10(4));
        const porLitro = v.precio_litro !== null ? aBig(v.precio_litro, 4)! : mulDiv(total, pot10(4), litros);
        const enPesos = v.moneda === "ARS";
        const totalUsd = enPesos ? mulDiv(total, pot10(4), TC) : total;
        return {
          precio_litro: aTexto(porLitro, 4), importe_total: aTexto(total, 2), tipo_cambio: enPesos ? TC_SIM : null,
          total_usd: aTexto(totalUsd, 2), precio_litro_usd: aTexto(mulDiv(totalUsd, pot10(4), litros), 4),
        };
      };
      const nueva: CombustibleSim = {
        id: nuevoId(), fecha: v.fecha, litros: v.litros, moneda: v.moneda, ...importes(),
        origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
      };
      e.combustible.push(nueva);
      if (clave) e.claves[`${u.id}:${clave}`] = nueva.id;
      return HttpResponse.json(aCombustible(e, nueva, u), { status: 201 });
    }),

    http.post("*/api/combustible/:id/anular", async ({ request, params }) => {
      const u = quienDe(estado(), request);
      if (u instanceof Response) return u;
      const c = vigentes().find((x) => x.id === params.id);
      if (!c) return noExiste("La carga de combustible no existe o ya está anulada.");
      if (u.rol !== "dueno" && c.creado_por !== u.id) return sinPermiso("Solo podés anular las cargas de combustible que hiciste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      c.anulada_en = horaArgentina();
      c.anulada_por = u.id;
      c.motivo_anulacion = motivo;
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
