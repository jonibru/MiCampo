import { useQuery } from "@tanstack/react-query";
import { useApi } from "../sesion";
import { esTransitorio, FRESCURA } from "./consultas";
import { SIN_GUARDAR } from "./guardado";
import type { PronosticoLugar, VentanaOrden } from "./tipos";

export const FUENTE_PRONOSTICO = { nombre: "WeatherAPI.com", url: "https://www.weatherapi.com/" };
// El mismo texto que manda el backend: se usa mientras no llega o cuando no hay pronóstico.
export const AVISO_PRONOSTICO = "Es un pronóstico general y puede fallar en tu campo. No lo uses como única base para decisiones de seguridad: "
  + "consultá también al Servicio Meteorológico Nacional.";

/** El backend vuelve a probar con el servicio al minuto de una falla. */
const TRAS_FALLA = 60_000;

type ConDato = { state: { data: PronosticoLugar | VentanaOrden | undefined } };

/** Si no hubo pronóstico, vino uno viejo o falta la ubicación (se puede cargar por WhatsApp), se vuelve a pedir pronto; si
 *  no, cada media hora. */
function sinRenovar(consulta: ConDato): boolean {
  const dato = consulta.state.data;
  return dato?.estado === "no_disponible" || dato?.estado === "sin_ubicacion" || (dato?.estado === "listo" && dato.desactualizado);
}

/** Lo común al pronóstico de un campo o una zona y a la ventana de una orden. No se guardan en el celular: uno viejo engaña. */
export const OPCIONES_PRONOSTICO = {
  staleTime: (consulta: ConDato) => (sinRenovar(consulta) ? TRAS_FALLA : FRESCURA.catalogo),
  // Con la pantalla abierta, cada 5 minutos: cada pedido cuenta para el tope de 60 por hora por usuario.
  refetchInterval: (consulta: ConDato) => (sinRenovar(consulta) ? 5 * TRAS_FALLA : FRESCURA.catalogo),
  gcTime: FRESCURA.catalogo,
  // El tope (429) es por hora: insistir solo dejaría "Cargando".
  retry: (intentos: number, error: unknown) => intentos < 2 && esTransitorio(error),
  meta: SIN_GUARDAR,
};

/** De qué se pide el pronóstico. */
export type Lugar = { tipo: "campo" | "zona"; id: string };

const RUTAS = { campo: { clave: "campos", base: "/api/campos" }, zona: { clave: "puntos-lluvia", base: "/api/puntos-lluvia" } };

/** La clave empieza como la de los campos o la de las zonas: al cambiar una ubicación se vuelve a pedir con ellos. */
export function usePronostico(lugar: Lugar | undefined) {
  const api = useApi();
  const { clave, base } = RUTAS[lugar?.tipo ?? "campo"];
  return useQuery({
    queryKey: [clave, "pronostico", lugar?.id],
    queryFn: () => api.pedir<PronosticoLugar>("GET", `${base}/${encodeURIComponent(lugar!.id)}/pronostico`),
    enabled: lugar !== undefined,
    ...OPCIONES_PRONOSTICO,
  });
}
