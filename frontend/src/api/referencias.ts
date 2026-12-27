import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi, useMarcarSesion } from "../sesion";
import { esTransitorio, FRESCURA } from "./consultas";
import { CLAVE_ORDENES } from "./ordenes";
import { CLAVE_PROYECCIONES } from "./proyecciones";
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
function useCambio<T, V>(clave: string[], ruta: (v: V) => string, datos: (v: V) => unknown, tambien: string[] = []) {
  const api = useApi();
  const consultas = useQueryClient();
  const marcarSesion = useMarcarSesion();
  return useMutation({
    mutationFn: (v: V) => api.pedir<T>("PUT", ruta(v), datos(v)),
    onMutate: marcarSesion,
    onSuccess: (todo, _v, antes) => {
      // Una respuesta de antes de un corte no se usa, pero el sistema ya guardó: se vuelve a pedir.
      if (antes.vigente()) consultas.setQueryData(clave, todo);
      else void consultas.invalidateQueries({ queryKey: clave });
      // Cambian la cuenta de los lotes y con cuánto se paga cada orden.
      for (const c of tambien) void consultas.invalidateQueries({ queryKey: [c] });
    },
    onError: (error) => { if (esTransitorio(error)) void consultas.invalidateQueries({ queryKey: clave }); },
  });
}

export const useGuardarReferencia = () =>
  useCambio<Referencias, { cultivoId: string; datos: DatosReferencia }>(REFERENCIAS, (v) => `/api/referencias/${encodeURIComponent(v.cultivoId)}`, (v) => v.datos,
    [CLAVE_PROYECCIONES, CLAVE_ORDENES]);
export const useGuardarAlquiler = () =>
  useCambio<Alquileres, { campoId: string; datos: DatosAlquiler }>(ALQUILERES, (v) => `/api/campos/${encodeURIComponent(v.campoId)}/alquiler`, (v) => v.datos,
    [CLAVE_PROYECCIONES, CLAVE_ORDENES]);
