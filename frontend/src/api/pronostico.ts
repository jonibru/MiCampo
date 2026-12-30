import { useQuery } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { FRESCURA } from "./consultas";
import { SIN_GUARDAR } from "./guardado";
import type { PronosticoCampo } from "./tipos";

export const FUENTE_PRONOSTICO = { nombre: "WeatherAPI.com", url: "https://www.weatherapi.com/" };
// El mismo texto que manda el backend: se usa mientras no llega o cuando no hay pronóstico.
export const AVISO_PRONOSTICO = "Es un pronóstico general y puede fallar en tu campo. No lo uses como única base para decisiones de seguridad: "
  + "consultá también al Servicio Meteorológico Nacional.";

export function usePronostico(campoId: string | undefined) {
  const api = useApi();
  return useQuery({
    queryKey: ["campos", "pronostico", campoId],
    queryFn: () => api.pedir<PronosticoCampo>("GET", `/api/campos/${encodeURIComponent(campoId!)}/pronostico`),
    enabled: campoId !== undefined,
    staleTime: FRESCURA.catalogo,
    refetchInterval: FRESCURA.catalogo,
    gcTime: FRESCURA.catalogo,
    meta: SIN_GUARDAR,
  });
}
