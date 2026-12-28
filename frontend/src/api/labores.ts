import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { sumarDias } from "../util/fechas";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import { CLAVE_ORDENES } from "./ordenes";
import type { DatosEdicion, DatosLabor, DatosVariasLabores, LaboresCargadas, ListaLabores, Labor, Lote, RevisionEdicion, RevisionLabor, RevisionVarias } from "./tipos";

// Labores (RF-08 a RF-10, RF-27) y cierre de lote (RF-34). Contrato: docs/api-panel.md, "Labores".

const LABORES = "labores";

export function useLabores(desde?: string, hasta?: string) {
  const api = useApi();
  return useQuery({
    queryKey: [LABORES, desde ?? null, hasta ?? null],
    queryFn: () => api.pedir<ListaLabores>("GET", "/api/labores", undefined, { desde, hasta }),
    staleTime: FRESCURA.cargas,
  });
}

/** Las del último año: alcanzan para saber qué se hizo en el ciclo de cada lote. */
export const useLaboresDelAnio = (hoyAr: string) => useLabores(sumarDias(hoyAr, -364), hoyAr);

export function useRevisarLabor() {
  const api = useApi();
  return useMutation({ mutationFn: (datos: DatosLabor) => api.pedir<RevisionLabor>("POST", "/api/labores/revisar", datos) });
}

/** Una labor puede abrir un ciclo, cambiar el cultivo del lote, sumar un producto y mover el stock; anulada, deja pendiente su orden. */
function useInvalidarTodo() {
  const consultas = useQueryClient();
  return () =>
    Promise.all([LABORES, CLAVE_HISTORIAL, "campos", "productos", CLAVE_ORDENES].map((k) => consultas.invalidateQueries({ queryKey: [k] })));
}

export function useCargarLabor() {
  const api = useApi();
  const invalidar = useInvalidarTodo();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosLabor; clave: string }) =>
      // `avisos` es opcional: una API todavía sin actualizar no los manda.
      api.pedir<Labor & { avisos?: string[] }>("POST", "/api/labores", datos, undefined, { clave }),
    // También si falla: un corte puede llegar después de que el backend guardó, y la lista tiene que mostrarlo.
    onSettled: invalidar,
  });
}

// La misma labor en varios lotes (RF-08): un solo pedido, así quedan todas o ninguna.
export function useRevisarVarias() {
  const api = useApi();
  return useMutation({ mutationFn: (datos: DatosVariasLabores) => api.pedir<RevisionVarias>("POST", "/api/labores/varias/revisar", datos) });
}

export function useCargarVarias() {
  const api = useApi();
  const invalidar = useInvalidarTodo();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosVariasLabores; clave: string }) =>
      api.pedir<LaboresCargadas>("POST", "/api/labores/varias", datos, undefined, { clave }),
    onSettled: invalidar,
  });
}

// Editar una labor ya cargada (28/12/2026). Vuelve con otro id: por dentro se anula y se carga corregida.
export function useRevisarEdicion() {
  const api = useApi();
  return useMutation({
    mutationFn: ({ id, datos }: { id: string; datos: DatosEdicion }) =>
      api.pedir<RevisionEdicion>("POST", `/api/labores/${encodeURIComponent(id)}/editar/revisar`, datos),
  });
}

export function useEditarLabor() {
  const api = useApi();
  const invalidar = useInvalidarTodo();
  return useMutation({
    mutationFn: ({ id, datos, clave }: { id: string; datos: DatosEdicion; clave: string }) =>
      api.pedir<Labor & { avisos: string[] }>("POST", `/api/labores/${encodeURIComponent(id)}/editar`, datos, undefined, { clave }),
    onSettled: invalidar,
  });
}

export function useAnularLabor() {
  const api = useApi();
  const invalidar = useInvalidarTodo();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/labores/${encodeURIComponent(id)}/anular`, { motivo }),
    onSettled: invalidar,
  });
}

export function useCerrarLote() {
  const api = useApi();
  const invalidar = useInvalidarTodo();
  return useMutation({
    mutationFn: ({ id, fecha }: { id: string; fecha: string }) =>
      api.pedir<Lote>("POST", `/api/lotes/${encodeURIComponent(id)}/cerrar`, { fecha }),
    onSettled: invalidar,
  });
}
