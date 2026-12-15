import { useQuery } from "@tanstack/react-query";
import { useApi } from "../sesion";
import type { GastoLote, HistorialLote } from "./tipos";

// Cargas de un lote (docs/api-panel.md, "GET /api/lotes/{id}/historial"): labores, desmontes y las lluvias del
// establecimiento, del último año, de la más nueva a la más vieja.

/** El gasto del ciclo actual del lote (el último cerrado si no hay uno abierto). Solo para quien ve costos (RB-18): sin permiso no se pide. */
export function useGastoLote(id: string, habilitada: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: ["lotes", id, "gasto"],
    queryFn: () => api.pedir<GastoLote>("GET", `/api/lotes/${encodeURIComponent(id)}/gasto`),
    enabled: habilitada,
    staleTime: 0,
  });
}

/** Siempre se vuelve a pedir al entrar: se llega seguido desde una labor que se acaba de anular o cargar. */
export function useHistorialLote(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: ["lotes", id, "historial"],
    queryFn: () => api.pedir<HistorialLote>("GET", `/api/lotes/${encodeURIComponent(id)}/historial`),
    staleTime: 0,
  });
}
