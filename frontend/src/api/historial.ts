import { useInfiniteQuery, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import type { DetalleLaborApi, FiltrosHistorial, HistorialFiltrado, Labor, ListaPersonas } from "./tipos";

// Historial de cargas con filtros (RF-38, HU-19). Contrato: docs/api-panel.md, "Historial".

/** La clave la comparten las cargas y las anulaciones: todas cambian el historial. */
export const CLAVE_HISTORIAL = "historial";

export function useHistorial(filtros: FiltrosHistorial, porPagina: number) {
  const api = useApi();
  return useInfiniteQuery({
    queryKey: [CLAVE_HISTORIAL, filtros, porPagina],
    queryFn: ({ pageParam }) => api.pedir<HistorialFiltrado>("GET", "/api/historial", undefined, { ...filtros, limite: String(porPagina), cursor: pageParam ?? undefined }),
    initialPageParam: null as string | null,
    getNextPageParam: (ultima) => ultima.siguiente,
    staleTime: FRESCURA.cargas,
    // Sin placeholderData: al cambiar un filtro no se muestran las cargas del filtro anterior como si fueran las nuevas.
  });
}

/** Por quién se puede filtrar. Solo el dueño: al encargado el backend le responde 403 (RF-38). */
export function usePersonas(habilitada: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: ["personas"],
    queryFn: () => api.pedir<ListaPersonas>("GET", "/api/historial/personas"),
    staleTime: FRESCURA.configuracion,
    enabled: habilitada,
  });
}

/** Una labor por su id, de cualquier fecha; anulada, solo para el dueño. Lo que ya se vio en una lista se muestra al instante. */
export function useLabor(id: string) {
  const api = useApi();
  const consultas = useQueryClient();
  return useQuery({
    queryKey: ["labores", "una", id],
    queryFn: () => api.pedir<DetalleLaborApi>("GET", `/api/labores/${encodeURIComponent(id)}`),
    staleTime: FRESCURA.cargas,
    initialData: () => yaVista(consultas, id)?.datos,
    // Una lista no dice si se editó: se muestra lo que hay y se pide igual.
    initialDataUpdatedAt: 0,
  });
}

/** La labor en el historial, en la lista de labores o en la de su lote, si ya se trajo. Lo invalidado se muestra y se vuelve a pedir. */
function yaVista(consultas: QueryClient, id: string): { datos: DetalleLaborApi; cuando: number } | undefined {
  for (const q of consultas.getQueryCache().getAll()) {
    const datos = q.state.data as { labores?: Labor[]; cargas?: HistorialFiltrado["cargas"]; pages?: HistorialFiltrado[] } | undefined;
    if (!datos || typeof datos !== "object") continue;
    const cuando = q.state.isInvalidated ? 0 : q.state.dataUpdatedAt;
    const labor = q.queryKey[0] === "labores" ? datos.labores?.find((l) => l.id === id) : undefined;
    if (labor) return { datos: { labor, anulacion: null }, cuando };
    const cargas = q.queryKey[0] === CLAVE_HISTORIAL ? datos.pages?.flatMap((p) => p.cargas) : q.queryKey[0] === "lotes" ? datos.cargas : undefined;
    for (const c of cargas ?? []) if (c.tipo === "labor" && c.labor.id === id) return { datos: { labor: c.labor, anulacion: c.anulacion ?? null }, cuando };
  }
  return undefined;
}
