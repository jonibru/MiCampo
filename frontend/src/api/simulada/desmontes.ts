// API simulada: desmonte (docs/api-panel.md, "Desmonte"; RF-02, RN-18, RN-15, RN-01, RN-16). Pasa ha de monte a limpias
// en el lote; el costo va al establecimiento, no al lote. Mismos mensajes que el backend.
import { http, HttpResponse } from "msw";
import type { CostoDesmonte, Desmonte, ListaDesmontes } from "../tipos";
import { formatearSinCeros } from "../../util/numeros";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, periodo, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { TC_SIM, nuevoId, normalizarEscala, type DesmonteSim, type EstadoSim, type LoteSim, type UsuarioSim } from "./estado";
import { veCostos } from "./productos";

const TC = aBig(TC_SIM, 4)!;

interface Revisado {
  lote: LoteSim;
  fecha: string;
  ha: string; // 2 decimales
  costo: CostoDesmonte; // importe con 4 decimales
}

/** Valida el pedido como el backend, con sus mensajes y en su orden. */
function validar(estado: EstadoSim, cuerpo: unknown): Revisado | Response {
  if (!esObjeto(cuerpo)) return invalido("El pedido no es válido.");
  if (typeof cuerpo.lote_id !== "string" || !cuerpo.lote_id) return invalido("Falta el lote.", "lote_id");
  const lote = estado.lotes.find((l) => l.id === cuerpo.lote_id);
  if (!lote) return noExiste("El lote no existe.");

  if (cuerpo.fecha === undefined || cuerpo.fecha === null || cuerpo.fecha === "") return invalido("Falta la fecha.", "fecha");
  const fecha = validarFecha(cuerpo.fecha, "fecha");
  if (fecha instanceof Response) return fecha;
  if (fecha > estado.hoy) return invalido("La fecha del desmonte no puede ser futura.", "fecha");

  if (lote.ciclo?.estado === "abierto") {
    return invalido("El lote ya está sembrado: el desmonte se carga antes de la siembra.", "lote_id", "lote_sembrado");
  }

  const ha = typeof cuerpo.ha === "string" ? normalizarEscala(cuerpo.ha, 2) : null;
  if (cuerpo.ha === undefined || cuerpo.ha === null || cuerpo.ha === "" || ha === null) return invalido("Las ha tienen que ser un número.", "ha");
  if (aBig(ha, 2)! <= 0n) return invalido("Las ha tienen que ser más que cero.", "ha");
  if (aBig(ha, 2)! > aBig(lote.ha_monte, 2)!) {
    return invalido(`El lote tiene ${formatearSinCeros(lote.ha_monte)} ha de monte: no se pueden desmontar ${formatearSinCeros(ha)}.`, "ha", "ha_de_monte");
  }

  if (!esObjeto(cuerpo.costo)) return invalido("Falta el costo.", "costo.importe");
  const costo = cuerpo.costo;
  if (costo.tipo_cambio !== undefined && costo.tipo_cambio !== null) return invalido("El tipo de cambio no se carga: se usa el actual.", "costo.tipo_cambio");
  if (costo.importe === undefined || costo.importe === null || costo.importe === "") return invalido("Falta el costo.", "costo.importe");
  const importe = typeof costo.importe === "string" ? normalizarEscala(costo.importe, 4) : null;
  if (importe === null) return invalido("El importe tiene que ser un número.", "costo.importe");
  if (aBig(importe, 4)! < 0n) return invalido("El importe no puede ser negativo.", "costo.importe");
  if (costo.por !== "ha" && costo.por !== "total") return invalido("Elegí si el costo es por ha o total.", "costo.por");
  const moneda = costo.moneda === undefined || costo.moneda === null ? "USD" : costo.moneda;
  if (moneda !== "USD" && moneda !== "ARS") return invalido("Elegí la moneda del costo.", "costo.moneda");
  return { lote, fecha, ha, costo: { importe, por: costo.por, moneda } };
}

function costoUsd(r: { ha: string; costo: CostoDesmonte }): string {
  const importe = aBig(r.costo.importe, 4)!;
  // Por ha: importe × ha; total: el importe. En pesos, con el tipo de cambio actual.
  const total = r.costo.por === "ha" ? mulDiv(importe, aBig(r.ha, 2)!, pot10(2)) : importe;
  const usd = r.costo.moneda === "ARS" ? mulDiv(total, pot10(4), TC) : total;
  return aTexto(mulDiv(usd, 1n, pot10(2)), 2);
}

export function aDesmonte(estado: EstadoSim, d: DesmonteSim, u: UsuarioSim): Desmonte {
  const lote = estado.lotes.find((l) => l.id === d.lote_id)!;
  const campo = estado.campos.find((c) => c.id === lote.campo_id)!;
  const base: Desmonte = {
    id: d.id,
    lote: { id: lote.id, nombre: lote.nombre, campo: campo.nombre },
    fecha: d.fecha,
    ha: d.ha,
    origen: d.origen,
    creado_por: { id: d.creado_por, nombre: estado.usuarios[d.creado_por]?.nombre ?? "?" },
    creado_en: d.creado_en,
    puede_anular: u.rol === "dueno" || d.creado_por === u.id,
  };
  return veCostos(estado, u) ? { ...base, costo: d.costo, costo_usd: d.costo_usd } : base;
}

export function handlersDesmontes(estado: () => EstadoSim) {
  const vigentes = () => estado().desmontes.filter((d) => d.anulada_en === null);

  return [
    http.get("*/api/desmontes", ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const p = periodo(request, e.hoy, 365);
      if (p instanceof Response) return p;
      const loteId = new URL(request.url).searchParams.get("lote_id");
      const lista = vigentes()
        .filter((d) => d.fecha >= p.desde && d.fecha <= p.hasta && (!loteId || d.lote_id === loteId))
        .sort((a, b) => (a.fecha === b.fecha ? b.creado_en.localeCompare(a.creado_en) : b.fecha.localeCompare(a.fecha)));
      const cuerpo: ListaDesmontes = {
        ...p,
        ha: aTexto(lista.reduce((s, d) => s + aBig(d.ha, 2)!, 0n), 2),
        desmontes: lista.map((d) => aDesmonte(e, d, u)),
      };
      if (veCostos(e, u)) cuerpo.costo_usd = aTexto(lista.reduce((s, d) => s + aBig(d.costo_usd, 2)!, 0n), 2);
      return HttpResponse.json(cuerpo);
    }),

    http.post("*/api/desmontes/revisar", async ({ request }) => {
      const u = quienDe(estado(), request);
      if (u instanceof Response) return u;
      const v = validar(estado(), await leerCuerpo(request));
      if (v instanceof Response) return v;
      return HttpResponse.json({ lote_id: v.lote.id, fecha: v.fecha, ha: v.ha, costo: v.costo });
    }),

    http.post("*/api/desmontes", async ({ request }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      // Clave contra duplicados: si ya se usó, no se carga de nuevo y se responde lo mismo que la primera vez.
      const clave = request.headers.get("Idempotency-Key");
      const yaCargada = clave ? e.claves[`${u.id}:${clave}`] : undefined;
      if (yaCargada) return HttpResponse.json(aDesmonte(e, e.desmontes.find((x) => x.id === yaCargada)!, u), { status: 201 });
      const v = validar(e, await leerCuerpo(request));
      if (v instanceof Response) return v;

      // Pasa de monte a limpias; el ciclo en preparación toma las ha nuevas.
      const limpias = aBig(v.lote.ha_limpias, 2)! + aBig(v.ha, 2)!;
      v.lote.ha_limpias = aTexto(limpias, 2);
      v.lote.ha_monte = aTexto(aBig(v.lote.ha_monte, 2)! - aBig(v.ha, 2)!, 2);
      if (v.lote.ciclo?.estado === "en_preparacion") v.lote.ciclo.ha_limpias = v.lote.ha_limpias;

      const nuevo: DesmonteSim = {
        id: nuevoId(), lote_id: v.lote.id, fecha: v.fecha, ha: v.ha,
        costo: { ...v.costo, tipo_cambio: v.costo.moneda === "ARS" ? TC_SIM : null }, costo_usd: costoUsd(v),
        origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
      };
      e.desmontes.push(nuevo);
      if (clave) e.claves[`${u.id}:${clave}`] = nuevo.id;
      return HttpResponse.json(aDesmonte(e, nuevo, u), { status: 201 });
    }),

    http.post("*/api/desmontes/:id/anular", async ({ request, params }) => {
      const e = estado();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const d = vigentes().find((x) => x.id === params.id);
      if (!d) return noExiste("El desmonte no existe o ya está anulado.");
      if (u.rol !== "dueno" && d.creado_por !== u.id) return sinPermiso("Solo podés anular los desmontes que cargaste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      const lote = e.lotes.find((l) => l.id === d.lote_id)!;
      if (aBig(lote.ha_limpias, 2)! < aBig(d.ha, 2)!) {
        return invalido(`El lote tiene ${formatearSinCeros(lote.ha_limpias)} ha limpias: no se puede deshacer un desmonte de ${formatearSinCeros(d.ha)} ha.`, "ha");
      }
      // Las ha vuelven a ser de monte.
      lote.ha_limpias = aTexto(aBig(lote.ha_limpias, 2)! - aBig(d.ha, 2)!, 2);
      lote.ha_monte = aTexto(aBig(lote.ha_monte, 2)! + aBig(d.ha, 2)!, 2);
      if (lote.ciclo?.estado === "en_preparacion") lote.ciclo.ha_limpias = lote.ha_limpias;
      d.anulada_en = horaArgentina();
      d.anulada_por = u.id;
      d.motivo_anulacion = motivo;
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
