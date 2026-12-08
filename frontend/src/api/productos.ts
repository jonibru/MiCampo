import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import type { DatosProducto, ResultadoProducto } from "./tipos";

// Productos y catálogo (RF-03, RN-30). Contrato: docs/api-panel.md, "Productos y catálogo".

export function useBuscarProductos(texto: string) {
  const api = useApi();
  const t = texto.trim();
  return useQuery({
    queryKey: ["productos", "buscar", t],
    queryFn: () => api.pedir<{ resultados: ResultadoProducto[] }>("GET", "/api/productos/buscar", undefined, { texto: t }),
    enabled: t.length >= 2,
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
