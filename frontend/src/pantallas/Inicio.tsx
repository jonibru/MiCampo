import { useState, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useCampos } from "../api/campos";
import { falloSinDatos } from "../api/consultas";
import { useGastoEstablecimiento } from "../api/gastos";
import { useLabores } from "../api/labores";
import { useLluviaPorZona } from "../api/lluvias";
import { useOrdenes } from "../api/ordenes";
import { useProductos } from "../api/productos";
import type { CategoriaProducto, GastoEstablecimiento } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { ActivarWhatsApp } from "../ui/ActivarWhatsApp";
import { Dialogo, Encabezado } from "../ui/comunes";
import { AvisoReintentar, Dato, esSinConexion, type Consulta } from "../ui/Dato";
import { Fila } from "../ui/Fila";
import { sinCostoTodavia } from "../ui/gasto";
import { Icono, type NombreIcono } from "../ui/iconos";
import { lotesDe, porCultivo, type GrupoDeLotes } from "../ui/lotes";
import { primeraMayuscula } from "../ui/ordenes";
import { useCompu } from "../ui/pantalla";
import { useOrigen } from "../ui/volver";
import { fechaCorta, fechaRelativa } from "../util/fechas";
import { acumulado, desdeDe } from "../util/lluviaPorZona";
import { enTotal, formatearMm, formatearSinCeros, sumarTextos } from "../util/numeros";
import { NombreEstablecimiento } from "./inicio/NombreEstablecimiento";
import { OrdenesPendientes } from "./inicio/OrdenesPendientes";
import { ETIQUETA_UNIDAD, nombreConModelo } from "./labores/Insumos";
import { iconoDeLabor } from "./Historial";
import { useHoy } from "./Lluvias";
import { conStockNegativo, sinPrecio as esSinPrecio } from "./Stock";

// Inicio (RF-43, "el campo primero", pedido del 27/12/2026): las hectáreas con sus cultivos, la lluvia y el gasto, las
// órdenes, el stock en negativo, los últimos trabajos y, al final, lo que falta completar. En la compu es la misma pantalla
// en tres columnas. Lo demás (gasoil, silobolsas y las cuentas para decidir) está en Más.

const DIAS = 30;

/** Todo lo que muestra Inicio. Los costos se piden solo si la persona los puede ver (RB-18). */
function useTablero() {
  const yo = useYo();
  const [hoyAr] = useHoy();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const campos = useCampos();
  const lluvias = useLluviaPorZona(hoyAr);
  const productos = useProductos();
  const labores = useLabores();
  const ordenes = useOrdenes();
  const gasto = useGastoEstablecimiento(null, verCostos);
  const todas: Consulta[] = [campos, lluvias.consulta, productos, labores, ordenes, ...(verCostos ? [gasto] : [])];
  return { hoyAr, verCostos, campos, lluvias, productos, labores, gasto, todas };
}
type Tablero = ReturnType<typeof useTablero>;

export function Inicio() {
  const t = useTablero();
  const compu = useCompu();
  const fecha = primeraMayuscula(fechaCorta(t.hoyAr));
  // En el celular, con varias zonas la lluvia va a lo ancho: los gastos quedan arriba (pedido del 1/1/2027). Si no, van lado a lado.
  const gastosPrimero = !compu && (t.lluvias.datos?.zonas.length ?? 0) > 1;
  const lluvias = <Lluvias key="lluvias" t={t} />;
  const gastos = t.verCostos && <Gastos key="gastos" t={t} />;

  return (
    <>
      {/* En el celular, la franja de las demás pantallas con la fecha al lado; en la compu hay lugar para el paisaje. */}
      {compu ? <Encabezado paisaje donde={fecha} titulo={<NombreEstablecimiento />} />
        : <Encabezado donde="" titulo={<NombreEstablecimiento />} detalle={fecha} />}
      <ActivarWhatsApp />
      {/* Sin conexión, un solo aviso arriba en vez de un error por dato (decisión del 17/12). */}
      {t.todas.some(esSinConexion) && (
        <AvisoReintentar alReintentar={() => t.todas.forEach((c) => void c.refetch())}>No hay conexión. Revisá la señal y probá de nuevo.</AvisoReintentar>
      )}
      <div className={`inicio__tablero${t.verCostos ? "" : " inicio__tablero--sin-gastos"}${gastosPrimero ? " inicio__tablero--zonas" : ""}`}>
        <Superficie t={t} />
        {gastosPrimero ? [gastos, lluvias] : [lluvias, gastos]}
        <div className="inicio__pendientes">
          <OrdenesPendientes />
          <StockEnNegativo t={t} />
        </div>
        <UltimosTrabajos t={t} />
        <ParaRevisar t={t} />
      </div>
    </>
  );
}

/** Una tarjeta que se toca entera: la de la lluvia y la del gasto. */
function Tarjeta({ a, clase, icono, titulo, consulta, children }: {
  a: string; clase: string; icono: NombreIcono; titulo: string; consulta: Consulta; children: ReactNode;
}) {
  const origen = useOrigen();
  const rotulo = <><Icono nombre={icono} tamano={20} />{titulo}</>;
  // Con un error no es un enlace: adentro va el botón para reintentar.
  if (falloSinDatos(consulta) && !esSinConexion(consulta)) {
    return <div className={`dato dato--error ${clase}`}><span className="dato__rotulo">{rotulo}</span><AvisoReintentar consulta={consulta} /></div>;
  }
  return (
    <Link className={`dato ${clase}`} to={a} state={origen()}>
      <span className="dato__rotulo">{rotulo}<span className="flecha"><Icono nombre="seguir" /></span></span>
      <Dato consulta={consulta} alto={2}>{children}</Dato>
    </Link>
  );
}

/** Con más renglones que estos, quedan los dos cultivos de más ha, el resto junto y lo que está en preparación. */
const MAXIMO_CULTIVOS = 4;
const lotesEn = (n: number) => `${n} ${n === 1 ? "lote" : "lotes"}`;

/** Cuántas ha limpias hay, cuántas con cultivo y de qué. Cada renglón lleva a sus lotes. */
function Superficie({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const yo = useYo();
  const campos = t.campos.data?.campos ?? [];
  const lotes = lotesDe(campos);
  const grupos = porCultivo(lotes);
  const total = sumarTextos(grupos.map((g) => g.ha));
  const sembrados = grupos.filter((g) => g.surco !== "preparacion");
  const conCultivo = sumarTextos(sembrados.map((g) => g.ha));
  const juntos = grupos.length > MAXIMO_CULTIVOS ? sembrados.slice(2) : [];
  const aLaVista = grupos.filter((g) => !juntos.includes(g));
  const renglon = (g: GrupoDeLotes) => (
    <Fila key={g.nombre} surco={g.surco} titulo={g.nombre} detalle={lotesEn(g.lotes.length)} dato={`${formatearSinCeros(g.ha)} ha`}
      a={g.surco === "preparacion" ? "/lotes?ver=preparacion" : g.cultivo ? `/lotes?cultivo=${encodeURIComponent(g.cultivo)}` : "/lotes?ver=con-cultivo"} />
  );
  return (
    <section className="hoja inicio__superficie" aria-label="Estado productivo">
      <Dato consulta={t.campos}>
        {lotes.length === 0 ? (yo.data?.rol === "dueno"
          ? <Link className="inicio__ver" to="/campos" state={origen()}>Empezá por tu primer campo<Icono nombre="seguir" tamano={20} /></Link>
          : <p className="vacio">Pedile al dueño que agregue los lotes.</p>) : (
          <>
            <div className="estado__cabeza">
              <p className="numero-grande">{formatearSinCeros(total)} ha limpias</p>
              <Link className="hoja__ver" to="/lotes" state={origen()}>
                {lotesEn(lotes.length)} · {campos.length} {campos.length === 1 ? "campo" : "campos"}<span className="flecha"><Icono nombre="seguir" /></span>
              </Link>
            </div>
            <p className="estado__resumen"><strong>{formatearSinCeros(conCultivo)} ha con cultivo</strong> · {Math.round((Number(conCultivo) / Number(total)) * 100) || 0}% del total</p>
            <div className="reparto" aria-hidden="true">
              {grupos.map((g) => <span key={g.nombre} className={`surco--${g.surco}`} style={{ "--parte": Number(g.ha) } as CSSProperties} />)}
            </div>
            <ul className="estado__cultivos" aria-label="Hectáreas por cultivo">
              {aLaVista.filter((g) => g.surco !== "preparacion").map(renglon)}
              {juntos.length > 0 && (
                <Fila a="/lotes?ver=con-cultivo" titulo={`Ver ${juntos.length} cultivos más`} detalle={lotesEn(juntos.reduce((n, g) => n + g.lotes.length, 0))}
                  dato={`${formatearSinCeros(sumarTextos(juntos.map((g) => g.ha)))} ha`} />
              )}
              {aLaVista.filter((g) => g.surco === "preparacion").map(renglon)}
            </ul>
          </>
        )}
      </Dato>
    </section>
  );
}

/** A la vista van las últimas cuatro fechas con lluvia cargada. */
const MAXIMO_FECHAS = 4;
const MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const diaMes = (fecha: string) => `${Number(fecha.slice(8))}/${Number(fecha.slice(5, 7))}`;

/** Con más zonas que estas, el resto se cuenta y se ve en Lluvias. */
const MAXIMO_ZONAS = 3;

/** Lo que llovió en los últimos 30 días: con varias zonas, lo de cada una; si no, el total y sus últimas fechas. */
function Lluvias({ t }: { t: Tablero }) {
  const compu = useCompu();
  const { consulta, datos, hayZonas, ultima } = t.lluvias;
  const tarjeta = { a: "/lluvias?periodo=30", icono: "lluvia", consulta } as const;
  const desde = desdeDe("30", t.hoyAr);

  if (datos && datos.zonas.length > 1) {
    const resto = datos.zonas.length - MAXIMO_ZONAS;
    return (
      <Tarjeta {...tarjeta} clase="dato--lluvia inicio__lluvias" titulo={`Lluvias · Últimos ${DIAS} días`}>
        <ul className="inicio__zonas" aria-label="Lluvia de cada zona">
          {datos.zonas.slice(0, MAXIMO_ZONAS).map((z) => {
            const a = acumulado(z, datos.fechas, desde);
            const u = ultima(z);
            const cuando = typeof u === "string" ? u : `Última lluvia · ${fechaCorta(u.fecha, t.hoyAr)}`;
            return (
              <li key={z.id}>
                <span className="inicio__zona"><b>{z.nombre}</b>{(a.mm !== null || cuando !== "Sin datos") && <span className="dato__nota">{cuando}</span>}</span>
                <span className="inicio__zona-mm"><b className="numero">{a.mm === null ? "Sin datos" : `${formatearMm(a.mm)} mm`}</b>
                  {a.mm !== null && a.faltan.length > 0 && <span className="dato__nota">Parcial</span>}</span>
              </li>
            );
          })}
        </ul>
        {resto > 0 && <span className="dato__nota">{resto === 1 ? "Y 1 zona más" : `Y ${resto} zonas más`}</span>}
      </Tarjeta>
    );
  }

  const [zona] = datos?.zonas ?? [];
  const dias = [...(zona?.dias ?? [])].filter(([fecha]) => fecha >= desde).map(([fecha, mm]) => ({ fecha, mm })).sort((a, b) => a.fecha.localeCompare(b.fecha));
  const ultimos = dias.slice(-MAXIMO_FECHAS);
  const mayor = Math.max(...ultimos.map((d) => Number(d.mm)), 0);
  // En el celular no hay ancho para repetir el mes en cada columna: si es uno solo, se dice una vez.
  const unMes = !compu && new Set(ultimos.map((d) => d.fecha.slice(0, 7))).size === 1;
  return (
    <Tarjeta {...tarjeta} clase="dato--lluvia inicio__lluvias" titulo="Lluvias">
      {dias.length === 0 ? <span className="dato__nota">Sin cargas en {DIAS} días</span> : (
        <>
          <span className="dato__valor numero">{formatearMm(sumarTextos(dias.map((d) => d.mm)))} mm</span>
          <span className="dato__nota">Últimos {DIAS} días{hayZonas && ` en ${zona.nombre}`}</span>
          <ul className="barras" aria-label="Milímetros por fecha">
            {ultimos.map((d) => (
              <li key={d.fecha}>
                <span className="barras__valor">{formatearMm(d.mm)}<span className="solo-lector"> mm</span></span>
                <span className="barras__caja" aria-hidden="true">
                  <span className="barras__barra" style={{ "--parte": `${mayor > 0 ? (Number(d.mm) / mayor) * 100 : 0}%` } as CSSProperties} />
                </span>
                <span className="barras__nombre">{unMes ? Number(d.fecha.slice(8)) : diaMes(d.fecha)}</span>
              </li>
            ))}
          </ul>
          {unMes && <span className="dato__nota inicio__centrado">Días de {MESES[Number(ultimos[0].fecha.slice(5, 7)) - 1]}</span>}
          {dias.length > MAXIMO_FECHAS && <span className="dato__nota inicio__centrado">Últimos {MAXIMO_FECHAS} registros</span>}
        </>
      )}
    </Tarjeta>
  );
}

/**
 * En qué se fue el gasto (servicios, insumos y otros), con el % de cada parte. Solo si las partes suman lo mismo que el total: si el backend le suma
 * algo que acá no se separa, se muestra el total solo antes que un reparto equivocado.
 */
function repartoDelGasto(g: GastoEstablecimiento) {
  const ciclos = [...g.campanas, ...g.en_preparacion];
  const partes = [
    { nombre: "Servicios", color: "servicios", usd: sumarTextos(ciclos.map((c) => c.servicios_usd)) },
    { nombre: "Insumos", color: "insumos", usd: sumarTextos(ciclos.map((c) => c.insumos_usd)) },
    // Lo que no es ni una labor ni lo que se aplicó: desmonte, embolsado, silobolsas, repuestos y otros (27/12/2026).
    { nombre: "Otros", color: "otros", usd: sumarTextos([g.desmontes_usd, g.usos_usd, ...ciclos.map((c) => c.embolsado_usd)]) },
  ].filter((p) => Number(p.usd) > 0);
  if (Number(sumarTextos(partes.map((p) => p.usd))) !== Number(g.total_usd)) return [];
  // El último se lleva el redondeo, para que sumen 100.
  let resto = 100;
  return partes.map((p, n) => {
    const pct = n === partes.length - 1 ? resto : Math.round((Number(p.usd) / Number(g.total_usd)) * 100);
    resto -= pct;
    return { ...p, pct };
  });
}

/** Lo gastado en la campaña. El total va sin centavos, como todos (29/12/2026). */
function Gastos({ t }: { t: Tablero }) {
  const compu = useCompu();
  const g = t.gasto.data;
  // Le puede faltar el costo a una labor o el precio a algo que se usó (RF-19).
  const faltan = g ? g.incompletas + g.usos_sin_precio : 0;
  const sinCosto = !!g && sinCostoTodavia(g.total_usd, faltan);
  const nada = !!g && !sinCosto && Number(g.total_usd) === 0;
  const reparto = g && !sinCosto && !nada ? repartoDelGasto(g) : [];
  return (
    <Tarjeta a="/gastos" clase="inicio__gastos" icono="analisis" titulo="Gastos" consulta={t.gasto}>
      {g && (
        <>
          <span className="dato__valor numero">
            {sinCosto ? "Sin costo todavía" : nada ? "Sin gastos cargados" : enTotal(g.total_usd)}
          </span>
          <span className="dato__nota">Campaña {g.nombre}</span>
          {/* RN-10: si falta algún costo, el total es de lo que se sabe. */}
          {!sinCosto && faltan > 0 && <span className="dato__nota">Parcial: faltan costos</span>}
          {reparto.length === 1 && <span className="dato__nota">Todo en {reparto[0].nombre.toLowerCase()}</span>}
          {reparto.length > 1 && (
            <>
              <span className="reparto" aria-hidden="true">
                {reparto.map((p) => <span key={p.nombre} className={`gasto-color--${p.color}`} style={{ "--parte": Number(p.usd) } as CSSProperties} />)}
              </span>
              <ul className="inicio__leyenda" aria-label="En qué se fue">
                {reparto.map((p) => (
                  <li key={p.nombre}>
                    <span className={`punto gasto-color--${p.color}`} aria-hidden="true" />
                    <span>{p.nombre}</span>
                    <b className="numero">{compu && `${enTotal(p.usd)} · `}{p.pct}%</b>
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </Tarjeta>
  );
}

/** Cómo se cuentan los productos de cada tipo: uno y varios. */
const DE_CADA_TIPO: Record<CategoriaProducto, [string, string]> = {
  semilla: ["semilla", "semillas"], herbicida: ["herbicida", "herbicidas"], insecticida: ["insecticida", "insecticidas"],
  fungicida: ["fungicida", "fungicidas"], coadyuvante: ["coadyuvante", "coadyuvantes"], fertilizante: ["fertilizante", "fertilizantes"],
  silobolsa: ["silobolsa", "silobolsas"], repuesto: ["repuesto", "repuestos"], otro: ["otro", "otros"],
};

/** Lo que quedó en negativo, contado por tipo: hay que cargar la compra o corregir una labor (RN-32). */
function StockEnNegativo({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const negativos = (t.productos.data?.productos ?? []).filter(conStockNegativo);
  const porTipo = (Object.keys(DE_CADA_TIPO) as CategoriaProducto[]).flatMap((c) => {
    const n = negativos.filter((p) => p.categoria === c).length;
    return n ? [`${n} ${DE_CADA_TIPO[c][n === 1 ? 0 : 1]}`] : [];
  });
  const [uno] = negativos;
  const detalle = negativos.length === 1 ? `${nombreConModelo(uno)}: ${formatearSinCeros(uno.stock)} ${ETIQUETA_UNIDAD[uno.unidad]}`
    : porTipo.length > 1 ? `${porTipo.slice(0, -1).join(", ")} y ${porTipo.at(-1)}` : porTipo[0];
  const titulo = !t.productos.data ? "Stock de insumos"
    : negativos.length === 0 ? "Nada en negativo" : `${negativos.length} ${negativos.length === 1 ? "insumo" : "insumos"} en negativo`;
  return (
    <section className="hoja inicio__stock" aria-label="Stock de insumos">
      <div className="hoja__cabeza">
        <h2 className={`hoja__titulo${negativos.length > 0 ? " stock__alerta" : ""}`}>{titulo}</h2>
        <Link className="hoja__ver" to={negativos.length > 0 ? "/productos?ver=negativos" : "/productos"} state={origen()}>
          {negativos.length > 0 ? "Revisar" : "Ver stock"}<span className="flecha"><Icono nombre="seguir" /></span>
        </Link>
      </div>
      <Dato consulta={t.productos} alto={1}>
        {negativos.length > 0 && <p className="suave inicio__detalle">{detalle}</p>}
      </Dato>
    </section>
  );
}

/** Las tres últimas labores: cuándo, en qué lote y cuántas ha. */
function UltimosTrabajos({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const labores = [...(t.labores.data?.labores ?? [])].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en)).slice(0, 3);
  return (
    <section className="hoja inicio__trabajos" aria-label="Últimos trabajos">
      <div className="hoja__cabeza">
        <h2 className="hoja__titulo">Últimos trabajos</h2>
        <Link className="hoja__ver" to="/historial" state={origen()}>Historial<span className="flecha"><Icono nombre="seguir" /></span></Link>
      </div>
      <Dato consulta={t.labores}>
        {labores.length === 0 ? <p className="vacio">No hay labores cargadas en los últimos {DIAS} días.</p> : (
          <ul className="filas trabajos">
            {labores.map((l) => (
              <Fila key={l.id} a={`/labores/${encodeURIComponent(l.id)}`} icono={iconoDeLabor(l.tipo.codigo)} titulo={l.tipo.nombre}
                detalle={`${primeraMayuscula(fechaRelativa(l.fecha, t.hoyAr))} · ${l.lote.nombre} · ${formatearSinCeros(l.ha)} ha`} />
            ))}
          </ul>
        )}
      </Dato>
    </section>
  );
}

/** Lo que falta completar: sin esos precios los gastos dan de menos. El stock en negativo tiene su lugar propio. */
function ParaRevisar({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const [abierto, setAbierto] = useState(false);
  const sinPrecio = t.productos.data?.productos.filter(esSinPrecio).length ?? 0;
  const incompletos = t.verCostos ? t.labores.data?.labores.filter((l) => l.costos?.costo_incompleto).length ?? 0 : 0;
  const cosas = [
    sinPrecio && { texto: `${sinPrecio} ${sinPrecio === 1 ? "producto" : "productos"} sin precio`, a: "/productos?ver=sin-precio" },
    incompletos && { texto: `${incompletos} ${incompletos === 1 ? "labor" : "labores"} con costo incompleto`, a: "/historial?ver=costo-incompleto" },
  ].filter((c): c is { texto: string; a: string } => !!c);
  if (cosas.length === 0) return null;
  // El título y cuántas cosas hay (pedido del 23/12/2026): el detalle se abre en una pestaña flotante, como los avisos.
  return (
    <div>
      <button type="button" className="inicio__revisar-caja" onClick={() => setAbierto(true)} aria-haspopup="dialog">
        <strong>Para revisar ({sinPrecio + incompletos})</strong>
        <span className="flecha"><Icono nombre="seguir" /></span>
      </button>
      {abierto && (
        <Dialogo titulo="Para revisar" alCerrar={() => setAbierto(false)}>
          <ul className="inicio__revisar">
            {cosas.map((c) => <li key={c.texto}><Link to={c.a} state={origen()}><span>{c.texto}</span><Icono nombre="seguir" tamano={22} /></Link></li>)}
          </ul>
          <button type="button" className="boton boton--principal" onClick={() => setAbierto(false)}>Volver</button>
        </Dialogo>
      )}
    </div>
  );
}
