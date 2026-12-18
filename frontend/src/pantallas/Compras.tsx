import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAnularCompra, useCompras } from "../api/compras";
import type { Compra } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada, DialogoAnularCarga } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, fechaRelativa } from "../util/fechas";
import { formatearImporte, formatearSinCeros } from "../util/numeros";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";

// Compras de insumos (RF-04, RF-05): las de los últimos 30 días, con lo que se compró y, para quien ve costos, lo que
// costó. Una compra no se edita: se anula y se vuelve a cargar (RN-09). Se carga en /compras/nueva.

export const POR_UNIDAD: Record<string, string> = { l: "litro", kg: "kilo", bolsa: "bolsa", unidad: "unidad" };

/** "200 l de Glifosato 48%": un renglón dicho en una línea. */
export const renglon = (i: Compra["items"][number]) => `${formatearSinCeros(i.cantidad)} ${ETIQUETA_UNIDAD[i.producto.unidad]} de ${i.producto.nombre}`;

/** El resumen de una compra: sus productos, uno tras otro. */
export function resumenDe(c: Compra): string {
  return c.items.length === 1 ? renglon(c.items[0]) : `${c.items.length} productos: ${c.items.map((i) => i.producto.nombre).join(", ")}`;
}

/** "US$ 900" o "$ 900.000 (US$ 900)": lo que costó, en la moneda de la compra. Vacío sin permiso (RB-18). */
export function costoDe(c: Compra): string | null {
  if (!c.total_usd) return null;
  return c.moneda === "ARS" && c.monto_ars ? `${formatearImporte(c.monto_ars, "ARS")} (${formatearImporte(c.total_usd, "USD")})` : formatearImporte(c.total_usd, "USD");
}

export function Compras() {
  const consulta = useCompras();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const origen = useOrigen();
  const yo = useYo();
  const [aAnular, setAAnular] = useState<Compra | null>(null);
  const [anulada, setAnulada] = useState<Compra | null>(null);
  const anulacion = useAnularCompra();
  // El backend no manda importes a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  return (
    <>
      <Encabezado titulo="Compras" detalle="Insumos comprados en los últimos 30 días" volver={volver} />
      <section className="hoja">
        <Link className="boton boton--principal" style={{ marginBottom: "0.5rem" }} to="/compras/nueva" state={origen()}>
          Cargar compra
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
            {anulada && <AvisoAnulada texto={`Listo: anulaste la compra del ${fechaCorta(anulada.fecha)}. El stock vuelve a lo de antes.`} />}
            {consulta.data.compras.length === 0 ? (
              <p className="vacio">No hay compras en los últimos 30 días.</p>
            ) : (
              <>
                {verCostos && consulta.data.total_usd && <p className="total">Últimos 30 días: {formatearImporte(consulta.data.total_usd, "USD")}</p>}
                <ul className="lista" aria-label="Compras cargadas">
                  {consulta.data.compras.map((c) => (
                    <li key={c.id} className="lista__item">
                      <div>
                        <div className="lista__principal">{resumenDe(c)}</div>
                        <div className="lista__secundario">{fechaRelativa(c.fecha)}{c.proveedor && ` · ${c.proveedor}`}</div>
                        {verCostos && costoDe(c) && <div className="lista__secundario">{costoDe(c)}</div>}
                        <div className="lista__secundario">{c.creado_por.nombre ?? "otra persona"} · {c.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
                      </div>
                      {c.puede_anular && (
                        <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAAnular(c)}
                          aria-label={`Anular la compra del ${fechaCorta(c.fecha)}`}>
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
        <DialogoAnularCarga titulo={`¿Anular la compra del ${fechaCorta(aAnular.fecha)}?`} id={aAnular.id} anulacion={anulacion}
          detalle="El stock vuelve a lo de antes y el precio de referencia, al anterior. Los productos que se agregaron con la compra quedan."
          alCerrar={() => setAAnular(null)} alAnular={() => setAnulada(aAnular)} />
      )}
    </>
  );
}
