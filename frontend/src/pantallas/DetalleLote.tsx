import { falloSinDatos } from "../api/consultas";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useCampos } from "../api/campos";
import { ErrorApi } from "../api/cliente";
import { useGastoLote } from "../api/gastos";
import { useHistorialLote } from "../api/lotes";
import { faltaMedir, hayCargasDesde, mmDesde, mmPorDia, nombreZonas, useLluviasDelAnio } from "../api/lluvias";
import type { CargaDeLote, GastoCiclo, HistorialLote, Labor } from "../api/tipos";
import { puedeVerCostos, puedeVerTodo, useYo } from "../sesion";
import { AvisoAnulada } from "../ui/AnularCarga";
import { IvaAparte } from "../ui/iva";
import { Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar, Dato } from "../ui/Dato";
import { Plegable } from "../ui/Plegable";
import { AvisoIncompletas, GastoPorTipo, PendientesDeCosto, sinCostoTodavia } from "../ui/gasto";
import { Icono } from "../ui/iconos";
import { aComparar, comparables, cultivoDelLote, lotesDe, tieneCultivo } from "../ui/lotes";
import { primeraMayuscula } from "../ui/ordenes";
import { surcoDe } from "../ui/surco";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, fechaLarga, fechaRelativa, hoy } from "../util/fechas";
import { enTotal, formatearMm, formatearSinCeros, porHa, sumarTextos } from "../util/numeros";
import { diaTitulo, ha, ItemDesmonte, ItemLabor, ItemLluvia, ItemSilobolsa, silobolsaAnulada } from "./Historial";
import { ItemGrano, granoAnulado } from "./historial/ItemGrano";
import { CosechaDelLote } from "./CosechaDelLote";
import { SilobolsasDelLote } from "./SilobolsasDelLote";
import { primeraSiembra } from "./Analisis";

// Detalle de un lote (RF-44, F4): sus números de un vistazo, los datos, el gasto (solo para quien ve costos, RB-18), lo que
// ayuda a decidir y lo que se hizo, de lo más nuevo a lo más viejo. Las lluvias son las de su zona y la
// general; si no tiene zona, las de todo el establecimiento (RF-35).

export function DetalleLote() {
  const { id = "" } = useParams();
  const volver = useVolver({ a: "/lotes", texto: "Lotes" });
  const consulta = useHistorialLote(id);
  const consultas = useQueryClient();
  const yo = useYo();
  const [anulada, setAnulada] = useState<string | null>(null);
  const hoyAr = hoy();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  if (consulta.isPending) return <><Encabezado titulo="Lote" volver={volver} /><Cargando /></>;
  if (falloSinDatos(consulta)) {
    const noExiste = consulta.error instanceof ErrorApi && consulta.error.estado === 404;
    return (
      <>
        <Encabezado titulo="Lote" volver={volver} />
        <AvisoReintentar consulta={consulta} sinBoton={noExiste} />
      </>
    );
  }

  const { lote, cargas } = consulta.data;
  const dias = new Map<string, CargaDeLote[]>();
  for (const c of cargas) dias.set(c.fecha, [...(dias.get(c.fecha) ?? []), c]);
  // Lo que se anula desde acá cambia lo que se ve: se vuelve a pedir en vez de sacar la fila a mano.
  const alAnular = (texto: string) => { setAnulada(texto); void consultas.invalidateQueries({ queryKey: ["lotes"] }); };

  return (
    <>
      <Encabezado titulo={lote.nombre} detalle={lote.campo} volver={volver} />
      <Numeros lote={lote} cargas={cargas} hoyAr={hoyAr} />

      <div className="dos-columnas">
      <div>
      {verCostos && <GastoDelLote id={lote.id} cargas={cargas} />}
      <section className="hoja" aria-label="Datos del lote">
        <p style={{ margin: "0 0 0.625rem" }}><span className="chapa"><span className={`punto surco--${surcoDe(lote)}`} aria-hidden="true" />{cultivoDelLote(lote)}</span></p>
        <dl className="datos">
          <dt>Hectáreas limpias</dt><dd>{formatearSinCeros(lote.ha_limpias)} ha</dd>
          {Number(lote.ha_monte) > 0 && <><dt>De monte</dt><dd>{formatearSinCeros(lote.ha_monte)} ha</dd></>}
          {tieneCultivo(lote) && <><dt>Ciclo</dt><dd>{lote.ciclo.nombre}</dd></>}
          {lote.ciclo && <><dt>Desde</dt><dd>{fechaCorta(lote.ciclo.fecha_inicio, hoyAr)}</dd></>}
          {nombreZonas(lote) && <><dt>Zona de lluvia</dt><dd>{primeraMayuscula(nombreZonas(lote))}</dd></>}
        </dl>
      </section>

      <CosechaDelLote id={lote.id} sembrado={tieneCultivo(lote)} verMargen={!!yo.data && puedeVerTodo(yo.data)} />
      <SilobolsasDelLote id={lote.id} />
      <Planificacion lote={lote} verMargen={!!yo.data && puedeVerTodo(yo.data)} />
      </div>

      <section className="hoja" aria-label="Historial del lote">
        <h2 className="hoja__titulo">Lo que se hizo</h2>
        <p className="suave" style={{ marginTop: 0 }}>El último año, con las lluvias.</p>
        <AgregarLaboreo id={lote.id} />
        {anulada && <AvisoAnulada texto={anulada} />}
        {cargas.length === 0 ? (
          <p className="vacio" style={{ paddingBottom: 0 }}>Este lote todavía no tiene cargas en el último año.</p>
        ) : (
          [...dias].map(([fecha, delDia]) => (
            <div key={fecha} className="historial__dia">
              <h3 className="historial__fecha">{diaTitulo(fecha, hoyAr)}</h3>
              <ul className="lista" aria-label={`Cargas del ${fechaLarga(fecha, hoyAr)}`}>
                {delDia.map((c) => {
                  switch (c.tipo) {
                    case "labor": return <ItemLabor key={`l-${c.labor.id}`} labor={c.labor} />;
                    case "lluvia": return <ItemLluvia key={`ll-${c.lluvia.id}`} lluvia={c.lluvia} alAnular={() => alAnular(`Listo: anulaste los ${formatearMm(c.lluvia.mm)} mm del ${fechaCorta(c.lluvia.fecha)}.`)} />;
                    case "silobolsa": return <ItemSilobolsa key={`s-${c.silobolsa.id}`} silobolsa={c.silobolsa} alAnular={() => alAnular(silobolsaAnulada(c.silobolsa))} />;
                    case "grano": return <ItemGrano key={`g-${c.grano.id}`} grano={c.grano} alAnular={() => alAnular(granoAnulado(c.grano))} />;
                    case "desmonte": return <ItemDesmonte key={`d-${c.desmonte.id}`} desmonte={c.desmonte} alAnular={() => alAnular(`Listo: anulaste el desmonte de ${ha(c.desmonte.ha)} en ${c.desmonte.lote.nombre}. Las ha vuelven a ser de monte.`)} />;
                  }
                })}
              </ul>
            </div>
          ))
        )}
      </section>
      </div>
    </>
  );
}

/** La carga con este lote ya elegido. En un campo archivado no se ofrece: el lote no está en la lista de la carga. */
function AgregarLaboreo({ id }: { id: string }) {
  const origen = useOrigen();
  const campos = useCampos();
  if (campos.data && !lotesDe(campos.data.campos).some((l) => l.id === id)) return null;
  return (
    <p style={{ marginTop: 0 }}>
      <Link className="boton boton--principal" to={`/labores/nueva?lote=${encodeURIComponent(id)}`} state={origen()}>Agregar laboreo</Link>
    </p>
  );
}

/** La última lluvia y la de este cultivo. Lo gastado va una sola vez, en su tarjeta (29/12/2026). */
function Numeros({ lote, cargas, hoyAr }: { lote: HistorialLote["lote"]; cargas: CargaDeLote[]; hoyAr: string }) {
  const lluvias = useLluviasDelAnio(hoyAr);
  const ultima = mmPorDia(lluvias.data, lote).filter((d) => Number(d.mm) > 0).sort((a, b) => b.fecha.localeCompare(a.fecha))[0];
  const delCiclo = cargas.flatMap((c) => (c.tipo === "labor" && c.labor.ciclo.id === lote.ciclo?.id ? [c.labor] : []));
  const siembra = tieneCultivo(lote) ? primeraSiembra(delCiclo) : undefined;
  const falta = siembra ? faltaMedir(lluvias.data, siembra.fecha, lote) : "";
  const datos: ({ rotulo: string; valor: string; nota: string } | false | undefined)[] = [
    ultima && { rotulo: "Última lluvia", valor: `${formatearMm(ultima.mm)} mm`, nota: primeraMayuscula(fechaRelativa(ultima.fecha, hoyAr)) },
    siembra && lluvias.data && { rotulo: "Lluvia desde la siembra", ...(hayCargasDesde(lluvias.data, siembra.fecha, lote)
      ? { valor: `${formatearMm(mmDesde(lluvias.data, siembra.fecha, lote))} mm`, nota: `Desde el ${fechaCorta(siembra.fecha, hoyAr)}${falta && `. ${falta}`}` }
      : { valor: "Sin cargar", nota: `Sin lluvias cargadas desde el ${fechaCorta(siembra.fecha, hoyAr)}` }) },
  ];
  const lluvia = datos.filter((d) => !!d);
  if (lluvia.length === 0) return null;
  return (
    <div className="tarjetas" role="group" aria-label="El lote en números">
      {lluvia.map((d) => (
        <div key={d.rotulo} className="dato dato--lluvia">
          <span className="dato__rotulo">{d.rotulo}</span><span className="dato__valor numero">{d.valor}</span><span className="dato__nota">{d.nota}</span>
        </div>
      ))}
    </div>
  );
}

/** Lo que ayuda a decidir sobre este lote. Acá entra también su margen (Números), cuando esté. */
function Planificacion({ lote, verMargen }: { lote: HistorialLote["lote"]; verMargen: boolean }) {
  const origen = useOrigen();
  const campos = useCampos();
  const grupo = comparables(lotesDe(campos.data?.campos ?? [])).find((g) => g.lotes.length > 1 && g.lotes.some((l) => l.id === lote.id));
  return (
    <section className="hoja" aria-label="Planificación">
      <h2 className="hoja__titulo">Planificación</h2>
      <div className="pila">
        {/* Un solo botón (29/12/2026): con cultivo, a la cuenta de este lote; sin cultivo, a probar cuánto dejaría uno acá. */}
        {verMargen && <Link className="boton" to={lote.ciclo?.cultivo ? `/cuanto-me-deja/${encodeURIComponent(lote.id)}` : `/cuanto-me-deja?lote=${encodeURIComponent(lote.id)}`} state={origen()}>Cuentas de rendimiento<Icono nombre="seguir" tamano={18} /></Link>}
        <Link className="boton" to={`/aplicacion?lote=${encodeURIComponent(lote.id)}`} state={origen()}>Calcular aplicación<Icono nombre="seguir" tamano={18} /></Link>
        {grupo && <Link className="boton" to={aComparar(grupo, lote.id)} state={origen()}>Comparar los lotes de {grupo.cultivo.nombre.toLowerCase()}<Icono nombre="seguir" tamano={18} /></Link>}
      </div>
    </section>
  );
}

/**
 * Cuánto se lleva gastado en el ciclo del lote (RN-10, RN-18), por ha y en total; en qué se fue se abre al tocarlo, y cada tipo de labor
 * muestra las suyas (29/12/2026). Solo para quien ve costos: el backend lo exige (RB-18).
 */
function GastoDelLote({ id, cargas }: { id: string; cargas: CargaDeLote[] }) {
  const consulta = useGastoLote(id, true);
  const ciclo = consulta.data?.ciclos[0];
  return (
    <section className="hoja" aria-label="Gasto del lote">
      <h2 className="hoja__titulo">Gasto del lote</h2>
      <Dato consulta={consulta} alto={2}>
        {!ciclo ? <p className="suave" style={{ margin: 0 }}>Todavía no hay labores en este lote, así que no hay gasto para mostrar.</p>
          : <GastoDelCiclo ciclo={ciclo} labores={cargas.flatMap((c) => (c.tipo === "labor" && c.labor.ciclo.id === ciclo.id ? [c.labor] : []))} />}
      </Dato>
    </section>
  );
}

function GastoDelCiclo({ ciclo, labores }: { ciclo: GastoCiclo; labores: Labor[] }) {
  const sinCosto = sinCostoTodavia(ciclo.total_usd, ciclo.incompletas);
  return (
    <>
      <p className="suave" style={{ marginTop: 0 }}>{ciclo.estado === "cerrado" ? `Último ciclo: ${ciclo.nombre}` : ciclo.estado === "abierto" ? ciclo.nombre : "Ciclo en preparación"}</p>
      <Plegable cabeza={<span className="gasto__cabeza">
        <span className="gasto__principal">{sinCosto ? "Sin costo todavía" : ciclo.total_ha_usd ? porHa(ciclo.total_ha_usd) : enTotal(ciclo.total_usd)}</span>
        <span className="gasto__secundario">{!sinCosto && ciclo.total_ha_usd ? `${enTotal(ciclo.total_usd)} en total` : "Ver el detalle"}</span>
      </span>}>
        {!sinCosto && (
          <dl className="datos">
            <dt>Servicios</dt><dd>{enTotal(ciclo.servicios_usd)}</dd>
            <dt className="datos__junto">Insumos</dt><dd className="datos__junto">{enTotal(ciclo.insumos_usd)}</dd>
          </dl>
        )}
        <IvaAparte iva={ciclo.iva} />
        <GastoPorTipo lista={ciclo.por_labor} labores={labores} />
        <PendientesDeCosto pendientes={ciclo.pendientes} />
        {ciclo.desmontes.length > 0 && (
          <p className="suave" style={{ marginBottom: 0 }}>
            Aparte, no suma al lote: desmonte de {formatearSinCeros(sumarTextos(ciclo.desmontes.map((d) => d.ha)))} ha por{" "}
            {enTotal(sumarTextos(ciclo.desmontes.map((d) => d.costo_usd)))}. Es un costo del establecimiento.
          </p>
        )}
      </Plegable>
      <AvisoIncompletas cantidad={ciclo.incompletas} />
    </>
  );
}
