import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useCampos, useConfiguracion } from "../../api/campos";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { useCargarLabor, useCerrarLote, useRevisarLabor } from "../../api/labores";
import type {
  CostoReal, DatosLabor, Equipo, InsumoCarga, Labor, ResultadoProducto, RevisionLabor, Temporales, UnidadInsumo,
} from "../../api/tipos";
import { Aviso, useUnaVez } from "../../ui/comunes";
import { useMarcarCarga } from "../../ui/cargaEnCurso";
import { fechaCorta, hoy, sumarDias } from "../../util/fechas";
import { esAmbiguo, formatearSinCeros, normalizarNumero } from "../../util/numeros";
import { BuscadorProducto, ETIQUETA_UNIDAD } from "./Insumos";

// Formulario de una labor (RF-08 a RF-10, RF-27): lo mínimo a la vista y lo opcional, a pedido. Una labor no se edita:
// se anula y se vuelve a cargar (RN-35). Toda carga se revisa antes de guardar, con los mismos avisos que el bot.

type Costeo = "ninguno" | "temporales" | "costo" | "propio";
type Errores = Record<string, string>;

interface InsumoForm {
  id: number;
  producto: ResultadoProducto;
  modo: "dosis" | "cantidad";
  valor: string;
  unidad: UnidadInsumo;
}

const EQUIPOS: { valor: Equipo; texto: string }[] = [
  { valor: "mosquito", texto: "Mosquito" }, { valor: "dron", texto: "Dron" }, { valor: "avion", texto: "Avión" },
];

/** Un número escrito o el texto del error para mostrar. */
function numero(texto: string, error: string): { ok: string } | { error: string } {
  if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
  const n = normalizarNumero(texto);
  return n === null ? { error } : { ok: n };
}

interface Props {
  alGuardar: (labor: Labor) => void;
  alCancelar: () => void;
}

export function FormLabor({ alGuardar, alCancelar }: Props) {
  const campos = useCampos();
  const config = useConfiguracion();
  const revisar = useRevisarLabor();
  const cargar = useCargarLabor();
  const cerrarLote = useCerrarLote();
  const unaVez = useUnaVez();

  const hoyAr = hoy();
  const [loteId, setLoteId] = useState("");
  const [fechaElegida, setFechaElegida] = useState<string | null>(null); // null = "hoy", que se calcula al guardar (RB-25)
  const fecha = fechaElegida ?? hoyAr;
  const [grupo, setGrupo] = useState(""); // código del tipo; "pulverizacion" agrupa los tres equipos
  const [equipo, setEquipo] = useState<Equipo>("mosquito");
  const [haEscrita, setHaEscrita] = useState<string | null>(null);
  const [cultivoElegido, setCultivoElegido] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [contratado, setContratado] = useState(false);
  const [costeo, setCosteo] = useState<Costeo>("ninguno");
  const [importe, setImporte] = useState("");
  const [por, setPor] = useState<"ha" | "total">("ha");
  const [moneda, setMoneda] = useState<"USD" | "ARS">("USD");
  const [tipoCambio, setTipoCambio] = useState("");
  const [personas, setPersonas] = useState("");
  const [dias, setDias] = useState("");
  const [horas, setHoras] = useState("");
  const [pago, setPago] = useState("");
  const [insumos, setInsumos] = useState<InsumoForm[]>([]);
  const [agregando, setAgregando] = useState(false);
  const siguiente = useRef(1);

  // Un error vale solo mientras el formulario no cambie: apenas la persona corrige algo, deja de mostrarse.
  const [fallo, setFallo] = useState<{ firma: string; errores: Errores; caso: string | null } | null>(null);
  const [revision, setRevision] = useState<{ firma: string; datos: DatosLabor; r: RevisionLabor } | null>(null);
  const clave = useRef<{ firma: string; clave: string } | null>(null);
  useMarcarCarga("labor", !!(loteId || fechaElegida || grupo || haEscrita || cultivoElegido || descripcion || contratado
    || importe || personas || dias || horas || pago || insumos.length > 0));

  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => ({ campo: c.nombre, lote: l })));
  const lote = lotes.find((x) => x.lote.id === loteId)?.lote;
  const tipos = config.data?.tipos_labor ?? [];
  const esPulverizacion = grupo === "pulverizacion";
  const codigo = esPulverizacion ? `pulverizacion_${equipo}` : grupo;
  const tipo = tipos.find((t) => t.codigo === codigo);
  const esSiembra = codigo === "siembra";
  const temporalesTipo = tipo?.costeo === "temporales";

  const haDefecto = lote ? formatearSinCeros(lote.ciclo?.ha_limpias ?? lote.ha_limpias) : "";
  const ha = haEscrita ?? haDefecto;
  const semilla = insumos.find((i) => i.producto.categoria === "semilla")?.producto;
  const cultivoId = esSiembra ? cultivoElegido || semilla?.cultivo?.id || "" : "";

  // "Pulverización" es una sola opción; el equipo se elige aparte (RN-11).
  const opcionesTipo = tipos.filter((t) => !t.equipo).map((t) => ({ valor: t.codigo, texto: t.nombre }));
  const antesDe = opcionesTipo.findIndex((o) => o.valor === "fertilizacion");
  opcionesTipo.splice(antesDe < 0 ? 1 : antesDe, 0, { valor: "pulverizacion", texto: "Pulverización" });

  const firmaForm = JSON.stringify([loteId, fecha, grupo, equipo, ha, cultivoId, descripcion, contratado, costeo, importe, por, moneda, tipoCambio, personas, dias, horas, pago, insumos.map((i) => [i.producto.nombre, i.modo, i.valor, i.unidad])]);
  const errores: Errores = fallo?.firma === firmaForm ? fallo.errores : {};
  const caso = fallo?.firma === firmaForm ? fallo.caso : null;
  const setErrores = (e: Errores, c: string | null = null) => setFallo({ firma: firmaForm, errores: e, caso: c });

  /** Lo escrito listo para mandar, o los errores para mostrar. */
  function armar(): { datos: DatosLabor } | { errores: Errores } {
    const e: Errores = {};
    if (!loteId) e.lote_id = "Elegí el lote.";
    if (!grupo) e.tipo = "Elegí qué labor fue.";
    let haN = "";
    const h = numero(ha, "Escribí las ha, por ejemplo 120 o 12,5.");
    if ("error" in h) e.ha = h.error;
    else haN = h.ok;
    if (esSiembra && !cultivoId) e.cultivo_id = "Elegí el cultivo que se sembró.";
    if (codigo === "otra" && !descripcion.trim()) e.descripcion = "Contá qué se hizo.";

    let costoReal: CostoReal | null = null;
    let temporales: Temporales | null = null;
    const quiereCosto = (temporalesTipo && costeo === "costo") || (!temporalesTipo && contratado && importe.trim() !== "");
    if (quiereCosto) {
      const i = numero(importe, "Escribí el importe, por ejemplo 12 o 12,5.");
      if ("error" in i) e["costo_real.importe"] = i.error;
      else {
        // En pesos se usa el tipo de cambio del día de la labor, salvo que se diga otro (RN-16, queda como manual).
        let tc: string | null = null;
        if (moneda === "ARS" && tipoCambio.trim()) {
          const t = numero(tipoCambio, "Escribí cuántos pesos vale un dólar, por ejemplo 1200.");
          if ("error" in t) e["costo_real.tipo_cambio"] = t.error;
          else tc = t.ok;
        }
        if (!e["costo_real.tipo_cambio"]) costoReal = { importe: i.ok, por, moneda, tipo_cambio: tc };
      }
    }
    if (temporalesTipo && costeo === "temporales") {
      const p = Number(personas.trim());
      if (!/^\d+$/.test(personas.trim()) || p <= 0) e["temporales.personas"] = "Escribí cuántas personas, por ejemplo 3.";
      const d = numero(dias, "Escribí los días, por ejemplo 2 o 1,5.");
      if ("error" in d) e["temporales.dias"] = d.error;
      let hN: string | null = null;
      if (horas.trim()) {
        const x = numero(horas, "Escribí las horas por día, por ejemplo 8.");
        if ("error" in x) e["temporales.horas_dia"] = x.error;
        else hN = x.ok;
      }
      let pN: string | null = null;
      if (pago.trim()) {
        const x = numero(pago, "Escribí el pago por hora en US$, por ejemplo 4,5.");
        if ("error" in x) e["temporales.pago_hora"] = x.error;
        else pN = x.ok;
      }
      if (!e["temporales.personas"] && !("error" in d)) temporales = { personas: p, dias: d.ok, horas_dia: hN, pago_hora: pN };
    }

    const lista: InsumoCarga[] = [];
    insumos.forEach((i, n) => {
      const x = numero(i.valor, `Escribí ${i.modo === "dosis" ? "la dosis" : "la cantidad"}, por ejemplo 2,5.`);
      if ("error" in x) {
        e[`insumos.${n}.valor`] = x.error;
        return;
      }
      lista.push({
        producto_id: i.producto.producto_id, catalogo_id: i.producto.producto_id ? null : i.producto.catalogo_id,
        dosis_ha: i.modo === "dosis" ? x.ok : null, cantidad: i.modo === "cantidad" ? x.ok : null, unidad: i.unidad,
      });
    });
    if (Object.keys(e).length) return { errores: e };
    return {
      datos: {
        lote_id: loteId, fecha, tipo: codigo, ha: haN, cultivo_id: esSiembra ? cultivoId : null,
        descripcion: codigo === "otra" ? descripcion.trim() : null, contratado: !temporalesTipo && contratado, costo_real: costoReal,
        personal_propio: temporalesTipo && costeo === "propio", temporales, insumos: lista,
      },
    };
  }

  const armado = armar();
  // Lo que se revisó vale solo mientras el formulario no cambie: lo que se guarda es lo que se ve.
  const firmaActual = "datos" in armado ? JSON.stringify(armado.datos) : null;
  const ocupado = revisar.isPending || cargar.isPending || cerrarLote.isPending;

  // Clave contra duplicados atada a los datos: la misma carga reintentada lleva la misma clave (RNF-01, RB-02).
  function claveDe(firma: string) {
    if (clave.current?.firma !== firma) clave.current = { firma, clave: nuevaClave() };
    return clave.current.clave;
  }

  function mostrarError(err: unknown) {
    setRevision(null);
    if (err instanceof ErrorApi && err.codigo === "validacion") {
      setErrores({ [err.campo ?? "general"]: err.message }, err.caso ?? null);
    } else {
      setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
    }
  }

  async function guardar(datos: DatosLabor, firma: string) {
    try {
      const l = await cargar.mutateAsync({ datos, clave: claveDe(firma) });
      clave.current = null; // guardada: una carga igual después es otra labor
      alGuardar(l);
    } catch (err) {
      mostrarError(err);
    }
  }

  function enviar(ev: FormEvent) {
    ev.preventDefault();
    void unaVez(async () => {
      setErrores({});
      setRevision(null);
      if ("errores" in armado) return setErrores(armado.errores);
      const { datos } = armado;
      const firma = JSON.stringify(datos);
      try {
        const r = await revisar.mutateAsync(datos);
        if (r.avisos.length) setRevision({ firma, datos, r });
        else await guardar(datos, firma);
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  /** "Cerrar el lote y seguir" (RN-02): como el bot, cierra el ciclo abierto en la fecha de la siembra; después se vuelve a guardar. */
  function cerrarYSeguir() {
    void unaVez(async () => {
      try {
        await cerrarLote.mutateAsync({ id: loteId, fecha });
        setErrores({});
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  function elegirProducto(p: ResultadoProducto) {
    // RN-13: la dosis de siembra de soja y trigo es en kg/ha; en girasol y maíz, en bolsas/ha.
    const enKg = p.categoria === "semilla" && (p.cultivo?.nombre === "Soja" || p.cultivo?.nombre === "Trigo");
    const unidad: UnidadInsumo = enKg ? "kg" : p.unidad;
    setInsumos([...insumos, { id: siguiente.current++, producto: p, modo: "dosis", valor: "", unidad }]);
    setAgregando(false);
  }
  const cambiarInsumo = (id: number, cambio: Partial<InsumoForm>) => setInsumos(insumos.map((i) => (i.id === id ? { ...i, ...cambio } : i)));

  const errorDe = (k: string) => errores[k] && <span className="campo__error" role="alert">{errores[k]}</span>;
  const revisionVigente = revision && revision.firma === firmaActual ? revision : null;

  /** Una semilla solo va en una siembra, y del cultivo elegido (RN-36). */
  const admiteProducto = (p: ResultadoProducto) => p.categoria !== "semilla" || (esSiembra && (!cultivoId || p.cultivo?.id === cultivoId));

  return (
    <form className="tarjeta" onSubmit={enviar} noValidate aria-label="Cargar labor">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}

      <div className="campo">
        <label htmlFor="labor-lote">Lote</label>
        <select id="labor-lote" value={loteId} onChange={(e) => { setLoteId(e.target.value); setHaEscrita(null); }} aria-invalid={!!errores.lote_id}>
          <option value="">Elegí el lote…</option>
          {lotes.map((x) => <option key={x.lote.id} value={x.lote.id}>{x.campo} · {x.lote.nombre}</option>)}
        </select>
        {lote && (
          <span className="suave">
            {lote.ciclo ? (lote.ciclo.estado === "abierto" ? `Ciclo ${lote.ciclo.nombre}` : "Ciclo en preparación") : "Todavía sin ciclo: esta labor lo abre."}
            {" · "}{formatearSinCeros(lote.ciclo?.ha_limpias ?? lote.ha_limpias)} ha limpias
          </span>
        )}
        {errorDe("lote_id")}
        {caso === "otro_ciclo_abierto" && (
          <button type="button" className="boton boton--chico" onClick={cerrarYSeguir} disabled={ocupado}>Cerrar el lote y seguir</button>
        )}
      </div>

      <div className="campo">
        <fieldset>
          <legend>Fecha</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFechaElegida(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === sumarDias(hoyAr, -1) ? " boton--elegido" : ""}`} aria-pressed={fecha === sumarDias(hoyAr, -1)} onClick={() => setFechaElegida(sumarDias(hoyAr, -1))}>Ayer</button>
          </div>
          <label htmlFor="labor-fecha" className="solo-lector">Fecha de la labor</label>
          <input id="labor-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)} aria-invalid={!!errores.fecha} />
        </fieldset>
        {errorDe("fecha")}
      </div>

      <div className="campo">
        <label htmlFor="labor-tipo">Labor</label>
        <select id="labor-tipo" value={grupo} onChange={(e) => setGrupo(e.target.value)} aria-invalid={!!errores.tipo}>
          <option value="">Elegí la labor…</option>
          {opcionesTipo.map((o) => <option key={o.valor} value={o.valor}>{o.texto}</option>)}
        </select>
        {errorDe("tipo")}
        {caso === "equipo_no_propio" && (
          <button type="button" className="boton boton--chico" onClick={() => { setContratado(true); }}>Fue contratada</button>
        )}
      </div>

      {esPulverizacion && (
        <div className="campo">
          <fieldset>
            <legend>Equipo</legend>
            <div className="opciones">
              {EQUIPOS.map((q) => (
                <button key={q.valor} type="button" className={`boton boton--chico${equipo === q.valor ? " boton--elegido" : ""}`} aria-pressed={equipo === q.valor} onClick={() => setEquipo(q.valor)}>
                  {q.texto}
                </button>
              ))}
            </div>
          </fieldset>
        </div>
      )}

      {esSiembra && (
        <div className="campo">
          <label htmlFor="labor-cultivo">Cultivo</label>
          <select id="labor-cultivo" value={cultivoId} onChange={(e) => setCultivoElegido(e.target.value)} aria-invalid={!!errores.cultivo_id}>
            <option value="">Elegí el cultivo…</option>
            {config.data?.cultivos.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
          </select>
          {errorDe("cultivo_id")}
        </div>
      )}

      {codigo === "otra" && (
        <div className="campo">
          <label htmlFor="labor-descripcion">¿Qué se hizo?</label>
          <input id="labor-descripcion" value={descripcion} onChange={(e) => setDescripcion(e.target.value)} autoComplete="off" aria-invalid={!!errores.descripcion} />
          {errorDe("descripcion")}
        </div>
      )}

      <div className="campo">
        <label htmlFor="labor-ha">Hectáreas</label>
        <input id="labor-ha" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={ha} onChange={(e) => setHaEscrita(e.target.value)} aria-invalid={!!errores.ha} />
        {errorDe("ha")}
      </div>

      <section aria-label="Insumos">
        {insumos.map((i, n) => {
          const esSemilla = i.producto.categoria === "semilla";
          const etiqueta = i.modo === "dosis" ? `Dosis por ha de ${i.producto.nombre}` : `Cantidad total de ${i.producto.nombre}`;
          const prefijo = `insumos.${n}.`;
          const erroresInsumo = Object.entries(errores).filter(([k]) => k.startsWith(prefijo));
          return (
            <div key={i.id} className="tarjeta" role="group" aria-label={`Insumo ${i.producto.nombre}`}>
              <div className="lista__item" style={{ borderBottom: 0, paddingTop: 0 }}>
                <strong>{i.producto.nombre}</strong>
                <button type="button" className="boton boton--chico boton--peligro" onClick={() => setInsumos(insumos.filter((x) => x.id !== i.id))} aria-label={`Quitar ${i.producto.nombre}`}>Quitar</button>
              </div>
              <div className="opciones" style={{ marginBottom: "0.5rem" }}>
                <button type="button" className={`boton boton--chico${i.modo === "dosis" ? " boton--elegido" : ""}`} aria-pressed={i.modo === "dosis"} onClick={() => cambiarInsumo(i.id, { modo: "dosis" })}>Por ha</button>
                <button type="button" className={`boton boton--chico${i.modo === "cantidad" ? " boton--elegido" : ""}`} aria-pressed={i.modo === "cantidad"} onClick={() => cambiarInsumo(i.id, { modo: "cantidad" })}>Total</button>
              </div>
              <div className="campo">
                <label htmlFor={`insumo-${i.id}`}>{etiqueta}</label>
                <input id={`insumo-${i.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={i.valor} onChange={(e) => cambiarInsumo(i.id, { valor: e.target.value })} />
              </div>
              {esSemilla ? (
                <div className="campo">
                  <label htmlFor={`unidad-${i.id}`}>Unidad de la semilla</label>
                  <select id={`unidad-${i.id}`} value={i.unidad} onChange={(e) => cambiarInsumo(i.id, { unidad: e.target.value as UnidadInsumo })}>
                    <option value="kg">kg</option>
                    <option value="bolsa">bolsas</option>
                    {i.producto.semillas_por_bolsa ? <option value="semilla">semillas</option> : null}
                  </select>
                </div>
              ) : (
                <span className="suave">{ETIQUETA_UNIDAD[i.producto.unidad]}{i.modo === "dosis" ? " por ha" : " en total"}</span>
              )}
              {erroresInsumo.map(([k, m]) => <span key={k} className="campo__error" role="alert">{m}</span>)}
            </div>
          );
        })}
        {agregando ? (
          <div className="tarjeta">
            <BuscadorProducto admite={admiteProducto} alElegir={elegirProducto} />
            <button type="button" className="boton boton--chico" onClick={() => setAgregando(false)}>Cancelar</button>
          </div>
        ) : (
          <button type="button" className="boton" style={{ width: "100%", marginBottom: "var(--espacio)" }} onClick={() => setAgregando(true)}>Agregar insumo</button>
        )}
      </section>

      {tipo && !temporalesTipo && (
        <div className="campo">
          <label className="opciones" style={{ alignItems: "center", fontWeight: 600 }}>
            <input type="checkbox" checked={contratado} onChange={(e) => setContratado(e.target.checked)} style={{ width: "1.5rem", height: "1.5rem" }} />
            Contraté el servicio
          </label>
          {contratado && (
            <CostoDicho
              importe={importe} setImporte={setImporte} por={por} setPor={setPor} moneda={moneda} setMoneda={setMoneda}
              tipoCambio={tipoCambio} setTipoCambio={setTipoCambio} errorTc={errores["costo_real.tipo_cambio"]} error={errores["costo_real.importe"]} ayuda="Opcional: si lo dejás vacío se usa el precio de referencia."
            />
          )}
        </div>
      )}

      {tipo && temporalesTipo && (
        <div className="campo">
          <fieldset>
            <legend>¿Cómo se costea?</legend>
            <div className="opciones">
              {([["ninguno", "Después"], ["temporales", "Temporales"], ["costo", "Costo dicho"], ["propio", "Personal propio"]] as [Costeo, string][]).map(([v, t]) => (
                <button key={v} type="button" className={`boton boton--chico${costeo === v ? " boton--elegido" : ""}`} aria-pressed={costeo === v} onClick={() => setCosteo(v)}>{t}</button>
              ))}
            </div>
          </fieldset>
          {costeo === "temporales" && (
            <>
              <Num id="temp-personas" etiqueta="Personas" valor={personas} poner={setPersonas} error={errores["temporales.personas"]} />
              <Num id="temp-dias" etiqueta="Días" valor={dias} poner={setDias} error={errores["temporales.dias"]} />
              <details>
                <summary>Cambiar horas por día o pago por hora</summary>
                <Num id="temp-horas" etiqueta="Horas por día" valor={horas} poner={setHoras} error={errores["temporales.horas_dia"]} ayuda="Si no, las de referencia." />
                <Num id="temp-pago" etiqueta="Pago por hora (US$)" valor={pago} poner={setPago} error={errores["temporales.pago_hora"]} ayuda="Si no, el de referencia." />
              </details>
            </>
          )}
          {costeo === "costo" && (
            <CostoDicho importe={importe} setImporte={setImporte} por={por} setPor={setPor} moneda={moneda} setMoneda={setMoneda} tipoCambio={tipoCambio} setTipoCambio={setTipoCambio} errorTc={errores["costo_real.tipo_cambio"]} error={errores["costo_real.importe"]} />
          )}
          {costeo === "ninguno" && <span className="suave">Queda con costo incompleto hasta que se cargue.</span>}
        </div>
      )}

      {revisionVigente ? (
        <Aviso tipo="atencion">
          <ul>{revisionVigente.r.avisos.map((a) => <li key={a}>{a}</li>)}</ul>
          <p style={{ margin: "0.75rem 0" }}>
            ¿Guardás {revisionVigente.r.tipo.nombre.toLowerCase()} en {revisionVigente.r.lote.nombre}, {formatearSinCeros(revisionVigente.r.ha)} ha del {fechaCorta(revisionVigente.r.fecha)}, igual?
          </p>
          <div className="botones">
            <button type="button" className="boton" onClick={() => setRevision(null)} disabled={ocupado}>Corregir</button>
            <button type="button" className="boton boton--principal" disabled={ocupado} onClick={() => void unaVez(() => guardar(revisionVigente.datos, revisionVigente.firma))}>
              {cargar.isPending ? "Guardando…" : "Guardar igual"}
            </button>
          </div>
        </Aviso>
      ) : (
        <div className="botones">
          <button type="button" className="boton" onClick={alCancelar} disabled={ocupado}>Cancelar</button>
          <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar labor"}</button>
        </div>
      )}
    </form>
  );
}

function Num({ id, etiqueta, valor, poner, error, ayuda }: { id: string; etiqueta: string; valor: string; poner: (t: string) => void; error?: string; ayuda?: ReactNode }) {
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      <input id={id} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={valor} onChange={(e) => poner(e.target.value)} aria-invalid={!!error} />
      {ayuda && !error && <span className="suave">{ayuda}</span>}
      {error && <span className="campo__error" role="alert">{error}</span>}
    </div>
  );
}

interface PropsCosto {
  importe: string; setImporte: (t: string) => void;
  por: "ha" | "total"; setPor: (p: "ha" | "total") => void;
  moneda: "USD" | "ARS"; setMoneda: (m: "USD" | "ARS") => void;
  tipoCambio: string; setTipoCambio: (t: string) => void; errorTc?: string;
  error?: string; ayuda?: string;
}

/** Costo real dicho: importe, por ha o total, en US$ o en pesos (RN-01, RF-10). */
function CostoDicho({ importe, setImporte, por, setPor, moneda, setMoneda, tipoCambio, setTipoCambio, errorTc, error, ayuda }: PropsCosto) {
  return (
    <>
      <Num id="costo-importe" etiqueta="Costo" valor={importe} poner={setImporte} error={error} ayuda={ayuda} />
      <div className="opciones">
        <button type="button" className={`boton boton--chico${por === "ha" ? " boton--elegido" : ""}`} aria-pressed={por === "ha"} onClick={() => setPor("ha")}>Por ha</button>
        <button type="button" className={`boton boton--chico${por === "total" ? " boton--elegido" : ""}`} aria-pressed={por === "total"} onClick={() => setPor("total")}>Total</button>
        <button type="button" className={`boton boton--chico${moneda === "USD" ? " boton--elegido" : ""}`} aria-pressed={moneda === "USD"} onClick={() => setMoneda("USD")}>US$</button>
        <button type="button" className={`boton boton--chico${moneda === "ARS" ? " boton--elegido" : ""}`} aria-pressed={moneda === "ARS"} onClick={() => setMoneda("ARS")}>Pesos</button>
      </div>
      {moneda === "ARS" && (
        <details open={!!errorTc}>
          <summary>Usar otro tipo de cambio</summary>
          <Num id="costo-tc" etiqueta="Pesos por US$" valor={tipoCambio} poner={setTipoCambio} error={errorTc} ayuda="Si no, el del día de la labor." />
        </details>
      )}
    </>
  );
}
