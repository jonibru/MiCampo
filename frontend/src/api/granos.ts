import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { CargaGrano, DatosCosecha, DatosSalida, Granos, OpcionesCosecha, ResultadoLote } from "./tipos";

// Cosecha y granos (RF-14, RF-16, RF-30): lo que salió de cada lote, dónde está y lo vendido. Contrato: docs/api-panel.md,
// "Cosecha y granos".

const CLAVE = "granos";

/** Una cosecha o una salida cambia el grano que hay, las silobolsas, el historial, su lote y el stock de vacías. */
const refrescar = (consultas: QueryClient) =>
  Promise.all([CLAVE, "silobolsas", CLAVE_HISTORIAL, "lotes", "productos", "gasto"].map((k) => consultas.invalidateQueries({ queryKey: [k] })));

export function useGranos() {
  const api = useApi();
  return useQuery({ queryKey: [CLAVE, "lista"], queryFn: () => api.pedir<Granos>("GET", "/api/granos"), staleTime: FRESCURA.cargas });
}

/** Siempre al día: los nombres que siguen y lo que tiene cada bolsa cambian con cada carga. */
export function useOpcionesCosecha(loteId: string, dia: string) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, "opciones", loteId, dia],
    queryFn: () => api.pedir<OpcionesCosecha>("GET", `/api/cosechas/opciones?lote_id=${encodeURIComponent(loteId)}&dia=${dia}`),
    enabled: loteId !== "" && dia !== "",
    staleTime: 0,
  });
}

export function useCosechaDelLote(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: ["lotes", id, "cosecha"],
    queryFn: () => api.pedir<{ resultado: ResultadoLote | null }>("GET", `/api/lotes/${encodeURIComponent(id)}/cosecha`),
    staleTime: 0,
  });
}

/** También refrescan si fallan: un corte puede llegar después de que el backend guardó. */
function useCarga<D, R>(ruta: string) {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: D; clave: string }) => api.pedir<R>("POST", ruta, datos, undefined, { clave }),
    onSettled: () => refrescar(consultas),
  });
}

export const useCargarCosecha = () => useCarga<DatosCosecha, { cargas: CargaGrano[]; resultado: ResultadoLote }>("/api/cosechas");
export const useCargarSalida = () => useCarga<DatosSalida, { carga: CargaGrano; queda: string; avisos: string[] }>("/api/granos/salidas");

export function usePonerPrecio() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...precio }: { id: string; precio_t: string; moneda?: "ARS"; tipo_cambio?: string | null }) =>
      api.pedir<CargaGrano>("POST", `/api/granos/movimientos/${encodeURIComponent(id)}/precio`, precio),
    onSettled: () => refrescar(consultas),
  });
}

export function useAnularGrano() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/granos/movimientos/${encodeURIComponent(id)}/anular`, { motivo }),
    onSettled: () => refrescar(consultas),
  });
}
