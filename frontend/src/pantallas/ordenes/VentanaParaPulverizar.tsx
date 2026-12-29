import { Link } from "react-router-dom";
import { useVentana } from "../../api/ordenes";
import type { RatoVentana } from "../../api/tipos";
import { useYo } from "../../sesion";
import { Aviso, Cargando } from "../../ui/comunes";

// Cuándo conviene pulverizar, en las próximas 48 horas (RF-46; pedido del 29/12/2026). De día y de noche por separado: hay
// productos que van mejor con sol y otros sin sol. Las reglas y los textos son del backend, los mismos del bot. No va en el
// PDF: el pronóstico cambia.

export function VentanaParaPulverizar({ id }: { id: string }) {
  const { data: v, isPending, isError } = useVentana(id);
  const esDueno = useYo().data?.rol === "dueno";
  if (v?.estado === "no_corresponde") return null;
  return (
    <section className="hoja" aria-label="Cuándo conviene pulverizar">
      <h2 className="hoja__titulo">Cuándo conviene pulverizar</h2>
      {isPending ? <Cargando /> : isError || v.estado === "no_disponible" ? (
        <p className="suave">Ahora no se pudo traer el pronóstico. Probá de nuevo en un rato.</p>
      ) : v.estado === "sin_ubicacion" ? (
        <>
          <p style={{ margin: "0 0 0.75rem" }}>
            Falta la ubicación del campo{esDueno ? ". Cargala una vez y acá vas a ver las mejores horas." : ": la carga el dueño."}
          </p>
          {esDueno && <Link className="boton" to="/campos">Cargar la ubicación</Link>}
        </>
      ) : v.estado === "lista" ? (
        <>
          <Rato titulo="De día" rato={v.dia} />
          <Rato titulo="De noche o con poco sol" rato={v.noche} />
          <p className="suave">{v.nota}</p>
          <p className="suave" style={{ marginBottom: 0 }}>
            Pronóstico de <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo.com</a>
          </p>
        </>
      ) : null}
    </section>
  );
}

function Rato({ titulo, rato: r }: { titulo: string; rato: RatoVentana }) {
  return (
    <div style={{ marginBottom: "1rem" }}>
      <h3 className="suave" style={{ margin: 0 }}>{titulo}</h3>
      {r.cuando === null ? <p style={{ margin: 0 }}>No hay un buen momento: {r.motivo}.</p> : (
        <>
          <p style={{ margin: 0 }}>
            <strong>{r.cuando[0].toUpperCase() + r.cuando.slice(1)}</strong> {r.con_cuidado && <span className="etiqueta etiqueta--atencion">Con cuidado</span>}
          </p>
          <p className="suave" style={{ margin: "0.25rem 0" }}>{r.resumen}</p>
          {r.avisos.length > 0 && <Aviso tipo="atencion"><ul>{r.avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
        </>
      )}
    </div>
  );
}
