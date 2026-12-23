import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosOrden, DatosOrdenHecha, ListaOrdenes, Orden, RevisionLabor } from "./tipos";

// Órdenes para el plaguero (mejoras de diciembre, punto B). Sin importes. Contrato: docs/api-panel.md, "Órdenes para el
// plaguero".

export const CLAVE_ORDENES = "ordenes";
const ruta = (id: string, accion = "") => `/api/ordenes/${encodeURIComponent(id)}${accion}`;

const refrescar = (consultas: QueryClient, claves: string[]) =>
  Promise.all([CLAVE_ORDENES, ...claves].map((k) => consultas.invalidateQueries({ queryKey: [k] })));

export function useOrdenes() {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE_ORDENES, "lista"],
    queryFn: () => api.pedir<ListaOrdenes>("GET", "/api/ordenes"),
    staleTime: FRESCURA.cargas,
  });
}

/** Una orden vigente. Lo que ya se vio en la lista se muestra al instante. */
export function useOrden(id: string) {
  const api = useApi();
  const consultas = useQueryClient();
  const lista = () => consultas.getQueryState<ListaOrdenes>([CLAVE_ORDENES, "lista"]);
  return useQuery({
    queryKey: [CLAVE_ORDENES, "una", id],
    queryFn: () => api.pedir<Orden>("GET", ruta(id)),
    staleTime: FRESCURA.cargas,
    initialData: () => lista()?.data?.ordenes.find((o) => o.id === id),
    initialDataUpdatedAt: () => (lista()?.isInvalidated ? 0 : lista()?.dataUpdatedAt),
  });
}

/** Lo que devuelve el backend es la orden como quedó: se muestra sin volver a pedirla. */
const mostrar = (consultas: QueryClient, o: Orden) => consultas.setQueryData([CLAVE_ORDENES, "una", o.id], o);

export function useGuardarOrden() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosOrden; clave: string }) => api.pedir<Orden>("POST", "/api/ordenes", datos, undefined, { clave }),
    onSuccess: (o) => { mostrar(consultas, o); },
    // También si falla: un corte puede llegar después de que el backend guardó. Una orden puede sumar un producto del
    // catálogo y dejar guardados el tanque y el caldo.
    onSettled: (_o, _e, { datos }) => refrescar(consultas, ["valores-referencia", ...(datos.insumos.some((i) => i.catalogo_id) ? ["productos"] : [])]),
  });
}

/** Cómo quedaría la labor, sin guardar nada: los avisos son los mismos que al cargar una labor. */
export function useRevisarHecha() {
  const api = useApi();
  return useMutation({
    mutationFn: ({ id, datos }: { id: string; datos: DatosOrdenHecha }) => api.pedir<RevisionLabor>("POST", ruta(id, "/hecha/revisar"), datos),
  });
}

/** Marcar como hecha carga la labor: puede cambiar todo lo que cambia una labor. */
export function useHacerOrden() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, datos, clave }: { id: string; datos: DatosOrdenHecha; clave: string }) =>
      api.pedir<Orden>("POST", ruta(id, "/hecha"), datos, undefined, { clave }),
    onSuccess: (o) => { mostrar(consultas, o); },
    onSettled: () => refrescar(consultas, ["labores", CLAVE_HISTORIAL, "campos", "lotes", "productos"]),
  });
}

export function useAnularOrden() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) => api.pedir<void>("POST", ruta(id, "/anular"), { motivo }),
    // También si falla: un 404 puede ser que otra persona (o el bot) ya la anuló.
    onSettled: () => refrescar(consultas, []),
  });
}

/** Baja el PDF de la orden con su nombre: "Orden 001.pdf". */
export function useBajarPdf() {
  const api = useApi();
  return useMutation({
    mutationFn: async (o: Orden) => {
      const url = URL.createObjectURL(await api.archivo(ruta(o.id, "/pdf")));
      const enlace = document.createElement("a");
      enlace.href = url;
      enlace.download = `${o.nombre}.pdf`;
      document.body.append(enlace);
      enlace.click();
      enlace.remove();
      // Con margen: algunos celulares leen el archivo recién cuando la persona acepta bajarlo.
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    },
  });
}
