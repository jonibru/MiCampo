import { useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { falloSinDatos } from "../api/consultas";
import { useGastoDeLotes } from "../api/gastos";
import { useLaboresDelAnio } from "../api/labores";
import type { GastoCiclo, Labor } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { FiltroActivo, useFiltro } from "../ui/filtro";
import { sinCostoTodavia } from "../ui/gasto";
import { cultivoDelLote, estadoDelLote, lotesDe, tieneCultivo, type LoteDeCampo } from "../ui/lotes";
import { Icono } from "../ui/iconos";
import { surcoDe } from "../ui/surco";
import { useOrigen, type Origen } from "../ui/volver";
import { hoy } from "../util/fechas";
import { coincide } from "../util/texto";
import { enTotal, formatearSinCeros, porHa, sumarTextos } from "../util/numeros";

// Lotes (RF-44, rediseño del 24/12/2026): una ficha por lote, para entrar a cada uno. Cargar, editar y archivar campos y
// lotes sigue en Más > Campos y lotes.

/** Con estos o menos se ven todos juntos: no hace falta buscar. */
const POCOS = 6;

const VER = [["con-cultivo", "Con cultivo"], ["preparacion", "En preparación"]] as const;

// Por campo siempre está cada lote en el mismo lugar y se lo encuentra de memoria (pedido del 24/12/2026): cada campo con sus
// lotes debajo, todo por nombre. Los otros dos se eligen y van en la dirección, como el filtro. Por costo, solo quien ve costos (RB-18).
const ORDENES = [["campo", "Ordenar por campo"], ["actividad", "Ordenar por actividad"], ["costo", "Ordenar por costo por ha"]] as const;
type Orden = (typeof ORDENES)[number][0];

/** El alfabeto con los números como números: "Lote 2" antes que "Lote 10". */
const comparar = new Intl.Collator("es", { numeric: true, sensitivity: "base" }).compare;
const porCampo = (a: LoteDeCampo, b: LoteDeCampo) => comparar(a.campo, b.campo) || comparar(a.nombre, b.nombre);

export function Lotes() {
  const consulta = useCampos(false);
  // Como el Historial: es una sección de la barra y solo muestra "Volver" si se llegó desde otra pantalla (Inicio).
  const volver = (useLocation().state as { de?: Origen } | null)?.de;
  return (
    <>
      <Encabezado titulo="Lotes" volver={volver} detalle={consulta.data && consulta.data.campos.length > 0 ? resumen(lotesDe(consulta.data.campos)) : undefined} />
      {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? <AvisoReintentar consulta={consulta} /> : consulta.data.campos.length === 0 ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay campos cargados.</p>
          <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>El dueño los crea en Más, en "Campos y lotes".</p>
        </section>
      ) : <Fichas lotes={lotesDe(consulta.data.campos)} />}
    </>
  );
}

const resumen = (lotes: LoteDeCampo[]) =>
  lotes.length === 0 ? "Sin lotes todavía" : `${lotes.length} ${lotes.length === 1 ? "lote" : "lotes"} · ${formatearSinCeros(sumarTextos(lotes.map((l) => l.ha_limpias)))} ha limpias`;

function Fichas({ lotes }: { lotes: LoteDeCampo[] }) {
  const yo = useYo();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const [ver, quitar] = useFiltro(VER.map(([v]) => v));
  const [parametros, setParametros] = useSearchParams();
  const cultivo = parametros.get("cultivo");
  // Lo escrito va también en la dirección: al volver de un lote, la lista sigue igual.
  const [buscado, setBuscado] = useState(parametros.get("buscar") ?? "");
  const { state } = useLocation();
  const gasto = useGastoDeLotes(lotes, verCostos);
  const hoyAr = hoy();
  const labores = useLaboresDelAnio(hoyAr);
  const ultima = new Map<string, Labor>();
  for (const l of labores.data?.labores ?? []) {
    const antes = ultima.get(l.lote.id);
    if (!antes || l.fecha > antes.fecha || (l.fecha === antes.fecha && l.creado_en > antes.creado_en)) ultima.set(l.lote.id, l);
  }

  const delCultivo = cultivo ? lotes.filter((l) => tieneCultivo(l) && l.ciclo.cultivo?.id === cultivo) : [];
  const ordenes = ORDENES.filter(([o]) => o !== "costo" || verCostos);
  const orden: Orden = ordenes.find(([o]) => o === parametros.get("orden"))?.[0] ?? "campo";
  const cambiar = (clave: string, valor: string | null) => {
    const nuevos = new URLSearchParams(parametros);
    if (valor === null) nuevos.delete(clave); else nuevos.set(clave, valor);
    setParametros(nuevos, { replace: true, state });
  };
  // Arriba lo último que se hizo, o lo que más lleva gastado por ha; los que no tienen, al final y por campo.
  const actividad = (l: LoteDeCampo) => { const u = ultima.get(l.id); return u ? `${u.fecha} ${u.creado_en}` : ""; };
  const gastado = (l: LoteDeCampo) => Number(gasto.porLote.get(l.id)?.total_ha_usd ?? 0);
  // Hasta que llega el dato no se muestran: si no, los lotes cambiarían de lugar debajo del dedo.
  const esperando = orden === "actividad" ? labores.isPending : orden === "costo" && gasto.isPending;
  const sinDato = orden === "actividad" ? labores.isError && !labores.data : orden === "costo" && !!gasto.error;
  const juntos = sinDato || orden === "campo";
  const elegidos = delCultivo.length > 0 ? delCultivo : lotes.filter((l) => ver === null || tieneCultivo(l) === (ver === "con-cultivo"));
  const vistos = elegidos.filter((l) => coincide(`${l.nombre} ${l.campo}`, buscado))
    .sort((a, b) => (juntos ? 0 : orden === "actividad" ? actividad(b).localeCompare(actividad(a)) : gastado(b) - gastado(a)) || porCampo(a, b));
  const campos = [...new Set(vistos.map((l) => l.campo))];

  const ficha = (l: LoteDeCampo) => (
    <Ficha key={l.id} lote={l} gasto={gasto.porLote.get(l.id)} verCostos={verCostos && !gasto.isPending && !gasto.error}
      conTotal={orden === "costo"} conCampo={!juntos} />
  );

  if (lotes.length === 0) {
    return <section className="hoja"><p className="vacio">Los campos todavía no tienen lotes. Se agregan en Más, en "Campos y lotes".</p></section>;
  }
  return (
    <>
      {lotes.length > POCOS && (
        <div className="campo lotes__buscar">
          <label className="solo-lector" htmlFor="lotes-buscar">Buscar un lote</label>
          <Icono nombre="buscar" tamano={22} />
          <input id="lotes-buscar" type="search" autoComplete="off" placeholder="Buscar un lote o un campo" value={buscado}
            onChange={(e) => { setBuscado(e.target.value); cambiar("buscar", e.target.value.trim() || null); }} />
        </div>
      )}
      {delCultivo.length > 0 ? <FiltroActivo texto={`Solo ${cultivoDelLote(delCultivo[0]).toLowerCase()}`} alQuitar={quitar} /> : (
        <div className="solapas" role="group" aria-label="Qué lotes ver">
          <button type="button" className={`boton${ver === null ? " boton--elegido" : ""}`} aria-pressed={ver === null} onClick={quitar}>Todos</button>
          {VER.map(([valor, texto]) => (
            <button key={valor} type="button" className={`boton${ver === valor ? " boton--elegido" : ""}`} aria-pressed={ver === valor}
              onClick={() => cambiar("ver", valor)}>{texto}</button>
          ))}
        </div>
      )}
      {vistos.length > 1 && (
        <select className="ordenar" aria-label="Cómo ordenar los lotes" value={orden} onChange={(e) => cambiar("orden", e.target.value === "campo" ? null : e.target.value)}>
          {ordenes.map(([valor, texto]) => <option key={valor} value={valor}>{texto}</option>)}
        </select>
      )}
      {sinDato && <Aviso tipo="atencion">No se pudo cargar {orden === "costo" ? "el costo" : "lo último que se hizo"}: los lotes están por campo.</Aviso>}
      {vistos.length === 0 && elegidos.length > 0 ? (
        <section className="hoja" role="status"><p className="vacio" style={{ paddingBottom: 0 }}>No hay ningún lote con ese nombre{(ver !== null || delCultivo.length > 0) && " entre los que elegiste"}.</p></section>
      ) : vistos.length === 0 ? (
        <section className="hoja"><p className="vacio">{ver === "preparacion" ? "No hay lotes en preparación: están todos sembrados." : "Todavía no hay lotes sembrados."}</p></section>
      ) : esperando ? <Cargando /> : juntos ? campos.map((campo) => {
        const suyos = vistos.filter((l) => l.campo === campo);
        return (
          <section key={campo} className="campo-lotes ancho" aria-label={campo}>
            <h2>{campo}<small>{resumen(suyos)}</small></h2>
            <ul className="fichas">{suyos.map(ficha)}</ul>
          </section>
        );
      }) : <ul className="fichas ancho" aria-label="Lotes">{vistos.map(ficha)}</ul>}
    </>
  );
}

function Ficha({ lote: l, gasto, verCostos, conTotal, conCampo }: {
  lote: LoteDeCampo; gasto?: GastoCiclo; verCostos: boolean; conTotal: boolean; conCampo: boolean;
}) {
  const origen = useOrigen();
  // Ordenados por costo, debajo del costo por ha va el total.
  const total = conTotal && verCostos && gasto && Number(gasto.total_usd) > 0 ? enTotal(gasto.total_usd) : null;
  const costo = !verCostos || !gasto ? null
    : sinCostoTodavia(gasto.total_usd, gasto.incompletas) ? "Sin costo todavía"
    : gasto.total_ha_usd && Number(gasto.total_usd) > 0 ? porHa(gasto.total_ha_usd) : null;
  return (
    <li>
      <Link className="lote-ficha" to={`/lotes/${encodeURIComponent(l.id)}`} state={origen()}
        aria-label={`${l.nombre}, ${l.campo}, ${formatearSinCeros(l.ha_limpias)} ha. ${estadoDelLote(l)}${costo ? `. ${costo}` : ""}${total ? `. ${total} en total` : ""}`}>
        <span className="lote-ficha__cabeza">
          <strong className="lote-ficha__nombre">{l.nombre}</strong>
          <span className="lote-ficha__ha">{formatearSinCeros(l.ha_limpias)}&nbsp;ha</span>
        </span>
        {conCampo && <span className="lote-ficha__donde">{l.campo}</span>}
        <span className="lote-ficha__estado"><span className={`punto surco--${surcoDe(l)}`} aria-hidden="true" />{cultivoDelLote(l)}</span>
        {costo && <span className="lote-ficha__costo numero">{costo}</span>}
        {total && <span className="lote-ficha__donde numero">Total {total}</span>}
      </Link>
    </li>
  );
}
