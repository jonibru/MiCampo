import { Fragment, useId, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useLabores } from "../api/labores";
import { useLluvias } from "../api/lluvias";
import type { Labor, Lluvia } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { Icono } from "../ui/iconos";
import { useOrigen } from "../ui/volver";
import { fechaLarga, fechaRelativa, momento, sumarDias } from "../util/fechas";
import { formatearMm, formatearSinCeros } from "../util/numeros";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";
import { AvisoLluviaAnulada, CalendarioDeLluvias, DialogoAnular, useHoy } from "./Lluvias";

// Historial (RF-38, RF-43; pedido del 14/12/2026): las cargas de los últimos 30 días agrupadas por día, cada una se
// amplía al tocarla, y abajo el calendario de lluvias para desplegar. Hoy junta labores y lluvias, que son las cargas
// que el panel ya tiene; las anulaciones y el filtro por persona llegan con la API del historial.

type Carga = { tipo: "labor"; fecha: string; creado_en: string; labor: Labor } | { tipo: "lluvia"; fecha: string; creado_en: string; lluvia: Lluvia };

const DIAS = 30;

export function Historial() {
  const [hoyAr] = useHoy();
  const desde = sumarDias(hoyAr, -(DIAS - 1));
  const labores = useLabores();
  const lluvias = useLluvias(desde, hoyAr);
  const [calendario, setCalendario] = useState(false);
  const [anulada, setAnulada] = useState<Lluvia | null>(null);
  const idCalendario = useId();

  const cargando = labores.isPending || lluvias.isPending;
  const fallo = labores.isError ? labores : lluvias.isError ? lluvias : null;

  // Lo más nuevo arriba: por fecha de la carga y, el mismo día, por cuándo se cargó.
  const cargas: Carga[] = [
    ...(labores.data?.labores ?? []).map((l): Carga => ({ tipo: "labor", fecha: l.fecha, creado_en: l.creado_en, labor: l })),
    ...(lluvias.data?.lluvias ?? []).map((l): Carga => ({ tipo: "lluvia", fecha: l.fecha, creado_en: l.creado_en, lluvia: l })),
  ].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en));

  const dias = new Map<string, Carga[]>();
  for (const c of cargas) dias.set(c.fecha, [...(dias.get(c.fecha) ?? []), c]);

  return (
    <>
      <Encabezado titulo="Historial" detalle={`Lo cargado en los últimos ${DIAS} días`} />

      {anulada && <AvisoLluviaAnulada lluvia={anulada} />}

      {cargando ? (
        <Cargando />
      ) : fallo ? (
        <Aviso tipo="error">
          {fallo.error!.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => { void labores.refetch(); void lluvias.refetch(); }}>Reintentar</button>
        </Aviso>
      ) : cargas.length === 0 ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay cargas en los últimos {DIAS} días.</p>
          <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>Lo que se carga por WhatsApp o con "Cargar datos" aparece acá.</p>
        </section>
      ) : (
        <section className="hoja" aria-label="Cargas">
          {[...dias].map(([fecha, delDia]) => (
            <div key={fecha} className="historial__dia">
              <h2 className="historial__fecha">{diaTitulo(fecha, hoyAr)}</h2>
              <ul className="lista" aria-label={`Cargas del ${fechaLarga(fecha, hoyAr)}`}>
                {delDia.map((c) => c.tipo === "labor"
                  ? <ItemLabor key={`l-${c.labor.id}`} labor={c.labor} />
                  : <ItemLluvia key={`ll-${c.lluvia.id}`} lluvia={c.lluvia} alAnular={() => setAnulada(c.lluvia)} />)}
              </ul>
            </div>
          ))}
        </section>
      )}

      <section className="hoja hoja--plegable">
        <button type="button" className="plegable__boton" aria-expanded={calendario} aria-controls={idCalendario}
          onClick={() => setCalendario(!calendario)}>
          <span className="menu__circulo menu__circulo--claro"><Icono nombre="lluvia" tamano={24} /></span>
          <span className="menu__textos">
            <span className="menu__titulo">Calendario de lluvias</span>
            <span className="menu__detalle">Los mm de cada día, mes por mes</span>
          </span>
          <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
        </button>
        <div id={idCalendario} className="plegable" data-abierto={calendario}>
          <div className="plegable__adentro">
            {calendario && <div className="plegable__contenido"><CalendarioDeLluvias hoyAr={hoyAr} /></div>}
          </div>
        </div>
      </section>
    </>
  );
}

function diaTitulo(fecha: string, hoyAr: string): string {
  const relativa = fechaRelativa(fecha, hoyAr);
  const larga = fechaLarga(fecha, hoyAr);
  return relativa === "hoy" || relativa === "ayer" ? `${relativa[0].toUpperCase()}${relativa.slice(1)} · ${larga}` : larga;
}

const quien = (c: { creado_por: { nombre: string | null }; origen: string }) =>
  `${c.creado_por.nombre ?? "otra persona"} · ${c.origen === "bot" ? "por WhatsApp" : "en el panel"}`;

/** Una fila que se amplía al tocarla: el resumen siempre a la vista y el detalle abajo. */
function Ampliable({ icono, titulo, resumen, segundo, etiqueta, children }: {
  icono: "labor" | "lluvia"; titulo: string; resumen: string; segundo?: string; etiqueta: string; children: ReactNode;
}) {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  return (
    <li className="carga" data-abierto={abierto}>
      <button type="button" className="carga__boton" aria-expanded={abierto} aria-controls={id} aria-label={etiqueta}
        onClick={() => setAbierto(!abierto)}>
        <span className="menu__circulo menu__circulo--claro"><Icono nombre={icono} tamano={22} /></span>
        <span className="carga__textos">
          <span className="lista__principal">{titulo}</span>
          <span className="lista__secundario">{resumen}</span>
          {segundo && <span className="lista__secundario">{segundo}</span>}
        </span>
        <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
      </button>
      <div id={id} className="plegable" data-abierto={abierto}>
        <div className="plegable__adentro">
          {abierto && <div className="carga__detalle">{children}</div>}
        </div>
      </div>
    </li>
  );
}

function ItemLabor({ labor: l }: { labor: Labor }) {
  const yo = useYo();
  const origen = useOrigen();
  // El backend no manda costos a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const costos = yo.data && puedeVerCostos(yo.data) ? l.costos : undefined;
  return (
    <Ampliable icono="labor" titulo={l.tipo.nombre} resumen={`${l.lote.campo} · ${l.lote.nombre} · ${formatearSinCeros(l.ha)} ha`}
      segundo={quien(l)}
      etiqueta={`${l.tipo.nombre} en ${l.lote.nombre}, ${formatearSinCeros(l.ha)} ha`}>
      <dl className="datos">
        <dt>Lote</dt><dd>{l.lote.campo} · {l.lote.nombre}</dd>
        <dt>Hectáreas</dt><dd>{formatearSinCeros(l.ha)} ha</dd>
        {l.insumos.map((i) => (
          <Fragment key={i.producto.id}>
            <dt>{i.producto.nombre}</dt><dd>{formatearSinCeros(i.cantidad_producto)} {ETIQUETA_UNIDAD[i.producto.unidad]}</dd>
          </Fragment>
        ))}
        {costos && !(costos.costo_incompleto && Number(costos.costo_total_usd) === 0) && (
          <><dt>Costo</dt><dd>US$ {formatearSinCeros(costos.costo_total_usd)} · US$ {formatearSinCeros(costos.costo_total_ha_usd)} por ha</dd></>
        )}
        <dt>Cargó</dt><dd>{quien(l)}</dd>
        <dt>Cuándo</dt><dd>{momento(l.creado_en)}</dd>
      </dl>
      {l.descripcion && <p className="suave">{l.descripcion}</p>}
      {costos?.costo_incompleto && <p><span className="etiqueta etiqueta--atencion">Costo incompleto</span></p>}
      <Link className="boton boton--chico" to={`/labores/${l.id}`} state={origen()} style={{ marginTop: "0.75rem" }}>
        Ver la labor completa{l.puede_anular ? " o anularla" : ""}
      </Link>
    </Ampliable>
  );
}

function ItemLluvia({ lluvia: l, alAnular }: { lluvia: Lluvia; alAnular: () => void }) {
  const [anulando, setAnulando] = useState(false);
  return (
    <Ampliable icono="lluvia" titulo={`Lluvia de ${formatearMm(l.mm)} mm`} resumen={quien(l)} etiqueta={`Lluvia de ${formatearMm(l.mm)} mm`}>
      <dl className="datos">
        <dt>Milímetros</dt><dd>{formatearMm(l.mm)} mm</dd>
        <dt>Cargó</dt><dd>{quien(l)}</dd>
        <dt>Cuándo</dt><dd>{momento(l.creado_en)}</dd>
      </dl>
      {l.puede_anular && (
        <button type="button" className="boton boton--chico boton--peligro" style={{ marginTop: "0.75rem" }} onClick={() => setAnulando(true)}>
          Anular esta lluvia
        </button>
      )}
      {anulando && <DialogoAnular lluvia={l} alCerrar={() => setAnulando(false)} alAnular={alAnular} />}
    </Ampliable>
  );
}
