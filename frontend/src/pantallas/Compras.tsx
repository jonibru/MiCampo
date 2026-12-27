import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAnularCombustible, useCombustible } from "../api/combustible";
import { useAnularCompra, useCompras } from "../api/compras";
import type { Combustible, Compra } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada, DialogoAnularCarga } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { SolapasCompras } from "../ui/SolapasCompras";
import { IvaFinal, llevaIva, RenglonIva, textoIva } from "../ui/iva";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, fechaRelativa } from "../util/fechas";
import { formatearImporte, formatearSinCeros } from "../util/numeros";
import { litros, precioDe, tituloAnular } from "./gasoil/comunes";
import { unidadDe, nombreConModelo } from "./labores/Insumos";

// Compras de insumos (RF-04, RF-05) y de gasoil (RF-45, decisión del 23/12/2026): las de los últimos 30 días, con lo que se
// compró y, para quien ve costos, lo que costó. El total es solo de los insumos: el precio del gasoil es una nota y no suma.
// Una compra no se edita: se anula y se vuelve a cargar (RN-09). Se carga en /compras/nueva.

export const POR_UNIDAD: Record<string, string> = { l: "litro", kg: "kilo", bolsa: "bolsa", unidad: "unidad", m: "metro" };

/** "200 l de Glifosato 48%": un renglón dicho en una línea. */
export const renglon = (i: Compra["items"][number]) => `${formatearSinCeros(i.cantidad)} ${unidadDe(i.cantidad, i.producto.unidad)} de ${nombreConModelo(i.producto)}`;

/** El resumen de una compra: sus productos, uno tras otro. */
export function resumenDe(c: Compra): string {
  return c.items.length === 1 ? renglon(c.items[0]) : `${c.items.length} productos: ${c.items.map((i) => nombreConModelo(i.producto)).join(", ")}`;
}

/** "US$ 900" o "$ 900.000 (US$ 900)": lo que costó, en la moneda de la compra, con el IVA si se muestra. Vacío sin permiso (RB-18). */
export function costoDe(c: Compra): string | null {
  if (!c.total_usd) return null;
  if (llevaIva(c.iva)) return textoIva(c.iva);
  return c.moneda === "ARS" && c.monto_ars ? `${formatearImporte(c.monto_ars, "ARS")} (${formatearImporte(c.total_usd, "USD")})` : formatearImporte(c.total_usd, "USD");
}

type Fila = { tipo: "insumos"; compra: Compra } | { tipo: "gasoil"; compra: Combustible };

/** Las dos listas en una, de la más nueva a la más vieja; el mismo día, la última que se cargó primero. */
function juntar(insumos: Compra[], gasoil: Combustible[]): Fila[] {
  const filas: Fila[] = [
    ...insumos.map((compra) => ({ tipo: "insumos" as const, compra })),
    ...gasoil.filter((c) => c.tipo !== "entrega").map((compra) => ({ tipo: "gasoil" as const, compra })),
  ];
  return filas.sort((a, b) => b.compra.fecha.localeCompare(a.compra.fecha) || b.compra.creado_en.localeCompare(a.compra.creado_en));
}

const nombreDe = (f: Fila) => (f.tipo === "insumos" ? `la compra del ${fechaCorta(f.compra.fecha)}` : `${tituloAnular(f.compra)}`);
const costoDeFila = (f: Fila) => (f.tipo === "insumos" ? costoDe(f.compra) : precioDe(f.compra));

export function Compras() {
  const compras = useCompras();
  const gasoil = useCombustible();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const origen = useOrigen();
  const yo = useYo();
  const [aAnular, setAAnular] = useState<Fila | null>(null);
  const [anulada, setAnulada] = useState<Fila | null>(null);
  const anularCompra = useAnularCompra();
  const anularGasoil = useAnularCombustible();
  const fallo = [compras, gasoil].find(falloSinDatos);
  // El backend no manda importes a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  return (
    <>
      <Encabezado titulo="Compras" detalle="Lo comprado en los últimos 30 días" volver={volver} />
      <SolapasCompras />
      <section className="hoja">
        <Link className="boton boton--principal" style={{ marginBottom: "0.5rem" }} to="/compras/nueva" state={origen()}>
          Cargar compra
        </Link>

        {fallo ? (
          <Aviso tipo="error">
            {fallo.error?.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => { void compras.refetch(); void gasoil.refetch(); }}>Reintentar</button>
          </Aviso>
        ) : !compras.data || !gasoil.data ? (
          <Cargando />
        ) : (
          <>
            {anulada && (
              <AvisoAnulada texto={`Listo: anulaste ${nombreDe(anulada)}. ${anulada.tipo === "insumos" ? "El stock vuelve a lo de antes." : "Lo que tenés a favor se volvió a calcular."}`} />
            )}
            {juntar(compras.data.compras, gasoil.data.cargas).length === 0 ? (
              <p className="vacio">No hay compras en los últimos 30 días.</p>
            ) : (
              <>
                {verCostos && compras.data.total_usd && compras.data.compras.length > 0 && (
                  llevaIva(compras.data.iva) ? (
                    <section aria-label="Insumos, últimos 30 días">
                      <h2 className="hoja__titulo">Insumos, últimos 30 días</h2>
                      <IvaFinal iva={compras.data.iva} />
                    </section>
                  ) : <p className="total">Últimos 30 días: {formatearImporte(compras.data.total_usd, "USD")} en insumos</p>
                )}
                <ul className="lista" aria-label="Compras cargadas">
                  {juntar(compras.data.compras, gasoil.data.cargas).map((f) => (
                    <li key={f.compra.id} className="lista__item">
                      <div>
                        <div className="lista__principal">{f.tipo === "insumos" ? resumenDe(f.compra) : `${litros(f.compra.litros)} de gasoil`}</div>
                        <div className="lista__secundario">{fechaRelativa(f.compra.fecha)}{f.compra.proveedor && ` · ${f.compra.proveedor}`}</div>
                        {verCostos && (llevaIva(f.compra.iva) ? <RenglonIva iva={f.compra.iva} /> : costoDeFila(f) && <div className="lista__secundario">{costoDeFila(f)}</div>)}
                        <div className="lista__secundario">{f.compra.creado_por.nombre ?? "otra persona"} · {f.compra.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
                      </div>
                      {f.compra.puede_anular && (
                        <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAAnular(f)} aria-label={`Anular ${nombreDe(f)}`}>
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
        <DialogoAnularCarga titulo={`¿Anular ${nombreDe(aAnular)}?`} id={aAnular.compra.id} anulacion={aAnular.tipo === "insumos" ? anularCompra : anularGasoil}
          detalle={aAnular.tipo === "insumos" ? "El stock vuelve a lo de antes y el precio de referencia, al anterior. Los productos que se agregaron con la compra quedan."
            : "Lo que tenés a favor se vuelve a calcular."}
          alCerrar={() => setAAnular(null)} alAnular={() => setAnulada(aAnular)} />
      )}
    </>
  );
}
