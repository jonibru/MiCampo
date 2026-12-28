import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { falloSinDatos } from "../api/consultas";
import { useSilobolsas } from "../api/silobolsas";
import type { ListaSilobolsas } from "../api/tipos";
import { Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { Dibujo } from "../ui/dibujos";
import { Icono } from "../ui/iconos";
import { primeraMayuscula } from "../ui/ordenes";
import { granoDe, toneladas, useDonde } from "../ui/silobolsas";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaRelativa } from "../util/fechas";

// Silobolsas (RN-33): cada una con lo que tiene y dónde está, y el total por grano y campaña. Sin importes: la ven el dueño y el
// encargado (RB-18). Se cargan en /silobolsas/nueva.

export function Silobolsas() {
  const consulta = useSilobolsas();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const origen = useOrigen();
  const cuantas = consulta.data?.silobolsas.length ?? 0;

  return (
    <>
      <Encabezado titulo="Silobolsas" volver={volver} detalle={cuantas > 0 ? `${cuantas} ${cuantas === 1 ? "cargada" : "cargadas"}` : undefined} />
      <div className="acciones-pantalla"><Link className="boton boton--principal" to="/silobolsas/nueva" state={origen()}>Cargar silobolsa</Link></div>
      {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? <AvisoReintentar consulta={consulta} /> : cuantas === 0 ? (
        <section className="hoja"><p className="vacio">No hay silobolsas cargadas.</p></section>
      ) : <Bolsas lista={consulta.data} />}
    </>
  );
}

const clave = (t: ListaSilobolsas["totales"][number]) => `${t.cultivo.id}-${t.campana}`;

function Bolsas({ lista }: { lista: ListaSilobolsas }) {
  const { state } = useLocation();
  const donde = useDonde();
  const [grano, setGrano] = useState<string | null>(null);
  // Si se anuló la última de ese grano, se vuelve a ver todo.
  const elegido = lista.totales.find((t) => clave(t) === grano) ?? null;
  return (
    <>
      <section className="hoja" aria-label="Total por grano">
        <h2 className="hoja__titulo">Por grano</h2>
        {lista.totales.length === 1 ? <p className="total" style={{ margin: 0 }}>{granoDe(lista.totales[0], lista.totales)}: {toneladas(lista.totales[0].toneladas)}</p> : (
          <div className="solapas" style={{ marginBottom: 0 }}>
            <button type="button" className={`boton${elegido === null ? " boton--elegido" : ""}`} aria-pressed={elegido === null} onClick={() => setGrano(null)}>Todas</button>
            {lista.totales.map((t) => (
              <button key={clave(t)} type="button" className={`boton${elegido === t ? " boton--elegido" : ""}`} aria-pressed={elegido === t}
                onClick={() => setGrano(clave(t))}>{granoDe(t, lista.totales)}: {toneladas(t.toneladas)}</button>
            ))}
          </div>
        )}
      </section>
      <ul className="bolsas" aria-label="Silobolsas cargadas">
        {lista.silobolsas.filter((s) => elegido === null || elegido.ids.includes(s.id)).map((s) => (
          <li key={s.id}>
            <Link className="hoja fila bolsa" to={`/silobolsas/${s.id}`} state={{ de: { a: "/silobolsas", texto: "Silobolsas", estado: state } }}>
              <Dibujo nombre="silobolsas" />
              <span className="fila__textos">
                <b>{s.nombre}</b>
                <small>{s.cultivo.nombre} · {donde(s)}</small>
                <small>{primeraMayuscula(fechaRelativa(s.fecha))}</small>
              </span>
              <span className="fila__dato numero">{toneladas(s.toneladas)}</span>
              <span className="flecha"><Icono nombre="seguir" /></span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
