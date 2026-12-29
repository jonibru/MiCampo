import { Fragment } from "react";
import type { Iva, IvaCompra, LineaIva, Moneda } from "../api/tipos";
import { enTotal, multiplicarTextos, formatearImporte, formatearSinCeros, partirTexto, restarTextos, sumarTextos } from "../util/numeros";

// El IVA de insumos y gasoil (pedido del 26/12/2026). Los costos van siempre sin IVA y el IVA lo calcula el backend: acá solo
// se muestra. En una compra, al final y una sola vez (IvaFinal); en el gasto de un lote, una labor o una campaña, aparte del
// total (IvaAparte). Si está apagado o la persona no ve costos, `iva` no viene y no aparece nada (RB-18).

const importe = (v: string, m: Moneda) => formatearImporte(v, m).replace(" ", "\u00a0"); // el "$" no queda solo al cortar el renglón
const total = (v: string) => enTotal(v).replace(" ", "\u00a0"); // en un gasto, como los demás totales: sin centavos
const tasa = (l: LineaIva) => `IVA ${formatearSinCeros(l.alicuota)}%`;

/** Lo de una compra en su moneda: en pesos si se cargó en pesos. */
function enSuMoneda(iva: IvaCompra) {
  const m: Moneda = iva.costo_ars ? "ARS" : "USD";
  const lineas = iva.lineas.map((l) => ({ tasa: tasa(l), base: (m === "ARS" ? l.base_ars : l.base_usd) ?? "0", iva: (m === "ARS" ? l.iva_ars : l.iva_usd) ?? "0" }));
  return { m, lineas, costo: (m === "ARS" ? iva.costo_ars : iva.costo_usd) ?? "0", total: (m === "ARS" ? iva.total_ars : iva.total_usd) ?? "0" };
}

/** Si hay algo de IVA para mostrar: una compra que no lleva se ve como siempre. */
export const llevaIva = (iva: IvaCompra | undefined): iva is IvaCompra => !!iva && iva.lineas.length > 0;

/** "US$ 3.900 + IVA US$ 630 = US$ 4.530": una compra en un renglón, partida para destacar el total. */
function enUnRenglon(iva: IvaCompra) {
  const { m, lineas, costo, total } = enSuMoneda(iva);
  return {
    cuenta: `${importe(costo, m)} + IVA ${importe(sumarTextos(lineas.map((l) => l.iva)), m)} = `,
    total: importe(total, m),
    dolares: m === "ARS" && iva.total_usd ? ` (${importe(iva.total_usd, "USD")})` : "",
  };
}

export function textoIva(iva: IvaCompra): string {
  const r = enUnRenglon(iva);
  return r.cuenta + r.total + r.dolares;
}

export function RenglonIva({ iva }: { iva: IvaCompra }) {
  const r = enUnRenglon(iva);
  return <div className="lista__secundario">{r.cuenta}<strong className="iva__total">{r.total}</strong>{r.dolares}</div>;
}

/** El cierre de una compra: el costo, el IVA de cada alícuota y el total con IVA. "Sobre cuánto" va solo si hay dos. */
export function IvaFinal({ iva }: { iva: IvaCompra }) {
  const { m, lineas, costo, total } = enSuMoneda(iva);
  return (
    <dl className="datos iva-final">
      <dt>Costo</dt><dd>{importe(costo, m)}</dd>
      {lineas.map((l) => (
        <Fragment key={l.tasa}>
          <dt className="datos__junto">+ {l.tasa}{lineas.length > 1 && <small className="datos__nota">sobre {importe(l.base, m)}</small>}</dt>
          <dd className="datos__junto">{importe(l.iva, m)}</dd>
        </Fragment>
      ))}
      <dt className="iva__rotulo">Costo total con IVA</dt>
      <dd><span className="total">{importe(total, m)}</span>{m === "ARS" && iva.total_usd && <small className="datos__nota">{importe(iva.total_usd, "USD")}</small>}</dd>
    </dl>
  );
}

/** Lo mismo, como renglones del detalle de una carga. */
export function FilasIva({ iva }: { iva: IvaCompra }) {
  const { m, lineas, costo, total } = enSuMoneda(iva);
  return (
    <>
      <tr><th scope="row">Costo</th><td>{importe(costo, m)}</td></tr>
      {lineas.map((l) => <tr key={l.tasa}><th scope="row">{l.tasa}</th><td>{importe(l.iva, m)}</td></tr>)}
      <tr><th scope="row">Total con IVA</th><td>{importe(total, m)}</td></tr>
      {m === "ARS" && iva.total_usd && <tr><th scope="row">Total en dólares</th><td>{importe(iva.total_usd, "USD")}</td></tr>}
    </>
  );
}

/** El IVA de los insumos de un lote, una labor o una campaña: aparte, sin sumarlo al total. */
export function IvaAparte({ iva }: { iva: Iva | undefined }) {
  if (!iva?.iva_usd || iva.lineas.length === 0) return null;
  return (
    <section aria-label="IVA" className="iva-aparte">
      <dl className="datos">
        <dt className="iva__rotulo">IVA de insumos</dt><dd>{total(iva.iva_usd)}</dd>
        {iva.lineas.map((l) => (
          <Fragment key={l.alicuota}>
            <dt className="datos__junto">{tasa(l)}<small className="datos__nota">sobre {total(l.base_usd ?? "0")}</small></dt>
            <dd className="datos__junto">{total(l.iva_usd ?? "0")}</dd>
          </Fragment>
        ))}
      </dl>
      <p className="suave">Va aparte: no está sumado al total.</p>
    </section>
  );
}

/** El IVA de un gasoil mientras se escribe, para verlo antes de guardar. La cuenta que queda la hace el backend, igual. */
export function ivaDelGasoil(total: string, moneda: Moneda, conIva: boolean): IvaCompra {
  const base = conIva ? partirTexto(total, "1.21", 2) : total;
  const iva = conIva ? restarTextos(total, base) : multiplicarTextos([total, "0.21"], 2)!;
  const conTotal = sumarTextos([base, iva]);
  const usd = moneda === "USD";
  return {
    lineas: [{ alicuota: "21", base_usd: usd ? base : null, iva_usd: usd ? iva : null, base_ars: usd ? null : base, iva_ars: usd ? null : iva }],
    iva_usd: usd ? iva : null, costo_usd: usd ? base : null, total_usd: usd ? conTotal : null, costo_ars: usd ? null : base, total_ars: usd ? null : conTotal,
  };
}
