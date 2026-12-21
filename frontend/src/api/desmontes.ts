import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { CLAVE_HISTORIAL } from "./historial";

// Desmonte (RF-02). Por ahora el panel no lo carga ni lo lista (21/12/2026): queda anular uno que ya esté en el Historial.
// Contrato: docs/api-panel.md, "Desmonte".

/** Un desmonte (o su anulación) cambia las ha de monte y limpias del lote: también se vuelven a pedir los campos. */
function useRefrescar() {
  const consultas = useQueryClient();
  return () => Promise.all([CLAVE_HISTORIAL, "campos"].map((k) => consultas.invalidateQueries({ queryKey: [k] })));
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
