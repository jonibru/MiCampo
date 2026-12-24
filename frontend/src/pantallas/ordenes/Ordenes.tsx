import { Link, useLocation } from "react-router-dom";
import { falloSinDatos } from "../../api/consultas";
import { useOrdenes } from "../../api/ordenes";
import type { Orden } from "../../api/tipos";
import { Cargando, Encabezado } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { Dibujo } from "../../ui/dibujos";
import { Icono } from "../../ui/iconos";
import { cuantasTachadas, primeraMayuscula } from "../../ui/ordenes";
import { useNombreDeLote } from "../../ui/silobolsas";
import { useOrigen, useVolver } from "../../ui/volver";
import { fechaRelativa } from "../../util/fechas";
import { formatearSinCeros } from "../../util/numeros";

// Más › Órdenes: las del plaguero que faltan hacer y las hechas, de la más nueva a la más vieja (así las manda el
// backend). Sin importes: las ven el dueño y el encargado (RB-18).

export function Ordenes() {
  const consulta = useOrdenes();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const origen = useOrigen();
  const ordenes = consulta.data?.ordenes ?? [];
  const pendientes = ordenes.filter((o) => o.estado === "pendiente");
  const hechas = ordenes.filter((o) => o.estado === "hecha");
  return (
    <>
      <Encabezado titulo="Órdenes" detalle="Las que le mandás al plaguero" volver={volver} />
      <div className="acciones-pantalla"><Link className="boton boton--principal" to="/ordenes/nueva" state={origen()}>Nueva orden</Link></div>
      {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? <AvisoReintentar consulta={consulta} /> : ordenes.length === 0 ? (
        <section className="hoja"><p className="vacio">No hay órdenes cargadas.</p></section>
      ) : (
        <>
          {pendientes.length > 0 ? (
            <section className="ordenes" aria-label="Órdenes pendientes">
              <ul aria-label="Pendientes">{pendientes.map((o) => <Pendiente key={o.id} orden={o} />)}</ul>
            </section>
          ) : <section className="hoja"><p className="vacio">No hay ninguna pendiente.</p></section>}
          {hechas.length > 0 && (
            <section className="hoja">
              <h2 className="hoja__titulo">Hechas</h2>
              <ul className="filas" aria-label="Hechas">{hechas.map((o) => <Hecha key={o.id} orden={o} />)}</ul>
            </section>
          )}
        </>
      )}
    </>
  );
}

function useALaOrden() {
  const { state } = useLocation();
  return (o: Orden) => ({ to: `/ordenes/${o.id}`, state: { de: { a: "/ordenes", texto: "Órdenes", estado: state } } });
}

function Pendiente({ orden: o }: { orden: Orden }) {
  const nombre = useNombreDeLote();
  const a = useALaOrden();
  return (
    <li className="orden orden--sola">
      <Link className="orden__enlace" {...a(o)}>
        <Dibujo nombre="pulverizadora" />
        <span className="orden__textos">
          <span className="orden__numero">{o.nombre} · Pendiente</span>
          <b>{nombre(o.lote)} · {formatearSinCeros(o.ha)} ha</b>
          <small>{o.equipo.nombre} · {cuantasTachadas(o)} · {fechaRelativa(o.fecha)}</small>
        </span>
        <span className="flecha"><Icono nombre="seguir" /></span>
      </Link>
    </li>
  );
}

/** Una hecha lleva el día en que se hizo. */
function Hecha({ orden: o }: { orden: Orden }) {
  const nombre = useNombreDeLote();
  const a = useALaOrden();
  return (
    <li>
      <Link className="fila" {...a(o)}>
        <span className="fila__textos">
          <b>{nombre(o.lote)} · {formatearSinCeros(o.ha)} ha</b>
          <small>{o.equipo.nombre} · {primeraMayuscula(fechaRelativa(o.labor?.fecha ?? o.fecha))}</small>
        </span>
        <span className="fila__dato numero">{String(o.numero).padStart(3, "0")}</span>
        <span className="flecha"><Icono nombre="seguir" /></span>
      </Link>
    </li>
  );
}
