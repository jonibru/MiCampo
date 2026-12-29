import { falloSinDatos } from "../api/consultas";
import { useId, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAnularCompra } from "../api/compras";
import { useAnularDesmonte } from "../api/desmontes";
import { useHistorial } from "../api/historial";
import { useAnularSilobolsa } from "../api/silobolsas";
import { useAnularUso } from "../api/usos";
import type { AnulacionCarga, CargaHistorial, Combustible, Compra, Desmonte, FiltrosHistorial, Labor, Lluvia, Silobolsa, Uso } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada, DialogoAnularCarga, FilasAnulacion } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { Ampliable, quien } from "../ui/FilaCarga";
import { FiltroActivo } from "../ui/filtro";
import { Icono, type NombreIcono } from "../ui/iconos";
import { conRotulo, toneladas, useDonde, useNombreDeLote } from "../ui/silobolsas";
import { useOrigen, type Origen } from "../ui/volver";
import { fechaCorta, fechaLarga, fechaRelativa, mesesAntes, momento } from "../util/fechas";
import { formatearImporte, formatearMm, formatearSinCeros } from "../util/numeros";
import { FilasIva, llevaIva } from "../ui/iva";
import { POR_UNIDAD, costoDe as costoDeCompra, resumenDe } from "./Compras";
import { DetalleGasoil, DialogoAnularGasoil, litros, tituloAnular } from "./gasoil/comunes";
import { BarraFiltros, textoPeriodo, useFiltrosHistorial } from "./historial/Filtros";
import { ETIQUETA_UNIDAD, nombreConModelo, unidadDe } from "./labores/Insumos";
import { ItemGrano, granoAnulado } from "./historial/ItemGrano";
import { CalendarioDeLluvias, DialogoAnular, tituloLluvia, useHoy } from "./Lluvias";

// Historial (RF-38, RF-43, HU-19): las cargas agrupadas por día, de la más nueva a la más vieja, con filtros; cada una
// se amplía al tocarla, de a 15. Sin filtros muestra los últimos 6 meses. Abajo, el calendario de lluvias para desplegar.

export const ha = (h: string) => `${formatearSinCeros(h)} ha`;

/** "US$ 2.000 por ha · US$ 30.000 en total": lo que dijo la persona y lo que suma, en dólares. Vacío sin permiso (RB-18). */
function costoDe(d: Desmonte): string | null {
  if (!d.costo || d.costo_usd === undefined) return null;
  const partes: string[] = [];
  if (d.costo.por === "ha") partes.push(`${formatearImporte(d.costo.importe, d.costo.moneda)} por ha`);
  else if (d.costo.moneda === "ARS") partes.push(formatearImporte(d.costo.importe, "ARS"));
  partes.push(`US$ ${formatearSinCeros(d.costo_usd)} en total`);
  return partes.join(" · ");
}

/** Cada tipo de carga con su ícono, para reconocerlo de un vistazo: siembra, aplicación, otra labor, gasoil, lluvia, desmonte, compra y silobolsa. */
export function iconoDeLabor(codigo: string): NombreIcono {
  if (codigo === "siembra") return "siembra";
  if (codigo.startsWith("pulverizacion") || codigo === "fertilizacion") return "pulverizacion";
  return "labor";
}

const MESES = 6;
/** Cuántas cargas se ven, y cuántas suma cada «Mostrar más» (pedido del 25/12/2026). */
const POR_PAGINA = 15;

export function Historial() {
  const [hoyAr] = useHoy();
  const { filtros, aplicar, dueno } = useFiltrosHistorial();
  const filtrado = Object.keys(filtros).length > 0;
  // Las fechas van siempre: el período no cambia entre una página y otra aunque pase la medianoche.
  const consulta = useHistorial({ ...filtros, desde: filtros.desde ?? mesesAntes(hoyAr, MESES), hasta: filtros.hasta ?? hoyAr }, POR_PAGINA);
  const [calendario, setCalendario] = useState(false);
  // Lo último que se anuló desde acá: la fila desaparece de la lista y sin este aviso no se sabe si se anuló.
  const [anulada, setAnulada] = useState<string | null>(null);
  const idCalendario = useId();
  // Es una sección de la barra: solo muestra "Volver" si se llegó desde otra pantalla (una alerta de Inicio).
  const volver = (useLocation().state as { de?: Origen } | null)?.de;

  const cambiarFiltros = (f: FiltrosHistorial) => { setAnulada(null); aplicar(f); };
  const paginas = consulta.data?.pages ?? [];
  const cargas = paginas.flatMap((p) => p.cargas);
  const total = paginas.at(-1)?.total ?? 0;
  const dias = new Map<string, CargaHistorial[]>();
  for (const c of cargas) dias.set(c.fecha, [...(dias.get(c.fecha) ?? []), c]);

  return (
    <>
      <Encabezado titulo="Historial" volver={volver}
        detalle={filtros.desde ? `Lo cargado: ${textoPeriodo(filtros, hoyAr).toLowerCase()}` : `Lo cargado en los últimos ${MESES} meses`} />

      <BarraFiltros filtros={filtros} aplicar={cambiarFiltros} dueno={dueno} hoyAr={hoyAr} />
      {filtros.ver && <FiltroActivo texto="Solo las labores con costo incompleto" alQuitar={() => cambiarFiltros({})} />}
      {anulada && <AvisoAnulada texto={anulada} />}

      <div className="dos-columnas">
      <div>
      {consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => void consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : cargas.length === 0 ? (
        filtrado ? <SinResultados filtros={filtros} aplicar={cambiarFiltros} /> : (
          <section className="hoja">
            <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay cargas en los últimos {MESES} meses.</p>
            <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>Lo que se carga por WhatsApp o con el botón "Cargar" aparece acá.</p>
          </section>
        )
      ) : (
        <section className="hoja" aria-label="Cargas">
          {filtrado && <p className="historial__total" role="status">{total === 1 ? "1 carga" : `${total} cargas`}</p>}
          {[...dias].map(([fecha, delDia]) => (
            <div key={fecha} className="historial__dia">
              <h2 className="historial__fecha">{diaTitulo(fecha, hoyAr)}</h2>
              <ul className="lista" aria-label={`Cargas del ${fechaLarga(fecha, hoyAr)}`}>
                {delDia.map((c) => <ItemCarga key={`${c.tipo}-${idDe(c)}`} carga={c} porLote={!!filtros.lote} alAnular={setAnulada} />)}
              </ul>
            </div>
          ))}
          {consulta.hasNextPage && (
            <>
              {consulta.isFetchNextPageError && <Aviso tipo="error">No se pudieron traer las que siguen. Probá de nuevo.</Aviso>}
              <button type="button" className="boton boton--ancho" style={{ marginTop: "0.75rem" }} disabled={consulta.isFetchingNextPage}
                onClick={() => void consulta.fetchNextPage()}>
                {consulta.isFetchingNextPage ? "Trayendo…" : `Mostrar más (${total === cargas.length + 1 ? "queda 1" : `quedan ${total - cargas.length}`})`}
              </button>
            </>
          )}
        </section>
      )}

      </div>

      <section className="hoja">
        <button type="button" className="plegable__boton" aria-expanded={calendario} aria-controls={idCalendario}
          onClick={() => setCalendario(!calendario)}>
          <span className="menu__circulo"><Icono nombre="lluvia" tamano={24} /></span>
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
      </div>
    </>
  );
}

/** Nada con esos filtros: se dice por qué, si se sabe, y cómo seguir. */
function SinResultados({ filtros, aplicar }: { filtros: FiltrosHistorial; aplicar: (f: FiltrosHistorial) => void }) {
  // El gasoil, las compras y los usos no son de un lote (decisión del 18/12/2026): con un lote elegido nunca hay.
  const delEstablecimiento = filtros.lote && (filtros.tipo === "gasoil" || filtros.tipo === "compra" || filtros.tipo === "uso");
  const { lote: _lote, ...sinLote } = filtros;
  return (
    <section className="hoja historial__nada" role="status">
      <p>
        {delEstablecimiento ? `${filtros.tipo === "gasoil" ? "El gasoil es" : filtros.tipo === "uso" ? "Los usos de insumos son" : "Las compras son"} de todo el establecimiento, no de un lote.`
          : filtros.ver ? "No hay labores con costo incompleto."
          : filtros.anuladas === "solo" ? "No hay cargas anuladas con esos filtros."
          : "No hay cargas con esos filtros."}
      </p>
      {!delEstablecimiento && !filtros.ver && <p className="suave">Probá con otras fechas o sacá algún filtro.</p>}
      {!filtros.ver && (
        <button type="button" className="boton" onClick={() => aplicar(delEstablecimiento ? sinLote : {})}>
          {delEstablecimiento ? "Sacar el lote" : "Limpiar los filtros"}
        </button>
      )}
    </section>
  );
}

function idDe(c: CargaHistorial): string {
  switch (c.tipo) {
    case "labor": return c.labor.id;
    case "lluvia": return c.lluvia.id;
    case "gasoil": return c.gasoil.id;
    case "desmonte": return c.desmonte.id;
    case "compra": return c.compra.id;
    case "silobolsa": return c.silobolsa.id;
    case "uso": return c.uso.id;
    case "grano": return c.grano.id;
  }
}

function ItemCarga({ carga: c, porLote, alAnular }: { carga: CargaHistorial; porLote: boolean; alAnular: (aviso: string) => void }) {
  const anulacion = c.anulacion;
  switch (c.tipo) {
    case "labor": return <ItemLabor labor={c.labor} anulacion={anulacion} />;
    // Con un lote elegido, la lluvia sin punto aclara que no es solo de ese lote (RF-35).
    case "lluvia": return <ItemLluvia lluvia={c.lluvia} anulacion={anulacion} resumen={porLote && !c.lluvia.punto ? "De todo el establecimiento" : undefined}
      alAnular={() => alAnular(`Listo: anulaste los ${formatearMm(c.lluvia.mm)} mm del ${fechaCorta(c.lluvia.fecha)}.`)} />;
    case "gasoil": return <ItemGasoil gasoil={c.gasoil} anulacion={anulacion}
      alAnular={() => alAnular(`Listo: anulaste ${tituloAnular(c.gasoil)}.`)} />;
    case "compra": return <ItemCompra compra={c.compra} anulacion={anulacion}
      alAnular={() => alAnular(`Listo: anulaste la compra del ${fechaCorta(c.compra.fecha)}. El stock vuelve a lo de antes.`)} />;
    case "silobolsa": return <ItemSilobolsa silobolsa={c.silobolsa} anulacion={anulacion} alAnular={() => alAnular(silobolsaAnulada(c.silobolsa))} />;
    case "uso": return <ItemUso uso={c.uso} anulacion={anulacion}
      alAnular={() => alAnular(`Listo: anulaste el uso de ${cuantoSeUso(c.uso)}. El stock vuelve a lo de antes.`)} />;
    case "grano": return <ItemGrano grano={c.grano} anulacion={anulacion} alAnular={() => alAnular(granoAnulado(c.grano))} />;
    case "desmonte": return <ItemDesmonte desmonte={c.desmonte} anulacion={anulacion}
      alAnular={() => alAnular(`Listo: anulaste el desmonte de ${ha(c.desmonte.ha)} en ${c.desmonte.lote.nombre}. Las ha vuelven a ser de monte.`)} />;
  }
}

export function diaTitulo(fecha: string, hoyAr: string): string {
  const relativa = fechaRelativa(fecha, hoyAr);
  const larga = fechaLarga(fecha, hoyAr);
  return relativa === "hoy" || relativa === "ayer" ? `${relativa[0].toUpperCase()}${relativa.slice(1)} · ${larga}` : larga;
}

export function ItemLabor({ labor: l, anulacion }: { labor: Labor; anulacion?: AnulacionCarga }) {
  const yo = useYo();
  const origen = useOrigen();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const costos = yo.data && puedeVerCostos(yo.data) ? l.costos : undefined;
  return (
    <Ampliable anulada={!!anulacion} icono={iconoDeLabor(l.tipo.codigo)} titulo={l.tipo.nombre} resumen={<>{l.lote.campo} · <strong>{l.lote.nombre}</strong> · {formatearSinCeros(l.ha)} ha</>}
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
          <FilasAnulacion anulacion={anulacion} />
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

export function ItemLluvia({ lluvia: l, alAnular, resumen, anulacion }: { lluvia: Lluvia; alAnular: () => void; resumen?: string; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  return (
    <Ampliable anulada={!!anulacion} icono="lluvia" resumen={resumen} titulo={tituloLluvia(l)} etiqueta={tituloLluvia(l)}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Milímetros</th><td>{formatearMm(l.mm)} mm</td></tr>
          {l.punto && <tr><th scope="row">Zona</th><td>{l.punto.nombre}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(l)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(l.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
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

const TITULO_GASOIL = { compra: "Compra de gasoil", entrega: "Gasoil que trajeron", compra_entregada: "Compra de gasoil, ya traído" };

function ItemGasoil({ gasoil: g, alAnular, anulacion }: { gasoil: Combustible; alAnular: () => void; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  const origen = useOrigen();
  return (
    <Ampliable anulada={!!anulacion} icono="gasoil" titulo={`${TITULO_GASOIL[g.tipo]} · ${litros(g.litros)}`} resumen={g.proveedor ?? undefined}
      etiqueta={`${TITULO_GASOIL[g.tipo]}, ${litros(g.litros)}`}>
      <DetalleGasoil gasoil={g} anulacion={anulacion} alAnular={() => setAnulando(true)}>
        <Link className="boton boton--chico" to="/gasoil" state={origen()}>Ver todo el gasoil</Link>
      </DetalleGasoil>
      {anulando && <DialogoAnularGasoil gasoil={g} alCerrar={() => setAnulando(false)} alAnular={alAnular} />}
    </Ampliable>
  );
}

export function ItemDesmonte({ desmonte: d, alAnular, anulacion }: { desmonte: Desmonte; alAnular: () => void; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  const mutacion = useAnularDesmonte();
  const costo = costoDe(d);
  return (
    <Ampliable anulada={!!anulacion} icono="desmonte" titulo={`Desmonte · ${ha(d.ha)}`} resumen={<>{d.lote.campo} · <strong>{d.lote.nombre}</strong></>}
      etiqueta={`Desmonte de ${ha(d.ha)} en ${d.lote.nombre}`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Lote</th><td>{d.lote.campo} · {d.lote.nombre}</td></tr>
          <tr><th scope="row">Hectáreas</th><td>{ha(d.ha)}</td></tr>
          {costo && <tr><th scope="row">Costo</th><td>{costo}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(d)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(d.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
        </tbody>
      </table>
      {costo && <p className="suave" style={{ marginBottom: 0 }}>El costo va al establecimiento, no al lote.</p>}
      <div className="botones" style={{ marginTop: "0.75rem" }}>
        {d.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular este desmonte</button>}
      </div>
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular el desmonte de ${ha(d.ha)} en ${d.lote.nombre}?`} id={d.id} anulacion={mutacion}
          detalle="Las ha vuelven a ser de monte." alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}

/** El aviso después de anularla, también desde el detalle del lote. */
export const silobolsaAnulada = (s: Silobolsa) => `Listo: anulaste ${conRotulo(s.nombre)} (${toneladas(s.toneladas)} de ${s.cultivo.nombre.toLowerCase()}).`;

export function ItemSilobolsa({ silobolsa: s, alAnular, anulacion }: { silobolsa: Silobolsa; alAnular: () => void; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  const mutacion = useAnularSilobolsa();
  const origen = useOrigen();
  const donde = useDonde();
  const nombreDeLote = useNombreDeLote();
  const nombre = conRotulo(s.nombre);
  return (
    <Ampliable anulada={!!anulacion} icono="silobolsa" titulo={`${nombre} · ${toneladas(s.toneladas)}`} resumen={<>{s.cultivo.nombre} · {donde(s)}</>}
      etiqueta={`${nombre}, ${toneladas(s.toneladas)} de ${s.cultivo.nombre.toLowerCase()} ${donde(s)}`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Cantidad</th><td>{toneladas(s.toneladas)}</td></tr>
          <tr><th scope="row">Grano</th><td>{s.cultivo.nombre}</td></tr>
          <tr><th scope="row">Dónde está</th><td>{s.lote ? `${s.lote.campo} · ${s.lote.nombre}` : "En la casa"}</td></tr>
          {s.variedad && <tr><th scope="row">Variedad</th><td>{s.variedad}</td></tr>}
          {s.humedad && <tr><th scope="row">Humedad</th><td>{formatearSinCeros(s.humedad)}%</td></tr>}
          {s.lote_origen && <tr><th scope="row">Salió del</th><td>{nombreDeLote(s.lote_origen)}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(s)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(s.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
        </tbody>
      </table>
      {!anulacion && (
        <div className="botones" style={{ marginTop: "0.75rem", flexWrap: "wrap" }}>
          <Link className="boton boton--chico" to={`/silobolsas/${s.id}`} state={origen()}>Ver la silobolsa</Link>
          {s.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular esta silobolsa</button>}
        </div>
      )}
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular ${nombre}?`} id={s.id} anulacion={mutacion} alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}

const cuantoSeUso = (u: Uso) => `${formatearSinCeros(u.cantidad)} ${unidadDe(u.cantidad, u.producto.unidad)} de ${nombreConModelo(u.producto)}`;

function ItemUso({ uso: u, alAnular, anulacion }: { uso: Uso; alAnular: () => void; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  const mutacion = useAnularUso();
  const origen = useOrigen();
  const que = cuantoSeUso(u);
  return (
    <Ampliable anulada={!!anulacion} icono="producto" titulo={`Uso · ${que}`} etiqueta={`Uso de ${que}`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Producto</th><td>{nombreConModelo(u.producto)}</td></tr>
          <tr><th scope="row">Cantidad</th><td>{formatearSinCeros(u.cantidad)} {unidadDe(u.cantidad, u.producto.unidad)}</td></tr>
          {u.silobolsa && <tr><th scope="row">Para armar</th><td>{conRotulo(u.silobolsa.nombre)}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(u)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(u.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
        </tbody>
      </table>
      <div className="botones" style={{ marginTop: "0.75rem", flexWrap: "wrap" }}>
        <Link className="boton boton--chico" to="/productos" state={origen()}>Ver el stock</Link>
        {u.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular este uso</button>}
      </div>
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular el uso de ${que}?`} id={u.id} anulacion={mutacion} detalle="El stock vuelve a lo de antes."
          alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}

function ItemCompra({ compra: c, alAnular, anulacion }: { compra: Compra; alAnular: () => void; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  const mutacion = useAnularCompra();
  const origen = useOrigen();
  const yo = useYo();
  // El backend no manda importes a quien no ve costos (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const total = verCostos ? costoDeCompra(c) : null;
  const resumen = resumenDe(c);
  return (
    <Ampliable anulada={!!anulacion} icono="compra" titulo={`Compra · ${resumen}`} resumen={c.proveedor ?? undefined} etiqueta={`Compra, ${resumen}`}>
      <table className="tabla-datos">
        <tbody>
          {c.items.map((i, n) => (
            <tr key={`${i.producto.id ?? "nuevo"}-${n}`}>
              <th scope="row">{nombreConModelo(i.producto)}</th>
              <td>
                {formatearSinCeros(i.cantidad)} {ETIQUETA_UNIDAD[i.producto.unidad]}
                {verCostos && c.moneda && i.precio_unitario && ` · ${formatearImporte(i.precio_unitario, c.moneda)} por ${POR_UNIDAD[i.producto.unidad]}`}
              </td>
            </tr>
          ))}
          {c.proveedor && <tr><th scope="row">Proveedor</th><td>{c.proveedor}</td></tr>}
          {verCostos && llevaIva(c.iva) ? <FilasIva iva={c.iva} /> : total && <tr><th scope="row">Total</th><td>{total}</td></tr>}
          {verCostos && c.original && (
            <tr>
              <th scope="row">Factura</th>
              <td>{formatearImporte(c.original.monto_ars, "ARS")} con impuestos · cambio {formatearImporte(c.original.tipo_cambio, "ARS")}</td>
            </tr>
          )}
          <tr><th scope="row">Cargó</th><td>{quien(c)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(c.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
        </tbody>
      </table>
      <div className="botones" style={{ marginTop: "0.75rem" }}>
        <Link className="boton boton--chico" to="/compras" state={origen()}>Ver las compras</Link>
        {c.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular esta compra</button>}
      </div>
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular la compra del ${fechaCorta(c.fecha)}?`} id={c.id} anulacion={mutacion}
          detalle="El stock vuelve a lo de antes y el precio de referencia, al anterior. Los productos que se agregaron con la compra quedan."
          alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
    </Ampliable>
  );
}
