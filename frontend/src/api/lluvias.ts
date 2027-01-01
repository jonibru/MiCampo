import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { sumarDias } from "../util/fechas";
import { lluviaPorZona, ultimaLluvia, type LluviaPorZona, type ZonaMedida } from "../util/lluviaPorZona";
import { sumarTextos } from "../util/numeros";
import { FRESCURA, juntas } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { Campo, DatosLluvia, DatosMediciones, ListaLluvias, Lluvia, Lote, MedicionesGuardadas, PuntoLluvia, RevisionLluvia, RevisionMediciones, Ubicacion } from "./tipos";
import { CLAVE_ORDENES } from "./ordenes";

// Lluvias (RF-35). Contrato: docs/api-panel.md, "Lluvias".

const CLAVE = "lluvias";
const PUNTOS = "puntos-lluvia";

type LoteConZonas = Pick<Lote, "zonas_lluvia">;

/** Los días de las zonas del lote (pedido del 29/12/2026); undefined si no tiene zona: ahí vale el promedio de todas. */
function deSusZonas(lista: ListaLluvias, lote?: LoteConZonas) {
  const ids = (lote?.zonas_lluvia?.zonas ?? []).map((z) => z.id).sort().join();
  return ids ? lista.por_zonas?.find((g) => [...g.zonas].sort().join() === ids)?.dias : undefined;
}

/** "Casa" o "promedio de Casa y Rivas"; vacío si el lote no tiene zona. */
export function nombreZonas(lote?: LoteConZonas): string {
  const nombres = (lote?.zonas_lluvia?.zonas ?? []).map((z) => z.nombre);
  return nombres.length > 1 ? `promedio de ${nombres.join(" y ")}` : nombres.join("");
}

export const tieneZona = (c: Campo, zona: string) => !!c.zonas_lluvia?.some((z) => z.id === zona);

/** Los campos de la zona y los lotes de otros campos que la eligieron aparte. */
export function quienesLaUsan(campos: Campo[], zona: string): string {
  const lotes = campos.flatMap((c) => c.lotes.filter((l) => l.zonas_lluvia?.propias && l.zonas_lluvia.zonas.some((z) => z.id === zona)).map((l) => `${l.nombre} (${c.nombre})`));
  return [...campos.filter((c) => tieneZona(c, zona)).map((c) => c.nombre), ...lotes].join(", ");
}

/** Los días en que se midió en otra zona y no en la del lote: cuentan como 0, y se avisa. Vacío si no falta ninguno. */
export function faltaMedir(lista: ListaLluvias | undefined, desde: string, lote: LoteConZonas): string {
  const veces = new Map<string, number>();
  for (const d of mmPorDia(lista, lote)) if (d.fecha >= desde) for (const z of d.sin_medir ?? []) veces.set(z, (veces.get(z) ?? 0) + 1);
  return [...veces].map(([zona, n]) => `Falta medir ${n === 1 ? "1 día" : `${n} días`} en ${zona}, y cuenta como 0.`).join(" ");
}

/**
 * Con un lote, los de sus zonas. Los mm de cada día, como los calcula el backend. Una respuesta guardada en el celular antes de los puntos de lluvia no
 * trae `dias`: ahí se suman las cargas, que es lo que valía entonces.
 */
export function mmPorDia(lista?: ListaLluvias, lote?: LoteConZonas): { fecha: string; mm: string; puntos?: number; sin_medir?: string[] }[] {
  if (!lista) return [];
  const suyas = deSusZonas(lista, lote);
  if (suyas) return suyas;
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

/** Las del último año: de ahí salen los totales y comparaciones recientes, y las lluvias desde la siembra de un lote. */
export const useLluviasDelAnio = (hoyAr: string) => useLluvias(sumarDias(hoyAr, -364), hoyAr);

/** Sin zonas cargadas: todo el establecimiento, con los mm de cada día que calcula el backend. */
export const TODO_EL_CAMPO = "general";

/**
 * La lluvia de cada zona en uso, para Inicio, Lluvias y el detalle de una zona. Son las zonas y un solo pedido del último año. Si a
 * alguna no le llovió en ese tiempo, otro pedido para todas busca más atrás.
 */
export function useLluviaPorZona(hoyAr: string) {
  const puntos = usePuntosLluvia();
  const anio = useLluviasDelAnio(hoyAr);
  const activas = puntos.data?.puntos.filter((p) => !p.archivado);
  const medir = (lista: ListaLluvias): LluviaPorZona => {
    if (activas!.length) return lluviaPorZona(lista.lluvias, activas!);
    const dias = new Map(mmPorDia(lista).map((d) => [d.fecha, d.mm]));
    return { zonas: [{ id: TODO_EL_CAMPO, nombre: "Todo el campo", dias }], fechas: [...dias.keys()].sort().reverse() };
  };
  const datos = activas && anio.data ? medir(anio.data) : undefined;
  const anteriores = useLluvias("0001-01-01", sumarDias(hoyAr, -365), !!datos?.zonas.some((z) => !ultimaLluvia(z)));
  const viejas = activas && anteriores.data ? medir(anteriores.data) : undefined;
  return {
    consulta: juntas(puntos, anio),
    datos,
    hayZonas: !!activas?.length,
    /** La última lluvia de la zona o, si no hay, qué decir en su lugar. */
    ultima(zona: ZonaMedida): { fecha: string; mm: string } | string {
      const vieja = viejas?.zonas.find((z) => z.id === zona.id);
      const lluvia = ultimaLluvia(zona) ?? (vieja && ultimaLluvia(vieja));
      if (lluvia) return lluvia;
      if (!vieja) return anteriores.isError ? "Sin lluvia en el último año" : "Buscando…";
      return zona.dias.size || vieja.dias.size ? "Sin lluvia registrada" : "Sin datos";
    },
  };
}
export type LluviasDeZonas = ReturnType<typeof useLluviaPorZona>;

/** Los mm desde un día, ese incluido. */
export const mmDesde = (lista: ListaLluvias | undefined, desde: string, lote?: LoteConZonas): string =>
  sumarTextos(mmPorDia(lista, lote).filter((d) => d.fecha >= desde).map((d) => d.mm));

/** Si hay algo cargado desde ese día, también un cero: sin nada cargado no se sabe si llovió, y no es lo mismo que 0 mm. */
export const hayCargasDesde = (lista: ListaLluvias | undefined, desde: string, lote?: LoteConZonas): boolean => mmPorDia(lista, lote).some((d) => d.fecha >= desde);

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

/** Los cambios se ven en las lluvias y los pronósticos de los campos asociados y sus órdenes. */
function useCambioPunto<V>(hacer: (api: ReturnType<typeof useApi>, v: V) => Promise<PuntoLluvia>) {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (v: V) => hacer(api, v),
    onSettled: () => Promise.all([
      ...[PUNTOS, CLAVE, CLAVE_HISTORIAL, "campos", "lotes"].map((k) => consultas.invalidateQueries({ queryKey: [k] })),
      consultas.invalidateQueries({ queryKey: [CLAVE_ORDENES, "ventana"] }),
    ]),
  });
}

const rutaPunto = (id: string, resto = "") => `/api/puntos-lluvia/${encodeURIComponent(id)}${resto}`;

type DatosPunto = { nombre?: string; ubicacion?: Ubicacion | null };
export const useCrearPunto = () =>
  useCambioPunto((api, datos: DatosPunto & { nombre: string }) => api.pedir("POST", "/api/puntos-lluvia", datos));
export const useEditarPunto = () =>
  useCambioPunto((api, v: { id: string; datos: DatosPunto }) => api.pedir("PATCH", rutaPunto(v.id), v.datos));
export const useFijarCampos = () =>
  useCambioPunto((api, v: { id: string; campos: string[] }) => api.pedir("PUT", rutaPunto(v.id, "/campos"), { campos: v.campos }));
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
