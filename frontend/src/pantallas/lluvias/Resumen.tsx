import type { MouseEvent, ReactNode } from "react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { TODO_EL_CAMPO, type LluviasDeZonas } from "../../api/lluvias";
import { falloSinDatos } from "../../api/consultas";
import { Dato } from "../../ui/Dato";
import { Icono } from "../../ui/iconos";
import { fechaCorta, haceCuanto } from "../../util/fechas";
import { acumulado, desdeDe, textoFaltan, type Periodo } from "../../util/lluviaPorZona";
import { formatearMm } from "../../util/numeros";

// Lo que llovió en cada zona (RF-35), arriba en Lluvias: un renglón por zona y, aparte, las mediciones por fecha. La cuenta está en
// util/lluviaPorZona y los datos en useLluviaPorZona.

interface Props { lluvia: LluviasDeZonas; periodo: Periodo; hoyAr: string }

export const conMm = (t: string) => `${formatearMm(t)} mm`;
export const rangoDe = (periodo: Exclude<Periodo, "ultima">, hoyAr: string) => `Del ${fechaCorta(desdeDe(periodo, hoyAr), hoyAr)} al ${fechaCorta(hoyAr, hoyAr)}`;
export const rutaZona = (id: string, periodo: Periodo) => `/lluvias/zona/${encodeURIComponent(id)}${periodo === "ultima" ? "" : `?periodo=${periodo}`}`;

/** Un renglón por zona, siempre en el mismo orden. Sin zonas cargadas queda uno solo, que no lleva a ningún lado. */
export function ResumenPorZona({ lluvia, periodo, hoyAr, abrirZona }: Props & { abrirZona: (zona: string, destino: string) => void }) {
  const { datos, ultima } = lluvia;
  return (
    <section className="hoja" aria-label="Lluvia por zona">
      <h2 className="hoja__titulo">{periodo === "ultima" ? "Última lluvia registrada" : "Acumulado registrado"}</h2>
      {periodo !== "ultima" && <p className="suave" style={{ marginTop: 0 }}>{rangoDe(periodo, hoyAr)}</p>}
      <Dato consulta={lluvia.consulta}>
        <ul className="filas" aria-label="Lluvia de cada zona">
          {datos?.zonas.map((z) => {
            const u = ultima(z);
            const llovio = typeof u !== "string";
            let mm: string | null, detalle: ReactNode;
            if (periodo === "ultima") {
              mm = llovio ? u.mm : null;
              detalle = llovio && `${fechaCorta(u.fecha, hoyAr)} · ${haceCuanto(u.fecha, hoyAr)}`;
            } else {
              const a = acumulado(z, datos.fechas, desdeDe(periodo, hoyAr));
              mm = a.mm;
              detalle = <>{llovio ? `Última lluvia · ${fechaCorta(u.fecha, hoyAr)}` : u !== "Sin datos" && u}
                {a.faltan.length > 0 && <span className="falta">{textoFaltan(a.faltan.length)}</span>}</>;
            }
            const sinMm = periodo === "ultima" && !llovio ? u : "Sin datos";
            const adentro = (
              <>
                <span className="fila__textos"><b>{z.nombre}</b><small>{detalle}</small></span>
                <span className={`fila__mm${mm === null ? " fila__mm--texto" : ""}`}>{mm === null ? sinMm : conMm(mm)}</span>
              </>
            );
            if (z.id === TODO_EL_CAMPO) return <li key={z.id}><div className="fila">{adentro}</div></li>;
            const destino = rutaZona(z.id, periodo);
            return (
              <li key={z.id}>
                <Link className="fila" to={destino} data-zona={z.id} onClick={(e: MouseEvent) => {
                  // Con Ctrl o el botón del medio se abre en otra pestaña, como cualquier enlace.
                  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                  e.preventDefault();
                  abrirZona(z.id, destino);
                }}>
                  {adentro}
                  <span className="flecha"><Icono nombre="seguir" /></span>
                </Link>
              </li>
            );
          })}
        </ul>
      </Dato>
    </section>
  );
}

/** Cuántas fechas se ven de entrada y cuántas suma cada toque de "Ver más fechas". */
const DE_ENTRADA = 6;
const DE_A = 10;

export function useDeAPoco<T>(todas: T[]): { aLaVista: T[]; verMas: ReactNode } {
  const [cuantas, setCuantas] = useState(DE_ENTRADA);
  return {
    aLaVista: todas.slice(0, cuantas),
    verMas: todas.length > cuantas && <button type="button" className="boton boton--ancho" style={{ marginTop: "0.75rem" }} onClick={() => setCuantas(cuantas + DE_A)}>Ver más fechas</button>,
  };
}

/** Las mediciones por fecha, de la más nueva a la más vieja, con una columna por zona. */
export function MedicionesPorFecha({ lluvia, periodo, hoyAr }: Props) {
  const { datos } = lluvia;
  const fechas = datos?.fechas.filter((f) => periodo === "ultima" || f >= desdeDe(periodo, hoyAr)) ?? [];
  const { aLaVista, verMas } = useDeAPoco(fechas);
  // El error ya lo dice el resumen: es el mismo pedido.
  if (falloSinDatos(lluvia.consulta)) return null;
  const titulo = periodo === "ultima" ? "Últimas mediciones" : "Mediciones por fecha";
  return (
    <section className="hoja" aria-label={titulo}>
      <h2 className="hoja__titulo">{titulo} · mm</h2>
      <Dato consulta={lluvia.consulta} alto={6}>
        {fechas.length === 0 ? <p className="vacio">{periodo === "ultima" ? "No hay mediciones en el último año." : "No hay mediciones en esos días."}</p> : (
          <>
            {/* Con muchas zonas se corre de costado, también con las flechas del teclado. */}
            <div className="mediciones__caja" role="region" aria-label="Milímetros por fecha y zona" tabIndex={0}>
              <table className="mediciones">
                <thead><tr><th scope="col">Fecha</th>{datos!.zonas.map((z) => <th key={z.id} scope="col">{z.nombre}</th>)}</tr></thead>
                <tbody>
                  {aLaVista.map((f) => (
                    <tr key={f}>
                      <th scope="row"><time dateTime={f}>{fechaCorta(f, hoyAr)}</time></th>
                      {datos!.zonas.map((z) => {
                        const mm = z.dias.get(f);
                        return <td key={z.id}>{mm === undefined ? <><span aria-hidden="true">—</span><span className="solo-lector">Sin medición</span></> : formatearMm(mm)}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="suave" style={{ marginBottom: 0 }}>0 = sin lluvia · — = sin medición</p>
            {verMas}
            {!verMas && periodo === "ultima" && fechas.length > DE_ENTRADA && <p className="suave" style={{ marginBottom: 0 }}>Es el último año. Lo anterior está en el calendario.</p>}
          </>
        )}
      </Dato>
    </section>
  );
}
