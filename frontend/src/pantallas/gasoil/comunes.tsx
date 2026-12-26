import type { ReactNode } from "react";
import { useAnularCombustible } from "../../api/combustible";
import type { AnulacionCarga, Combustible, TipoCombustible } from "../../api/tipos";
import { DialogoAnularCarga, FilasAnulacion } from "../../ui/AnularCarga";
import { FilasIva, textoIva } from "../../ui/iva";
import { quien } from "../../ui/FilaCarga";
import { fechaCorta, momento } from "../../util/fechas";
import { formatearImporte, formatearSinCeros, sumarTextos } from "../../util/numeros";

// Lo que comparten las pantallas de gasoil (RF-45, decisión del 23/12/2026): cómo se dicen los litros, el precio y lo que
// queda a favor. El saldo es lo comprado que falta que traigan; no es lo que hay en el tanque ni un costo.

/** "5.000 litros", con la palabra entera (pedido del 23/12/2026) y espacio duro: la unidad nunca queda sola en otro renglón. */
export const litros = (l: string) => {
  const n = formatearSinCeros(l);
  return `${n}\u00a0${n === "1" ? "litro" : "litros"}`;
};
export const sinSigno = (l: string) => l.replace(/^-/, "");
const negativo = (l: string) => (l.startsWith("-") ? l.slice(1) : `-${l}`);
const signo = (l: string) => Math.sign(Number(l));

/** "$ 2.050 por litro · total $ 10.250.000": lo que dijo la persona, en la moneda de la carga; con el IVA prendido, la cuenta con el IVA. Vacío sin precio o sin permiso (RB-18). */
export function precioDe(c: Combustible): string | null {
  if (!c.moneda || !c.precio_litro || !c.importe_total) return null;
  if (c.iva) return textoIva(c.iva);
  const importe = (v: string) => formatearImporte(v, c.moneda!).replace(" ", "\u00a0"); // el "$" no queda solo al cortar el renglón
  return `${importe(c.precio_litro)} por litro · total ${importe(c.importe_total)}`;
}

/** "la compra de 5.000 l del 3/12" o "los 2.000 l que trajeron el 3/12", para "¿Anular …?" y "Listo: anulaste …". */
export function tituloAnular(c: Combustible): string {
  return c.tipo === "entrega" ? `los ${litros(c.litros)} que trajeron el ${fechaCorta(c.fecha)}` : `la compra de ${litros(c.litros)} del ${fechaCorta(c.fecha)}`;
}

/** Cómo queda el saldo con una carga, y si trajeron más de lo comprado (RN-32: se avisa y se guarda igual). Lo mismo que dice el bot. */
export function comoQueda(tipo: TipoCombustible, aFavor: string, cuantos: string): { texto: string; deMas: boolean } | null {
  const queda = sumarTextos([aFavor, tipo === "compra" ? cuantos : tipo === "entrega" ? negativo(cuantos) : "0"]);
  const deMas = signo(queda) < 0;
  if (tipo === "compra_entregada") return signo(queda) > 0 ? { texto: `Seguís con ${litros(queda)} a favor.`, deMas: false } : null;
  if (tipo === "compra") {
    if (signo(queda) > 0) return { texto: `Con esta compra tenés ${litros(queda)} a favor.`, deMas };
    if (!deMas) return { texto: "Con esta compra no te queda nada a favor: ya te la trajeron toda.", deMas };
    return { texto: `Aun con esta compra, trajeron ${litros(sinSigno(queda))} de más. Fijate si falta cargar otra.`, deMas };
  }
  const tenes = `Tenés ${litros(aFavor)} a favor`;
  if (!deMas) return { texto: `${tenes}. ${signo(queda) > 0 ? `Con esto te quedan ${litros(queda)}.` : "Con esto no te queda nada."}`, deMas };
  if (signo(aFavor) > 0) return { texto: `${tenes}: te trajeron ${litros(sinSigno(queda))} de más. Fijate si falta cargar una compra.`, deMas };
  if (signo(aFavor) === 0) return { texto: "No tenés gasoil a favor. Fijate si falta cargar una compra.", deMas };
  return { texto: `Con esto ya son ${litros(sinSigno(queda))} que trajeron de más. Fijate si falta cargar una compra.`, deMas };
}

/** El detalle de una carga, igual en el Historial y en Gasoil. `alAnular` abre el diálogo; `children`: otro botón al lado. */
export function DetalleGasoil({ gasoil: g, anulacion, alAnular, children }: {
  gasoil: Combustible; anulacion?: AnulacionCarga; alAnular: () => void; children?: ReactNode;
}) {
  return (
    <>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Litros</th><td>{litros(g.litros)}</td></tr>
          {g.proveedor && <tr><th scope="row">Proveedor</th><td>{g.proveedor}</td></tr>}
          {g.moneda && g.precio_litro && <tr><th scope="row">Precio por litro</th><td>{formatearImporte(g.precio_litro, g.moneda)}{g.iva && (g.precio_con_iva ? " con IVA" : " sin IVA")}</td></tr>}
          {g.iva && <FilasIva iva={g.iva} />}
          {!g.iva && g.moneda && g.importe_total && <tr><th scope="row">Total</th><td>{formatearImporte(g.importe_total, g.moneda)}</td></tr>}
          {!g.iva && g.total_usd && g.moneda === "ARS" && <tr><th scope="row">Total en dólares</th><td>US$ {formatearSinCeros(g.total_usd)}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(g)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(g.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
        </tbody>
      </table>
      {precioDe(g) && <p className="suave" style={{ marginBottom: 0 }}>El precio es solo informativo: no suma a los costos.</p>}
      {(children || g.puede_anular) && (
        <div className="botones" style={{ marginTop: "0.75rem" }}>
          {children}
          {g.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={alAnular}>Anular esta carga</button>}
        </div>
      )}
    </>
  );
}

export function DialogoAnularGasoil({ gasoil: g, alCerrar, alAnular }: { gasoil: Combustible; alCerrar: () => void; alAnular: () => void }) {
  return (
    <DialogoAnularCarga titulo={`¿Anular ${tituloAnular(g)}?`} id={g.id} anulacion={useAnularCombustible()}
      detalle="Lo que tenés a favor se vuelve a calcular." alCerrar={alCerrar} alAnular={alAnular} />
  );
}
