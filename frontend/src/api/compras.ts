import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { Compra, DatosCompra, ListaCompras, RevisionCompra } from "./tipos";

// Compras de insumos (RF-04, RF-05). Contrato: docs/api-panel.md, "Compras de insumos".

const CLAVE = "compras";

export function useCompras(desde?: string, hasta?: string) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, desde ?? null, hasta ?? null],
    queryFn: () => api.pedir<ListaCompras>("GET", "/api/compras", undefined, { desde, hasta }),
    staleTime: FRESCURA.cargas,
  });
}

export function useRevisarCompra() {
  const api = useApi();
  return useMutation({ mutationFn: (datos: DatosCompra) => api.pedir<RevisionCompra>("POST", "/api/compras/revisar", datos) });
}

/** Una compra suma stock, puede agregar productos y cambia el precio de referencia: también se piden de nuevo los productos. */
function useInvalidar() {
  const consultas = useQueryClient();
  return () => Promise.all([CLAVE, CLAVE_HISTORIAL, "productos"].map((k) => consultas.invalidateQueries({ queryKey: [k] })));
}

export function useCargarCompra() {
  const api = useApi();
  const invalidar = useInvalidar();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosCompra; clave: string }) =>
      api.pedir<Compra>("POST", "/api/compras", datos, undefined, { clave }),
    // También si falla: un corte puede llegar después de que el backend guardó.
    onSettled: invalidar,
  });
}

export function useAnularCompra() {
  const api = useApi();
  const invalidar = useInvalidar();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/compras/${encodeURIComponent(id)}/anular`, { motivo }),
    // También si falla: un 404 puede ser que otra persona (o el bot) ya la anuló.
    onSettled: invalidar,
  });
}
