import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { Combustible, DatosCombustible, ListaCombustible, RevisionCombustible } from "./tipos";

// Combustible (RF-45): gasoil comprado y traído, con lo que queda a favor; no es costo ni stock. Contrato: docs/api-panel.md, "Combustible".

const CLAVE = "combustible";

export function useCombustible(desde?: string, hasta?: string) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, desde ?? null, hasta ?? null],
    queryFn: () => api.pedir<ListaCombustible>("GET", "/api/combustible", undefined, { desde, hasta }),
    staleTime: FRESCURA.cargas,
  });
}

export function useRevisarCombustible() {
  const api = useApi();
  return useMutation({
    mutationFn: (datos: DatosCombustible) => api.pedir<RevisionCombustible>("POST", "/api/combustible/revisar", datos),
  });
}

export function useCargarCombustible() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosCombustible; clave: string }) =>
      api.pedir<Combustible>("POST", "/api/combustible", datos, undefined, { clave }),
    // También si falla: un corte puede llegar después de que el backend guardó, y la lista tiene que mostrarlo.
    onSettled: () => Promise.all([CLAVE, CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}

export function useAnularCombustible() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/combustible/${encodeURIComponent(id)}/anular`, { motivo }),
    // También si falla: un 404 puede ser que otra persona (o el bot) ya la anuló.
    onSettled: () => Promise.all([CLAVE, CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}
