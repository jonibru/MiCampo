import { useRef, useState, type FormEvent } from "react";
import { ErrorApi, nuevaClave } from "../api/cliente";
import { useCargarMediciones, useRevisarMediciones } from "../api/lluvias";
import type { DatosMediciones, PuntoLluvia, RevisionMediciones } from "../api/tipos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, useIrAlError, useUnaVez } from "../ui/comunes";
import { fechaCorta, hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, formatearMm, normalizarNumero } from "../util/numeros";

// Cargar lo que llovió en cada punto (RF-35, pedido del 22/12/2026): un casillero por punto. Los vacíos no se cargan ni
// cuentan en el promedio; un 0 sí cuenta. Mismas validaciones y avisos que el bot.

const GENERAL = "general";
type Errores = { fecha?: string; general?: string; puntos?: Record<string, string> };

export function FormMediciones({ puntos, alGuardar }: { puntos: PuntoLluvia[]; alGuardar: () => void }) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  // null = "hoy", que se calcula al guardar (RB-25), como en la carga sin puntos.
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const fecha = fechaElegida ?? hoyAr;
  const [mm, setMm] = useState<Record<string, string>>({});
  const [errores, setErrores] = useState<Errores>({});
  const [revision, setRevision] = useState<RevisionMediciones | null>(null);
  const [listo, setListo] = useState<string | null>(null);
  const revisar = useRevisarMediciones();
  const cargar = useCargarMediciones();
  const unaVez = useUnaVez();
  const ocupado = revisar.isPending || cargar.isPending;
  useMarcarCarga("lluvia", Object.values(mm).some((t) => t.trim() !== ""));
  useIrAlError(errores);
  // Cada cambio invalida la revisión en curso: lo que se guarda es lo que se ve.
  const version = useRef(0);
  // La misma carga reintentada lleva la misma clave: no se duplica (RNF-01).
  const clave = useRef<{ datos: string; clave: string } | null>(null);

  const casilleros = [...puntos.map((p) => ({ id: p.id, nombre: p.nombre })), { id: GENERAL, nombre: "General (sin punto)" }];

  function editar() {
    version.current++;
    setRevision(null);
  }

  function mostrarError(err: unknown, ids: string[]) {
    const n = err instanceof ErrorApi ? /^mediciones\.(\d+)\./.exec(err.campo ?? "") : null;
    const mensaje = err instanceof Error ? err.message : "No se pudo guardar.";
    if (n && ids[Number(n[1])]) setErrores({ puntos: { [ids[Number(n[1])]]: mensaje } });
    else if (err instanceof ErrorApi && err.campo === "fecha") setErrores({ fecha: mensaje });
    else setErrores({ general: mensaje });
  }

  async function guardar(datos: DatosMediciones) {
    const v = version.current;
    const firma = JSON.stringify(datos);
    if (clave.current?.datos !== firma) clave.current = { datos: firma, clave: nuevaClave() };
    try {
      const r = await cargar.mutateAsync({ datos, clave: clave.current.clave });
      clave.current = null;
      setRevision(null);
      setListo(`Listo: ${formatearMm(r.promedio_mm)} mm${r.lluvias.length > 1 ? ` de promedio en ${r.lluvias.length} puntos` : ""} el ${fechaCorta(r.fecha)}.`);
      if (version.current === v) setMm({});
      alGuardar();
    } catch (err) {
      setRevision(null);
      mostrarError(err, datos.mediciones.map((m) => m.punto_id ?? GENERAL));
    }
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setListo(null);
      setErrores({});
      const f = fechaElegida ?? hoy();
      if (!f) return setErrores({ fecha: "Elegí la fecha de la lluvia." });
      const malos: Record<string, string> = {};
      const mediciones: DatosMediciones["mediciones"] = [];
      for (const c of casilleros) {
        const texto = mm[c.id] ?? "";
        if (!texto.trim()) continue;
        const n = normalizarNumero(texto);
        if (esAmbiguo(texto)) malos[c.id] = `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.`;
        else if (n === null) malos[c.id] = "Escribí los mm, por ejemplo 25 o 12,5.";
        else mediciones.push({ punto_id: c.id === GENERAL ? null : c.id, mm: n });
      }
      if (Object.keys(malos).length) return setErrores({ puntos: malos });
      if (!mediciones.length) return setErrores({ general: "Escribí los mm de al menos un punto." });
      const v = version.current;
      try {
        const r = await revisar.mutateAsync({ fecha: f, mediciones });
        if (version.current !== v) return;
        if (r.avisos.length) setRevision(r);
        else await guardar({ fecha: r.fecha, mediciones: r.mediciones });
      } catch (err) {
        mostrarError(err, mediciones.map((m) => m.punto_id ?? GENERAL));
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
            {[{ texto: "Hoy", f: hoyAr, valor: null }, { texto: "Ayer", f: ayer, valor: ayer }].map((o) => (
              <button key={o.texto} type="button" className={`boton boton--chico${fecha === o.f ? " boton--elegido" : ""}`} aria-pressed={fecha === o.f}
                onClick={() => { editar(); setFechaElegida(o.valor); }}>{o.texto}</button>
            ))}
          </div>
          <label htmlFor="lluvia-fecha" className="solo-lector">Fecha de la lluvia</label>
          <input id="lluvia-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => { editar(); setFechaElegida(e.target.value); }}
            aria-invalid={!!errores.fecha} aria-describedby={errores.fecha ? "lluvia-fecha-error" : undefined} />
        </fieldset>
        {errores.fecha && <span id="lluvia-fecha-error" className="campo__error">{errores.fecha}</span>}
      </div>

      <p className="suave">Milímetros en cada punto. Los que dejes vacíos no cuentan en el promedio.</p>
      {casilleros.map((c) => {
        const error = errores.puntos?.[c.id];
        return (
          <div className="campo" key={c.id}>
            <label htmlFor={`lluvia-mm-${c.id}`}>{c.nombre}</label>
            <input id={`lluvia-mm-${c.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" value={mm[c.id] ?? ""}
              onChange={(e) => { editar(); setMm({ ...mm, [c.id]: e.target.value }); }}
              aria-invalid={!!error} aria-describedby={error ? `lluvia-mm-${c.id}-error` : undefined} />
            {error && <span id={`lluvia-mm-${c.id}-error`} className="campo__error">{error}</span>}
          </div>
        );
      })}

      {revision ? (
        <Aviso tipo="atencion">
          <ul>{revision.avisos.map((a) => <li key={a}>{a}</li>)}</ul>
          <p style={{ margin: "0.75rem 0" }}>¿Guardás igual lo del {fechaCorta(revision.fecha)}?</p>
          <div className="botones">
            <button type="button" className="boton" onClick={() => setRevision(null)} disabled={ocupado}>Corregir</button>
            <button type="button" className="boton boton--principal" disabled={ocupado}
              onClick={() => void unaVez(() => guardar({ fecha: revision.fecha, mediciones: revision.mediciones }))}>
              {cargar.isPending ? "Guardando…" : "Guardar igual"}
            </button>
          </div>
        </Aviso>
      ) : (
        <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar lluvia"}</button>
      )}
    </form>
  );
}
