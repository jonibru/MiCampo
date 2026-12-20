import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { CLAVE_HISTORIAL } from "./historial";
import type { DatosDesmonte, Desmonte, ListaDesmontes } from "./tipos";

// Desmonte (RF-02): pasa ha de monte a limpias en un lote. Contrato: docs/api-panel.md, "Desmonte".

const CLAVE = "desmontes";

export function useDesmontes(desde?: string, hasta?: string) {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE, desde ?? null, hasta ?? null],
    queryFn: () => api.pedir<ListaDesmontes>("GET", "/api/desmontes", undefined, { desde, hasta }),
    staleTime: FRESCURA.cargas,
  });
}

/** Un desmonte (o su anulación) cambia las ha de monte y limpias del lote: también se vuelven a pedir los campos. */
function useRefrescar() {
  const consultas = useQueryClient();
  return () => Promise.all([CLAVE, CLAVE_HISTORIAL, "campos"].map((k) => consultas.invalidateQueries({ queryKey: [k] })));
}

export function useRevisarDesmonte() {
  const api = useApi();
  return useMutation({
    mutationFn: (datos: DatosDesmonte) => api.pedir<DatosDesmonte>("POST", "/api/desmontes/revisar", datos),
  });
}

export function useCargarDesmonte() {
  const api = useApi();
  const refrescar = useRefrescar();
  return useMutation({
    mutationFn: ({ datos, clave }: { datos: DatosDesmonte; clave: string }) =>
      api.pedir<Desmonte>("POST", "/api/desmontes", datos, undefined, { clave }),
    // También si falla: un corte puede llegar después de que el backend guardó.
    onSettled: refrescar,
  });
}

export function useAnularDesmonte() {
  const api = useApi();
  const refrescar = useRefrescar();
  return useMutation({
    mutationFn: ({ id, motivo }: { id: string; motivo: string | null }) =>
      api.pedir<void>("POST", `/api/desmontes/${encodeURIComponent(id)}/anular`, { motivo }),
    onSettled: refrescar,
  });
}
