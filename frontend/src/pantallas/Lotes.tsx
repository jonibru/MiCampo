import { falloSinDatos } from "../api/consultas";
import { Link } from "react-router-dom";
import { useCampos } from "../api/campos";
import type { Campo, Lote } from "../api/tipos";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { Icono } from "../ui/iconos";
import { surcoDe } from "../ui/surco";
import { useOrigen } from "../ui/volver";
import { fechaCorta } from "../util/fechas";
import { formatearSinCeros, sumarTextos } from "../util/numeros";

// Lotes (RF-44, F4): los lotes de cada campo, para entrar al de cada uno y ver lo que se hizo. Cargar, editar y
// archivar campos y lotes sigue en Más > Campos y lotes.

/** Cultivo y desde cuándo, o en qué está el lote si todavía no se sembró. */
export function estadoDelLote(lote: Pick<Lote, "ciclo">): string {
  const c = lote.ciclo;
  if (!c) return "Sin ciclo";
  if (c.estado === "en_preparacion") return "En preparación";
  return `${c.cultivo?.nombre ?? c.nombre} · desde ${fechaCorta(c.fecha_inicio)}`;
}

export function Lotes() {
  const consulta = useCampos(false);
  return (
    <>
      <Encabezado titulo="Lotes" detalle="Tocá un lote para ver lo que se hizo en él" />
      {consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : consulta.data.campos.length === 0 ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay campos cargados.</p>
          <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>El dueño los crea en Más, en "Campos y lotes".</p>
        </section>
      ) : (
        <div className="tablero">{consulta.data.campos.map((c) => <CampoConLotes key={c.id} campo={c} />)}</div>
      )}
    </>
  );
}

function CampoConLotes({ campo }: { campo: Campo }) {
  const origen = useOrigen();
  const total = sumarTextos(campo.lotes.map((l) => l.ha_limpias));
  return (
    <section className="campo-lotes" aria-label={`Campo ${campo.nombre}`}>
      <header className="campo-lotes__cabeza">
        <h2 className="campo-lotes__nombre">{campo.nombre}</h2>
        <span className="campo-lotes__resumen">
          {campo.lotes.length === 0 ? "Sin lotes" : `${campo.lotes.length} ${campo.lotes.length === 1 ? "lote" : "lotes"} · ${formatearSinCeros(total)} ha`}
        </span>
      </header>
      {campo.lotes.length === 0 ? (
        <p className="suave campo-lotes__vacio">Este campo todavía no tiene lotes.</p>
      ) : (
        <ul className="lista" aria-label={`Lotes de ${campo.nombre}`}>
          {campo.lotes.map((l) => (
            <li key={l.id}>
              <Link className="lote-fila" to={`/lotes/${encodeURIComponent(l.id)}`} state={origen()}
                aria-label={`${l.nombre}, ${campo.nombre}, ${formatearSinCeros(l.ha_limpias)} ha. ${estadoDelLote(l)}`}>
                <span className={`surco surco--${surcoDe(l)}`} aria-hidden="true" />
                <span className="lote-fila__textos">
                  <strong>{l.nombre}</strong>
                  <span className="lista__secundario">{estadoDelLote(l)}</span>
                </span>
                <strong className="lote-opcion__ha">{formatearSinCeros(l.ha_limpias)} ha</strong>
                <span className="flecha"><Icono nombre="seguir" tamano={22} /></span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
