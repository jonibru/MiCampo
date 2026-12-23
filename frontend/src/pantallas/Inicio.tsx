import { falloSinDatos } from "../api/consultas";
import { useState, type CSSProperties, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { useCampos } from "../api/campos";
import { useLabores } from "../api/labores";
import { mmPorDia, useLluvias } from "../api/lluvias";
import { useProductos } from "../api/productos";
import { puedeVerCostos, useCambiarEstablecimiento, useYo } from "../sesion";
import { ErrorApi } from "../api/cliente";
import { ActivarWhatsApp } from "../ui/ActivarWhatsApp";
import { Aviso, Cargando, Dialogo, Encabezado } from "../ui/comunes";
import { conStockNegativo, sinPrecio as esSinPrecio } from "./Productos";
import { Icono } from "../ui/iconos";
import { surcoDe, type Surco } from "../ui/surco";
import { useOrigen } from "../ui/volver";
import { fechaRelativa, limitesDelMes, mesDe, nombreMes, sumarMeses } from "../util/fechas";
import { formatearMm, formatearSinCeros, sumarTextos } from "../util/numeros";
import { tituloLluvia, useHoy } from "./Lluvias";

// Inicio (RF-43): el campo de un vistazo, con las ha por cultivo, lo que hay que
// revisar, la lluvia de los últimos meses y lo último cargado. Las barras salen con CSS, sin librerías.

const MESES = 4;

export function Inicio() {
  const yo = useYo();
  const [hoyAr] = useHoy();
  const origen = useOrigen();
  const meses = Array.from({ length: MESES }, (_, i) => sumarMeses(mesDe(hoyAr), i - (MESES - 1)));
  const campos = useCampos();
  const labores = useLabores();
  const lluvias = useLluvias(limitesDelMes(meses[0]).desde, hoyAr);
  const productos = useProductos();
  // Sin conexión, un solo aviso arriba en vez de un error por sección (crítica del 15/12; decisión del 17/12).
  const todas = [campos, labores, lluvias, productos];
  const sinConexion = todas.some(esSinConexion);

  return (
    <>
      {/* El nombre del establecimiento manda; "HOY" va más chico, en amarillo y espaciado (pedido del 17/12). */}
      <Encabezado titulo={<>
        <NombreEstablecimiento />{" "}
        <span className="inicio__hoy">HOY</span>
      </>} />
      <ActivarWhatsApp />
      {sinConexion && (
        <Aviso tipo="error">
          No hay conexión. Revisá la señal y probá de nuevo.{" "}
          <button type="button" className="boton boton--chico" onClick={() => todas.forEach((c) => void c.refetch())}>Reintentar</button>
        </Aviso>
      )}
      {/* En la compu, dos columnas: el campo y la lluvia a la izquierda; lo pendiente y lo último a la derecha. */}
      <div className="inicio__tablero">
      <Cultivos consulta={campos} />
      <ParaRevisar
        negativos={productos.data?.productos.filter(conStockNegativo).length ?? 0}
        sinPrecio={productos.data?.productos.filter(esSinPrecio).length ?? 0}
        incompletos={yo.data && puedeVerCostos(yo.data) ? labores.data?.labores.filter((l) => l.costos?.costo_incompleto).length ?? 0 : 0}
      />

      <Seccion zona="lluvia" titulo="Lluvia por mes (mm)" consultas={[lluvias]}>
        <Barras items={meses.map((mes) => {
          const mm = sumarTextos(mmPorDia(lluvias.data).filter((d) => mesDe(d.fecha) === mes).map((d) => d.mm));
          return { clave: mes, nombre: nombreMes(mes).slice(0, 3), valor: Number(mm), texto: formatearMm(mm), color: "lluvia" };
        })} />
        <Link className="inicio__ver" to="/lluvias" state={origen()}>Lluvias y calendario <Icono nombre="seguir" tamano={20} /></Link>
      </Seccion>

      <Seccion zona="ultimas" titulo="Lo último en el campo" consultas={[labores, lluvias]}>
        <Ultimas hoyAr={hoyAr} cargas={[
          ...(labores.data?.labores ?? []).map((l) => ({ id: l.id, fecha: l.fecha, creado_en: l.creado_en, icono: "labor" as const, titulo: l.tipo.nombre, detalle: `${l.lote.nombre} · ${formatearSinCeros(l.ha)} ha` })),
          ...(lluvias.data?.lluvias ?? []).map((l) => ({ id: l.id, fecha: l.fecha, creado_en: l.creado_en, icono: "lluvia" as const, titulo: tituloLluvia(l), detalle: l.creado_por.nombre ?? "otra persona" })),
        ].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en)).slice(0, 3)} />
        <Link className="inicio__ver" to="/historial?tipo=labor" state={origen()}>Labores de los últimos 30 días <Icono nombre="seguir" tamano={20} /></Link>
      </Seccion>
      </div>
    </>
  );
}

interface Consulta { isPending: boolean; isError: boolean; error: Error | null; data: unknown; refetch: () => unknown }

const esSinConexion = (c: Consulta) => falloSinDatos(c) && c.error instanceof ErrorApi && c.error.codigo === "sin_conexion";

/**
 * El nombre del establecimiento. A quien tiene más de uno (RF-28), tocarlo le abre la lista para pasar a otro: el
 * panel y también los audios del bot quedan en el elegido.
 */
function NombreEstablecimiento() {
  const yo = useYo();
  const cambiar = useCambiarEstablecimiento();
  const [abierto, setAbierto] = useState(false);
  const nombre = yo.data?.establecimiento.nombre ?? "";
  const lista = yo.data?.establecimientos ?? [];
  if (lista.length < 2) return <span className="inicio__establecimiento">{nombre}</span>;
  const corte = nombre.lastIndexOf(" ");
  const [antes, ultima] = corte < 0 ? ["", nombre] : [nombre.slice(0, corte), nombre.slice(corte + 1)];
  const cerrar = () => {
    if (cambiar.isPending) return;
    cambiar.reset();
    setAbierto(false);
  };
  return (
    <>
      {/* El nombre queda como el texto solo (pedido del 17/12); la flecha, pegada a la última palabra, es el botón.
          Tocar el nombre también abre la lista. */}
      <span className="inicio__establecimiento" onClick={() => setAbierto(true)}>
        {antes && `${antes} `}<span className="inicio__elegir-fin">{ultima}<button type="button" className="inicio__elegir"
          aria-haspopup="dialog" aria-label="Cambiar de establecimiento" onClick={(e) => { e.stopPropagation(); setAbierto(true); }}>
          <Icono nombre="abajo" tamano={22} />
        </button></span>
      </span>
      {/* Va en el body y no adentro del h1: ahí heredaba la letra ancha y gruesa del título. */}
      {abierto && createPortal(
        <Dialogo titulo="Establecimiento" alCerrar={cerrar} bloqueado={cambiar.isPending}>
          <p className="inicio__elegir-nota">Lo que cargues por el panel o por audio va al que elijas.</p>
          {cambiar.isError && <Aviso tipo="error">{cambiar.error instanceof ErrorApi ? cambiar.error.message : "No se pudo cambiar. Probá de nuevo."}</Aviso>}
          <ul className="inicio__revisar inicio__establecimientos">
            {lista.map((e) => {
              const actual = e.id === yo.data?.establecimiento.id;
              return (
                <li key={e.id}>
                  <button type="button" aria-current={actual || undefined} disabled={cambiar.isPending}
                          onClick={() => actual ? cerrar() : cambiar.mutate(e.id, { onSuccess: () => setAbierto(false) })}>
                    <span>{e.nombre}<small>{e.rol === "dueno" ? "Dueño" : "Encargado"}{actual && " · el actual"}</small></span>
                    {actual ? <Icono nombre="listo" tamano={22} /> : <Icono nombre="seguir" tamano={22} />}
                  </button>
                </li>
              );
            })}
          </ul>
          <button type="button" className="boton" onClick={cerrar} disabled={cambiar.isPending}>Volver</button>
        </Dialogo>,
        document.body,
      )}
    </>
  );
}

function Seccion({ zona, titulo, consultas, children }: { zona: "cultivos" | "lluvia" | "ultimas"; titulo: string; consultas: Consulta[]; children: ReactNode }) {
  // Sin conexión lo avisa una sola vez Inicio: la sección muestra lo que ya tenía o queda vacía, sin otro error.
  if (consultas.some(esSinConexion)) {
    return (
      <section className={`hoja inicio__${zona}`} aria-label={titulo}>
        <h2 className="hoja__titulo">{titulo}</h2>
        {consultas.every((c) => c.data !== undefined) ? children : <p className="vacio">Sin datos por ahora.</p>}
      </section>
    );
  }
  const fallo = consultas.find(falloSinDatos);
  return (
    <section className={`hoja inicio__${zona}`} aria-label={titulo}>
      <h2 className="hoja__titulo">{titulo}</h2>
      {fallo ? (
        <Aviso tipo="error">
          {fallo.error!.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consultas.forEach((c) => void c.refetch())}>Reintentar</button>
        </Aviso>
      ) : consultas.some((c) => c.isPending) ? <Cargando /> : children}
    </section>
  );
}

type Barra = { clave: string; nombre: string; valor: number; texto: string; color: Surco | "lluvia"; pie?: string; emoji?: string };

/** Un dibujo al lado del cultivo para reconocerlo de un vistazo; la preparación, un tractor. */
const EMOJI_CULTIVO: Record<string, string> = { soja: "🌱", maiz: "🌽", girasol: "🌻", algodon: "☁️", trigo: "🌾", sorgo: "🌾" };
export function emojiDe(nombre: string): string {
  const clave = nombre.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
  if (clave === "preparacion") return "🚜";
  return EMOJI_CULTIVO[clave] ?? "🌿";
}

/** Barras verticales: la altura es proporcional a la mayor. El número va escrito, no depende de la barra. */
function Barras({ items }: { items: Barra[] }) {
  const mayor = Math.max(...items.map((i) => i.valor), 1);
  return (
    <ul className="barras">
      {items.map((i) => (
        <li key={i.clave}>
          <span className="barras__valor numero">{i.texto}</span>
          <span className="barras__caja" aria-hidden="true">
            <span className={`barras__barra barras__barra--${i.color}`} style={{ "--parte": `${(i.valor / mayor) * 100}%` } as CSSProperties} />
          </span>
          <span className="barras__nombre">{i.emoji && <span className="barras__emoji" aria-hidden="true">{i.emoji}</span>}{i.nombre}</span>
          {i.pie && <span className="barras__pie">{i.pie}</span>}
        </li>
      ))}
    </ul>
  );
}

function Cultivos({ consulta }: { consulta: ReturnType<typeof useCampos> }) {
  const grupos = new Map<string, { ha: string[]; color: Surco }>();
  for (const lote of (consulta.data?.campos ?? []).flatMap((c) => c.lotes)) {
    const abierto = lote.ciclo?.estado === "abierto" ? lote.ciclo : null;
    const nombre = abierto ? abierto.cultivo?.nombre ?? "Otro" : "Preparación";
    const grupo = grupos.get(nombre) ?? { ha: [], color: surcoDe(lote) };
    grupo.ha.push(abierto?.ha_limpias ?? lote.ha_limpias);
    grupos.set(nombre, grupo);
  }
  const lista = [...grupos].map(([nombre, g]) => ({ nombre, color: g.color, ha: sumarTextos(g.ha) })).sort((a, b) => Number(b.ha) - Number(a.ha));
  const total = sumarTextos(lista.map((g) => g.ha));
  return (
    <Seccion zona="cultivos" titulo="Composición" consultas={[consulta]}>
      {lista.length === 0 ? <p className="vacio">Todavía no hay lotes cargados.</p> : (
        <>
        <p className="inicio__total">{formatearSinCeros(total)} ha en total</p>
        <Barras items={lista.map((g) => ({
          clave: g.nombre, nombre: g.nombre, valor: Number(g.ha), color: g.color, emoji: emojiDe(g.nombre),
          texto: `${formatearSinCeros(g.ha)} ha`, pie: `${Math.round((Number(g.ha) / Number(total)) * 100)}%`,
        }))} />
        </>
      )}
    </Seccion>
  );
}

function ParaRevisar({ negativos, sinPrecio, incompletos }: { negativos: number; sinPrecio: number; incompletos: number }) {
  const cosas = [
    negativos && { texto: `${negativos} ${negativos === 1 ? "producto" : "productos"} con stock negativo`, a: "/productos?ver=negativos" },
    sinPrecio && { texto: `${sinPrecio} ${sinPrecio === 1 ? "producto" : "productos"} sin precio`, a: "/productos?ver=sin-precio" },
    incompletos && { texto: `${incompletos} ${incompletos === 1 ? "labor" : "labores"} con costo incompleto`, a: "/historial?ver=costo-incompleto" },
  ].filter((c): c is { texto: string; a: string } => !!c);
  const origen = useOrigen();
  const [abierto, setAbierto] = useState(false);
  if (cosas.length === 0) return null;
  const cuantas = negativos + sinPrecio + incompletos;
  // El título y cuántas cosas hay (pedido del 23/12/2026): el detalle se abre en una pestaña flotante, como los avisos.
  return (
    <div className="inicio__pendiente">
      <button type="button" className="inicio__revisar-caja" onClick={() => setAbierto(true)} aria-haspopup="dialog">
        <strong>Para revisar ({cuantas})</strong>
        <Icono nombre="seguir" tamano={22} />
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

function Ultimas({ hoyAr, cargas }: { hoyAr: string; cargas: { id: string; fecha: string; icono: "labor" | "lluvia"; titulo: string; detalle: string }[] }) {
  if (cargas.length === 0) return <p className="vacio">Todavía no hay cargas.</p>;
  return (
    <ul className="lista">
      {cargas.map((c) => (
        <li key={c.id} className="inicio__carga">
          <span className="menu__circulo menu__circulo--claro"><Icono nombre={c.icono} tamano={22} /></span>
          <span className="carga__textos">
            <span className="lista__principal">{c.titulo}</span>
            <span className="lista__secundario">{c.detalle} · {fechaRelativa(c.fecha, hoyAr)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
