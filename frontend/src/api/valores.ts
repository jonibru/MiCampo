import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import type { CambioEquipo, CambioValor, ValoresReferencia } from "./tipos";

// Valores de referencia (RF-37, RN-29). Contrato: docs/api-panel.md, "Valores de referencia".

const CLAVE = "valores-referencia";

export function useValores() {
  const api = useApi();
  return useQuery({
    queryKey: [CLAVE],
    queryFn: () => api.pedir<ValoresReferencia>("GET", "/api/valores-referencia"),
    staleTime: FRESCURA.configuracion,
  });
}

export function useGuardarValores() {
  const api = useApi();
  const consultas = useQueryClient();
  return useMutation({
    mutationFn: (cambios: { valores: CambioValor[]; equipos: CambioEquipo[] }) => api.pedir<ValoresReferencia>("POST", "/api/valores-referencia", cambios),
    // También si falla: un corte puede haber guardado.
    onSettled: () => consultas.invalidateQueries({ queryKey: [CLAVE] }),
  });
}
