import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { sumarDias } from "../util/fechas";
import { sumarTextos } from "../util/numeros";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosLluvia, DatosMediciones, ListaLluvias, Lluvia, MedicionesGuardadas, PuntoLluvia, RevisionLluvia, RevisionMediciones } from "./tipos";

// Lluvias (RF-35). Contrato: docs/api-panel.md, "Lluvias".

const CLAVE = "lluvias";
const PUNTOS = "puntos-lluvia";

/**
 * Los mm de cada día, como los calcula el backend. Una respuesta guardada en el celular antes de los puntos de lluvia no
 * trae `dias`: ahí se suman las cargas, que es lo que valía entonces.
 */
export function mmPorDia(lista?: ListaLluvias): { fecha: string; mm: string; puntos?: number }[] {
  if (!lista) return [];
  return lista.dias ?? [...new Set(lista.lluvias.map((l) => l.fecha))]
    .map((fecha) => ({ fecha, mm: sumarTextos(lista.lluvias.filter((l) => l.fecha === fecha).map((l) => l.mm)) }));
}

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

/** Las del último año: de ahí salen los totales por mes, desde la siembra y por zona. */
export const useLluviasDelAnio = (hoyAr: string) => useLluvias(sumarDias(hoyAr, -364), hoyAr);

/** Los mm desde un día, ese incluido. */
export const mmDesde = (lista: ListaLluvias | undefined, desde: string): string =>
  sumarTextos(mmPorDia(lista).filter((d) => d.fecha >= desde).map((d) => d.mm));

/** Si hay algo cargado desde ese día, también un cero: sin nada cargado no se sabe si llovió, y no es lo mismo que 0 mm. */
export const hayCargasDesde = (lista: ListaLluvias | undefined, desde: string): boolean => mmPorDia(lista).some((d) => d.fecha >= desde);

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

export function useRevisarMediciones() {
  const api = useApi();
  return useMutation({
    mutationFn: (datos: DatosMediciones) => api.pedir<RevisionMediciones>("POST", "/api/lluvias/mediciones/revisar", datos),
  });
}

export function useCargarMediciones() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosMediciones; clave: string }) =>
      api.pedir<MedicionesGuardadas>("POST", "/api/lluvias/mediciones", datos, undefined, { clave }),
    onSettled: () => Promise.all([CLAVE, CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}

export function usePuntosLluvia(archivados = false) {
  const api = useApi();
  return useQuery({
    queryKey: [PUNTOS, archivados],
    queryFn: () => api.pedir<{ puntos: PuntoLluvia[] }>("GET", "/api/puntos-lluvia", undefined, { archivados: archivados ? "1" : undefined }),
    staleTime: FRESCURA.configuracion,
  });
}

/** Un cambio de nombre también se ve en las lluvias ya cargadas y en el historial. */
function useCambioPunto<V>(hacer: (api: ReturnType<typeof useApi>, v: V) => Promise<PuntoLluvia>) {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (v: V) => hacer(api, v),
    onSettled: () => Promise.all([PUNTOS, CLAVE, CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}

const rutaPunto = (id: string, resto = "") => `/api/puntos-lluvia/${encodeURIComponent(id)}${resto}`;

export const useCrearPunto = () => useCambioPunto((api, nombre: string) => api.pedir("POST", "/api/puntos-lluvia", { nombre }));
export const useRenombrarPunto = () =>
  useCambioPunto((api, v: { id: string; nombre: string }) => api.pedir("PATCH", rutaPunto(v.id), { nombre: v.nombre }));
export const useArchivarPunto = () =>
  useCambioPunto((api, v: { id: string; archivar: boolean }) => api.pedir("POST", rutaPunto(v.id, v.archivar ? "/archivar" : "/desarchivar")));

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
