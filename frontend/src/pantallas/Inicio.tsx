import { useState, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useCampos } from "../api/campos";
import { useCombustible } from "../api/combustible";
import { falloSinDatos } from "../api/consultas";
import { useGastoEstablecimiento } from "../api/gastos";
import { useLabores } from "../api/labores";
import { mmPorDia, useLluvias } from "../api/lluvias";
import { useOrdenes } from "../api/ordenes";
import { useProductos } from "../api/productos";
import { useSilobolsas } from "../api/silobolsas";
import { puedeVerCostos, puedeVerTodo, useYo } from "../sesion";
import { ActivarWhatsApp } from "../ui/ActivarWhatsApp";
import { Aviso, Dialogo, Encabezado } from "../ui/comunes";
import { AvisoReintentar, Dato, esSinConexion, type Consulta } from "../ui/Dato";
import { Dibujo } from "../ui/dibujos";
import { Fila } from "../ui/Fila";
import { sinCostoTodavia } from "../ui/gasto";
import { Icono } from "../ui/iconos";
import { aComparar, lotesDe, porCultivo, tieneCultivo } from "../ui/lotes";
import { primeraMayuscula } from "../ui/ordenes";
import { useCompu } from "../ui/pantalla";
import { toneladas, useNombreDeLote } from "../ui/silobolsas";
import { useOrigen } from "../ui/volver";
import { campanaDeFecha, fechaCorta, fechaRelativa, nombreCampana, sumarDias } from "../util/fechas";
import { formatearImporte, formatearMm, formatearSinCeros, multiplicarTextos, sumarTextos } from "../util/numeros";
import { litros, sinSigno } from "./gasoil/comunes";
import { NombreEstablecimiento } from "./inicio/NombreEstablecimiento";
import { OrdenesPendientes } from "./inicio/OrdenesPendientes";
import { useHoy } from "./Lluvias";
import { conStockNegativo, sinPrecio as esSinPrecio } from "./Productos";

// Inicio (RF-43, rediseño del 24/12/2026): el campo de un vistazo. El orden lo eligió el equipo: las órdenes (que se
// marcan desde acá), cómo está el campo, lo último que se hizo, lluvia y gasto, gasoil y silobolsas, lo que hay para revisar
// y lo que ayuda a decidir.

const DIAS = 30;

/** Todo lo que muestra Inicio. Los costos se piden solo si la persona los puede ver (RB-18). */
function useTablero() {
  const yo = useYo();
  const [hoyAr] = useHoy();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const verMargen = !!yo.data && puedeVerTodo(yo.data);
  const campos = useCampos();
  const lluvias = useLluvias(sumarDias(hoyAr, 1 - DIAS), hoyAr);
  const productos = useProductos();
  const labores = useLabores();
  const ordenes = useOrdenes();
  const silobolsas = useSilobolsas();
  const gasoil = useCombustible();
  const gasto = useGastoEstablecimiento(null, verCostos);
  const todas: Consulta[] = [campos, lluvias, productos, labores, ordenes, silobolsas, gasoil, ...(verCostos ? [gasto] : [])];
  return { hoyAr, verCostos, verMargen, campos, lluvias, productos, labores, ordenes, silobolsas, gasoil, gasto, todas };
}
type Tablero = ReturnType<typeof useTablero>;

export function Inicio() {
  const t = useTablero();
  const compu = useCompu();
  const fecha = `${primeraMayuscula(fechaCorta(t.hoyAr))} · Campaña ${nombreCampana(campanaDeFecha(t.hoyAr))}`;
  const revisar = <ParaRevisar t={t} />;
  const planificar = PLANIFICAR.filter((p) => !p.margen || t.verMargen);

  return (
    <>
      {compu ? <Encabezado donde={fecha} titulo={<NombreEstablecimiento />} detalle={resumenDelCampo(t)} /> : (
        <header className="pantalla__encabezado pantalla__encabezado--inicio">
          <Dibujo nombre="campo" />
          <div className="pantalla__textos">
            <h1><NombreEstablecimiento /></h1>
            <p className="pantalla__detalle">{fecha}</p>
          </div>
        </header>
      )}
      <ActivarWhatsApp />
      {/* Sin conexión, un solo aviso arriba en vez de un error por dato (decisión del 17/12). */}
      {t.todas.some(esSinConexion) && (
        <Aviso tipo="error">
          No hay conexión. Revisá la señal y probá de nuevo.{" "}
          <button type="button" className="boton boton--chico" onClick={() => t.todas.forEach((c) => void c.refetch())}>Reintentar</button>
        </Aviso>
      )}
      {compu ? (
        <>
          <div className="inicio__tablero">
            <div>
              <OrdenesPendientes />
              <EstadoProductivo t={t} />
              <UltimosTrabajos t={t} />
            </div>
            <div>
              <LluviaRegistrada t={t} />
              {t.verCostos && <GestionDeCampana t={t} />}
              <GasoilYSilobolsas t={t} />
              {revisar}
            </div>
          </div>
          <section className="inicio__planificacion ancho" aria-label="Planificación">
            <h2>Planificación</h2>
            <div className="tarjetas">
              {planificar.map((p) => <Tarjeta key={p.a} a={p.a} rotulo={p.rotulo} valor={p.titulo} nota={p.detalle} />)}
            </div>
          </section>
        </>
      ) : (
        <>
          <OrdenesPendientes />
          <EstadoProductivo t={t} />
          <UltimosTrabajos t={t} />
          <div className="tarjetas">
            <Tarjeta a="/lluvias" lluvia rotulo={<><Icono nombre="lluvia" tamano={20} />Lluvias</>} consulta={t.lluvias} valor={`${formatearMm(t.lluvias.data?.total_mm ?? "0")} mm`} nota={`Últimos ${DIAS} días`} />
            {t.verCostos && <Tarjeta a="/gastos" rotulo={<><Icono nombre="analisis" tamano={20} />Gastos</>} consulta={t.gasto} valor={gastoTotal(t, 0)} nota={`Campaña ${t.gasto.data?.nombre ?? ""}`} />}
          </div>
          <GasoilYSilobolsas t={t} />
          {revisar}
          <section className="hoja" aria-label="Planificación">
            <h2 className="hoja__titulo">Planificación</h2>
            <ul className="filas">{planificar.map((p) => <Fila key={p.a} a={p.a} titulo={p.titulo} detalle={p.detalle} />)}</ul>
          </section>
        </>
      )}
    </>
  );
}

/** Lo que ayuda a decidir. La calculadora es un margen: solo para quien ve todo (RB-18). */
const PLANIFICAR: { a: string; rotulo: string; titulo: string; detalle: string; margen?: true }[] = [
  { a: "/cuanto-me-deja", rotulo: "Hacer números", titulo: "Calculadora", detalle: "El margen de cada lote, según el rinde", margen: true },
  { a: "/cobertura", rotulo: "Planificar insumos", titulo: "¿Para cuántas ha alcanza?", detalle: "Semillas y productos que tenés" },
  { a: "/analisis", rotulo: "Mirar la campaña", titulo: "Comparar lotes", detalle: "Los del mismo cultivo, uno al lado del otro" },
];

/** Una tarjeta con un dato, que se toca entera. */
function Tarjeta({ a, rotulo, valor, nota, consulta, lluvia = false }: { a: string; rotulo: ReactNode; valor: string; nota: string; consulta?: Consulta; lluvia?: boolean }) {
  const origen = useOrigen();
  // Con un error no es un enlace: adentro va el botón para reintentar.
  if (consulta && falloSinDatos(consulta) && !esSinConexion(consulta)) {
    return <div className="dato dato--error"><span className="dato__rotulo">{rotulo}</span><AvisoReintentar consulta={consulta} /></div>;
  }
  const dato = <><span className="dato__valor numero">{valor}</span><span className="dato__nota">{nota}</span></>;
  return (
    <Link className={`dato${lluvia ? " dato--lluvia" : ""}`} to={a} state={origen()}>
      <span className="dato__rotulo">{rotulo}<span className="flecha"><Icono nombre="seguir" /></span></span>
      {consulta ? <Dato consulta={consulta} alto={2}>{dato}</Dato> : dato}
    </Link>
  );
}

function resumenDelCampo(t: Tablero): string | undefined {
  if (!t.campos.data) return undefined;
  const campos = t.campos.data.campos.length;
  const lotes = lotesDe(t.campos.data.campos);
  if (lotes.length === 0) return undefined;
  return `${lotes.length} ${lotes.length === 1 ? "lote" : "lotes"} en ${campos} ${campos === 1 ? "campo" : "campos"} · ${formatearSinCeros(sumarTextos(lotes.map((l) => l.ha_limpias)))} ha limpias`;
}

/** Cuántas ha hay de cada cultivo, uno debajo del otro. Cada uno lleva a sus lotes. */
function EstadoProductivo({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const lotes = lotesDe(t.campos.data?.campos ?? []);
  const grupos = porCultivo(lotes);
  const total = sumarTextos(grupos.map((g) => g.ha));
  const conCultivo = sumarTextos(grupos.filter((g) => g.surco !== "preparacion").map((g) => g.ha));
  return (
    <section className="hoja" aria-label="Estado productivo">
      <div className="hoja__cabeza">
        <h2 className="hoja__titulo">Estado productivo</h2>
        <Link className="hoja__ver" to="/lotes" state={origen()}>{lotes.length > 0 ? `${formatearSinCeros(total)} ha limpias` : "Ver lotes"}<span className="flecha"><Icono nombre="seguir" /></span></Link>
      </div>
      <Dato consulta={t.campos}>
        {lotes.length === 0 ? <p className="vacio">Todavía no hay lotes cargados.</p> : (
          <>
            <p className="estado__resumen"><span className="numero-grande">{formatearSinCeros(conCultivo)} ha con cultivo</span><strong>{Math.round((Number(conCultivo) / Number(total)) * 100) || 0}% del total</strong></p>
            <div className="reparto" aria-hidden="true">
              {grupos.map((g) => <span key={g.nombre} className={`surco--${g.surco}`} style={{ "--parte": Number(g.ha) } as CSSProperties} />)}
            </div>
            <ul className="estado__cultivos" aria-label="Hectáreas por cultivo">
              {grupos.map((g) => (
                <Fila key={g.nombre} surco={g.surco} titulo={g.nombre} dato={`${formatearSinCeros(g.ha)} ha`}
                  detalle={g.lotes.length === 1 ? g.lotes[0].nombre : `${g.lotes.length} lotes`}
                  a={g.surco === "preparacion" ? "/lotes?ver=preparacion" : g.cultivo ? `/lotes?cultivo=${encodeURIComponent(g.cultivo)}` : "/lotes?ver=con-cultivo"} />
              ))}
            </ul>
          </>
        )}
      </Dato>
    </section>
  );
}

/** Lo gastado en la campaña, o que todavía no se sabe (RN-10). */
function gastoTotal(t: Tablero, decimales: number): string {
  const g = t.gasto.data;
  if (!g) return "";
  if (sinCostoTodavia(g.total_usd, g.incompletas)) return "Sin costo todavía";
  return formatearImporte(multiplicarTextos([g.total_usd], decimales) ?? g.total_usd, "USD");
}

/** En la compu: lo gastado en total y por ha de cada cultivo. */
function GestionDeCampana({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const g = t.gasto.data;
  const lotes = lotesDe(t.campos.data?.campos ?? []).filter(tieneCultivo);
  const deQue = !g ? [] : [
    [sumarTextos(g.campanas.map((c) => c.total_usd)), "con cultivo"], [sumarTextos(g.en_preparacion.map((c) => c.total_usd)), "en preparación"], [g.desmontes_usd, "de desmonte"],
  ].filter(([usd]) => Number(usd) > 0);
  return (
    <section className="hoja" aria-label="Gestión de campaña">
      <div className="hoja__cabeza">
        <h2 className="hoja__titulo">Gestión de campaña</h2>
        <Link className="hoja__ver" to="/gastos" state={origen()}>Ver los gastos<span className="flecha"><Icono nombre="seguir" /></span></Link>
      </div>
      <Dato consulta={t.gasto}>
        <p className="numero-grande">{gastoTotal(t, 2)}</p>
        {/* Si todo es de lo mismo, el total ya lo dijo. */}
        {deQue.length > 0 && <p className="suave" style={{ margin: "0.25rem 0 0.5rem" }}>{deQue.length === 1 ? `Todo ${deQue[0][1]}` : deQue.map(([usd, que]) => `${formatearImporte(usd, "USD")} ${que}`).join(" · ")}</p>}
        <ul className="filas">
          {(g?.campanas ?? []).map((c) => {
            const suyos = lotes.filter((l) => l.ciclo.cultivo?.id === c.cultivo.id).length;
            const porHa = sinCostoTodavia(c.total_usd, c.incompletas) ? "Sin costo todavía" : c.total_ha_usd ? `${formatearImporte(c.total_ha_usd, "USD")}/ha` : formatearImporte(c.total_usd, "USD");
            return (
              <Fila key={c.cultivo.id} titulo={c.cultivo.nombre} dato={porHa} detalle={suyos > 1 ? `Comparar los ${suyos} lotes` : `${formatearSinCeros(c.ha_limpias)} ha`}
                a={suyos > 1 ? aComparar(c) : `/gastos/campana/${encodeURIComponent(c.cultivo.id)}/${c.campana}`} />
            );
          })}
        </ul>
      </Dato>
    </section>
  );
}

/** El gasoil a favor y el grano embolsado. Lo que no hay no ocupa lugar. */
function GasoilYSilobolsas({ t }: { t: Tablero }) {
  const saldo = t.gasoil.data?.saldo;
  const bolsas = t.silobolsas.data;
  const cuantas = bolsas?.silobolsas.length ?? 0;
  const hayGasoil = !!saldo && Number(saldo.a_favor) !== 0;
  if (!hayGasoil && cuantas === 0) return null;
  const deMas = hayGasoil && Number(saldo.a_favor) < 0;
  return (
    <section className="hoja" aria-label="Gasoil y silobolsas">
      <ul className="filas">
        {hayGasoil && (
          <Fila a="/gasoil" dibujo="camion" titulo={deMas ? "Gasoil de más" : "Gasoil a favor"} dato={litros(sinSigno(saldo.a_favor))}
            detalle={deMas ? "Trajeron más de lo comprado" : "Falta que lo traigan"} />
        )}
        {cuantas > 0 && (
          <Fila a="/silobolsas" dibujo="silobolsas" titulo={cuantas === 1 ? "1 silobolsa" : `${cuantas} silobolsas`}
            detalle={bolsas!.totales.map((x) => `${x.cultivo.nombre} ${toneladas(x.toneladas)}`).join(" · ")} />
        )}
      </ul>
    </section>
  );
}

/** Las últimas labores. Una hecha desde una orden dice cuál. */
function UltimosTrabajos({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const nombre = useNombreDeLote();
  const orden = new Map((t.ordenes.data?.ordenes ?? []).flatMap((o) => (o.labor ? [[o.labor.id, o.nombre] as const] : [])));
  const labores = [...(t.labores.data?.labores ?? [])].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en)).slice(0, 3);
  return (
    <section className="hoja" aria-label="Últimos trabajos">
      <div className="hoja__cabeza">
        <h2 className="hoja__titulo">Últimos trabajos</h2>
        <Link className="hoja__ver" to="/historial" state={origen()}>Ver todos<span className="flecha"><Icono nombre="seguir" /></span></Link>
      </div>
      <Dato consulta={t.labores}>
        {labores.length === 0 ? <p className="vacio">No hay labores cargadas en los últimos {DIAS} días.</p> : (
          <ul className="filas">
            {labores.map((l) => (
              <Fila key={l.id} a={`/labores/${encodeURIComponent(l.id)}`} titulo={nombre(l.lote)} dato={`${formatearSinCeros(l.ha)} ha`}
                detalle={[primeraMayuscula(fechaRelativa(l.fecha, t.hoyAr)), l.tipo.nombre, orden.get(l.id)].filter(Boolean).join(" · ")} />
            ))}
          </ul>
        )}
      </Dato>
    </section>
  );
}

/** En la compu: lo que llovió en los últimos 30 días y cuándo fue la última. */
function LluviaRegistrada({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const ultima = mmPorDia(t.lluvias.data).filter((d) => Number(d.mm) > 0).sort((a, b) => b.fecha.localeCompare(a.fecha))[0];
  return (
    <section className="hoja" aria-label="Lluvia registrada">
      <h2 className="hoja__titulo">Lluvia registrada</h2>
      <Dato consulta={t.lluvias}>
        <p className="estado__resumen"><span className="numero-grande">{formatearMm(t.lluvias.data?.total_mm ?? "0")} mm</span><strong>Últimos {DIAS} días</strong></p>
        <p style={{ marginTop: 0 }}>{ultima ? `La última, de ${formatearMm(ultima.mm)} mm: ${fechaRelativa(ultima.fecha, t.hoyAr)}.` : "No hay lluvias cargadas en esos días."}</p>
      </Dato>
      <Link className="boton boton--ancho" to="/lluvias" state={origen()}>Ver por fecha y zona<Icono nombre="seguir" tamano={18} /></Link>
    </section>
  );
}

function ParaRevisar({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const [abierto, setAbierto] = useState(false);
  const negativos = t.productos.data?.productos.filter(conStockNegativo).length ?? 0;
  const sinPrecio = t.productos.data?.productos.filter(esSinPrecio).length ?? 0;
  const incompletos = t.verCostos ? t.labores.data?.labores.filter((l) => l.costos?.costo_incompleto).length ?? 0 : 0;
  const cosas = [
    negativos && { texto: `${negativos} ${negativos === 1 ? "producto" : "productos"} con stock negativo`, a: "/productos?ver=negativos" },
    sinPrecio && { texto: `${sinPrecio} ${sinPrecio === 1 ? "producto" : "productos"} sin precio`, a: "/productos?ver=sin-precio" },
    incompletos && { texto: `${incompletos} ${incompletos === 1 ? "labor" : "labores"} con costo incompleto`, a: "/historial?ver=costo-incompleto" },
  ].filter((c): c is { texto: string; a: string } => !!c);
  if (cosas.length === 0) return null;
  // El título y cuántas cosas hay (pedido del 23/12/2026): el detalle se abre en una pestaña flotante, como los avisos.
  return (
    <div>
      <button type="button" className="inicio__revisar-caja" onClick={() => setAbierto(true)} aria-haspopup="dialog">
        <strong>Para revisar ({negativos + sinPrecio + incompletos})</strong>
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
