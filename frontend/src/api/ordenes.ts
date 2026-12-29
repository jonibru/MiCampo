import { useRef } from "react";
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useApi, useMarcarSesion } from "../sesion";
import { FRESCURA } from "./consultas";
import { SIN_GUARDAR } from "./guardado";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosOrden, ListaOrdenes, Orden, OrdenHecha, VentanaOrden } from "./tipos";

// Órdenes para el plaguero (mejoras de diciembre, punto B). Sin importes. Contrato: docs/api-panel.md, "Órdenes para el
// plaguero".

export const CLAVE_ORDENES = "ordenes";
const ruta = (id: string, accion = "") => `/api/ordenes/${encodeURIComponent(id)}${accion}`;

/** Vuelve a pedir lo que pudo cambiar. Si falló no se espera: sin señal, los reintentos demorarían el aviso del error. */
const refrescar = (consultas: QueryClient, error: Error | null, claves: string[]) => {
  const pedidos = Promise.all([CLAVE_ORDENES, ...claves].map((k) => consultas.invalidateQueries({ queryKey: [k] })));
  return error ? undefined : pedidos;
};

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
    // Con cuánto se paga (`para_pagar`) viene solo al abrirla: lo que trajo la lista se muestra, pero se pide igual.
    staleTime: (q) => (q.state.data?.para_pagar === undefined ? 0 : FRESCURA.cargas),
    initialData: () => lista()?.data?.ordenes.find((o) => o.id === id),
    initialDataUpdatedAt: () => (lista()?.isInvalidated ? 0 : lista()?.dataUpdatedAt),
  });
}

/** Cuándo conviene pulverizar. No se guarda en el celular: un pronóstico viejo engaña. */
export function useVentana(id: string) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE_ORDENES, "ventana", id],
    queryFn: () => api.pedir<VentanaOrden>("GET", ruta(id, "/ventana")),
    staleTime: FRESCURA.catalogo,
    gcTime: FRESCURA.catalogo,
    meta: SIN_GUARDAR,
  });
}

/** Lo que devuelve el backend es la orden como quedó: se muestra sin volver a pedirla. */
const mostrar = (consultas: QueryClient, o: Orden) => consultas.setQueryData([CLAVE_ORDENES, "una", o.id], o);

export function useGuardarOrden() {
  const api = useApi();
  const consultas = useQueryClient();
  const marcarSesion = useMarcarSesion();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosOrden; clave: string }) => api.pedir<Orden>("POST", "/api/ordenes", datos, undefined, { clave }),
    onMutate: marcarSesion,
    onSuccess: (o, _v, antes) => { if (antes.vigente()) mostrar(consultas, o); },
    // También si falla: un corte puede llegar después de que el backend guardó. Una orden puede sumar un producto del
    // catálogo y dejar guardados el tanque y el caldo.
    onSettled: (_o, error, { datos }) => refrescar(consultas, error, ["valores-referencia", ...(datos.insumos.some((i) => i.catalogo_id) ? ["productos"] : [])]),
  });
}

/** Marcar como hecha carga la labor con lo que dice la orden y fecha de hoy: puede cambiar todo lo que cambia una labor. */
export function useHacerOrden() {
  const api = useApi();
  const consultas = useQueryClient();
  const marcarSesion = useMarcarSesion();
  return useMutation({
    mutationFn: ({ id, clave }: { id: string; clave: string }) => api.pedir<OrdenHecha>("POST", ruta(id, "/hecha"), {}, undefined, { clave }),
    onMutate: marcarSesion,
    onSuccess: ({ avisos: _, ...o }, _v, antes) => { if (antes.vigente()) mostrar(consultas, o); },
    onSettled: (_o, error) => refrescar(consultas, error, ["labores", CLAVE_HISTORIAL, "campos", "lotes", "productos"]),
  });
}

export function useAnularOrden() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) => api.pedir<void>("POST", ruta(id, "/anular"), { motivo }),
    // También si falla: un 404 puede ser que otra persona (o el bot) ya la anuló.
    onSettled: (_o, error) => refrescar(consultas, error, []),
  });
}

/**
 * En el celular el PDF se comparte: se abre su menú con el archivo puesto y se elige WhatsApp. En la compu, o si el
 * navegador no sabe compartir archivos (por ejemplo, sin https), se baja.
 */
export const comparteArchivos = () =>
  !!window.matchMedia?.("(pointer: coarse)").matches
  && !!navigator.canShare?.({ files: [new File([""], "orden.pdf", { type: "application/pdf" })] });

function bajar(archivo: File) {
  const url = URL.createObjectURL(archivo);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = archivo.name;
  document.body.append(enlace);
  enlace.click();
  enlace.remove();
  // Con margen: algunos celulares leen el archivo recién cuando la persona acepta bajarlo.
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** Comparte o baja el PDF de la orden, "Orden 001.pdf". Devuelve "otro toque" si el celular pide tocar de nuevo. */
export function useMandarPdf() {
  const api = useApi();
  // El menú solo se abre enseguida de un toque: si el PDF tardó, queda guardado para el próximo.
  const listo = useRef<File | null>(null);
  return useMutation({
    mutationFn: async (o: Orden): Promise<"otro toque" | null> => {
      const archivo = listo.current ?? new File([await api.archivo(ruta(o.id, "/pdf"))], `${o.nombre}.pdf`, { type: "application/pdf" });
      listo.current = null;
      if (!comparteArchivos()) {
        bajar(archivo);
        return null;
      }
      try {
        await navigator.share({ files: [archivo] });
      } catch (e) {
        const motivo = e instanceof DOMException ? e.name : "";
        if (motivo === "NotAllowedError") {
          listo.current = archivo;
          return "otro toque";
        }
        if (motivo !== "AbortError") bajar(archivo);      // AbortError: cerró el menú sin mandarlo
      }
      return null;
    },
  });
}
