import { falloSinDatos } from "../api/consultas";
import { Link } from "react-router-dom";
import { useLabores } from "../api/labores";
import type { Labor } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { FiltroActivo, useFiltro } from "../ui/filtro";
import { Icono } from "../ui/iconos";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, fechaRelativa } from "../util/fechas";
import { formatearSinCeros } from "../util/numeros";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";

// Labores (RF-08 a RF-10, RF-27): las de los últimos 30 días; cada una lleva a su detalle, donde se anula. Se cargan
// en /labores/nueva. No se editan: se anulan y se vuelven a cargar (RN-35). Cerrar un lote (RF-34) está en campos.

export function Labores() {
  const consulta = useLabores();
  const volver = useVolver({ a: "/historial", texto: "Historial" });
  const origen = useOrigen();
  const yo = useYo();
  // Solo quien ve costos filtra por costo incompleto (RB-18): es la alerta de Inicio que solo ve él.
  const [filtro, quitarFiltro] = useFiltro(["costo-incompleto"] as const, !!yo.data && puedeVerCostos(yo.data));
  const labores = (consulta.data?.labores ?? []).filter((l) => !filtro || l.costos?.costo_incompleto);

  return (
    <>
      <Encabezado titulo="Labores" volver={volver} />
      {filtro && <FiltroActivo texto="Solo las labores con costo incompleto" alQuitar={quitarFiltro} />}
      <section className="hoja">
      <Link className="boton boton--principal" style={{ marginBottom: "0.5rem" }} to="/labores/nueva" state={origen()}>
        Cargar labor
      </Link>

      {consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : labores.length === 0 ? (
        <p className="vacio">{filtro ? "No hay labores con costo incompleto." : "No hay labores cargadas en los últimos 30 días."}</p>
      ) : (
        <ul className="lista" aria-label="Labores cargadas">
          {labores.map((l) => <ItemLabor key={l.id} labor={l} />)}
        </ul>
      )}
      </section>
    </>
  );
}

/** Cada labor lleva a su detalle, donde se anula (RF-13). */
function ItemLabor({ labor: l }: { labor: Labor }) {
  const yo = useYo();
  const origen = useOrigen();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const costos = yo.data && puedeVerCostos(yo.data) ? l.costos : undefined;
  return (
    <li>
      <Link className="lista__item lista__enlace" to={`/labores/${l.id}`} state={origen()} aria-label={`${l.tipo.nombre} del ${fechaCorta(l.fecha)} en ${l.lote.nombre}`}>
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
            {costos.costo_incompleto && <>{Number(costos.costo_total_usd) === 0 ? "" : " · "}<span className="etiqueta etiqueta--atencion">Costo incompleto</span></>}
          </div>
        )}
        <div className="lista__secundario">{l.creado_por.nombre ?? "otra persona"} · {l.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
      </div>
      <Icono nombre="seguir" tamano={22} />
      </Link>
    </li>
  );
}
