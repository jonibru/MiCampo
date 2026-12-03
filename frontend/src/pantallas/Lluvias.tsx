import { useRef, useState, type FormEvent } from "react";
import { useAnularLluvia, useCargarLluvia, useLluvias, useRevisarLluvia } from "../api/lluvias";
import { ErrorApi } from "../api/cliente";
import type { DatosLluvia, Lluvia } from "../api/tipos";
import { Aviso, Cargando, Dialogo } from "../ui/comunes";
import { fechaCorta, fechaRelativa, hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, formatearMm, normalizarNumero } from "../util/numeros";

// Lluvias (RF-35): cargar fecha y mm, ver las de un período con su total y anular (RN-09).

export function Lluvias() {
  return (
    <>
      <h1>Lluvias</h1>
      <FormLluvia />
      <ListaDeLluvias />
    </>
  );
}

type Errores = { fecha?: string; mm?: string; general?: string };

function FormLluvia() {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  // null = "hoy", que se calcula al guardar: si la pantalla queda abierta y pasa la medianoche, sigue siendo hoy (RB-25).
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const fecha = fechaElegida ?? hoyAr;
  const [mm, setMmTexto] = useState("");
  const [errores, setErrores] = useState<Errores>({});
  const [avisos, setAvisos] = useState<{ datos: DatosLluvia; avisos: string[] } | null>(null);
  // Cada cambio en un campo invalida la revisión en curso o el aviso a la vista: lo que se guarda es lo que se ve.
  const version = useRef(0);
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
    try {
      const l = await cargar.mutateAsync(datos);
      setListo(`Listo: ${formatearMm(l.mm)} mm el ${fechaCorta(l.fecha)}.`);
      setMm("");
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

type Periodo = "30" | "365" | "elegir";

function ListaDeLluvias() {
  const hoyAr = hoy();
  const [periodo, setPeriodo] = useState<Periodo>("30");
  const [desdeElegido, setDesdeElegido] = useState(sumarDias(hoyAr, -30));
  const [hastaElegido, setHastaElegido] = useState(hoyAr);
  const [aAnular, setAAnular] = useState<Lluvia | null>(null);

  const desde = periodo === "elegir" ? desdeElegido : sumarDias(hoyAr, -Number(periodo));
  const hasta = periodo === "elegir" ? hastaElegido : hoyAr;
  // Con fechas elegidas incompletas o al revés no se pide nada: se dice qué falta (el backend rechazaría igual).
  const problemaRango =
    !desde || !hasta ? "Elegí las dos fechas." :
    desde > hasta ? "La fecha desde no puede ser posterior a la fecha hasta." : null;
  const consulta = useLluvias(desde, hasta, problemaRango === null);

  const opcion = (valor: Periodo, texto: string) => (
    <button type="button" className={`boton boton--chico${periodo === valor ? " boton--elegido" : ""}`} aria-pressed={periodo === valor} onClick={() => setPeriodo(valor)}>
      {texto}
    </button>
  );

  return (
    <section aria-labelledby="titulo-lista-lluvias">
      <h2 id="titulo-lista-lluvias">Cargadas</h2>
      <div className="opciones" style={{ marginBottom: "0.75rem" }}>
        {opcion("30", "30 días")}
        {opcion("365", "1 año")}
        {opcion("elegir", "Elegir fechas")}
      </div>
      {periodo === "elegir" && (
        <div className="opciones" style={{ marginBottom: "0.75rem" }}>
          <div className="campo" style={{ flex: 1 }}>
            <label htmlFor="lluvias-desde">Desde</label>
            <input id="lluvias-desde" type="date" value={desdeElegido} max={hastaElegido} onChange={(e) => setDesdeElegido(e.target.value)} />
          </div>
          <div className="campo" style={{ flex: 1 }}>
            <label htmlFor="lluvias-hasta">Hasta</label>
            <input id="lluvias-hasta" type="date" value={hastaElegido} max={hoyAr} onChange={(e) => setHastaElegido(e.target.value)} />
          </div>
        </div>
      )}

      {problemaRango ? (
        <Aviso tipo="atencion">{problemaRango}</Aviso>
      ) : consulta.isPending ? (
        <Cargando />
      ) : consulta.isError ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : (
        <>
          <p className="total" aria-live="polite">Total: {formatearMm(consulta.data.total_mm)} mm</p>
          {consulta.data.lluvias.length === 0 ? (
            <p className="vacio">No hay lluvias cargadas en estas fechas.</p>
          ) : (
            <ul className="lista" aria-label="Lluvias cargadas">
              {consulta.data.lluvias.map((l) => (
                <li key={l.id} className="lista__item">
                  <div>
                    <div className="lista__principal">{formatearMm(l.mm)} mm · {fechaRelativa(l.fecha)}</div>
                    <div className="lista__secundario">{l.creado_por.nombre ?? "otra persona"} · {l.origen === "bot" ? "por WhatsApp" : "en el panel"}</div>
                  </div>
                  {l.puede_anular && (
                    <button type="button" className="boton boton--chico boton--peligro" onClick={() => setAAnular(l)}
                      aria-label={`Anular ${formatearMm(l.mm)} mm del ${fechaCorta(l.fecha)}`}>
                      Anular
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {aAnular && <DialogoAnular lluvia={aAnular} alCerrar={() => setAAnular(null)} />}
    </section>
  );
}

function DialogoAnular({ lluvia, alCerrar }: { lluvia: Lluvia; alCerrar: () => void }) {
  const [motivo, setMotivo] = useState("");
  const anular = useAnularLluvia();
  const enCurso = useRef(false);

  async function confirmar() {
    if (enCurso.current) return;
    enCurso.current = true;
    try {
      // Un motivo en blanco va nulo, nunca vacío.
      await anular.mutateAsync({ id: lluvia.id, motivo: motivo.trim() || null });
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
