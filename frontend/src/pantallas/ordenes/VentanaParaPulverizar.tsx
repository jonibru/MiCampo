import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useVentana } from "../../api/ordenes";
import type { DiaVentana } from "../../api/tipos";
import { useYo } from "../../sesion";
import { Aviso, Cargando } from "../../ui/comunes";
import { FuentePronostico } from "../../ui/FuentePronostico";
import { hoy, momento } from "../../util/fechas";

// Cuándo conviene pulverizar en las próximas 48 horas (RF-46): tramos de 2 a 6 horas, día por día. Los de noche van marcados:
// hay productos que van mejor con sol y otros sin sol. Las reglas y los textos son del backend, los mismos del bot. No va en el
// PDF: el pronóstico cambia.
//
// Con la orden abierta y sin señal, lo que ya se bajó envejece: los tramos que terminaron se sacan, y si no se pudo renovar se
// avisa. De más de 24 horas no se muestra: no lo dejan los términos de WeatherAPI.

const HORA = 60 * 60_000;

export function VentanaParaPulverizar({ id }: { id: string }) {
  const { data, isPending, isError, isPaused, dataUpdatedAt } = useVentana(id);
  const ahora = useAhora();
  const esDueno = useYo().data?.rol === "dueno";
  if (data?.estado === "no_corresponde") return null;
  // Un backend de antes no dice de cuándo es: vale cuándo se pidió.
  const de = data?.estado === "tramos" ? data.actualizado_en ?? new Date(dataUpdatedAt).toISOString() : undefined;
  const v = de && ahora - Date.parse(de) >= 24 * HORA ? undefined : data;
  // Se renueva cada media hora: si pasó más de una, no se pudo (por ejemplo, el celular estaba dormido y sin señal).
  const desactualizado = isError || isPaused || ahora - dataUpdatedAt > HORA;
  const dias = v?.estado === "tramos" ? vigentes(v.dias, ahora) : [];
  return (
    <section className="hoja" aria-label="Cuándo conviene pulverizar">
      <h2 className="hoja__titulo">Cuándo conviene pulverizar</h2>
      {isPending && !isPaused ? <Cargando /> : !v || v.estado === "no_disponible" ? (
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
          {desactualizado && de && (
            <p style={{ marginTop: 0 }} role="status">
              <span className="etiqueta etiqueta--atencion">Desactualizado</span>{" "}
              Es el pronóstico de {momento(de, hoy(new Date(ahora))).toLowerCase()}: no se pudo renovar.
            </p>
          )}
          {dias.length === 0 && (
            <p style={{ marginTop: 0 }}>
              {v.dias.length ? "Los horarios recomendados ya pasaron." : "No hay un buen momento en las próximas 48 horas."}
            </p>
          )}
          {dias.map((d) => <Dia key={d.fecha} dia={d} />)}
          <p className="suave">{v.nota}</p>
        </>
      ) : null}
      <FuentePronostico fuente={v?.estado === "tramos" ? v.fuente : undefined} aviso={v?.estado === "tramos" ? v.aviso : undefined} />
    </section>
  );
}

/** Lo que todavía sirve: sin los tramos que terminaron ni los días que pasaron. */
function vigentes(dias: DiaVentana[], ahora: number): DiaVentana[] {
  const fecha = hoy(new Date(ahora));
  return dias.filter((d) => d.fecha >= fecha || d.tramos.some((t) => Date.parse(t.hasta) > ahora))
    .map((d) => ({ ...d, tramos: d.tramos.filter((t) => Date.parse(t.hasta) > ahora) }))
    .filter((d) => d.tramos.length > 0 || d.motivo);
}

/** La hora, al día mientras la pantalla está abierta y al volver a ella. */
function useAhora(): number {
  const [ahora, poner] = useState(() => Date.now());
  useEffect(() => {
    const refrescar = () => poner(Date.now());
    const reloj = setInterval(refrescar, 60_000);
    document.addEventListener("visibilitychange", refrescar);
    return () => {
      clearInterval(reloj);
      document.removeEventListener("visibilitychange", refrescar);
    };
  }, []);
  return Math.max(ahora, Date.now()); // un dato recién llegado puede ser posterior al último tic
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
      {avisos.length > 0 && <Aviso tipo="atencion" chico><ul>{avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
    </section>
  );
}

const mayuscula = (texto: string) => texto[0].toUpperCase() + texto.slice(1);
