import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_ORDENES } from "./ordenes";
import type { Campo, Configuracion, DatosLote, ListaCampos, Lote, Ubicacion } from "./tipos";

// Configuración, campos y lotes (RF-01). Contrato: docs/api-panel.md, "Configuración" y "Campos y lotes".

const CAMPOS = "campos";

export function useConfiguracion() {
  const api = useApi();
  return useQuery({
    queryKey: ["configuracion"],
    queryFn: () => api.pedir<Configuracion>("GET", "/api/configuracion"),
    staleTime: FRESCURA.catalogo,
  });
}

const sinArchivados = (lista: ListaCampos): ListaCampos => ({ campos: lista.campos.filter((c) => !c.archivado) });

/** Los campos con sus lotes. Se piden siempre todos y una sola vez: Inicio usa los activos y el nombre de los demás. */
export function useCampos(archivados = false) {
  const api = useApi();
  return useQuery({
    queryKey: [CAMPOS],
    queryFn: () => api.pedir<ListaCampos>("GET", "/api/campos", undefined, { archivados: "1" }),
    select: archivados ? undefined : sinArchivados,
    staleTime: FRESCURA.configuracion,
  });
}

/** Cualquier cambio en campos o lotes vuelve a pedir la lista (también si falla: un corte puede haber guardado). */
function useCambio<T, V>(hacer: (api: ReturnType<typeof useApi>, v: V) => Promise<T>, claves = [CAMPOS]) {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (v: V) => hacer(api, v),
    onSettled: () => Promise.all(claves.map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}

const ruta = (base: string, id: string, resto = "") => `${base}/${encodeURIComponent(id)}${resto}`;

export const useCrearCampo = () => useCambio((api, nombre: string) => api.pedir<Campo>("POST", "/api/campos", { nombre }));
/** El nombre, la ubicación o los dos: solo lo que cambió. Con otra ubicación, cambia la ventana de sus órdenes. */
export const useEditarCampo = () =>
  useCambio((api, v: { id: string; datos: { nombre?: string; ubicacion?: Ubicacion | null } }) =>
    api.pedir<Campo>("PATCH", ruta("/api/campos", v.id), v.datos), [CAMPOS, CLAVE_ORDENES]);
export const useArchivarCampo = () =>
  useCambio((api, v: { id: string; archivar: boolean }) => api.pedir<Campo>("POST", ruta("/api/campos", v.id, v.archivar ? "/archivar" : "/desarchivar")));
export const useBorrarCampo = () => useCambio((api, id: string) => api.pedir<void>("DELETE", ruta("/api/campos", id)));

export const useCrearLote = () =>
  useCambio((api, v: { campo_id: string } & DatosLote) => api.pedir<Lote>("POST", "/api/lotes", v));
export const useEditarLote = () =>
  useCambio((api, v: { id: string; datos: DatosLote }) => api.pedir<Lote>("PATCH", ruta("/api/lotes", v.id), v.datos),
    [CAMPOS, "lluvias", "lotes", "historial"]); // la zona de lluvia cambia los mm y las lluvias que se ven en el lote
export const useBorrarLote = () => useCambio((api, id: string) => api.pedir<void>("DELETE", ruta("/api/lotes", id)));
