import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi, useMarcarSesion } from "../sesion";
import { esTransitorio } from "./consultas";
import { CLAVE_ORDENES } from "./ordenes";
import type { Calculadora, DatosCalculadora, ListaCalculadoras } from "./tipos";

// ¿Cuánto me deja? (mejoras de diciembre, punto 2). Contrato: docs/api-panel.md. Es un margen: solo para quien ve todo; sin ese
// permiso el backend responde 403 (RB-18), así que `habilitada` va en false y ni se pide. Siempre se vuelve a pedir al
// entrar: lo gastado cambia con cada labor, también las que carga el bot.

export const CLAVE_PROYECCIONES = "proyecciones";
const CLAVE = CLAVE_PROYECCIONES;
const ruta = (loteId: string) => `/api/lotes/${encodeURIComponent(loteId)}/proyeccion`;

export function useCalculadoras(habilitada: boolean) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, "lista"],
    queryFn: () => api.pedir<ListaCalculadoras>("GET", "/api/proyecciones"),
    enabled: habilitada,
    staleTime: 0,
  });
}

/** La del cultivo que tiene el lote; null si todavía no tiene. Lo que ya se vio en la lista se muestra al instante. */
export function useCalculadora(loteId: string, habilitada: boolean) {
  const api = useApi();
  const consultas = useQueryClient();
  const lista = () => consultas.getQueryState<ListaCalculadoras>([CLAVE, "lista"]);
  return useQuery({
    queryKey: [CLAVE, "una", loteId],
    queryFn: () => api.pedir<Calculadora | null>("GET", ruta(loteId)),
    enabled: habilitada,
    staleTime: 0,
    initialData: () => (habilitada ? lista()?.data?.lotes.find((c) => c.lote.id === loteId) : undefined),
    initialDataUpdatedAt: () => lista()?.dataUpdatedAt,
  });
}

export function useGuardarCalculadora(loteId: string) {
  const api = useApi();
  const consultas = useQueryClient();
  const marcarSesion = useMarcarSesion();
  return useMutation({
    mutationFn: (datos: DatosCalculadora) => api.pedir<Calculadora>("PUT", ruta(loteId), datos),
    onMutate: marcarSesion,
    onSuccess: (c, _v, antes) => {
      // Una respuesta de antes de un corte no se usa, pero el sistema ya guardó: se vuelve a pedir.
      if (antes.vigente()) consultas.setQueryData([CLAVE, "una", loteId], c);
      else void consultas.invalidateQueries({ queryKey: [CLAVE, "una", loteId] });
      // Con cuánto se paga una orden puede salir de esta cuenta.
      void consultas.invalidateQueries({ queryKey: [CLAVE, "lista"] });
      void consultas.invalidateQueries({ queryKey: [CLAVE_ORDENES] });
    },
    // Un corte puede haber guardado.
    onError: (error) => { if (esTransitorio(error)) void consultas.invalidateQueries({ queryKey: [CLAVE] }); },
  });
}
