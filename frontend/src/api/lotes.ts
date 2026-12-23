import { useQuery } from "@tanstack/react-query";
import { useApi } from "../sesion";
import type { HistorialLote } from "./tipos";

// Cargas de un lote (docs/api-panel.md, "GET /api/lotes/{id}/historial"): labores, desmontes, silobolsas y las lluvias del
// establecimiento, del último año, de la más nueva a la más vieja.

/** Siempre se vuelve a pedir al entrar: se llega seguido desde una labor que se acaba de anular o cargar. */
export function useHistorialLote(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: ["lotes", id, "historial"],
    queryFn: () => api.pedir<HistorialLote>("GET", `/api/lotes/${encodeURIComponent(id)}/historial`),
    staleTime: 0,
  });
}
