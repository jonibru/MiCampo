import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAnularCombustible, useCombustible } from "../api/combustible";
import type { Combustible } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada, DialogoAnularCarga } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, fechaRelativa } from "../util/fechas";
import { formatearImporte, formatearSinCeros } from "../util/numeros";

// Gasoil (RF-45): las cargas de los últimos 30 días, con los litros y, si se anotó, el precio para quien ve costos.
// Es una nota: no es stock ni suma a los costos, porque el precio de cada labor ya lo incluye (21/12/2026). Se carga en /gasoil/nuevo.

export const litros = (l: string) => `${formatearSinCeros(l)} l`;

/** "$ 2.050 por litro · total $ 10.250.000": lo que dijo la persona, en la moneda de la carga. Vacío sin precio o sin permiso (RB-18). */
export function precioDe(c: Combustible): string | null {
  if (!c.moneda || !c.precio_litro || !c.importe_total) return null;
  return `${formatearImporte(c.precio_litro, c.moneda)} por litro · total ${formatearImporte(c.importe_total, c.moneda)}`;
}

export function Gasoil() {
  const consulta = useCombustible();
  const volver = useVolver({ a: "/historial", texto: "Historial" });
  const origen = useOrigen();
  const yo = useYo();
  const [aAnular, setAAnular] = useState<Combustible | null>(null);
  const [anulada, setAnulada] = useState<Combustible | null>(null);
  const anulacion = useAnularCombustible();
  // El backend no manda importes a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  return (
    <>
      <Encabezado titulo="Gasoil" volver={volver} />
      <section className="hoja">
        <Link className="boton boton--principal" style={{ marginBottom: "0.5rem" }} to="/gasoil/nuevo" state={origen()}>
          Cargar gasoil
        </Link>

        {consulta.isPending ? (
          <Cargando />
        ) : falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : (
          <>
            {anulada && <AvisoAnulada texto={`Listo: anulaste los ${litros(anulada.litros)} del ${fechaCorta(anulada.fecha)}.`} />}
            {consulta.data.cargas.length === 0 ? (
              <p className="vacio">No hay gasoil cargado en los últimos 30 días.</p>
            ) : (
              <>
                <p className="total">
                  Últimos 30 días: {litros(consulta.data.litros)}
                  {verCostos && Number(consulta.data.total_usd) > 0 && <> · US$ {formatearSinCeros(consulta.data.total_usd!)} anotados, no suman a los costos</>}
                </p>
                <ul className="lista" aria-label="Gasoil cargado">
                  {consulta.data.cargas.map((c) => (
                    <li key={c.id} className="lista__item">
                      <div>
                        <div className="lista__principal">{litros(c.litros)} · {fechaRelativa(c.fecha)}</div>
                        {verCostos && precioDe(c) && <div className="lista__secundario">{precioDe(c)}</div>}
                        <div className="lista__secundario">{c.creado_por.nombre ?? "otra persona"} · {c.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
                      </div>
                      {c.puede_anular && (
                        <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAAnular(c)}
                          aria-label={`Anular ${litros(c.litros)} del ${fechaCorta(c.fecha)}`}>
                          Anular
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
      </section>
      {aAnular && (
        <DialogoAnularCarga titulo={`¿Anular ${litros(aAnular.litros)} del ${fechaCorta(aAnular.fecha)}?`} id={aAnular.id} anulacion={anulacion}
          alCerrar={() => setAAnular(null)} alAnular={() => setAnulada(aAnular)} />
      )}
    </>
  );
}
