import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAnularLabor, useLabores } from "../api/labores";
import type { Labor } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, useUnaVez } from "../ui/comunes";
import { fechaCorta, fechaRelativa } from "../util/fechas";
import { formatearSinCeros } from "../util/numeros";
import { FormLabor } from "./labores/FormLabor";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";

// Labores (RF-08 a RF-10, RF-27): cargar y ver las de los últimos 30 días. No se editan: se anulan y se vuelven a
// cargar (RN-35). Cerrar un lote (RF-34) está en la pantalla de campos.

export function Labores() {
  const [abierto, setAbierto] = useState(false);
  const [listo, setListo] = useState<string | null>(null);
  // "Cargar datos" → Labor abre el formulario, también si ya se está en Labores. La marca se borra del historial
  // enseguida, para que Atrás o recargar la página no lo vuelvan a abrir.
  const ubicacion = useLocation();
  const navegar = useNavigate();
  const pideNueva = (ubicacion.state as { nueva?: boolean } | null)?.nueva === true;
  useEffect(() => {
    if (!pideNueva) return;
    setListo(null);
    setAbierto(true);
    navegar(ubicacion.pathname, { replace: true, state: null });
  }, [pideNueva, ubicacion.key, ubicacion.pathname, navegar]);
  const [aAnular, setAAnular] = useState<Labor | null>(null);
  const consulta = useLabores();

  return (
    <>
      <Encabezado titulo="Labores" volver={{ a: "/historial", texto: "Historial" }} />
      <section className="hoja">
      {listo && <Aviso tipo="ok">{listo}</Aviso>}
      {abierto ? (
        <FormLabor
          alCancelar={() => setAbierto(false)}
          alGuardar={(l) => {
            setAbierto(false);
            setListo(`Listo: ${l.tipo.nombre.toLowerCase()} en ${l.lote.nombre}, ${formatearSinCeros(l.ha)} ha.`);
          }}
        />
      ) : (
        <button type="button" className="boton boton--principal" style={{ marginBottom: "var(--espacio)" }} onClick={() => { setListo(null); setAbierto(true); }}>
          Cargar labor
        </button>
      )}

      {consulta.isPending ? (
        <Cargando />
      ) : consulta.isError ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : consulta.data.labores.length === 0 ? (
        <p className="vacio">No hay labores cargadas en los últimos 30 días.</p>
      ) : (
        <ul className="lista" aria-label="Labores cargadas">
          {consulta.data.labores.map((l) => <ItemLabor key={l.id} labor={l} anular={() => setAAnular(l)} />)}
        </ul>
      )}
      </section>
      {aAnular && <DialogoAnular labor={aAnular} alCerrar={() => setAAnular(null)} />}
    </>
  );
}

function ItemLabor({ labor: l, anular }: { labor: Labor; anular: () => void }) {
  const yo = useYo();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const costos = yo.data && puedeVerCostos(yo.data) ? l.costos : undefined;
  return (
    <li className="lista__item">
      <div>
        <div className="lista__principal">{l.tipo.nombre} · {fechaRelativa(l.fecha)}</div>
        <div className="lista__secundario">{l.lote.campo} · {l.lote.nombre} · {formatearSinCeros(l.ha)} ha</div>
        {l.descripcion && <div className="lista__secundario">{l.descripcion}</div>}
        {l.insumos.length > 0 && (
          <div className="lista__secundario">
            {l.insumos.map((i) => `${i.producto.nombre} ${formatearSinCeros(i.cantidad_producto)} ${ETIQUETA_UNIDAD[i.producto.unidad]}`).join(" · ")}
          </div>
        )}
        {costos && (
          <div className="lista__secundario">
            {/* Sin nada costeado todavía, un "US$ 0" se leería como costo real: solo se avisa que falta. */}
            {!(costos.costo_incompleto && Number(costos.costo_total_usd) === 0) && (
              <>US$ {formatearSinCeros(costos.costo_total_usd)} · US$ {formatearSinCeros(costos.costo_total_ha_usd)} por ha</>
            )}
            {costos.costo_incompleto && <>{Number(costos.costo_total_usd) === 0 ? "" : " · "}<span className="etiqueta">Costo incompleto</span></>}
          </div>
        )}
        <div className="lista__secundario">{l.creado_por.nombre ?? "otra persona"} · {l.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
      </div>
      {l.puede_anular && (
        <button type="button" className="boton boton--chico boton--peligro" onClick={anular} aria-label={`Anular ${l.tipo.nombre.toLowerCase()} del ${fechaCorta(l.fecha)} en ${l.lote.nombre}`}>
          Anular
        </button>
      )}
    </li>
  );
}

function DialogoAnular({ labor, alCerrar }: { labor: Labor; alCerrar: () => void }) {
  const [motivo, setMotivo] = useState("");
  const anular = useAnularLabor();
  const unaVez = useUnaVez();

  const confirmar = () =>
    unaVez(async () => {
      try {
        // Un motivo en blanco va nulo, nunca vacío.
        await anular.mutateAsync({ id: labor.id, motivo: motivo.trim() || null });
        alCerrar();
      } catch {
        /* el error se muestra abajo */
      }
    });

  return (
    <Dialogo titulo={`¿Anular ${labor.tipo.nombre.toLowerCase()} del ${fechaCorta(labor.fecha)} en ${labor.lote.nombre}?`} alCerrar={alCerrar} bloqueado={anular.isPending}>
      <p className="suave">No se borra: queda registrada como anulada, con quién y cuándo. Se devuelve el stock de los insumos y se revierte el costo. Para corregirla, anulala y volvé a cargarla.</p>
      {anular.isError && <Aviso tipo="error">{anular.error.message}</Aviso>}
      <div className="campo">
        <label htmlFor="motivo-anular-labor">Motivo (opcional)</label>
        <input id="motivo-anular-labor" value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Por ejemplo: me equivoqué de lote" />
      </div>
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar} disabled={anular.isPending}>Volver</button>
        <button type="button" className="boton boton--principal boton--peligro" onClick={() => void confirmar()} disabled={anular.isPending}>
          {anular.isPending ? "Anulando…" : "Anular"}
        </button>
      </div>
    </Dialogo>
  );
}
