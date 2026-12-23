import { falloSinDatos } from "../api/consultas";
import { useId, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { useAnularCombustible } from "../api/combustible";
import { useAnularCompra } from "../api/compras";
import { useAnularDesmonte } from "../api/desmontes";
import { useHistorial } from "../api/historial";
import { useAnularSilobolsa } from "../api/silobolsas";
import type { AnulacionCarga, CargaHistorial, Combustible, Compra, Desmonte, FiltrosHistorial, Labor, Lluvia, Silobolsa } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada, DialogoAnularCarga, FilasAnulacion } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { FiltroActivo } from "../ui/filtro";
import { Icono, type NombreIcono } from "../ui/iconos";
import { conRotulo, toneladas, useDonde, useNombreDeLote } from "../ui/silobolsas";
import { useOrigen, type Origen } from "../ui/volver";
import { fechaCorta, fechaLarga, fechaRelativa, momento, sumarDias } from "../util/fechas";
import { formatearImporte, formatearMm, formatearSinCeros } from "../util/numeros";
import { POR_UNIDAD, costoDe as costoDeCompra, resumenDe } from "./Compras";
import { litros, precioDe } from "./Gasoil";
import { BarraFiltros, textoPeriodo, useFiltrosHistorial } from "./historial/Filtros";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";
import { CalendarioDeLluvias, DialogoAnular, tituloLluvia, useHoy } from "./Lluvias";

// Historial (RF-38, RF-43, HU-19): las cargas agrupadas por día, de la más nueva a la más vieja, con filtros; cada una
// se amplía al tocarla. Sin filtros muestra los últimos 30 días. Abajo, el calendario de lluvias para desplegar.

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
function iconoDeLabor(codigo: string): NombreIcono {
  if (codigo === "siembra") return "siembra";
  if (codigo.startsWith("pulverizacion") || codigo === "fertilizacion") return "pulverizacion";
  return "labor";
}

const DIAS = 30;
/** Cuántas cargas se ven sin desplegar (pedido del 17/12/2026); el resto, con la flecha. Con filtros se ven todas. */
const A_LA_VISTA = 3;

export function Historial() {
  const [hoyAr] = useHoy();
  const { filtros, aplicar, dueno } = useFiltrosHistorial();
  const filtrado = Object.keys(filtros).length > 0;
  // Las fechas van siempre: el período no cambia entre una página y otra aunque pase la medianoche.
  const consulta = useHistorial({ ...filtros, desde: filtros.desde ?? sumarDias(hoyAr, -DIAS), hasta: filtros.hasta ?? hoyAr });
  const [calendario, setCalendario] = useState(false);
  // Lo último que se anuló desde acá: la fila desaparece de la lista y sin este aviso no se sabe si se anuló.
  const [anulada, setAnulada] = useState<string | null>(null);
  const idCalendario = useId();
  const [todas, setTodas] = useState(false);
  // Es una sección de la barra: solo muestra "Volver" si se llegó desde otra pantalla (una alerta de Inicio).
  const volver = (useLocation().state as { de?: Origen } | null)?.de;

  const cambiarFiltros = (f: FiltrosHistorial) => { setAnulada(null); aplicar(f); };
  const paginas = consulta.data?.pages ?? [];
  const cargas = paginas.flatMap((p) => p.cargas);
  const total = paginas.at(-1)?.total ?? 0;
  const entero = filtrado || todas;
  const aLaVista = entero ? cargas : cargas.slice(0, A_LA_VISTA);
  const resto = Math.max(total - A_LA_VISTA, 0);
  const dias = new Map<string, CargaHistorial[]>();
  for (const c of aLaVista) dias.set(c.fecha, [...(dias.get(c.fecha) ?? []), c]);

  return (
    <>
      <Encabezado titulo="Historial" volver={volver}
        detalle={filtros.desde ? `Lo cargado: ${textoPeriodo(filtros, hoyAr).toLowerCase()}` : `Lo cargado en los últimos ${DIAS} días`} />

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
            <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay cargas en los últimos {DIAS} días.</p>
            <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>Lo que se carga por WhatsApp o con "Cargar datos" aparece acá.</p>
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
          {entero && consulta.hasNextPage && (
            <>
              {consulta.isFetchNextPageError && <Aviso tipo="error">No se pudieron traer las que siguen. Probá de nuevo.</Aviso>}
              <button type="button" className="boton boton--ancho" style={{ marginTop: "0.75rem" }} disabled={consulta.isFetchingNextPage}
                onClick={() => void consulta.fetchNextPage()}>
                {consulta.isFetchingNextPage ? "Trayendo…" : `Ver más (${total === cargas.length + 1 ? "queda 1" : `quedan ${total - cargas.length}`})`}
              </button>
            </>
          )}
          {!filtrado && resto > 0 && (
            <button type="button" className="historial__mas" aria-expanded={todas} onClick={() => setTodas(!todas)}>
              <span>{todas ? "Ver solo las últimas" : `Ver ${resto === 1 ? "la anterior" : `las ${resto} anteriores`}`}</span>
              <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
            </button>
          )}
        </section>
      )}

      </div>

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
      </div>
    </>
  );
}

/** Nada con esos filtros: se dice por qué, si se sabe, y cómo seguir. */
function SinResultados({ filtros, aplicar }: { filtros: FiltrosHistorial; aplicar: (f: FiltrosHistorial) => void }) {
  // El gasoil y las compras no son de un lote (decisión del 18/12/2026): con un lote elegido nunca hay.
  const delEstablecimiento = filtros.lote && (filtros.tipo === "gasoil" || filtros.tipo === "compra");
  const { lote: _lote, ...sinLote } = filtros;
  return (
    <section className="hoja historial__nada" role="status">
      <p>
        {delEstablecimiento ? `${filtros.tipo === "gasoil" ? "El gasoil es" : "Las compras son"} de todo el establecimiento, no de un lote.`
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
      alAnular={() => alAnular(`Listo: anulaste los ${litros(c.gasoil.litros)} de gasoil del ${fechaCorta(c.gasoil.fecha)}.`)} />;
    case "compra": return <ItemCompra compra={c.compra} anulacion={anulacion}
      alAnular={() => alAnular(`Listo: anulaste la compra del ${fechaCorta(c.compra.fecha)}. El stock vuelve a lo de antes.`)} />;
    case "silobolsa": return <ItemSilobolsa silobolsa={c.silobolsa} anulacion={anulacion} alAnular={() => alAnular(silobolsaAnulada(c.silobolsa))} />;
    case "desmonte": return <ItemDesmonte desmonte={c.desmonte} anulacion={anulacion}
      alAnular={() => alAnular(`Listo: anulaste el desmonte de ${ha(c.desmonte.ha)} en ${c.desmonte.lote.nombre}. Las ha vuelven a ser de monte.`)} />;
  }
}

export function diaTitulo(fecha: string, hoyAr: string): string {
  const relativa = fechaRelativa(fecha, hoyAr);
  const larga = fechaLarga(fecha, hoyAr);
  return relativa === "hoy" || relativa === "ayer" ? `${relativa[0].toUpperCase()}${relativa.slice(1)} · ${larga}` : larga;
}

const quien = (c: { creado_por: { nombre: string | null }; origen: string }) =>
  `${c.creado_por.nombre ?? "otra persona"} · ${c.origen === "bot" ? "por WhatsApp" : "en el panel"}`;

/** Una fila que se amplía al tocarla: el resumen siempre a la vista y el detalle abajo. */
function Ampliable({ icono, titulo, resumen, etiqueta, anulada = false, children }: {
  icono: NombreIcono; titulo: string; resumen?: ReactNode; etiqueta: string; anulada?: boolean; children: ReactNode;
}) {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  return (
    <li className="carga" data-abierto={abierto} data-anulada={anulada || undefined}>
      <button type="button" className="carga__boton" aria-expanded={abierto} aria-controls={id} aria-label={anulada ? `${etiqueta}, anulada` : etiqueta}
        onClick={() => setAbierto(!abierto)}>
        <span className="menu__circulo menu__circulo--claro" data-icono={icono}><Icono nombre={icono} tamano={22} /></span>
        <span className="carga__textos">
          <span className="lista__principal">{titulo}</span>
          {anulada && <span><span className="etiqueta etiqueta--alerta">Anulada</span></span>}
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
          {l.punto && <tr><th scope="row">Punto</th><td>{l.punto.nombre}</td></tr>}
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

function ItemGasoil({ gasoil: g, alAnular, anulacion }: { gasoil: Combustible; alAnular: () => void; anulacion?: AnulacionCarga }) {
  const [anulando, setAnulando] = useState(false);
  const mutacion = useAnularCombustible();
  const origen = useOrigen();
  const precio = precioDe(g);
  return (
    <Ampliable anulada={!!anulacion} icono="gasoil" titulo={`Gasoil · ${litros(g.litros)}`} etiqueta={`Gasoil, ${litros(g.litros)}`}>
      <table className="tabla-datos">
        <tbody>
          <tr><th scope="row">Litros</th><td>{litros(g.litros)}</td></tr>
          {g.moneda && g.precio_litro && <tr><th scope="row">Precio por litro</th><td>{formatearImporte(g.precio_litro, g.moneda)}</td></tr>}
          {g.moneda && g.importe_total && <tr><th scope="row">Total</th><td>{formatearImporte(g.importe_total, g.moneda)}</td></tr>}
          {g.total_usd && g.moneda === "ARS" && <tr><th scope="row">Total en dólares</th><td>US$ {formatearSinCeros(g.total_usd)}</td></tr>}
          <tr><th scope="row">Cargó</th><td>{quien(g)}</td></tr>
          <tr><th scope="row">Cuándo</th><td>{momento(g.creado_en)}</td></tr>
          <FilasAnulacion anulacion={anulacion} />
        </tbody>
      </table>
      {precio === null ? null : <p className="suave" style={{ marginBottom: 0 }}>El precio es solo informativo: no suma a los costos.</p>}
      <div className="botones" style={{ marginTop: "0.75rem" }}>
        <Link className="boton boton--chico" to="/gasoil" state={origen()}>Ver todo el gasoil</Link>
        {g.puede_anular && <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAnulando(true)}>Anular esta carga</button>}
      </div>
      {anulando && (
        <DialogoAnularCarga titulo={`¿Anular ${litros(g.litros)} del ${fechaCorta(g.fecha)}?`} id={g.id} anulacion={mutacion}
          alCerrar={() => setAnulando(false)} alAnular={alAnular} />
      )}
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
