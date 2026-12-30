import { falloSinDatos } from "../api/consultas";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { mmPorDia, useAnularLluvia, useCargarLluvia, useLluvias, usePuntosLluvia, useRevisarLluvia } from "../api/lluvias";
import { ErrorApi, nuevaClave } from "../api/cliente";
import type { DatosLluvia, Lluvia } from "../api/tipos";
import { Aviso, Cargando, Dialogo, Encabezado, useIrAlError } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { Icono } from "../ui/iconos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { fechaCorta, fechaRelativa, hoy, limitesDelMes, mesDe, nombreMes, semanasDelMes, sumarDias, sumarMeses } from "../util/fechas";
import { useCompu } from "../ui/pantalla";
import { useVolverAMas } from "../ui/volver";
import { FormMediciones } from "./FormMediciones";
import { Pronostico } from "./lluvias/Pronostico";
import { CompararZonas, DesdeLaSiembra, LluviaPorMes, NumerosDeLluvia } from "./lluvias/Resumen";
import { esAmbiguo, formatearMm, normalizarNumero } from "../util/numeros";

// Lluvias (RF-35): cargar fecha y mm, verlas en un calendario por mes con los mm de cada día y anular (RN-09). Con puntos
// de lluvia (en pantalla, "zonas": pedido del 23/12/2026), se elige cargar general o por zona (un casillero por cada una).
// Alrededor, lo que se mira de la lluvia: los totales, por mes, desde la siembra y por zona (pantallas/lluvias/Resumen).

/** "Lluvia de 20 mm en Rivas"; sin punto, "Lluvia de 20 mm". */
export function tituloLluvia(l: Pick<Lluvia, "mm" | "punto">): string {
  return `Lluvia de ${formatearMm(l.mm)} mm${l.punto ? ` en ${l.punto.nombre}` : ""}`;
}

export function Lluvias() {
  const [hoyAr, refrescarHoy] = useHoy();
  const volver = useVolverAMas();
  const puntos = usePuntosLluvia();
  const hayPuntos = !!puntos.data?.puntos.length;
  const [general, setGeneral] = useState(false);
  // Se mantiene al pasar de general a por puntos. null = "hoy", que se calcula al guardar: si la pantalla queda abierta y
  // pasa la medianoche, sigue siendo hoy (RB-25).
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const comunes = { fechaElegida, setFechaElegida, alGuardar: refrescarHoy };
  const elegir = hayPuntos && (
    <div className="campo">
      <fieldset>
        <legend>¿Cómo la cargás?</legend>
        <div className="opciones">
          {[{ texto: "General", valor: true }, { texto: "Por zona", valor: false }].map((o) => (
            <button key={o.texto} type="button" className={`boton boton--chico${general === o.valor ? " boton--elegido" : ""}`}
              aria-pressed={general === o.valor} onClick={() => setGeneral(o.valor)}>{o.texto}</button>
          ))}
        </div>
      </fieldset>
    </div>
  );
  // En la compu la carga va plegada, para que no ocupe tanto, y debajo del mes van las zonas y "Desde la siembra"; en el
  // celular la carga queda a la vista y al final van "Desde la siembra" y las zonas (pedido del 30/12/2026).
  const compu = useCompu();
  const [cargaAbierta, setCargaAbierta] = useState(false);
  const idCarga = useId();
  return (
    <>
      <Encabezado titulo="Lluvias" volver={volver} />
      <NumerosDeLluvia hoyAr={hoyAr} />
      <Pronostico hoyAr={hoyAr} />
      <div className="dos-columnas">
      <div>
      <section className="hoja">
        {compu && (
          <h2 className="hoja__titulo" style={{ margin: 0 }}>
            <button type="button" className="plegable__boton" aria-expanded={cargaAbierta} aria-controls={idCarga} onClick={() => setCargaAbierta(!cargaAbierta)}>
              ¿Querés cargar una lluvia?
              <span className="plegable__flecha"><Icono nombre="seguir" tamano={22} /></span>
            </button>
          </h2>
        )}
        {/* Se esconde sin desmontarse: cerrarla no borra lo escrito. */}
        <div id={idCarga} className="hoja__carga" hidden={compu && !cargaAbierta}>
        {/* Hasta saber si hay puntos no se muestra ninguno: cambiar de formulario borraría lo escrito. Si no se pueden
            leer, queda la carga de siempre. */}
        {!puntos.isPending && (
          <>
            {hayPuntos && !general
              ? <FormMediciones puntos={puntos.data!.puntos} {...comunes}>{elegir}</FormMediciones>
              : <FormLluvia nota={hayPuntos ? "Vale para todas las zonas." : undefined} {...comunes}>{elegir}</FormLluvia>}
            <Link className="inicio__ver" to="/puntos-lluvia">{hayPuntos ? "Editar las zonas de lluvia" : "¿Medís en varios lugares? Agregá las zonas"}</Link>
          </>
        )}
        </div>
      </section>
      <LluviaPorMes hoyAr={hoyAr} />
      {compu && <><CompararZonas hoyAr={hoyAr} /><DesdeLaSiembra hoyAr={hoyAr} /></>}
      </div>
      <div>
      <section className="hoja"><CalendarioDeLluvias hoyAr={hoyAr} /></section>
      </div>
      </div>
      {!compu && <><DesdeLaSiembra hoyAr={hoyAr} /><CompararZonas hoyAr={hoyAr} /></>}
    </>
  );
}

/**
 * El día de hoy en Argentina, que se mantiene al día si la pantalla queda abierta y pasa la medianoche: se revisa
 * cada minuto, al volver a la pestaña y cuando se pide (por ejemplo, después de guardar).
 */
export function useHoy(): [string, () => void] {
  const [valor, setValor] = useState(hoy);
  const refrescar = useCallback(() => setValor(hoy()), []);
  useEffect(() => {
    const intervalo = setInterval(refrescar, 60_000);
    document.addEventListener("visibilitychange", refrescar);
    return () => {
      clearInterval(intervalo);
      document.removeEventListener("visibilitychange", refrescar);
    };
  }, [refrescar]);
  return [valor, refrescar];
}

type Errores = { fecha?: string; mm?: string; general?: string };

type PropsForm = {
  fechaElegida: string | null;
  setFechaElegida: (f: string | null) => void;
  alGuardar: () => void;
  nota?: string;
  children?: ReactNode;
};

function FormLluvia({ fechaElegida, setFechaElegida, alGuardar, nota, children }: PropsForm) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  const fecha = fechaElegida ?? hoyAr;
  const [mm, setMmTexto] = useState("");
  useMarcarCarga("lluvia", mm.trim() !== "");
  const [errores, setErrores] = useState<Errores>({});
  useIrAlError(errores);
  const [avisos, setAvisos] = useState<{ datos: DatosLluvia; avisos: string[] } | null>(null);
  // Cada cambio en un campo invalida la revisión en curso o el aviso a la vista: lo que se guarda es lo que se ve.
  const version = useRef(0);
  // Clave contra duplicados: la misma carga reintentada (por ejemplo, tras un corte) lleva la misma clave y el
  // backend no la carga dos veces. Va atada a los datos que se mandan, no a cada toque: tocar "Hoy" ya elegido o
  // reescribir el mismo número no la cambia. Se renueva si cambian los datos o después de guardar (RNF-01, RB-02).
  const clave = useRef<{ datos: string; clave: string } | null>(null);
  function claveDe(datos: DatosLluvia) {
    const firma = `${datos.fecha}|${datos.mm}`;
    if (clave.current?.datos !== firma) clave.current = { datos: firma, clave: nuevaClave() };
    return clave.current.clave;
  }
  function editar() {
    version.current++;
    setAvisos(null);
  }
  const setFecha = (f: string | null) => {
    editar();
    setFechaElegida(f);
  };
  const setMm = (t: string) => {
    editar();
    setMmTexto(t);
  };
  const [listo, setListo] = useState<string | null>(null);
  const revisar = useRevisarLluvia();
  const cargar = useCargarLluvia();
  const ocupado = revisar.isPending || cargar.isPending;

  function mostrarError(err: unknown) {
    if (err instanceof ErrorApi && err.codigo === "validacion" && (err.campo === "fecha" || err.campo === "mm")) {
      setErrores({ [err.campo]: err.message });
    } else {
      setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
    }
  }

  // Freno inmediato contra el doble toque: el estado de React llega tarde si se toca dos veces muy rápido.
  const enCurso = useRef(false);

  async function guardar(datos: DatosLluvia) {
    const v = version.current;
    try {
      const l = await cargar.mutateAsync({ datos, clave: claveDe(datos) });
      clave.current = null; // guardada: una carga igual después es otra lluvia
      setAvisos(null);
      setListo(`Listo: ${formatearMm(l.mm)} mm el ${fechaCorta(l.fecha)}.`);
      // Si mientras se guardaba la persona ya escribió la lluvia siguiente, no se le borra.
      if (version.current === v) setMmTexto("");
      alGuardar();
    } catch (err) {
      setAvisos(null);
      mostrarError(err);
    }
  }

  async function unaVez(accion: () => Promise<void>) {
    if (enCurso.current) return;
    enCurso.current = true;
    try {
      await accion();
    } finally {
      enCurso.current = false;
    }
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setListo(null);
      setErrores({});
      const f = fechaElegida ?? hoy();
      const mmNormal = normalizarNumero(mm);
      if (!f) return setErrores({ fecha: "Elegí la fecha de la lluvia." });
      if (esAmbiguo(mm)) return setErrores({ mm: `¿${mm.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` });
      if (mmNormal === null) return setErrores({ mm: "Escribí los mm, por ejemplo 25 o 12,5." });
      const v = version.current;
      try {
        // Mismas validaciones y avisos que el bot: primero se revisa; si hay avisos, la persona decide.
        const r = await revisar.mutateAsync({ fecha: f, mm: mmNormal });
        if (version.current !== v) return; // la persona cambió algo mientras se revisaba: no se guarda lo viejo
        if (r.avisos.length) setAvisos({ datos: { fecha: r.fecha, mm: r.mm }, avisos: r.avisos });
        else await guardar({ fecha: r.fecha, mm: r.mm });
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  return (
    <form className="tarjeta" onSubmit={enviar} noValidate aria-label="Cargar lluvia">
      {children}
      {listo && <Aviso tipo="ok">{listo}</Aviso>}
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}

      <div className="campo">
        <fieldset>
          <legend>Fecha</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFecha(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => setFecha(ayer)}>Ayer</button>
          </div>
          <label htmlFor="lluvia-fecha" className="solo-lector">Fecha de la lluvia</label>
          <input
            id="lluvia-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => setFecha(e.target.value)}
            aria-invalid={!!errores.fecha} aria-describedby={errores.fecha ? "lluvia-fecha-error" : undefined}
          />
        </fieldset>
        {errores.fecha && <span id="lluvia-fecha-error" className="campo__error">{errores.fecha}</span>}
      </div>

      <div className="campo">
        <label htmlFor="lluvia-mm">Milímetros</label>
        <input
          id="lluvia-mm" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0"
          value={mm} onChange={(e) => setMm(e.target.value)}
          aria-invalid={!!errores.mm} aria-describedby={errores.mm ? "lluvia-mm-error" : undefined}
        />
        {nota && <span className="suave">{nota}</span>}
        {errores.mm && <span id="lluvia-mm-error" className="campo__error">{errores.mm}</span>}
      </div>

      {avisos ? (
        <Aviso tipo="atencion">
          <ul>{avisos.avisos.map((a) => <li key={a}>{a}</li>)}</ul>
          <p style={{ margin: "0.75rem 0" }}>¿Guardás {formatearMm(avisos.datos.mm)} mm el {fechaCorta(avisos.datos.fecha)} igual?</p>
          <div className="botones">
            <button type="button" className="boton" onClick={() => setAvisos(null)} disabled={ocupado}>Corregir</button>
            <button type="button" className="boton boton--principal" onClick={() => void unaVez(() => guardar(avisos.datos))} disabled={ocupado}>
              {cargar.isPending ? "Guardando…" : "Guardar igual"}
            </button>
          </div>
        </Aviso>
      ) : (
        <button type="submit" className="boton boton--principal" disabled={ocupado}>
          {ocupado ? "Guardando…" : "Guardar lluvia"}
        </button>
      )}
    </form>
  );
}

const DIAS_SEMANA = ["lu", "ma", "mi", "ju", "vi", "sá", "do"];
const DIAS_LARGOS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"];

/** Calendario del mes con los mm de cada día y, debajo, las cargas del mes o del día tocado (RF-35). */
export function CalendarioDeLluvias({ hoyAr }: { hoyAr: string }) {
  const mesActual = mesDe(hoyAr);
  const [mes, setMes] = useState(mesActual);
  const [dia, setDia] = useState<string | null>(null);
  const [aAnular, setAAnular] = useState<Lluvia | null>(null);
  const [anulada, setAnulada] = useState<Lluvia | null>(null);
  const { desde, hasta } = limitesDelMes(mes);
  const consulta = useLluvias(desde, hasta);

  // mm de cada día: los calcula el backend (el promedio de los puntos), los mismos que dice el bot.
  const porDia = new Map(mmPorDia(consulta.data).map((d) => [d.fecha, d]));
  const mmDelDia = (f: string) => porDia.get(f)?.mm ?? null;
  const puntosDelDia = (f: string) => porDia.get(f)?.puntos ?? 0;

  function cambiarMes(meses: number) {
    setMes(sumarMeses(mes, meses));
    setDia(null);
    setAnulada(null);
  }

  const visibles = (consulta.data?.lluvias ?? []).filter((l) => dia === null || l.fecha === dia);

  return (
    <section aria-labelledby="titulo-calendario">
      <div className="calendario__encabezado">
        <button type="button" className="boton boton--chico" onClick={() => cambiarMes(-1)} aria-label="Mes anterior">‹</button>
        <h2 id="titulo-calendario" className="calendario__mes" aria-live="polite">{nombreMes(mes)}</h2>
        <button type="button" className="boton boton--chico" onClick={() => cambiarMes(1)} disabled={mes >= mesActual} aria-label="Mes siguiente">›</button>
      </div>

      {consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <AvisoReintentar consulta={consulta} />
      ) : (
        <>
          <table className="calendario" aria-label={`Lluvias de ${nombreMes(mes)}`}>
            <thead>
              <tr>{DIAS_SEMANA.map((d, i) => <th key={d} scope="col" abbr={DIAS_LARGOS[i]}>{d}</th>)}</tr>
            </thead>
            <tbody>
              {semanasDelMes(mes).map((semana, s) => (
                <tr key={s}>
                  {semana.map((f, i) => {
                    if (!f) return <td key={i} />;
                    const mm = mmDelDia(f);
                    const futuro = f > hoyAr;
                    const clases = ["calendario__dia", mm ? "calendario__dia--lluvia" : "", f === hoyAr ? "calendario__dia--hoy" : "", f === dia ? "calendario__dia--elegido" : ""].filter(Boolean).join(" ");
                    return (
                      <td key={f}>
                        <button
                          type="button" className={clases} disabled={futuro} aria-pressed={f === dia}
                          aria-label={`${DIAS_LARGOS[i]} ${Number(f.slice(8))}: ${mm ? `${formatearMm(mm)} mm` : "sin lluvia"}`}
                          onClick={() => setDia(f === dia ? null : f)}
                        >
                          <span className="calendario__numero">{Number(f.slice(8))}</span>
                          {mm && <span className="calendario__mm">{formatearMm(mm)}</span>}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>

          {dia === null ? (
            <p className="total">Total del mes: {formatearMm(consulta.data.total_mm)} mm</p>
          ) : (
            <div className="calendario__dia-elegido">
              <p className="total">{fechaCorta(dia)}: {formatearMm(mmDelDia(dia) ?? "0")} mm{puntosDelDia(dia) > 1 && ` (promedio de ${puntosDelDia(dia)} zonas)`}</p>
              <button type="button" className="boton boton--chico" onClick={() => setDia(null)}>Ver todo el mes</button>
            </div>
          )}

          {anulada && <AvisoLluviaAnulada lluvia={anulada} />}

          {visibles.length === 0 ? (
            <p className="vacio">{dia === null ? "No hay lluvias cargadas este mes." : "No hay lluvias cargadas ese día."}</p>
          ) : (
            <ul className="lista" aria-label="Lluvias cargadas">
              {visibles.map((l) => (
                <li key={l.id} className="lista__item">
                  <div>
                    <div className="lista__principal">{formatearMm(l.mm)} mm{l.punto && ` en ${l.punto.nombre}`} · {fechaRelativa(l.fecha)}</div>
                    <div className="lista__secundario">{l.creado_por.nombre ?? "otra persona"} · {l.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
                  </div>
                  {l.puede_anular && (
                    <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAAnular(l)}
                      aria-label={`Anular ${formatearMm(l.mm)} mm${l.punto ? ` en ${l.punto.nombre}` : ""} del ${fechaCorta(l.fecha)}`}>
                      Anular
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {aAnular && <DialogoAnular lluvia={aAnular} alCerrar={() => setAAnular(null)} alAnular={() => setAnulada(aAnular)} />}
    </section>
  );
}

/** La fila anulada desaparece de la lista: sin este aviso no se sabe si se anuló (critique del 14/12/2026, F9). */
export function AvisoLluviaAnulada({ lluvia }: { lluvia: Lluvia }) {
  const ref = useRef<HTMLDivElement>(null);
  // Puede quedar fuera de la vista si se anuló desde abajo de la lista.
  useEffect(() => ref.current?.scrollIntoView?.({ block: "nearest" }), [lluvia]);
  return (
    <div ref={ref}>
      <Aviso tipo="ok">Listo: anulaste los {formatearMm(lluvia.mm)} mm del {fechaCorta(lluvia.fecha)}.</Aviso>
    </div>
  );
}

export function DialogoAnular({ lluvia, alCerrar, alAnular }: { lluvia: Lluvia; alCerrar: () => void; alAnular?: () => void }) {
  const [motivo, setMotivo] = useState("");
  const anular = useAnularLluvia();
  const enCurso = useRef(false);

  async function confirmar() {
    if (enCurso.current) return;
    enCurso.current = true;
    try {
      // Un motivo en blanco va nulo, nunca vacío.
      await anular.mutateAsync({ id: lluvia.id, motivo: motivo.trim() || null });
      alAnular?.();
      alCerrar();
    } catch {
      /* el error se muestra abajo */
    } finally {
      enCurso.current = false;
    }
  }

  return (
    <Dialogo titulo={`¿Anular ${formatearMm(lluvia.mm)} mm del ${fechaCorta(lluvia.fecha)}?`} alCerrar={alCerrar} bloqueado={anular.isPending}>
      <p className="suave">No se borra: queda registrada como anulada, con quién y cuándo.</p>
      {anular.isError && <Aviso tipo="error">{anular.error.message}</Aviso>}
      <div className="campo">
        <label htmlFor="motivo-anular">Motivo (opcional)</label>
        <input id="motivo-anular" value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Por ejemplo: estaba repetida" />
      </div>
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar} disabled={anular.isPending}>Volver</button>
        <button type="button" className="boton boton--principal boton--peligro" onClick={confirmar} disabled={anular.isPending}>
          {anular.isPending ? "Anulando…" : "Anular"}
        </button>
      </div>
    </Dialogo>
  );
}
