import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { useAnularLabor } from "../../api/labores";
import { useHacerOrden, useOrdenes } from "../../api/ordenes";
import type { Orden, OrdenHecha } from "../../api/tipos";
import { Dibujo } from "../../ui/dibujos";
import { Icono } from "../../ui/iconos";
import { Dato } from "../../ui/Dato";
import { cuantasTachadas, primeraMayuscula } from "../../ui/ordenes";
import { useNombreDeLote } from "../../ui/silobolsas";
import { useOrigen } from "../../ui/volver";
import { formatearSinCeros } from "../../util/numeros";

// Las órdenes del plaguero que faltan hacer, para marcarlas desde Inicio con un toque (pedido del 24/12/2026) y para armar
// otra (26/12/2026). Está siempre: sin pendientes queda en un renglón, con "Nueva orden".

interface FilaOrden {
  orden: Orden;
  momento: "pendiente" | "marcando" | "hecha" | "deshaciendo";
  avisos: string[];
  error: string | null;
}

const sin = <T,>(r: Record<string, T>, id: string) => Object.fromEntries(Object.entries(r).filter(([k]) => k !== id));

/**
 * Es lo mismo que "Marcar como hecha" en la orden: carga la labor con lo que dice y fecha de hoy. La marcada queda a la
 * vista, en su lugar, hasta salir de Inicio: dice que se cargó, avisa si algún stock quedó en negativo (RN-32) y se puede
 * deshacer, que anula esa labor y la vuelve a dejar pendiente (RF-13).
 */
function useOrdenesParaHacer() {
  const consulta = useOrdenes();
  const ordenes = consulta.data?.ordenes ?? [];
  const hacer = useHacerOrden();
  const anular = useAnularLabor();
  const consultas = useQueryClient();
  // La clave contra duplicados de cada orden se guarda hasta que salga bien: reintentar sin señal no la carga dos veces.
  const claves = useRef(new Map<string, string>());
  const enCurso = useRef(new Set<string>());
  const [hechas, setHechas] = useState<Record<string, OrdenHecha>>({});
  const [ocupadas, setOcupadas] = useState<Record<string, "marcando" | "deshaciendo">>({});
  const [errores, setErrores] = useState<Record<string, string>>({});
  // El backend manda las hechas al final. Acá la que se marca no se mueve: si no, debajo del dedo quedaría el botón de otra.
  const [lugares, setLugares] = useState<string[]>([]);

  async function intentar(id: string, que: "marcando" | "deshaciendo", accion: () => Promise<void>) {
    if (enCurso.current.has(id)) return; // doble toque
    enCurso.current.add(id);
    setErrores((e) => sin(e, id));
    setOcupadas((o) => ({ ...o, [id]: que }));
    try {
      await accion();
      // El gasto está en esta misma pantalla y cambia con la labor.
      void consultas.invalidateQueries({ queryKey: ["gasto"] });
    } catch (e) {
      const cortada = e instanceof ErrorApi && e.codigo === "sin_conexion";
      const texto = !cortada ? (e instanceof Error ? e.message : "No se pudo. Probá de nuevo.")
        : que === "marcando" ? "Se cortó la conexión y no sabemos si se cargó. Tocá de nuevo: no se carga dos veces."
        : "Se cortó la conexión y no sabemos si se deshizo. Probá de nuevo.";
      setErrores((x) => ({ ...x, [id]: texto }));
    } finally {
      enCurso.current.delete(id);
      setOcupadas((o) => sin(o, id));
    }
  }

  const marcar = (o: Orden) => void intentar(o.id, "marcando", async () => {
    setLugares(filas.map((f) => f.orden.id));
    const clave = claves.current.get(o.id) ?? nuevaClave();
    claves.current.set(o.id, clave);
    const hecha = await hacer.mutateAsync({ id: o.id, clave });
    claves.current.delete(o.id);
    setHechas((h) => ({ ...h, [o.id]: hecha }));
  });
  const deshacer = (o: Orden) => void intentar(o.id, "deshaciendo", async () => {
    await anular.mutateAsync({ id: hechas[o.id].labor!.id, motivo: "Se deshizo desde Inicio" });
    setHechas((h) => sin(h, o.id));
  });

  const lugar = (f: FilaOrden) => { const n = lugares.indexOf(f.orden.id); return n < 0 ? lugares.length : n; };
  const filas: FilaOrden[] = ordenes
    .filter((o) => o.estado === "pendiente" || hechas[o.id] || ocupadas[o.id])
    .map((orden) => ({
      orden, momento: ocupadas[orden.id] ?? (hechas[orden.id] && orden.estado === "hecha" ? "hecha" : "pendiente"),
      avisos: hechas[orden.id]?.avisos ?? [], error: errores[orden.id] ?? null,
    }))
    .sort((a, b) => lugar(a) - lugar(b));
  return { consulta, filas, marcar, deshacer };
}

/** A la vista van tres para hacer, y las que se marcaron; el resto, en Órdenes. */
const MAXIMO = 3;
const estaHecha = (f: FilaOrden) => f.momento === "hecha" || f.momento === "deshaciendo";

export function OrdenesPendientes() {
  const { consulta, filas, marcar, deshacer } = useOrdenesParaHacer();
  const origen = useOrigen();
  const faltan = filas.filter((f) => f.momento !== "hecha").length;
  const visibles = filas.filter((f, n) => estaHecha(f) || filas.slice(0, n).filter((x) => !estaHecha(x)).length < MAXIMO);
  return (
    <section className="ordenes" aria-label="Órdenes pendientes">
      <div className="ordenes__cabeza">
        <h2>{!consulta.data ? "Órdenes" : faltan > 0 ? `${faltan} ${faltan === 1 ? "orden pendiente" : "órdenes pendientes"}` : filas.length > 0 ? "Órdenes hechas" : "Sin órdenes pendientes"}</h2>
        <Link className="boton boton--chico" to="/ordenes/nueva" state={origen()}>Nueva orden</Link>
      </div>
      {!consulta.data && <div className="ordenes__espera"><Dato consulta={consulta} alto={2}>{null}</Dato></div>}
      {visibles.length > 0 && <ul>{visibles.map((f) => <Renglon key={f.orden.id} fila={f} marcar={marcar} deshacer={deshacer} />)}</ul>}
      {visibles.length < filas.length && (
        <Link className="ordenes__mas" to="/ordenes" state={origen()}>Ver las {faltan}<Icono nombre="seguir" tamano={20} /></Link>
      )}
    </section>
  );
}

function Renglon({ fila, marcar, deshacer }: {
  fila: FilaOrden; marcar: (o: Orden) => void; deshacer: (o: Orden) => void;
}) {
  const origen = useOrigen();
  const nombre = useNombreDeLote();
  const { orden: o, momento, avisos, error } = fila;
  const hecha = estaHecha(fila);
  const cual = `la ${o.nombre.toLowerCase()}, ${nombre(o.lote)}`;
  return (
    <li className={`orden${hecha ? " orden--hecha" : ""}`}>
      <Link className="orden__enlace" to={`/ordenes/${o.id}`} state={origen()}>
        <Dibujo nombre="pulverizadora" />
        <span className="orden__textos">
          <span className="orden__numero">{o.nombre} · {hecha ? "Hecha" : "Pendiente"}</span>
          <b>{nombre(o.lote)} · {formatearSinCeros(o.ha)}&nbsp;ha</b>
          <small>{primeraMayuscula(o.equipo.codigo)} · {cuantasTachadas(o)}</small>
        </span>
      </Link>
      {hecha ? (
        <button type="button" className="boton" onClick={() => deshacer(o)} disabled={momento === "deshaciendo"} aria-label={`Deshacer ${cual}: vuelve a quedar pendiente`}>
          {momento === "deshaciendo" ? "Un momento…" : "Deshacer"}
        </button>
      ) : (
        <button type="button" className="boton" onClick={() => marcar(o)} disabled={momento === "marcando"} aria-label={`Marcar como hecha ${cual}`}>
          {momento === "marcando" ? "Cargando…" : "Hecha"}
        </button>
      )}
      <div role="status" className="orden__nota">
        {hecha && <p className="orden__lista"><Icono nombre="listo" tamano={20} />Se cargó la labor de hoy y se descontaron los productos.</p>}
        {hecha && avisos.map((a) => <p key={a}>{a}</p>)}
        {error && <p className="campo__error">{error}</p>}
      </div>
    </li>
  );
}
