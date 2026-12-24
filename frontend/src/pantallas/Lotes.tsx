import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { falloSinDatos } from "../api/consultas";
import { useGastoDeLotes } from "../api/gastos";
import { useLaboresDelAnio } from "../api/labores";
import type { GastoCiclo, Labor } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { FiltroActivo, useFiltro } from "../ui/filtro";
import { sinCostoTodavia } from "../ui/gasto";
import { Icono } from "../ui/iconos";
import { aComparar, comparables, cultivoDelLote, estadoDelLote, lotesDe, tieneCultivo, type LoteDeCampo } from "../ui/lotes";
import { primeraMayuscula } from "../ui/ordenes";
import { surcoDe } from "../ui/surco";
import { useOrigen } from "../ui/volver";
import { fechaRelativa, hoy } from "../util/fechas";
import { formatearImporte, formatearSinCeros, sumarTextos } from "../util/numeros";

// Lotes (RF-44, rediseño del 24/12/2026): una ficha por lote, para entrar a cada uno. Cargar, editar y archivar campos y
// lotes sigue en Más > Campos y lotes.

const VER = [["con-cultivo", "Con cultivo"], ["preparacion", "En preparación"]] as const;

export function Lotes() {
  const consulta = useCampos(false);
  return (
    <>
      <Encabezado titulo="Lotes" detalle={consulta.data && consulta.data.campos.length > 0 ? resumen(lotesDe(consulta.data.campos)) : undefined} />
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
  const cultivo = useSearchParams()[0].get("cultivo");
  const navegar = useNavigate();
  const { state } = useLocation();
  const origen = useOrigen();
  const gasto = useGastoDeLotes(lotes, verCostos);
  const hoyAr = hoy();
  const labores = useLaboresDelAnio(hoyAr);
  const ultima = new Map<string, Labor>();
  for (const l of labores.data?.labores ?? []) {
    const antes = ultima.get(l.lote.id);
    if (!antes || l.fecha > antes.fecha || (l.fecha === antes.fecha && l.creado_en > antes.creado_en)) ultima.set(l.lote.id, l);
  }

  const delCultivo = cultivo ? lotes.filter((l) => tieneCultivo(l) && l.ciclo.cultivo?.id === cultivo) : [];
  const vistos = (delCultivo.length > 0 ? delCultivo : lotes.filter((l) => ver === null || tieneCultivo(l) === (ver === "con-cultivo")))
    // Primero los sembrados; adentro de cada grupo queda el orden de los campos.
    .map((l, n) => ({ l, n })).sort((a, b) => Number(tieneCultivo(b.l)) - Number(tieneCultivo(a.l)) || a.n - b.n).map(({ l }) => l);
  const comparar = comparables(vistos)[0];

  if (lotes.length === 0) {
    return <section className="hoja"><p className="vacio">Los campos todavía no tienen lotes. Se agregan en Más, en "Campos y lotes".</p></section>;
  }
  return (
    <>
      {delCultivo.length > 0 ? <FiltroActivo texto={`Solo ${cultivoDelLote(delCultivo[0]).toLowerCase()}`} alQuitar={quitar} /> : (
        <div className="solapas" role="group" aria-label="Qué lotes ver">
          <button type="button" className={`boton${ver === null ? " boton--elegido" : ""}`} aria-pressed={ver === null} onClick={quitar}>Todos</button>
          {VER.map(([valor, texto]) => (
            <button key={valor} type="button" className={`boton${ver === valor ? " boton--elegido" : ""}`} aria-pressed={ver === valor}
              onClick={() => navegar(`/lotes?ver=${valor}`, { replace: true, state })}>{texto}</button>
          ))}
        </div>
      )}
      {vistos.length === 0 ? (
        <section className="hoja"><p className="vacio">{ver === "preparacion" ? "No hay lotes en preparación: están todos sembrados." : "Todavía no hay lotes sembrados."}</p></section>
      ) : (
        <ul className="fichas ancho" aria-label="Lotes">
          {vistos.map((l) => <Ficha key={l.id} lote={l} gasto={gasto.porLote.get(l.id)} verCostos={verCostos && !gasto.isPending && !gasto.error} ultima={ultima.get(l.id)} sabeLabores={!!labores.data} hoyAr={hoyAr} />)}
        </ul>
      )}
      {comparar && comparar.lotes.length > 1 && (
        <Link className="boton boton--ancho" to={aComparar(comparar)} state={origen()}>
          Comparar los lotes de {comparar.cultivo.nombre.toLowerCase()}<Icono nombre="seguir" tamano={18} />
        </Link>
      )}
    </>
  );
}

function Ficha({ lote: l, gasto, verCostos, ultima, sabeLabores, hoyAr }: {
  lote: LoteDeCampo; gasto?: GastoCiclo; verCostos: boolean; ultima?: Labor; sabeLabores: boolean; hoyAr: string;
}) {
  const origen = useOrigen();
  const costo = !verCostos || !gasto ? null
    : sinCostoTodavia(gasto.total_usd, gasto.incompletas) ? "Sin costo todavía"
    : gasto.total_ha_usd && Number(gasto.total_usd) > 0 ? `${formatearImporte(gasto.total_ha_usd, "USD")}/ha` : null;
  return (
    <li>
      <Link className="lote-ficha" to={`/lotes/${encodeURIComponent(l.id)}`} state={origen()}
        aria-label={`${l.nombre}, ${l.campo}, ${formatearSinCeros(l.ha_limpias)} ha. ${estadoDelLote(l)}${costo ? `. ${costo}` : ""}`}>
        <span className="lote-ficha__cabeza">
          <span className="chapa"><span className={`punto surco--${surcoDe(l)}`} aria-hidden="true" />{cultivoDelLote(l)}</span>
          <span className="flecha"><Icono nombre="seguir" /></span>
        </span>
        <strong className="lote-ficha__nombre">{l.nombre}</strong>
        <span className="lote-ficha__donde">{l.campo} · {formatearSinCeros(l.ha_limpias)}&nbsp;ha</span>
        {costo && <span className="lote-ficha__costo numero">{costo}</span>}
        {sabeLabores && <small>{ultima ? `${primeraMayuscula(fechaRelativa(ultima.fecha, hoyAr))} · ${ultima.tipo.nombre}` : "Sin labores todavía"}</small>}
      </Link>
    </li>
  );
}
