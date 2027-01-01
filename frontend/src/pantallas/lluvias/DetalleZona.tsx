import { useParams, useSearchParams } from "react-router-dom";
import { useCampos } from "../../api/campos";
import { juntas } from "../../api/consultas";
import { useLaboresDelAnio } from "../../api/labores";
import { TODO_EL_CAMPO, useLluviaPorZona } from "../../api/lluvias";
import { Encabezado } from "../../ui/comunes";
import { AvisoReintentar, Dato } from "../../ui/Dato";
import { lotesDe, siembrasDe, tieneCultivo, type LoteDeCampo } from "../../ui/lotes";
import { useDesdeArriba } from "../../ui/ordenes";
import { useVolver } from "../../ui/volver";
import { fechaCorta, fechaLarga, haceCuanto } from "../../util/fechas";
import { acumulado, desdeDe, leerPeriodo, textoFaltan, type LluviaPorZona, type ZonaMedida } from "../../util/lluviaPorZona";
import { useHoy } from "../Lluvias";
import { conMm, rangoDe, useDeAPoco } from "./Resumen";

// Una zona de lluvia (RF-35): lo del período elegido en Lluvias, lo que llovió desde la siembra de cada uno de sus lotes y sus mediciones.
// Todo sale de lo medido en esta zona más las lluvias generales, aunque un lote use también otra.

export function DetalleZona() {
  useDesdeArriba();
  const { id } = useParams();
  const [parametros] = useSearchParams();
  const periodo = leerPeriodo(parametros.get("periodo"));
  const [hoyAr] = useHoy();
  const volver = useVolver({ a: periodo === "ultima" ? "/lluvias" : `/lluvias?periodo=${periodo}`, texto: "Lluvias" });
  const { consulta, datos, ultima } = useLluviaPorZona(hoyAr);
  const zona = datos?.zonas.find((z) => z.id === id && z.id !== TODO_EL_CAMPO);
  const u = zona && ultima(zona);
  const a = datos && zona && periodo !== "ultima" ? acumulado(zona, datos.fechas, desdeDe(periodo, hoyAr)) : undefined;
  return (
    <>
      <Encabezado titulo={zona?.nombre ?? "Zona de lluvia"} volver={volver} detalle={periodo === "ultima" ? "Última lluvia" : `Últimos ${periodo} días`} />
      {!datos ? <section className="hoja"><Dato consulta={consulta}>{null}</Dato></section>
        : !zona ? <AvisoReintentar sinBoton>Esa zona no existe o está archivada.</AvisoReintentar> : (
          <div className="dos-columnas">
            <div>
              <section className="hoja zona__cabeza" aria-label={a ? "Acumulado registrado" : "Última lluvia registrada"}>
                {a ? (
                  <>
                    <p className="suave">Acumulado registrado</p>
                    <p className="zona__mm numero">{a.mm === null ? "Sin datos" : conMm(a.mm)}</p>
                    <p className="suave">{rangoDe(periodo as "30" | "90", hoyAr)}{a.mm !== null && ` · ${a.diasConLluvia === 1 ? "1 día" : `${a.diasConLluvia} días`} con lluvia`}</p>
                    {typeof u === "object" ? <p className="suave">Última lluvia · {fechaCorta(u.fecha, hoyAr)}</p> : a.mm !== null && <p className="suave">{u}</p>}
                    {a.faltan.length > 0 && <p className="falta">{a.mm !== null && "Parcial. "}{textoFaltan(a.faltan.length)}</p>}
                  </>
                ) : typeof u === "object" ? (
                  <>
                    <p className="suave"><time dateTime={u.fecha}>{fechaLarga(u.fecha, hoyAr)}</time></p>
                    <p className="zona__mm numero">{conMm(u.mm)}</p>
                    <p className="suave">{haceCuanto(u.fecha, hoyAr)}</p>
                  </>
                ) : <p className="zona__mm">{u}</p>}
              </section>
              <DesdeLaSiembra zona={zona} fechas={datos.fechas} hoyAr={hoyAr} />
            </div>
            <div><Mediciones zona={zona} fechas={datos.fechas} dias={periodo === "90" ? "90" : "30"} hoyAr={hoyAr} /></div>
          </div>
        )}
    </>
  );
}

/** Desde la primera siembra del cultivo que está en el lote, como en el detalle del lote: el ciclo puede haber empezado antes, con la preparación. */
function DesdeLaSiembra({ zona, fechas, hoyAr }: { zona: ZonaMedida; fechas: LluviaPorZona["fechas"]; hoyAr: string }) {
  const campos = useCampos();
  const labores = useLaboresDelAnio(hoyAr);
  const consulta = juntas(campos, labores);
  const lotes = lotesDe(campos.data?.campos ?? []).filter((l) => l.zonas_lluvia?.zonas.some((z) => z.id === zona.id));
  const renglon = (l: LoteDeCampo) => {
    const siembra = tieneCultivo(l) ? siembrasDe((labores.data?.labores ?? []).filter((x) => x.ciclo.id === l.ciclo.id))[0] : undefined;
    const a = siembra && acumulado(zona, fechas, siembra.fecha);
    const otras = l.zonas_lluvia!.zonas.filter((z) => z.id !== zona.id).map((z) => z.nombre);
    return (
      <li key={l.id}>
        <div className="fila">
          <span className="fila__textos">
            <b>{l.nombre}</b>
            <small>{l.campo} · {siembra ? `Siembra del ${fechaCorta(siembra.fecha, hoyAr)}` : tieneCultivo(l) ? "Falta la fecha de siembra" : "En preparación, sin siembra"}
              {a && a.mm !== null && a.faltan.length > 0 && <span className="falta">Parcial. {textoFaltan(a.faltan.length)}</span>}
              {siembra && otras.length > 0 && <><br />También usa la zona {otras.join(" y ")}, que acá no se cuenta</>}
            </small>
          </span>
          <span className={`fila__mm${a?.mm ? "" : " fila__mm--texto"}`}>{!a ? "—" : a.mm === null ? "Sin datos" : conMm(a.mm)}</span>
        </div>
      </li>
    );
  };
  return (
    <section className="hoja" aria-label="Desde la siembra de cada lote">
      <h2 className="hoja__titulo">Desde la siembra de cada lote</h2>
      <Dato consulta={consulta}>
        {lotes.length === 0 ? <p className="vacio">Ningún lote usa esta zona.</p> : (
          <>
            <ul className="filas">{lotes.map(renglon)}</ul>
            <p className="suave" style={{ marginBottom: 0 }}>Según lo medido en {zona.nombre} y las lluvias generales, hasta hoy.</p>
          </>
        )}
      </Dato>
    </section>
  );
}

function Mediciones({ zona, fechas, dias, hoyAr }: { zona: ZonaMedida; fechas: LluviaPorZona["fechas"]; dias: "30" | "90"; hoyAr: string }) {
  const { aLaVista, verMas } = useDeAPoco(fechas.filter((f) => f >= desdeDe(dias, hoyAr)));
  return (
    <section className="hoja" aria-label="Mediciones">
      <h2 className="hoja__titulo">Mediciones · Últimos {dias} días</h2>
      {aLaVista.length === 0 ? <p className="vacio">No hay mediciones en esos días.</p> : (
        <dl className="datos">
          {aLaVista.map((f) => {
            const mm = zona.dias.get(f);
            return [<dt key={f}><time dateTime={f}>{fechaCorta(f, hoyAr)}</time></dt>, <dd key={`${f}-mm`} className="numero">{mm === undefined ? "Sin medición" : conMm(mm)}</dd>];
          })}
        </dl>
      )}
      {verMas}
    </section>
  );
}
