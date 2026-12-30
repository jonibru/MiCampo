import { Link } from "react-router-dom";
import { useVentana } from "../../api/ordenes";
import type { DiaVentana } from "../../api/tipos";
import { useYo } from "../../sesion";
import { Aviso, Cargando } from "../../ui/comunes";
import { FuentePronostico } from "../../ui/FuentePronostico";

// Cuándo conviene pulverizar en las próximas 48 horas (RF-46): tramos de 2 a 6 horas, día por día. Los de noche van marcados:
// hay productos que van mejor con sol y otros sin sol. Las reglas y los textos son del backend, los mismos del bot. No va en el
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
      ) : v.estado === "tramos" ? (
        <>
          {v.dias.length === 0 && <p style={{ marginTop: 0 }}>No hay un buen momento en las próximas 48 horas.</p>}
          {v.dias.map((d) => <Dia key={d.fecha} dia={d} />)}
          <p className="suave">{v.nota}</p>
        </>
      ) : null}
      <FuentePronostico fuente={v?.estado === "tramos" ? v.fuente : undefined} aviso={v?.estado === "tramos" ? v.aviso : undefined} />
    </section>
  );
}

function Dia({ dia: d }: { dia: DiaVentana }) {
  const nombre = mayuscula(d.nombre);
  // Un aviso que se repite en el día va una sola vez.
  const avisos = [...new Set(d.tramos.flatMap((t) => t.avisos))];
  return (
    <section style={{ marginBottom: "1rem" }} aria-label={nombre}>
      <h3 className="suave" style={{ margin: 0 }}>{nombre}</h3>
      {d.tramos.map((t) => (
        <div key={t.desde} style={{ marginBottom: "0.5rem" }}>
          <p style={{ margin: 0 }}>
            <strong>{mayuscula(t.horario)}</strong>{" "}
            {t.de_noche && <span className="etiqueta">De noche o con poco sol</span>}{" "}
            {t.con_cuidado && <span className="etiqueta etiqueta--atencion">Con cuidado</span>}
          </p>
          <p className="suave" style={{ margin: "0.25rem 0" }}>{t.resumen}</p>
        </div>
      ))}
      {d.motivo && <p style={{ margin: 0 }}>De día no hay un buen momento: {d.motivo}.</p>}
      {avisos.length > 0 && <Aviso tipo="atencion"><ul>{avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
    </section>
  );
}

const mayuscula = (texto: string) => texto[0].toUpperCase() + texto.slice(1);
