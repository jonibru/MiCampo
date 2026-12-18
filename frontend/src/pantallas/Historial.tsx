import { falloSinDatos } from "../api/consultas";
import { useId, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useLabores } from "../api/labores";
import { useAnularCombustible, useCombustible } from "../api/combustible";
import { useAnularCompra, useCompras } from "../api/compras";
import { useAnularDesmonte, useDesmontes } from "../api/desmontes";
import { useLluvias } from "../api/lluvias";
import type { Combustible, Compra, Desmonte, Labor, Lluvia } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada, DialogoAnularCarga } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { Icono, type NombreIcono } from "../ui/iconos";
import { useOrigen } from "../ui/volver";
import { fechaCorta, fechaLarga, fechaRelativa, momento, sumarDias } from "../util/fechas";
import { formatearImporte, formatearMm, formatearSinCeros } from "../util/numeros";
import { POR_UNIDAD, costoDe as costoDeCompra, resumenDe } from "./Compras";
import { costoDe, ha } from "./Desmontes";
import { litros, precioDe } from "./Gasoil";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";
import { CalendarioDeLluvias, DialogoAnular, useHoy } from "./Lluvias";

// Historial (RF-38, RF-43; pedido del 14/12/2026): las cargas de los últimos 30 días agrupadas por día, cada una se
// amplía al tocarla, y abajo el calendario de lluvias para desplegar. Hoy junta labores y lluvias, que son las cargas
// que el panel ya tiene; las anulaciones y el filtro por persona llegan con la API del historial.

type Base = { fecha: string; creado_en: string };
type Carga =
  | (Base & { tipo: "labor"; labor: Labor })
  | (Base & { tipo: "lluvia"; lluvia: Lluvia })
  | (Base & { tipo: "gasoil"; gasoil: Combustible })
  | (Base & { tipo: "desmonte"; desmonte: Desmonte })
  | (Base & { tipo: "compra"; compra: Compra });

/** Cada tipo de carga con su ícono, para reconocerlo de un vistazo: siembra, aplicación, otra labor, gasoil, lluvia, desmonte y compra. */
function iconoDeLabor(codigo: string): NombreIcono {
  if (codigo === "siembra") return "siembra";
  if (codigo.startsWith("pulverizacion") || codigo === "fertilizacion") return "pulverizacion";
  return "labor";
}

const DIAS = 30;
/** Cuántas cargas se ven sin desplegar (pedido del 17/12/2026); el resto, con la flecha. */
const A_LA_VISTA = 3;

export function Historial() {
  const [hoyAr] = useHoy();
  const desde = sumarDias(hoyAr, -(DIAS - 1));
  const labores = useLabores();
  const lluvias = useLluvias(desde, hoyAr);
  const [calendario, setCalendario] = useState(false);
  const gasoil = useCombustible(desde, hoyAr);
  const desmontes = useDesmontes(desde, hoyAr);
  const compras = useCompras(desde, hoyAr);
  // Lo último que se anuló desde acá: la fila desaparece de la lista y sin este aviso no se sabe si se anuló.
  const [anulada, setAnulada] = useState<string | null>(null);
  const idCalendario = useId();
  const [todas, setTodas] = useState(false);

  const consultas = [labores, lluvias, gasoil, desmontes, compras];
  const cargando = consultas.some((c) => c.isPending);
  const fallo = consultas.find(falloSinDatos) ?? null;

  // Lo más nuevo arriba: por fecha de la carga y, el mismo día, por cuándo se cargó.
  const cargas: Carga[] = [
    ...(labores.data?.labores ?? []).map((l): Carga => ({ tipo: "labor", fecha: l.fecha, creado_en: l.creado_en, labor: l })),
    ...(lluvias.data?.lluvias ?? []).map((l): Carga => ({ tipo: "lluvia", fecha: l.fecha, creado_en: l.creado_en, lluvia: l })),
    ...(gasoil.data?.cargas ?? []).map((c): Carga => ({ tipo: "gasoil", fecha: c.fecha, creado_en: c.creado_en, gasoil: c })),
    ...(desmontes.data?.desmontes ?? []).map((d): Carga => ({ tipo: "desmonte", fecha: d.fecha, creado_en: d.creado_en, desmonte: d })),
    ...(compras.data?.compras ?? []).map((c): Carga => ({ tipo: "compra", fecha: c.fecha, creado_en: c.creado_en, compra: c })),
  ].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en));

  const resto = Math.max(cargas.length - A_LA_VISTA, 0);
  const dias = new Map<string, Carga[]>();
  for (const c of todas ? cargas : cargas.slice(0, A_LA_VISTA)) dias.set(c.fecha, [...(dias.get(c.fecha) ?? []), c]);

  return (
    <>
      <Encabezado titulo="Historial" detalle={`Lo cargado en los últimos ${DIAS} días`} />

      {anulada && <AvisoAnulada texto={anulada} />}

      {cargando ? (
        <Cargando />
      ) : fallo ? (
        <Aviso tipo="error">
          {fallo.error!.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consultas.forEach((c) => void c.refetch())}>Reintentar</button>
        </Aviso>
      ) : cargas.length === 0 ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay cargas en los últimos {DIAS} días.</p>
          <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>Lo que se carga por WhatsApp o con "Cargar datos" aparece acá.</p>
        </section>
      ) : (
        <section className="hoja" aria-label="Cargas">
          {[...dias].map(([fecha, delDia]) => (
            <div key={fecha} className="historial__dia">
              <h2 className="historial__fecha">{diaTitulo(fecha, hoyAr)}</h2>
              <ul className="lista" aria-label={`Cargas del ${fechaLarga(fecha, hoyAr)}`}>
                {delDia.map((c) => {
                  switch (c.tipo) {
                    case "labor": return <ItemLabor key={`l-${c.labor.id}`} labor={c.labor} />;
                    case "lluvia": return <ItemLluvia key={`ll-${c.lluvia.id}`} lluvia={c.lluvia} alAnular={() => setAnulada(`Listo: anulaste los ${formatearMm(c.lluvia.mm)} mm del ${fechaCorta(c.lluvia.fecha)}.`)} />;
                    case "gasoil": return <ItemGasoil key={`g-${c.gasoil.id}`} gasoil={c.gasoil} alAnular={() => setAnulada(`Listo: anulaste los ${litros(c.gasoil.litros)} de gasoil del ${fechaCorta(c.gasoil.fecha)}.`)} />;
                    case "compra": return <ItemCompra key={`c-${c.compra.id}`} compra={c.compra} alAnular={() => setAnulada(`Listo: anulaste la compra del ${fechaCorta(c.compra.fecha)}. El stock vuelve a lo de antes.`)} />;
                    case "desmonte": return <ItemDesmonte key={`d-${c.desmonte.id}`} desmonte={c.desmonte} alAnular={() => setAnulada(`Listo: anulaste el desmonte de ${ha(c.desmonte.ha)} en ${c.desmonte.lote.nombre}. Las ha vuelven a ser de monte.`)} />;
                  }
                })}
              </ul>
            </div>
          ))}
          {resto > 0 && (
            <button type="button" className="historial__mas" aria-expanded={todas} onClick={() => setTodas(!todas)}>
              <span>{todas ? "Ver solo las últimas" : `Ver ${resto === 1 ? "la anterior" : `las ${resto} anteriores`}`}</span>
              <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
            </button>
          )}
        </section>
      )}

      <section className="hoja hoja--plegable">
        <button type="button" className="plegable__boton" aria-expanded={calendario} aria-controls={idCalendario}
          onClick={() => setCalendario(!calendario)}>
          <span className="menu__circulo menu__circulo--claro"><Icono nombre="lluvia" tamano={24} /></span>
          <span className="menu__textos">
            <span className="menu__titulo">Calendario de lluvias</span>
          </span>
          <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
        </button>
        <div id={idCalendario} className="plegable" data-abierto={calendario}>
          <div className="plegable__adentro">
            {calendario && <div className="plegable__contenido"><CalendarioDeLluvias hoyAr={hoyAr} /></div>}
          </div>
        </div>
      </section>
    </>
  );
}

export function diaTitulo(fecha: string, hoyAr: string): string {
  const relativa = fechaRelativa(fecha, hoyAr);
  const larga = fechaLarga(fecha, hoyAr);
  return relativa === "hoy" || relativa === "ayer" ? `${relativa[0].toUpperCase()}${relativa.slice(1)} · ${larga}` : larga;
}

const quien = (c: { creado_por: { nombre: string | null }; origen: string }) =>
  `${c.creado_por.nombre ?? "otra persona"} · ${c.origen === "bot" ? "por WhatsApp" : "en el panel"}`;

/** Una fila que se amplía al tocarla: el resumen siempre a la vista y el detalle abajo. */
function Ampliable({ icono, titulo, resumen, etiqueta, children }: {
  icono: NombreIcono; titulo: string; resumen?: ReactNode; etiqueta: string; children: ReactNode;
}) {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  return (
    <li className="carga" data-abierto={abierto}>
      <button type="button" className="carga__boton" aria-expanded={abierto} aria-controls={id} aria-label={etiqueta}
        onClick={() => setAbierto(!abierto)}>
        <span className="menu__circulo menu__circulo--claro" data-icono={icono}><Icono nombre={icono} tamano={22} /></span>
        <span className="carga__textos">
          <span className="lista__principal">{titulo}</span>
          {resumen && <span className="carga__donde">{resumen}</span>}
        </span>
        <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
      </button>
      <div id={id} className="plegable" data-abierto={abierto}>
        <div className="plegable__adentro">
          {abierto && <div className="carga__detalle">{children}</div>}
        </div>
      </div>
    </li>
  );
}

export function ItemLabor({ labor: l }: { labor: Labor }) {
  const yo = useYo();
  const origen = useOrigen();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const costos = yo.data && puedeVerCostos(yo.data) ? l.costos : undefined;
  return (
    <Ampliable icono={iconoDeLabor(l.tipo.codigo)} titulo={l.tipo.nombre} resumen={<>{l.lote.campo} · <strong>{l.lote.nombre}</strong> · {formatearSinCeros(l.ha)} ha</>}
      etiqueta={`${l.tipo.nombre} en ${l.lote.nombre}, ${formatearSinCeros(l.ha)} ha`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Lote</th><td>{l.lote.campo} · {l.lote.nombre}</td></tr>
          <tr><th scope="row">Hectáreas</th><td>{formatearSinCeros(l.ha)} ha</td></tr>
          {l.insumos.map((i) => (
            <tr key={i.producto.id}><th scope="row">{i.producto.nombre}</th><td>{formatearSinCeros(i.cantidad_producto)} {ETIQUETA_UNIDAD[i.producto.unidad]}</td></tr>
          ))}
          {costos && !(costos.costo_incompleto && Number(costos.costo_total_usd) === 0) && (
            <tr><th scope="row">Costo</th><td>US$ {formatearSinCeros(costos.costo_total_usd)} · US$ {formatearSinCeros(costos.costo_total_ha_usd)} por ha</td></tr>
          )}
          <tr><th scope="row">Cargó</th><td>{quien(l)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(l.creado_en)}</td></tr>
        </tbody>
      </table>
      {l.descripcion && <p className="suave">{l.descripcion}</p>}
      {costos?.costo_incompleto && <p><span className="etiqueta etiqueta--atencion">Costo incompleto</span></p>}
      <Link className="boton boton--chico" to={`/labores/${l.id}`} state={origen()} style={{ marginTop: "0.75rem" }}>
        Ver la labor
      </Link>
    </Ampliable>
  );
}

export function ItemLluvia({ lluvia: l, alAnular }: { lluvia: Lluvia; alAnular: () => void }) {
  const [anulando, setAnulando] = useState(false);
  return (
    <Ampliable icono="lluvia" titulo={`Lluvia de ${formatearMm(l.mm)} mm`} etiqueta={`Lluvia de ${formatearMm(l.mm)} mm`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Milímetros</th><td>{formatearMm(l.mm)} mm</td></tr>
          <tr><th scope="row">Cargó</th><td>{quien(l)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(l.creado_en)}</td></tr>
        </tbody>
      </table>
      {l.puede_anular && (
        <button type="button" className="boton boton--chico boton--peligro" style={{ marginTop: "0.75rem" }} onClick={() => setAnulando(true)}>
          Anular esta lluvia
        </button>
      )}
      {anulando && <DialogoAnular lluvia={l} alCerrar={() => setAnulando(false)} alAnular={alAnular} />}
    </Ampliable>
  );
}

function ItemGasoil({ gasoil: g, alAnular }: { gasoil: Combustible; alAnular: () => void }) {
  const [anulando, setAnulando] = useState(false);
  const anulacion = useAnularCombustible();
  const origen = useOrigen();
  const precio = precioDe(g);
  return (
    <Ampliable icono="gasoil" titulo={`Gasoil · ${litros(g.litros)}`} etiqueta={`Gasoil, ${litros(g.litros)}`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Litros</th><td>{litros(g.litros)}</td></tr>
          {g.moneda && g.precio_litro && <tr><th scope="row">Precio por litro</th><td>{formatearImporte(g.precio_litro, g.moneda)}</td></tr>}
          {g.moneda && g.importe_total && <tr><th scope="row">Total</th><td>{formatearImporte(g.importe_total, g.moneda)}</td></tr>}
          {g.total_usd && g.moneda === "ARS" && <tr><th scope="row">Total en dólares</th><td>US$ {formatearSinCeros(g.total_usd)}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(g)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(g.creado_en)}</td></tr>
        </tbody>
      </table>
      {precio === null ? null : <p className="suave" style={{ marginBottom: 0 }}>El gasoil es un costo del establecimiento: no se descuenta del stock.</p>}
      <div className="botones" style={{ marginTop: "0.75rem" }}>
        <Link className="boton boton--chico" to="/gasoil" state={origen()}>Ver todo el gasoil</Link>
        {g.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular esta carga</button>}
      </div>
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular ${litros(g.litros)} del ${fechaCorta(g.fecha)}?`} id={g.id} anulacion={anulacion}
          alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}

export function ItemDesmonte({ desmonte: d, alAnular }: { desmonte: Desmonte; alAnular: () => void }) {
  const [anulando, setAnulando] = useState(false);
  const anulacion = useAnularDesmonte();
  const origen = useOrigen();
  const costo = costoDe(d);
  return (
    <Ampliable icono="desmonte" titulo={`Desmonte · ${ha(d.ha)}`} resumen={<>{d.lote.campo} · <strong>{d.lote.nombre}</strong></>}
      etiqueta={`Desmonte de ${ha(d.ha)} en ${d.lote.nombre}`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Lote</th><td>{d.lote.campo} · {d.lote.nombre}</td></tr>
          <tr><th scope="row">Hectáreas</th><td>{ha(d.ha)}</td></tr>
          {costo && <tr><th scope="row">Costo</th><td>{costo}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(d)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(d.creado_en)}</td></tr>
        </tbody>
      </table>
      {costo && <p className="suave" style={{ marginBottom: 0 }}>El costo va al establecimiento, no al lote.</p>}
      <div className="botones" style={{ marginTop: "0.75rem" }}>
        <Link className="boton boton--chico" to="/desmontes" state={origen()}>Ver los desmontes</Link>
        {d.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular este desmonte</button>}
      </div>
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular el desmonte de ${ha(d.ha)} en ${d.lote.nombre}?`} id={d.id} anulacion={anulacion}
          detalle="Las ha vuelven a ser de monte." alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}

function ItemCompra({ compra: c, alAnular }: { compra: Compra; alAnular: () => void }) {
  const [anulando, setAnulando] = useState(false);
  const anulacion = useAnularCompra();
  const origen = useOrigen();
  const yo = useYo();
  // El backend no manda importes a quien no ve costos (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const total = verCostos ? costoDeCompra(c) : null;
  const resumen = resumenDe(c);
  return (
    <Ampliable icono="compra" titulo={`Compra · ${resumen}`} resumen={c.proveedor ?? undefined} etiqueta={`Compra, ${resumen}`}>
      <table className="tabla-datos">
        <tbody>
          {c.items.map((i, n) => (
            <tr key={`${i.producto.id ?? "nuevo"}-${n}`}>
              <th scope="row">{i.producto.nombre}</th>
              <td>
                {formatearSinCeros(i.cantidad)} {ETIQUETA_UNIDAD[i.producto.unidad]}
                {verCostos && c.moneda && i.precio_unitario && ` · ${formatearImporte(i.precio_unitario, c.moneda)} por ${POR_UNIDAD[i.producto.unidad]}`}
              </td>
            </tr>
          ))}
          {c.proveedor && <tr><th scope="row">Proveedor</th><td>{c.proveedor}</td></tr>}
          {total && <tr><th scope="row">Total</th><td>{total}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(c)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(c.creado_en)}</td></tr>
        </tbody>
      </table>
      <div className="botones" style={{ marginTop: "0.75rem" }}>
        <Link className="boton boton--chico" to="/compras" state={origen()}>Ver las compras</Link>
        {c.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular esta compra</button>}
      </div>
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular la compra del ${fechaCorta(c.fecha)}?`} id={c.id} anulacion={anulacion}
          detalle="El stock vuelve a lo de antes y el precio de referencia, al anterior. Los productos que se agregaron con la compra quedan."
          alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}
