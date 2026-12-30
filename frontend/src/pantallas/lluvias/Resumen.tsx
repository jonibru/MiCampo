import { mmDesde, mmPorDia, useLluvias, useLluviasDelAnio, usePuntosLluvia } from "../../api/lluvias";
import type { ListaLluvias, PuntoLluvia } from "../../api/tipos";
import { BarraDato } from "../../ui/BarraDato";
import { fechaCorta, sumarDias } from "../../util/fechas";
import { formatearMm, sumarTextos } from "../../util/numeros";

const DIAS = 30;
const mm = (t: string) => `${formatearMm(t)} mm`;

function ultimaLluvia(lista?: ListaLluvias) {
  return mmPorDia(lista).filter((d) => Number(d.mm) > 0).sort((a, b) => b.fecha.localeCompare(a.fecha))[0];
}

export function NumerosDeLluvia({ hoyAr }: { hoyAr: string }) {
  const consulta = useLluviasDelAnio(hoyAr);
  const reciente = ultimaLluvia(consulta.data);
  const anteriores = useLluvias("0001-01-01", sumarDias(hoyAr, -365), consulta.isSuccess && !reciente);
  if (!consulta.data) return null;
  const ultima = reciente ?? ultimaLluvia(anteriores.data);
  return (
    <dl className="tira ancho" aria-label="La lluvia en números">
      <div>
        <dt>Última lluvia{ultima && <><br /><time dateTime={ultima.fecha}>{fechaCorta(ultima.fecha, hoyAr)}</time></>}</dt>
        <dd>{ultima ? mm(ultima.mm) : "–"}</dd>
      </div>
      <div><dt>Últimos 30 días</dt><dd>{mm(mmDesde(consulta.data, sumarDias(hoyAr, -29)))}</dd></div>
      <div><dt>Últimos 90 días</dt><dd>{mm(mmDesde(consulta.data, sumarDias(hoyAr, -89)))}</dd></div>
    </dl>
  );
}

/** Con dos zonas o más: lo propio más la general de los últimos 30 días, y los días que faltó medir. */
export function CompararZonas({ hoyAr }: { hoyAr: string }) {
  const puntos = usePuntosLluvia();
  const consulta = useLluviasDelAnio(hoyAr);
  const zonas = puntos.data?.puntos ?? [];
  if (zonas.length < 2 || !consulta.data) return null;
  const desde = sumarDias(hoyAr, 1 - DIAS);
  const comparacion = consulta.data.comparacion_zonas ?? compararLluviasGuardadas(consulta.data, zonas, desde);
  const porId = new Map(comparacion.zonas.map((z) => [z.id, z]));
  const generales = comparacion.general_mm;
  const totales = zonas.map((zona) => {
    const datos = porId.get(zona.id);
    if (datos?.total_mm !== undefined) return { zona, mm: datos.total_mm };
    const propio = datos?.mm ?? null;
    return { zona, mm: propio === null && generales === null ? null : sumarTextos([propio ?? "0", generales ?? "0"]) };
  })
    .sort((a, b) => Number(b.mm ?? -1) - Number(a.mm ?? -1) || a.zona.nombre.localeCompare(b.zona.nombre));
  const conTotal = totales.flatMap(({ zona, mm: total }) => total === null ? [] : [{ zona, mm: total }]);
  const [mas, menos] = [conTotal[0], conTotal.at(-1)];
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
      {conTotal.length === 0 ? <p className="vacio">No hay mediciones por zona en esos días.</p> : (
        <>
          <ul className="filas" aria-label="Lluvia de cada zona">
            {totales.map((t) => <li key={t.zona.id}><BarraDato titulo={t.zona.nombre} dato={t.mm === null ? "Sin registros" : mm(t.mm)} valor={Number(t.mm)} mayor={Number(mas?.mm)} clase="medidor--lluvia" /></li>)}
          </ul>
          <div className="nota" style={{ marginTop: "0.5rem" }}>
            {mas && menos && conTotal.length > 1 && <strong>{Number(diferencia) === 0 ? "Las zonas con registros tienen el mismo total." : `${mm(diferencia)} más en ${mas.zona.nombre} que en ${menos.zona.nombre}.`}</strong>}
            {faltan.map((f) => <p key={f}>{f}</p>)}
          </div>
        </>
      )}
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
