import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosUso, Uso } from "./tipos";

// Uso de silobolsas, repuestos y otros (RF-19, RN-32): sale del stock y se anula. Contrato: docs/api-panel.md, "Usos".

/** Cargar o anular un uso cambia el stock y el historial. */
const refrescar = (consultas: QueryClient) =>
  Promise.all(["productos", CLAVE_HISTORIAL].map((k) => consultas.invalidateQueries({ queryKey: [k] })));

export function useCargarUso() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosUso; clave: string }) => api.pedir<Uso>("POST", "/api/usos", datos, undefined, { clave }),
    // También si falla: un corte puede llegar después de que el backend guardó, y el stock tiene que mostrarlo.
    onSettled: () => refrescar(consultas),
  });
}

export function useAnularUso() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/usos/${encodeURIComponent(id)}/anular`, { motivo }),
    onSettled: () => refrescar(consultas),
  });
}
