import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosLluvia, ListaLluvias, Lluvia, RevisionLluvia } from "./tipos";

// Lluvias (RF-35). Contrato: docs/api-panel.md, "Lluvias".

const CLAVE = "lluvias";

/** `habilitada` en false no pide nada (por ejemplo, con fechas elegidas incompletas). */
export function useLluvias(desde?: string, hasta?: string, habilitada = true) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, desde ?? null, hasta ?? null],
    queryFn: () => api.pedir<ListaLluvias>("GET", "/api/lluvias", undefined, { desde, hasta }),
    staleTime: FRESCURA.cargas,
    enabled: habilitada,
    // Sin placeholderData: al cambiar de período no se muestra el total del período anterior como si fuera el nuevo.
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
    mutationFn: ({ datos, clave }: { datos: DatosLluvia; clave: string }) =>
      api.pedir<Lluvia>("POST", "/api/lluvias", datos, undefined, { clave }),
    // También si falla: un corte puede llegar después de que el backend guardó, y la lista tiene que mostrarlo.
    onSettled: () => Promise.all([CLAVE, CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}

export function useAnularLluvia() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/lluvias/${encodeURIComponent(id)}/anular`, { motivo }),
    // También si falla: un 404 puede ser que otra persona (o el bot) ya la anuló.
    onSettled: () => Promise.all([CLAVE, CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}
