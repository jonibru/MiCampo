import { Link, useLocation } from "react-router-dom";
import { falloSinDatos } from "../../api/consultas";
import { useOrdenes } from "../../api/ordenes";
import type { Orden } from "../../api/tipos";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import { Icono } from "../../ui/iconos";
import { primeraMayuscula } from "../../ui/ordenes";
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
  const nueva = <Link className="boton boton--principal" style={{ marginBottom: "1rem" }} to="/ordenes/nueva" state={origen()}>Nueva orden</Link>;

  if (consulta.isPending || falloSinDatos(consulta) || consulta.data.ordenes.length === 0) {
    return (
      <>
        <Encabezado titulo="Órdenes" volver={volver} />
        <section className="hoja">
          {nueva}
          {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? (
            <Aviso tipo="error">
              {consulta.error.message}{" "}
              <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
            </Aviso>
          ) : <p className="vacio">No hay órdenes cargadas.</p>}
        </section>
      </>
    );
  }

  const pendientes = consulta.data.ordenes.filter((o) => o.estado === "pendiente");
  const hechas = consulta.data.ordenes.filter((o) => o.estado === "hecha");
  return (
    <>
      <Encabezado titulo="Órdenes" volver={volver} />
      <section className="hoja">
        {nueva}
        {pendientes.length > 0 ? <Lista titulo="Pendientes" ordenes={pendientes} /> : <p className="vacio">No hay ninguna pendiente.</p>}
      </section>
      {hechas.length > 0 && <section className="hoja"><Lista titulo="Hechas" ordenes={hechas} /></section>}
    </>
  );
}

function Lista({ titulo, ordenes }: { titulo: string; ordenes: Orden[] }) {
  const { state } = useLocation();
  const nombreDeLote = useNombreDeLote();
  return (
    <>
      <h2 className="hoja__titulo">{titulo}</h2>
      <ul className="lista" aria-label={titulo}>
        {ordenes.map((o) => (
          <li key={o.id}>
            <Link className="lista__item lista__enlace" to={`/ordenes/${o.id}`} state={{ de: { a: "/ordenes", texto: "Órdenes", estado: state } }}>
              <div>
                <div className="lista__principal">{nombreDeLote(o.lote)} · {formatearSinCeros(o.ha)} ha</div>
                {/* Una hecha lleva el día en que se hizo. */}
                <div className="lista__secundario">{o.equipo.nombre} · {primeraMayuscula(fechaRelativa(o.labor?.fecha ?? o.fecha))}</div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: "0.25rem", flex: "none" }}>
                <span className="lista__secundario numero">{String(o.numero).padStart(3, "0")}</span>
                <Icono nombre="seguir" tamano={22} />
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
