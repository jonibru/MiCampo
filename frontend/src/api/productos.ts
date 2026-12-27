import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosProducto, ProductoConStock, ResultadoProducto } from "./tipos";

// Productos y catálogo (RF-03, RN-30). Contrato: docs/api-panel.md, "Productos y catálogo".

/** `compra`: trae todo lo que se compra, también lo que se cuenta por unidad, que no es insumo de una labor (RN-36). */
export function useBuscarProductos(texto: string, compra = false) {
  const api = useApi();
  const t = texto.trim();
  return useQuery({
    queryKey: ["productos", "buscar", t, compra],
    queryFn: () => api.pedir<{ resultados: ResultadoProducto[] }>("GET", "/api/productos/buscar", undefined, { texto: t, ...(compra ? { para: "compra" } : {}) }),
    enabled: t.length >= 2,
    staleTime: FRESCURA.configuracion,
  });
}

/** Todos los insumos para elegir sin escribir: los del establecimiento y los del catálogo que todavía no tiene. */
export function useProductosParaElegir(pedir: boolean, compra = false) {
  const api = useApi();
  return useQuery({
    queryKey: ["productos", "para-elegir", compra],
    queryFn: () => api.pedir<{ productos: ResultadoProducto[] }>("GET", "/api/productos/para-elegir", undefined, compra ? { para: "compra" } : undefined),
    enabled: pedir,
    staleTime: FRESCURA.configuracion,
  });
}

export function useCrearProducto() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (datos: DatosProducto) => api.pedir<ResultadoProducto>("POST", "/api/productos", datos),
    onSettled: () => consultas.invalidateQueries({ queryKey: ["productos"] }),
  });
}

/** Los productos del establecimiento con su stock y su precio de referencia (sin precio para quien no ve costos, RB-18). */
export function useProductos() {
  const api = useApi();
  return useQuery({
    queryKey: ["productos", "lista"],
    queryFn: () => api.pedir<{ productos: ProductoConStock[] }>("GET", "/api/productos"),
    // El stock cambia con cada labor, también por el bot: se trata como una carga.
    staleTime: FRESCURA.cargas,
  });
}

/**
 * Cambia el precio de referencia (RN-30, decisión del 13/12/2026). Las labores cargadas sin precio lo toman, así que
 * también se vuelven a pedir las labores; las que ya tenían precio no cambian (RN-10).
 */
export function useCambiarPrecio() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, precio_usd }: { id: string; precio_usd: string }) =>
      api.pedir<void>("POST", `/api/productos/${encodeURIComponent(id)}/precio`, { precio_usd }),
    onSettled: () => Promise.all(["productos", "labores", CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] }))),
  });
}
