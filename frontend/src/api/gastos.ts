import { useQuery } from "@tanstack/react-query";
import { useApi } from "../sesion";
import type { GastoCampana, GastoEstablecimiento, GastoLote, GastoPeriodo } from "./tipos";

// Gasto (RN-10, RN-15, RN-18, RF-39, HU-07, HU-08). Contrato: docs/api-panel.md, "Gasto por lote, campaña,
// establecimiento y período". Solo para quien ve los costos: sin ese permiso el backend responde 403 sin_permiso
// (RB-18), así que `habilitada` va en false y ni se pide. Siempre se vuelve a pedir al entrar: el gasto cambia con
// cada labor, también las que carga el bot.

/** El gasto del ciclo actual del lote (el último cerrado si no hay uno abierto). */
export function useGastoLote(id: string, habilitada: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: ["gasto", "lote", id],
    queryFn: () => api.pedir<GastoLote>("GET", `/api/lotes/${encodeURIComponent(id)}/gasto`),
    enabled: habilitada,
    staleTime: 0,
  });
}

/** Todos los ciclos de un grano en un año agrícola (la campaña es el año en que empieza: 2026 es la 2026/27). */
export function useGastoCampana(cultivoId: string | null, campana: number | null, habilitada: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: ["gasto", "campana", cultivoId, campana],
    queryFn: () => api.pedir<GastoCampana>("GET", "/api/campanas/gasto", undefined, { cultivo_id: cultivoId ?? undefined, campana: campana === null ? undefined : String(campana) }),
    enabled: habilitada && cultivoId !== null && campana !== null,
    staleTime: 0,
  });
}

/** Todo el año agrícola del establecimiento; sin campaña, la actual. */
export function useGastoEstablecimiento(campana: number | null, habilitada: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: ["gasto", "establecimiento", campana],
    queryFn: () => api.pedir<GastoEstablecimiento>("GET", "/api/establecimiento/gasto", undefined, { campana: campana === null ? undefined : String(campana) }),
    enabled: habilitada,
    staleTime: 0,
  });
}

/** Lo gastado entre dos fechas; con `loteId`, solo en ese lote. `hasta` vacío es hoy. */
export function useGastoPeriodo(p: { desde: string; hasta?: string; loteId?: string }, habilitada: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: ["gasto", "periodo", p.desde, p.hasta ?? null, p.loteId ?? null],
    queryFn: () => api.pedir<GastoPeriodo>("GET", "/api/gasto", undefined, { desde: p.desde, hasta: p.hasta || undefined, lote_id: p.loteId }),
    enabled: habilitada && p.desde !== "",
    staleTime: 0,
    // Un período inválido es un 422: reintentar no lo cambia.
    retry: false,
  });
}
