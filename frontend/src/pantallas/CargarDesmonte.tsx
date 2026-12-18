import { falloSinDatos } from "../api/consultas";
import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useCampos } from "../api/campos";
import { useCargarDesmonte, useRevisarDesmonte } from "../api/desmontes";
import { ErrorApi, nuevaClave } from "../api/cliente";
import type { DatosDesmonte, Desmonte, Moneda } from "../api/tipos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, Cargando, Encabezado, useIrAlError, useUnaVez } from "../ui/comunes";
import { useOrigen, useVolver } from "../ui/volver";
import { hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, normalizarNumero } from "../util/numeros";
import { costoDe, ha } from "./Desmontes";

// Cargar un desmonte (RF-02, RN-18): el lote, la fecha, las ha y el costo, por ha o total, en dólares o pesos. Pasa ha
// de monte a limpias antes de la siembra y su costo va al establecimiento. Revisar y guardar, como las lluvias.

type Por = "ha" | "total";
type Errores = { lote?: string; fecha?: string; ha?: string; costo?: string; general?: string };

/** El campo del formulario al que pertenece un error de validación del backend. */
const CAMPO_DE_ERROR: Record<string, keyof Errores> = {
  lote_id: "lote", fecha: "fecha", ha: "ha", "costo.importe": "costo", "costo.por": "costo", "costo.moneda": "costo",
};

export function CargarDesmonte() {
  const [hecho, setHecho] = useState<Desmonte | null>(null);
  // Cambia con "Cargar otro": el formulario arranca de cero.
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/desmontes", texto: "Desmontes" });
  const origen = useOrigen();

  return (
    <>
      <Encabezado titulo="Cargar desmonte" volver={volver} />
      <section className="hoja">
        {hecho ? (
          <div aria-label="Listo">
            <Aviso tipo="ok">
              Listo: {ha(hecho.ha)} desmontadas en {hecho.lote.campo} · {hecho.lote.nombre}{costoDe(hecho) ? ` (${costoDe(hecho)})` : ""}.
            </Aviso>
            <div className="botones">
              <Link className="boton" to="/desmontes" state={origen()}>Ver los desmontes</Link>
              <button type="button" className="boton boton--principal" onClick={() => { setHecho(null); setVuelta(vuelta + 1); }}>Cargar otro</button>
            </div>
          </div>
        ) : (
          <FormDesmonte key={vuelta} alGuardar={setHecho} />
        )}
      </section>
    </>
  );
}

function FormDesmonte({ alGuardar }: { alGuardar: (d: Desmonte) => void }) {
  const campos = useCampos();
  // Solo los lotes que todavía tienen monte. Con el ciclo abierto el backend rechaza el desmonte y lo explica.
  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.filter((l) => Number(l.ha_monte) > 0).map((l) => ({ campo: c.nombre, lote: l })));
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  const [loteId, setLoteId] = useState("");
  // null = "hoy", que se calcula al guardar: si la pantalla queda abierta y pasa la medianoche, sigue siendo hoy (RB-25).
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const fecha = fechaElegida ?? hoyAr;
  const [haTexto, setHa] = useState("");
  const [por, setPor] = useState<Por>("ha");
  const [importe, setImporte] = useState("");
  const [moneda, setMoneda] = useState<Moneda>("USD");
  useMarcarCarga("desmonte", haTexto.trim() !== "" || importe.trim() !== "");
  const [errores, setErrores] = useState<Errores>({});
  useIrAlError(errores);
  const revisar = useRevisarDesmonte();
  const cargar = useCargarDesmonte();
  const ocupado = revisar.isPending || cargar.isPending;
  const unaVez = useUnaVez();

  // Clave contra duplicados: la misma carga reintentada lleva la misma clave y el backend no la carga dos veces.
  const clave = useRef<{ datos: string; clave: string } | null>(null);
  function claveDe(datos: DatosDesmonte) {
    const firma = JSON.stringify(datos);
    if (clave.current?.datos !== firma) clave.current = { datos: firma, clave: nuevaClave() };
    return clave.current.clave;
  }

  function mostrarError(err: unknown) {
    const campo = err instanceof ErrorApi && err.codigo === "validacion" && err.campo ? CAMPO_DE_ERROR[err.campo] : undefined;
    if (campo && err instanceof ErrorApi) setErrores({ [campo]: err.message });
    else setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
  }

  function leer(texto: string, falta: string, ejemplo: string): { valor: string } | { error: string } {
    if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
    const valor = normalizarNumero(texto);
    return valor === null ? { error: `${falta}, por ejemplo ${ejemplo}.` } : { valor };
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setErrores({});
      if (!loteId) return setErrores({ lote: "Elegí el lote." });
      const h = leer(haTexto, "Escribí las hectáreas desmontadas", "15 o 12,5");
      if ("error" in h) return setErrores({ ha: h.error });
      const c = leer(importe, por === "ha" ? "Escribí el costo por hectárea" : "Escribí el costo total", por === "ha" ? "2000" : "30000");
      if ("error" in c) return setErrores({ costo: c.error });
      const datos: DatosDesmonte = { lote_id: loteId, fecha: fechaElegida ?? hoy(), ha: h.valor, costo: { importe: c.valor, por, moneda } };
      try {
        // Mismas validaciones que el bot: primero se revisa; sin avisos, se guarda (decisión del 3/12).
        const r = await revisar.mutateAsync(datos);
        const aGuardar: DatosDesmonte = { lote_id: r.lote_id, fecha: r.fecha, ha: r.ha, costo: r.costo };
        alGuardar(await cargar.mutateAsync({ datos: aGuardar, clave: claveDe(aGuardar) }));
        clave.current = null; // guardado: uno igual después es otro desmonte
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar desmonte">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}

      <div className="campo">
        <label htmlFor="desmonte-lote">Lote</label>
        {campos.isPending ? (
          <Cargando texto="Cargando lotes…" />
        ) : falloSinDatos(campos) ? (
          <Aviso tipo="error">
            {campos.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => campos.refetch()}>Reintentar</button>
          </Aviso>
        ) : lotes.length === 0 ? (
          <p className="suave" style={{ margin: 0 }}>Ningún lote tiene hectáreas de monte para desmontar.</p>
        ) : (
          <select
            id="desmonte-lote" value={loteId} onChange={(e) => setLoteId(e.target.value)}
            aria-invalid={!!errores.lote} aria-describedby={errores.lote ? "desmonte-lote-error" : undefined}
          >
            <option value="">Elegí el lote…</option>
            {lotes.map((x) => <option key={x.lote.id} value={x.lote.id}>{x.campo} · {x.lote.nombre} ({ha(x.lote.ha_monte)} de monte)</option>)}
          </select>
        )}
        {errores.lote && <span id="desmonte-lote-error" className="campo__error">{errores.lote}</span>}
      </div>

      <div className="campo">
        <fieldset>
          <legend>Fecha</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFechaElegida(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => setFechaElegida(ayer)}>Ayer</button>
          </div>
          <label htmlFor="desmonte-fecha" className="solo-lector">Fecha del desmonte</label>
          <input
            id="desmonte-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)}
            aria-invalid={!!errores.fecha} aria-describedby={errores.fecha ? "desmonte-fecha-error" : undefined}
          />
        </fieldset>
        {errores.fecha && <span id="desmonte-fecha-error" className="campo__error">{errores.fecha}</span>}
      </div>

      <div className="campo">
        <label htmlFor="desmonte-ha">Hectáreas desmontadas</label>
        <input
          id="desmonte-ha" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0"
          value={haTexto} onChange={(e) => setHa(e.target.value)}
          aria-invalid={!!errores.ha} aria-describedby={errores.ha ? "desmonte-ha-error" : undefined}
        />
        {errores.ha && <span id="desmonte-ha-error" className="campo__error">{errores.ha}</span>}
      </div>

      <div className="campo">
        <fieldset>
          <legend>El costo es</legend>
          <div className="opciones">
            <button type="button" className={`boton boton--chico${por === "ha" ? " boton--elegido" : ""}`} aria-pressed={por === "ha"} onClick={() => setPor("ha")}>Por ha</button>
            <button type="button" className={`boton boton--chico${por === "total" ? " boton--elegido" : ""}`} aria-pressed={por === "total"} onClick={() => setPor("total")}>Total</button>
          </div>
        </fieldset>
      </div>

      <div className="campo">
        <label htmlFor="desmonte-costo">{por === "ha" ? "Costo por hectárea" : "Costo total"}</label>
        <input
          id="desmonte-costo" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0"
          value={importe} onChange={(e) => setImporte(e.target.value)}
          aria-invalid={!!errores.costo} aria-describedby={errores.costo ? "desmonte-costo-error" : undefined}
        />
        {errores.costo && <span id="desmonte-costo-error" className="campo__error">{errores.costo}</span>}
      </div>

      <div className="campo">
        <fieldset>
          <legend>En</legend>
          <div className="opciones">
            <button type="button" className={`boton boton--chico${moneda === "USD" ? " boton--elegido" : ""}`} aria-pressed={moneda === "USD"} onClick={() => setMoneda("USD")}>Dólares</button>
            <button type="button" className={`boton boton--chico${moneda === "ARS" ? " boton--elegido" : ""}`} aria-pressed={moneda === "ARS"} onClick={() => setMoneda("ARS")}>Pesos</button>
          </div>
        </fieldset>
      </div>

      <button type="submit" className="boton boton--principal" disabled={ocupado || lotes.length === 0}>
        {ocupado ? "Guardando…" : "Guardar desmonte"}
      </button>
    </form>
  );
}
