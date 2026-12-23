import { Link, useLocation } from "react-router-dom";
import { falloSinDatos } from "../api/consultas";
import { useSilobolsas } from "../api/silobolsas";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { Icono } from "../ui/iconos";
import { toneladas, useDonde } from "../ui/silobolsas";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaRelativa } from "../util/fechas";

// Silobolsas (RN-33): cada una con lo que tiene y dónde está, y el total por grano. Sin importes: la ven el dueño y el
// encargado (RB-18). Se cargan en /silobolsas/nueva.

export function Silobolsas() {
  const consulta = useSilobolsas();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const { state } = useLocation();
  const origen = useOrigen();
  const donde = useDonde();

  return (
    <>
      <Encabezado titulo="Silobolsas" volver={volver} />
      <section className="hoja">
        <Link className="boton boton--principal" style={{ marginBottom: "0.5rem" }} to="/silobolsas/nueva" state={origen()}>
          Cargar silobolsa
        </Link>
        {consulta.isPending ? (
          <Cargando />
        ) : falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : consulta.data.silobolsas.length === 0 ? (
          <p className="vacio">No hay silobolsas cargadas.</p>
        ) : (
          <>
            <div role="group" aria-label="Total por grano" style={{ margin: "1rem 0 0.25rem" }}>
              {consulta.data.totales.map((t) => (
                <div key={t.cultivo.id} className="total">{t.cultivo.nombre}: {toneladas(t.toneladas)}</div>
              ))}
            </div>
            <ul className="lista" aria-label="Silobolsas cargadas">
              {consulta.data.silobolsas.map((s) => (
                <li key={s.id}>
                  <Link className="lista__item lista__enlace" to={`/silobolsas/${s.id}`} state={{ de: { a: "/silobolsas", texto: "Silobolsas", estado: state } }}>
                    <div>
                      <div className="lista__principal">{s.nombre}</div>
                      <div className="lista__secundario">{s.cultivo.nombre} · {donde(s)}</div>
                      <div className="lista__secundario">{primeraMayuscula(fechaRelativa(s.fecha))}</div>
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: "0.25rem", flex: "none" }}>
                      <span className="lista__principal numero">{toneladas(s.toneladas)}</span>
                      <Icono nombre="seguir" tamano={22} />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </>
  );
}

const primeraMayuscula = (t: string) => t[0].toUpperCase() + t.slice(1);
