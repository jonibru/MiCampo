import { useState, type CSSProperties } from "react";
import { useCampos } from "../../api/campos";
import { useLaboresDelAnio } from "../../api/labores";
import { mmDesde, mmPorDia, useLluviasDelAnio, usePuntosLluvia } from "../../api/lluvias";
import type { ListaLluvias, PuntoLluvia } from "../../api/tipos";
import { BarraDato } from "../../ui/BarraDato";
import { falloSinDatos } from "../../api/consultas";
import { Dato } from "../../ui/Dato";
import { lotesDe, tieneCultivo } from "../../ui/lotes";
import { fechaCorta, fechaRelativa, mesDe, nombreMes, sumarDias, sumarMeses } from "../../util/fechas";
import { formatearMm, sumarTextos } from "../../util/numeros";

// Lo que se mira de la lluvia (RF-35, pedido del 24/12/2026): los totales, cuánto llovió cada mes, desde la siembra de
// cada lote y en cada zona. Todo sale de los mm por día que calcula el backend, los mismos que dice el bot.

const DIAS = 30;
const MESES = 4;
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

/** Cuánto llovió desde cada siembra. Con una resiembra, se elige desde cuál contar. */
export function DesdeLaSiembra({ hoyAr }: { hoyAr: string }) {
  const lluvias = useLluviasDelAnio(hoyAr);
  const labores = useLaboresDelAnio(hoyAr);
  const campos = useCampos();
  const [elegida, setElegida] = useState<string | null>(null);
  const abiertos = new Set(lotesDe(campos.data?.campos ?? []).filter(tieneCultivo).map((l) => l.ciclo.id));
  const siembras = (labores.data?.labores ?? []).filter((l) => l.tipo.codigo === "siembra" && abiertos.has(l.ciclo.id))
    .sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en));
  // Hasta que haya una siembra no hay desde cuándo contar: no ocupa lugar.
  if (siembras.length === 0 || !lluvias.data) return null;
  const siembra = siembras.find((s) => s.id === elegida) ?? siembras[0];
  const dias = mmPorDia(lluvias.data).filter((d) => d.fecha >= siembra.fecha && Number(d.mm) > 0).sort((a, b) => b.fecha.localeCompare(a.fecha));
  return (
    <section className="hoja" aria-label="Desde la siembra">
      <h2 className="hoja__titulo">Desde la siembra</h2>
      <div className="campo">
        <label htmlFor="lluvia-siembra">Lote y siembra</label>
        <select id="lluvia-siembra" value={siembra.id} onChange={(e) => setElegida(e.target.value)}>
          {siembras.map((s) => <option key={s.id} value={s.id}>{s.lote.nombre} ({s.lote.campo}) · {fechaCorta(s.fecha, hoyAr)}{s.resiembra ? " · resiembra" : ""}</option>)}
        </select>
      </div>
      <div className="nota" role="status">
        <strong>{mm(sumarTextos(dias.map((d) => d.mm)))} desde el {fechaCorta(siembra.fecha, hoyAr)}</strong>
        <p>{dias.length === 0 ? "No hay lluvias cargadas desde ese día."
          : `${dias.slice(0, 4).map((d) => `${fechaCorta(d.fecha, hoyAr)}, ${mm(d.mm)}`).join(" · ")}${dias.length > 4 ? ` y ${dias.length - 4} más` : ""}`}</p>
      </div>
      <p className="suave" style={{ marginBottom: 0 }}>Cuenta también el día de la siembra. Un día sin cargar no quiere decir que no llovió.</p>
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
  const recientes = consulta.data.lluvias.filter((l) => l.fecha >= desde);
  const medidas = recientes.filter((l) => l.punto && zonas.some((z) => z.id === l.punto!.id));
  const generales = sumarTextos(recientes.filter((l) => !l.punto).map((l) => l.mm));
  const totales = zonas.map((zona) => ({ zona, mm: sumarTextos(medidas.filter((l) => l.punto!.id === zona.id).map((l) => l.mm)) }))
    .sort((a, b) => Number(b.mm) - Number(a.mm) || a.zona.nombre.localeCompare(b.zona.nombre));
  const [mas, menos] = [totales[0], totales.at(-1)!];
  const diferencia = sumarTextos([mas.mm, `-${menos.mm}`]);
  // Un día medido en una zona y no en otra puede ser que no llovió ahí o que faltó cargarla: se avisa, no se supone.
  const faltan = faltantes(zonas, medidas.map((l) => ({ fecha: l.fecha, zona: l.punto!.id })), hoyAr);
  return (
    <section className="hoja" aria-label="Comparar zonas">
      <h2 className="hoja__titulo">Comparar zonas</h2>
      <p className="suave" style={{ marginTop: 0 }}>Lo que mediste en los últimos {DIAS} días.</p>
      {medidas.length === 0 ? <p className="vacio">No hay mediciones por zona en esos días.</p> : (
        <>
          <ul className="filas" aria-label="Lluvia de cada zona">
            {totales.map((t) => <li key={t.zona.id}><BarraDato titulo={t.zona.nombre} dato={mm(t.mm)} valor={Number(t.mm)} mayor={Number(mas.mm)} clase="medidor--lluvia" /></li>)}
          </ul>
          <div className="nota" style={{ marginTop: "0.5rem" }}>
            <strong>{Number(diferencia) === 0 ? "Llovió lo mismo en todas." : `${mm(diferencia)} más en ${mas.zona.nombre} que en ${menos.zona.nombre}.`}</strong>
            {faltan.map((f) => <p key={f}>{f}</p>)}
            {Number(generales) > 0 && <p>Aparte cargaste {mm(generales)} como lluvia general, que vale para todas.</p>}
          </div>
        </>
      )}
    </section>
  );
}

function faltantes(zonas: PuntoLluvia[], medidas: { fecha: string; zona: string }[], hoyAr: string): string[] {
  const dias = [...new Set(medidas.map((m) => m.fecha))].sort();
  return zonas.flatMap((z) => {
    const sin = dias.filter((d) => !medidas.some((m) => m.fecha === d && m.zona === z.id));
    if (sin.length === 0) return [];
    return [`En ${z.nombre} no hay medición ${sin.length > 3 ? `de ${sin.length} días en que midieron en otra zona` : `del ${sin.map((d) => fechaCorta(d, hoyAr)).join(" ni del ")}`}.`];
  });
}
