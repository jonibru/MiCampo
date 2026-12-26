import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { esTransitorio, FRESCURA } from "./consultas";
import type { Alquileres, DatosAlquiler, DatosReferencia, Referencias } from "./tipos";

// Referencias por cultivo y alquiler de cada campo (26/12/2026). Contrato: docs/api-panel.md. Son parte de un margen: sin permiso
// el backend responde 403 (RB-18), así que `habilitada` va en false y ni se piden.

const REFERENCIAS = ["referencias"], ALQUILERES = ["alquileres"];

export function useReferencias(habilitada: boolean) {
  const api = useApi();
  return useQuery({ queryKey: REFERENCIAS, queryFn: () => api.pedir<Referencias>("GET", "/api/referencias"), enabled: habilitada, staleTime: FRESCURA.configuracion });
}

export function useAlquileres(habilitada: boolean) {
  const api = useApi();
  return useQuery({ queryKey: ALQUILERES, queryFn: () => api.pedir<Alquileres>("GET", "/api/alquileres"), enabled: habilitada, staleTime: FRESCURA.configuracion });
}

/** La respuesta trae todo como quedó. Un corte puede haber guardado: ahí se vuelve a pedir. */
function useCambio<T, V>(clave: string[], ruta: (v: V) => string, datos: (v: V) => unknown) {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (v: V) => api.pedir<T>("PUT", ruta(v), datos(v)),
    onSuccess: (todo) => { consultas.setQueryData(clave, todo); },
    onError: (error) => { if (esTransitorio(error)) void consultas.invalidateQueries({ queryKey: clave }); },
  });
}

export const useGuardarReferencia = () =>
  useCambio<Referencias, { cultivoId: string; datos: DatosReferencia }>(REFERENCIAS, (v) => `/api/referencias/${encodeURIComponent(v.cultivoId)}`, (v) => v.datos);
export const useGuardarAlquiler = () =>
  useCambio<Alquileres, { campoId: string; datos: DatosAlquiler }>(ALQUILERES, (v) => `/api/campos/${encodeURIComponent(v.campoId)}/alquiler`, (v) => v.datos);
