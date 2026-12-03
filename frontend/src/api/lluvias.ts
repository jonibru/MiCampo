import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import type { DatosLluvia, ListaLluvias, Lluvia, RevisionLluvia } from "./tipos";

// Lluvias (RF-35). Contrato: docs/api-panel.md, "Lluvias".

const CLAVE = "lluvias";

export function useLluvias(desde?: string, hasta?: string) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, desde ?? null, hasta ?? null],
    queryFn: () => api.pedir<ListaLluvias>("GET", "/api/lluvias", undefined, { desde, hasta }),
    staleTime: FRESCURA.cargas,
    placeholderData: (anterior) => anterior,
  });
}

export function useRevisarLluvia() {
  const api = useApi();
  return useMutation({
    mutationFn: (datos: DatosLluvia) => api.pedir<RevisionLluvia>("POST", "/api/lluvias/revisar", datos),
  });
}

export function useCargarLluvia() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (datos: DatosLluvia) => api.pedir<Lluvia>("POST", "/api/lluvias", datos),
    onSuccess: () => consultas.invalidateQueries({ queryKey: [CLAVE] }),
  });
}

export function useAnularLluvia() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/lluvias/${encodeURIComponent(id)}/anular`, { motivo }),
    onSuccess: () => consultas.invalidateQueries({ queryKey: [CLAVE] }),
  });
}
