import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosSilobolsa, ListaSilobolsas, Silobolsa } from "./tipos";

// Silobolsas (RN-33): el grano embolsado, cada bolsa por separado. Sin importes. Contrato: docs/api-panel.md, "Silobolsas".

const CLAVE = "silobolsas";

/** Cargar o anular una cambia la lista, el historial, lo que se ve en su lote y el stock de vacías. */
const refrescar = (consultas: QueryClient) =>
  Promise.all([CLAVE, CLAVE_HISTORIAL, "granos", "lotes", "productos", "gasto"].map((k) => consultas.invalidateQueries({ queryKey: [k] })));

export function useSilobolsas() {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, "lista"],
    queryFn: () => api.pedir<ListaSilobolsas>("GET", "/api/silobolsas"),
    staleTime: FRESCURA.cargas,
  });
}

/** Una silobolsa vigente. Lo que ya se vio en la lista se muestra al instante. */
export function useSilobolsa(id: string) {
  const api = useApi();
  const consultas = useQueryClient();
  const lista = () => consultas.getQueryState<ListaSilobolsas>([CLAVE, "lista"]);
  return useQuery({
    queryKey: [CLAVE, "una", id],
    queryFn: () => api.pedir<Silobolsa>("GET", `/api/silobolsas/${encodeURIComponent(id)}`),
    staleTime: FRESCURA.cargas,
    initialData: () => lista()?.data?.silobolsas.find((s) => s.id === id),
    initialDataUpdatedAt: () => (lista()?.isInvalidated ? 0 : lista()?.dataUpdatedAt),
  });
}

export function useCargarSilobolsa() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosSilobolsa; clave: string }) =>
      api.pedir<Silobolsa>("POST", "/api/silobolsas", datos, undefined, { clave }),
    // También si falla: un corte puede llegar después de que el backend guardó, y la lista tiene que mostrarlo.
    onSettled: () => refrescar(consultas),
  });
}

export function useAnularSilobolsa() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/silobolsas/${encodeURIComponent(id)}/anular`, { motivo }),
    // También si falla: un 404 puede ser que otra persona (o el bot) ya la anuló.
    onSettled: () => refrescar(consultas),
  });
}
