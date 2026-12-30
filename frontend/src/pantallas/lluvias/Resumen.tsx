import { useState, type CSSProperties } from "react";
import { useCampos } from "../../api/campos";
import { useLaboresDelAnio } from "../../api/labores";
import { faltaMedir, hayCargasDesde, mmDesde, mmPorDia, nombreZonas, useLluviasDelAnio, usePuntosLluvia } from "../../api/lluvias";
import type { ListaLluvias, PuntoLluvia } from "../../api/tipos";
import { BarraDato } from "../../ui/BarraDato";
import { falloSinDatos } from "../../api/consultas";
import { Dato } from "../../ui/Dato";
import { lotesDe, siembrasDe, tieneCultivo } from "../../ui/lotes";
import { fechaCorta, fechaRelativa, mesDe, nombreMes, sumarDias, sumarMeses } from "../../util/fechas";
import { formatearMm, sumarTextos } from "../../util/numeros";

// Lo que se mira de la lluvia (RF-35, pedido del 24/12/2026): los totales, cuánto llovió cada mes, desde la siembra de
// cada lote y en cada zona. Todo sale de los mm por día que calcula el backend, los mismos que dice el bot.

const DIAS = 30;
const MESES = 4;
/** En "Contar desde", la opción de poner el día a mano. */
const OTRA = "otra";
const mm = (t: string) => `${formatearMm(t)} mm`;
const mesLargo = (mes: string) => nombreMes(mes).split(" ")[0];
const delMes = (lista: ListaLluvias | undefined, mes: string) => sumarTextos(mmPorDia(lista).filter((d) => mesDe(d.fecha) === mes).map((d) => d.mm));

/** Los tres números, en una tira: no empujan la carga para abajo. */
export function NumerosDeLluvia({ hoyAr }: { hoyAr: string }) {
  const consulta = useLluviasDelAnio(hoyAr);
  if (!consulta.data) return null; // el calendario ya dice si está cargando o si falló
  const ultima = mmPorDia(consulta.data).filter((d) => Number(d.mm) > 0).sort((a, b) => b.fecha.localeCompare(a.fecha))[0];
  const mes = mesDe(hoyAr);
  return (
    <dl className="tira ancho" aria-label="La lluvia en números">
      <div><dt>Últimos {DIAS} días</dt><dd>{mm(mmDesde(consulta.data, sumarDias(hoyAr, 1 - DIAS)))}</dd></div>
      <div><dt>{ultima ? `La última, ${fechaRelativa(ultima.fecha, hoyAr)}` : "La última"}</dt><dd>{ultima ? mm(ultima.mm) : "–"}</dd></div>
      <div><dt>En {mesLargo(mes)}</dt><dd>{mm(delMes(consulta.data, mes))}</dd></div>
    </dl>
  );
}

/** La lluvia de los últimos meses. La altura es contra el mes que más llovió; el número va escrito arriba. */
export function LluviaPorMes({ hoyAr }: { hoyAr: string }) {
  const consulta = useLluviasDelAnio(hoyAr);
  const meses = Array.from({ length: MESES }, (_, i) => sumarMeses(mesDe(hoyAr), i - (MESES - 1))).map((mes) => ({ mes, mm: delMes(consulta.data, mes) }));
  const mayor = Math.max(...meses.map((m) => Number(m.mm)), 1);
  if (falloSinDatos(consulta)) return null; // el calendario ya muestra el error, con su Reintentar
  return (
    <section className="hoja" aria-label="Lluvia por mes">
      <h2 className="hoja__titulo">Lluvia por mes (mm)</h2>
      <Dato consulta={consulta}>
        <ul className="barras">
          {meses.map((m) => (
            <li key={m.mes}>
              <span className="barras__valor numero">{formatearMm(m.mm)}</span>
              <span className="barras__caja" aria-hidden="true"><span className="barras__barra" style={{ "--parte": `${(Number(m.mm) / mayor) * 100}%` } as CSSProperties} /></span>
              <span className="barras__nombre">{nombreMes(m.mes).slice(0, 3)}</span>
            </li>
          ))}
        </ul>
      </Dato>
    </section>
  );
}

/** Cuánto llovió desde la primera siembra de cada lote. Se puede contar desde otra siembra o desde el día que se quiera. */
export function DesdeLaSiembra({ hoyAr }: { hoyAr: string }) {
  const lluvias = useLluviasDelAnio(hoyAr);
  const labores = useLaboresDelAnio(hoyAr);
  const campos = useCampos();
  const [lote, setLote] = useState<string | null>(null);
  const [desdeQue, setDesdeQue] = useState<string | null>(null);
  const [otraFecha, setOtraFecha] = useState("");
  const sembrados = lotesDe(campos.data?.campos ?? []).filter(tieneCultivo).flatMap((l) => {
    const siembras = siembrasDe((labores.data?.labores ?? []).filter((x) => x.ciclo.id === l.ciclo.id));
    return siembras.length > 0 ? [{ id: l.id, nombre: `${l.nombre} (${siembras[0].lote.campo})`, siembras, zonas_lluvia: l.zonas_lluvia }] : [];
  }).sort((a, b) => b.siembras[0].fecha.localeCompare(a.siembras[0].fecha) || a.nombre.localeCompare(b.nombre));
  // Hasta que haya una siembra no hay desde cuándo contar: no ocupa lugar.
  if (sembrados.length === 0 || !lluvias.data) return null;
  const actual = sembrados.find((l) => l.id === lote) ?? sembrados[0];
  const siembra = actual.siembras.find((s) => s.id === desdeQue) ?? actual.siembras[0];
  const aMano = desdeQue === OTRA;
  const desde = aMano ? otraFecha : siembra.fecha;
  const dias = mmPorDia(lluvias.data, actual).filter((d) => d.fecha >= desde && Number(d.mm) > 0).sort((a, b) => b.fecha.localeCompare(a.fecha));
  const total = mmDesde(lluvias.data, desde, actual);
  const falta = faltaMedir(lluvias.data, desde, actual);
  return (
    <section className="hoja" aria-label="Desde la siembra">
      <h2 className="hoja__titulo">Desde la siembra</h2>
      <div className="campo">
        <label htmlFor="lluvia-lote">Lote</label>
        <select id="lluvia-lote" value={actual.id} onChange={(e) => { setLote(e.target.value); if (!aMano) setDesdeQue(null); }}>
          {sembrados.map((l) => <option key={l.id} value={l.id}>{l.nombre}</option>)}
        </select>
      </div>
      <div className="campo">
        <label htmlFor="lluvia-desde-que">Contar desde</label>
        <select id="lluvia-desde-que" value={aMano ? OTRA : siembra.id} onChange={(e) => { setDesdeQue(e.target.value); if (e.target.value === OTRA) setOtraFecha(desde); }}>
          {actual.siembras.map((s, i) => (
            <option key={s.id} value={s.id}>{s.resiembra ? "Resiembra" : i === 0 && actual.siembras.length > 1 ? "Primera siembra" : "Siembra"} del {fechaCorta(s.fecha, hoyAr)}</option>
          ))}
          <option value={OTRA}>Otra fecha</option>
        </select>
      </div>
      {aMano && (
        <div className="campo">
          <label htmlFor="lluvia-otra-fecha">Desde qué día</label>
          <input id="lluvia-otra-fecha" type="date" value={otraFecha} min={sumarDias(hoyAr, -364)} max={hoyAr} onChange={(e) => setOtraFecha(e.target.value)} />
        </div>
      )}
      <div className="nota" role="status">
        {!desde ? <strong>Elegí desde qué día contar.</strong> : !hayCargasDesde(lluvias.data, desde, actual) ? (
          <strong>Sin lluvias cargadas desde el {fechaCorta(desde, hoyAr)}</strong>
        ) : (
          <>
            <strong>{mm(total)} desde el {fechaCorta(desde, hoyAr)}</strong>
            {dias.length > 0 && <p>{dias.slice(0, 4).map((d) => `${fechaCorta(d.fecha, hoyAr)}, ${mm(d.mm)}`).join(" · ")}{dias.length > 4 && ` y ${dias.length - 4} más`}</p>}
            {falta && <p>{falta}</p>}
          </>
        )}
      </div>
      <p className="suave" style={{ marginBottom: 0 }}>{nombreZonas(actual) && `Zona: ${nombreZonas(actual)}. `}Cuenta también ese día. Un día sin cargar no quiere decir que no llovió.</p>
    </section>
  );
}

/** Con dos zonas o más: cuánto se midió en cada una en los últimos 30 días y en qué días falta la medición de alguna. */
export function CompararZonas({ hoyAr }: { hoyAr: string }) {
  const puntos = usePuntosLluvia();
  const consulta = useLluviasDelAnio(hoyAr);
  const zonas = puntos.data?.puntos ?? [];
  if (zonas.length < 2 || !consulta.data) return null;
  const desde = sumarDias(hoyAr, 1 - DIAS);
  const comparacion = consulta.data.comparacion_zonas ?? compararLluviasGuardadas(consulta.data, zonas, desde);
  const porId = new Map(comparacion.zonas.map((z) => [z.id, z]));
  const generales = comparacion.general_mm;
  const totales = zonas.map((zona) => ({ zona, mm: porId.get(zona.id)?.mm ?? null }))
    .sort((a, b) => Number(b.mm ?? -1) - Number(a.mm ?? -1) || a.zona.nombre.localeCompare(b.zona.nombre));
  const medidas = totales.flatMap(({ zona, mm: total }) => total === null ? [] : [{ zona, mm: total }]);
  const [mas, menos] = [medidas[0], medidas.at(-1)];
  const diferencia = mas && menos ? sumarTextos([mas.mm, `-${menos.mm}`]) : "0";
  // Un día medido en una zona y no en otra puede ser que no llovió ahí o que faltó cargarla: se avisa, no se supone.
  const faltan = zonas.flatMap((z) => {
    const sin = porId.get(z.id)?.sin_medir ?? [];
    if (!sin.length) return [];
    return [`En ${z.nombre} no hay medición ${sin.length > 3 ? `de ${sin.length} días en que midieron en otra zona` : `del ${sin.map((d) => fechaCorta(d, hoyAr)).join(" ni del ")}`}.`];
  });
  return (
    <section className="hoja" aria-label="Comparar zonas">
      <h2 className="hoja__titulo">Comparar zonas</h2>
      <p className="suave" style={{ marginTop: 0 }}>Lo que mediste en los últimos {DIAS} días.</p>
      {medidas.length === 0 ? <p className="vacio">No hay mediciones por zona en esos días.</p> : (
        <>
          <ul className="filas" aria-label="Lluvia de cada zona">
            {totales.map((t) => <li key={t.zona.id}><BarraDato titulo={t.zona.nombre} dato={t.mm === null ? "Sin registros" : mm(t.mm)} valor={Number(t.mm)} mayor={Number(mas?.mm)} clase="medidor--lluvia" /></li>)}
          </ul>
          <div className="nota" style={{ marginTop: "0.5rem" }}>
            {mas && menos && medidas.length > 1 && <strong>{Number(diferencia) === 0 ? "Las zonas medidas tienen el mismo total." : `${mm(diferencia)} más en ${mas.zona.nombre} que en ${menos.zona.nombre}.`}</strong>}
            {faltan.map((f) => <p key={f}>{f}</p>)}
          </div>
        </>
      )}
      {generales !== null && <p>Aparte cargaste {mm(generales)} como lluvia general, que vale para todas.</p>}
    </section>
  );
}

/** Para las respuestas anteriores guardadas en el celular y la API simulada. */
function compararLluviasGuardadas(lista: ListaLluvias, zonas: PuntoLluvia[], desde: string): NonNullable<ListaLluvias["comparacion_zonas"]> {
  const recientes = lista.lluvias.filter((l) => l.fecha >= desde);
  const generales = recientes.filter((l) => !l.punto);
  const medidas = recientes.filter((l) => zonas.some((z) => z.id === l.punto?.id));
  const dias = [...new Set(medidas.map((m) => m.fecha))].sort();
  return {
    general_mm: generales.length ? sumarTextos(generales.map((l) => l.mm)) : null,
    zonas: zonas.map((z) => {
      const propias = medidas.filter((l) => l.punto?.id === z.id);
      return { id: z.id, mm: propias.length ? sumarTextos(propias.map((l) => l.mm)) : null,
        sin_medir: dias.filter((d) => !propias.some((l) => l.fecha === d)) };
    }),
  };
}
