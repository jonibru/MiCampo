import { useState } from "react";
import { Link } from "react-router-dom";
import { useAnularGrano } from "../../api/granos";
import type { AnulacionCarga, CargaGrano } from "../../api/tipos";
import { DialogoAnularCarga, FilasAnulacion } from "../../ui/AnularCarga";
import { Ampliable, quien } from "../../ui/FilaCarga";
import { toneladas } from "../../ui/silobolsas";
import { useOrigen } from "../../ui/volver";
import { fechaCorta, momento } from "../../util/fechas";
import { formatearImporte, formatearSinCeros } from "../../util/numeros";

// Una cosecha o una salida de grano en el historial y en su lote (RF-14, RF-16, RF-38, RN-09).

const TITULO: Record<CargaGrano["tipo"], string> = { cosecha: "Cosecha", envio: "Envío al acopio", venta: "Venta de grano", alquiler: "Alquiler con grano", vaciado: "Silobolsa vacía" };

/** A dónde fue o de dónde salió, en dos palabras. */
const lugarDe = (g: CargaGrano) => (g.tipo === "cosecha" && g.vendido ? "vendida" : [g.silobolsa, g.tipo !== "envio" || !g.silobolsa ? null : "a", g.acopio].filter(Boolean).join(" "));

export const granoAnulado = (g: CargaGrano) => `Listo: anulaste ${TITULO[g.tipo].toLowerCase()} de ${toneladas(g.toneladas)} del ${fechaCorta(g.fecha)}.`;

export function ItemGrano({ grano: g, alAnular, anulacion }: { grano: CargaGrano; alAnular: () => void; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  const mutacion = useAnularGrano();
  const origen = useOrigen();
  return (
    <Ampliable anulada={!!anulacion} icono={g.tipo === "cosecha" ? "cosecha" : "silobolsa"} titulo={`${TITULO[g.tipo]} · ${toneladas(g.toneladas)}`}
      resumen={g.lote ? <>{g.lote.campo} · <strong>{g.lote.nombre}</strong> · {g.cultivo}, {lugarDe(g)}</> : <>{g.cultivo} · {lugarDe(g)}</>} etiqueta={g.que_fue}>
      <p style={{ marginTop: 0 }}>{g.que_fue}.</p>
      <table className="tabla-datos">
        <tbody>
          {g.vendido && <tr><th scope="row">Condición</th><td>{g.condicion ?? 1}</td></tr>}
          {g.precio_t && <tr><th scope="row">Precio</th><td>{formatearImporte(g.precio_t, "USD")} por t</td></tr>}
          {g.humedad && <tr><th scope="row">Humedad</th><td>{formatearSinCeros(g.humedad)}%</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(g)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(g.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
        </tbody>
      </table>
      {!anulacion && (
        <div className="botones" style={{ marginTop: "0.75rem", flexWrap: "wrap" }}>
          <Link className="boton boton--chico" to="/granos" state={origen()}>Ver los granos</Link>
          {g.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular esta carga</button>}
        </div>
      )}
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular ${TITULO[g.tipo].toLowerCase()} de ${toneladas(g.toneladas)}?`} id={g.id} anulacion={mutacion}
          detalle={g.tipo === "cosecha" ? "Los kilos dejan de contar para el lote y para el grano que hay." : "El grano vuelve a donde estaba."}
          alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}
