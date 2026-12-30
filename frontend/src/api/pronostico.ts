import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { useApi } from "../sesion";
import { esTransitorio, FRESCURA } from "./consultas";
import { SIN_GUARDAR } from "./guardado";
import type { Campo, PronosticoLugar, PuntoLluvia, VentanaOrden } from "./tipos";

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

export interface LugarConNombre extends Lugar {
  nombre: string;
  conUbicacion: boolean;
  /** Los campos a los que les vale: los que usan justo esa ubicación. Los lotes van con su campo. */
  campos: string[];
}

/** Si el pronóstico del campo es el de esa zona. Con una ubicación propia o con el punto medio de dos zonas, es otro. A una zona que
 *  todavía no tiene ubicación, la van a usar los campos suyos que no tienen de dónde sacarla. */
function usaLaDe(campo: Campo, zona: string): boolean {
  if (campo.ubicacion) return false;
  const heredada = campo.ubicacion_heredada_de ?? [];
  return heredada.length > 0 ? heredada.length === 1 && heredada[0].id === zona : !!campo.zonas_lluvia?.some((z) => z.id === zona);
}

/** De qué se puede ver el pronóstico: primero todas las zonas, para que se les cargue la ubicación, y después los campos que no
 *  usan la de una de esas zonas: con una propia, con el punto medio de dos o con la de una archivada. Quiénes cuentan la lluvia de
 *  la zona es otra cosa: un campo o un lote puede medir ahí y tener el pronóstico de otro lado (pedido del 30/12/2026). */
export function lugaresDelPronostico(zonas: PuntoLluvia[], campos: Campo[]): LugarConNombre[] {
  const porNombre = (a: { nombre: string }, b: { nombre: string }) => a.nombre.localeCompare(b.nombre, "es", { numeric: true });
  const aparte = campos.filter((c) => (c.ubicacion || c.ubicacion_heredada_de?.length) && !zonas.some((z) => usaLaDe(c, z.id)));
  return [
    ...zonas.map((z): LugarConNombre => ({
      tipo: "zona", id: z.id, nombre: z.nombre, conUbicacion: !!z.ubicacion,
      campos: campos.filter((c) => usaLaDe(c, z.id)).map((c) => c.nombre),
    })).sort(porNombre),
    ...aparte.map((c): LugarConNombre => ({
      tipo: "campo", id: c.id, nombre: c.nombre, conUbicacion: true, campos: [],
    })).sort(porNombre),
  ];
}

type Renovable = { dataUpdatedAt: number; refetch: () => unknown };

/** Mientras no hay ninguna ubicación no hay pronóstico que pedir: se vuelven a pedir las listas, porque se puede cargar por
 *  WhatsApp o desde otro celular. */
export function useEsperarUbicacion(esperando: boolean, listas: Renovable[]) {
  const actuales = useRef(listas);
  actuales.current = listas;
  useEffect(() => {
    if (!esperando) return;
    const mirar = () => {
      if (document.visibilityState === "hidden") return;
      for (const l of actuales.current) if (Date.now() - l.dataUpdatedAt >= TRAS_FALLA) void l.refetch();
    };
    const reloj = setInterval(mirar, 5 * TRAS_FALLA);
    window.addEventListener("visibilitychange", mirar);
    return () => {
      clearInterval(reloj);
      window.removeEventListener("visibilitychange", mirar);
    };
  }, [esperando]);
}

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
