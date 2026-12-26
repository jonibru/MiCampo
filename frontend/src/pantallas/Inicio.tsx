import { useState, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useCampos } from "../api/campos";
import { falloSinDatos } from "../api/consultas";
import { useGastoEstablecimiento } from "../api/gastos";
import { useLabores } from "../api/labores";
import { mmPorDia, useLluvias } from "../api/lluvias";
import { useOrdenes } from "../api/ordenes";
import { useProductos } from "../api/productos";
import { puedeVerCostos, useYo } from "../sesion";
import { ActivarWhatsApp } from "../ui/ActivarWhatsApp";
import { Aviso, Dialogo, Encabezado } from "../ui/comunes";
import { AvisoReintentar, Dato, esSinConexion, type Consulta } from "../ui/Dato";
import { Fila } from "../ui/Fila";
import { sinCostoTodavia } from "../ui/gasto";
import { Icono } from "../ui/iconos";
import { aComparar, lotesDe, porCultivo, tieneCultivo } from "../ui/lotes";
import { primeraMayuscula } from "../ui/ordenes";
import { useCompu } from "../ui/pantalla";
import { useOrigen } from "../ui/volver";
import { campanaDeFecha, fechaCorta, fechaRelativa, nombreCampana, sumarDias } from "../util/fechas";
import { formatearImporte, formatearMm, formatearSinCeros, multiplicarTextos, sumarTextos } from "../util/numeros";
import { NombreEstablecimiento } from "./inicio/NombreEstablecimiento";
import { OrdenesPendientes } from "./inicio/OrdenesPendientes";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";
import { iconoDeLabor } from "./Historial";
import { useHoy } from "./Lluvias";
import { conStockNegativo, sinPrecio as esSinPrecio } from "./Stock";

// Inicio (RF-43, pedido del 26/12/2026): primero lo que hay que hacer y después el campo. Las órdenes (que se marcan y se
// arman desde acá), el stock en negativo, lo que falta completar, cómo está el campo, lo último que se hizo, lluvia y gasto.
// Lo demás (gasoil, silobolsas y las cuentas para decidir) está en Más.

const DIAS = 30;

/** Todo lo que muestra Inicio. Los costos se piden solo si la persona los puede ver (RB-18). */
function useTablero() {
  const yo = useYo();
  const [hoyAr] = useHoy();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const campos = useCampos();
  const lluvias = useLluvias(sumarDias(hoyAr, 1 - DIAS), hoyAr);
  const productos = useProductos();
  const labores = useLabores();
  const ordenes = useOrdenes();
  const gasto = useGastoEstablecimiento(null, verCostos);
  const todas: Consulta[] = [campos, lluvias, productos, labores, ordenes, ...(verCostos ? [gasto] : [])];
  return { hoyAr, verCostos, campos, lluvias, productos, labores, gasto, todas };
}
type Tablero = ReturnType<typeof useTablero>;

export function Inicio() {
  const t = useTablero();
  const compu = useCompu();
  const fecha = `${primeraMayuscula(fechaCorta(t.hoyAr))} · Campaña ${nombreCampana(campanaDeFecha(t.hoyAr))}`;

  return (
    <>
      {/* En el celular, la misma franja que las demás pantallas; en la compu hay lugar para el paisaje. */}
      {compu ? <Encabezado paisaje donde={fecha} titulo={<NombreEstablecimiento />} detalle={resumenDelCampo(t)} />
        : <Encabezado donde="" titulo={<NombreEstablecimiento />} detalle={fecha} />}
      <ActivarWhatsApp />
      {/* Sin conexión, un solo aviso arriba en vez de un error por dato (decisión del 17/12). */}
      {t.todas.some(esSinConexion) && (
        <Aviso tipo="error">
          No hay conexión. Revisá la señal y probá de nuevo.{" "}
          <button type="button" className="boton boton--chico" onClick={() => t.todas.forEach((c) => void c.refetch())}>Reintentar</button>
        </Aviso>
      )}
      {compu ? (
        <div className="inicio__tablero">
          <div>
            <OrdenesPendientes />
            <EstadoProductivo t={t} />
            <UltimosTrabajos t={t} />
          </div>
          <div>
            <StockEnNegativo t={t} />
            <ParaRevisar t={t} />
            <LluviaRegistrada t={t} />
            {t.verCostos && <GestionDeCampana t={t} />}
          </div>
        </div>
      ) : (
        <>
          <OrdenesPendientes />
          <StockEnNegativo t={t} />
          <ParaRevisar t={t} />
          <EstadoProductivo t={t} />
          <UltimosTrabajos t={t} />
          <div className="tarjetas">
            <Tarjeta a="/lluvias" lluvia rotulo={<><Icono nombre="lluvia" tamano={20} />Lluvias</>} consulta={t.lluvias} valor={`${formatearMm(t.lluvias.data?.total_mm ?? "0")} mm`} nota={`Últimos ${DIAS} días`} />
            {t.verCostos && <Tarjeta a="/gastos" rotulo={<><Icono nombre="analisis" tamano={20} />Gastos</>} consulta={t.gasto} valor={gastoTotal(t, 0)} nota={`Campaña ${t.gasto.data?.nombre ?? ""}`} />}
          </div>
        </>
      )}
    </>
  );
}

/** Una tarjeta con un dato, que se toca entera. */
function Tarjeta({ a, rotulo, valor, nota, consulta, lluvia = false }: { a: string; rotulo: ReactNode; valor: string; nota: string; consulta: Consulta; lluvia?: boolean }) {
  const origen = useOrigen();
  // Con un error no es un enlace: adentro va el botón para reintentar.
  if (falloSinDatos(consulta) && !esSinConexion(consulta)) {
    return <div className="dato dato--error"><span className="dato__rotulo">{rotulo}</span><AvisoReintentar consulta={consulta} /></div>;
  }
  return (
    <Link className={`dato${lluvia ? " dato--lluvia" : ""}`} to={a} state={origen()}>
      <span className="dato__rotulo">{rotulo}<span className="flecha"><Icono nombre="seguir" /></span></span>
      <Dato consulta={consulta} alto={2}><span className="dato__valor numero">{valor}</span><span className="dato__nota">{nota}</span></Dato>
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

/** A la vista van tres; el resto, en Stock. */
const MAXIMO_NEGATIVOS = 3;

/** Lo que quedó en negativo, de lo que más falta a lo que menos: hay que cargar la compra o corregir una labor (RN-32). */
function StockEnNegativo({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const negativos = (t.productos.data?.productos ?? []).filter(conStockNegativo).sort((a, b) => Number(a.stock) - Number(b.stock));
  return (
    <section className="hoja" aria-label="Stock de insumos">
      <div className="hoja__cabeza">
        <h2 className="hoja__titulo">Stock de insumos</h2>
        <Link className="hoja__ver" to="/productos" state={origen()}>Ver todo<span className="flecha"><Icono nombre="seguir" /></span></Link>
      </div>
      <Dato consulta={t.productos} alto={1}>
        {negativos.length === 0 ? <p className="suave" style={{ margin: 0 }}>Nada en negativo.</p> : (
          <>
            <ul className="filas" aria-label="Productos en negativo">
              {negativos.slice(0, MAXIMO_NEGATIVOS).map((p) => (
                <Fila key={p.producto_id} a="/productos?ver=negativos" titulo={p.nombre} detalle="En negativo"
                  dato={<span className="stock__alerta">{formatearSinCeros(p.stock)} {ETIQUETA_UNIDAD[p.unidad]}</span>} />
              ))}
            </ul>
            {negativos.length > MAXIMO_NEGATIVOS && (
              <Link className="inicio__ver" to="/productos?ver=negativos" state={origen()}>Ver los {negativos.length} en negativo<Icono nombre="seguir" tamano={20} /></Link>
            )}
          </>
        )}
      </Dato>
    </section>
  );
}

/** Las últimas labores, con el formato del Historial y, a la derecha, el lote bien a la vista con su campo debajo. */
function UltimosTrabajos({ t }: { t: Tablero }) {
  const origen = useOrigen();
  const labores = [...(t.labores.data?.labores ?? [])].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en)).slice(0, 3);
  return (
    <section className="hoja" aria-label="Últimos trabajos">
      <div className="hoja__cabeza">
        <h2 className="hoja__titulo">Últimos trabajos</h2>
        <Link className="hoja__ver" to="/historial" state={origen()}>Ver todos<span className="flecha"><Icono nombre="seguir" /></span></Link>
      </div>
      <Dato consulta={t.labores}>
        {labores.length === 0 ? <p className="vacio">No hay labores cargadas en los últimos {DIAS} días.</p> : (
          <ul className="filas trabajos">
            {labores.map((l) => (
              <Fila key={l.id} a={`/labores/${encodeURIComponent(l.id)}`} icono={iconoDeLabor(l.tipo.codigo)} titulo={l.tipo.nombre}
                detalle={`${primeraMayuscula(fechaRelativa(l.fecha, t.hoyAr))} · ${l.lote.nombre}`} />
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
