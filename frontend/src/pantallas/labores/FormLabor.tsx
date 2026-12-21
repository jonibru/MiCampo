import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useCampos, useConfiguracion } from "../../api/campos";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { useCargarLabor, useCerrarLote, useRevisarLabor } from "../../api/labores";
import type {
  CostoRealCarga, DatosLabor, InsumoCarga, Labor, Lote, Moneda, ResultadoProducto, RevisionLabor, UnidadInsumo,
} from "../../api/tipos";
import { surcoDe } from "../../ui/surco";
import { Aviso, useIrAlError, useUnaVez } from "../../ui/comunes";
import { useMarcarCarga } from "../../ui/cargaEnCurso";
import { fechaCorta, hoy, sumarDias } from "../../util/fechas";
import { esAmbiguo, formatearSinCeros, multiplicarTextos, normalizarNumero } from "../../util/numeros";
import { BuscadorProducto, ETIQUETA_UNIDAD } from "./Insumos";

// Formulario de una labor en una sola pantalla (RF-08 a RF-10, RF-27, RF-44): lote,
// cuándo, qué se hizo (desplegable), hectáreas, insumos y costo. Una labor no se edita: se anula y se vuelve a cargar
// (RN-35). Toda carga se revisa antes de guardar, con los mismos avisos que el bot: siempre se ve el resumen, con
// "Guardar labor" (o "Guardar igual" si hay avisos) y "Corregir". Nunca se pide tipo de cambio.

type Errores = Record<string, string>;

interface InsumoForm {
  id: number;
  producto: ResultadoProducto;
  modo: "dosis" | "cantidad";
  valor: string;
  unidad: UnidadInsumo;
}

// Campos del backend que el formulario muestra junto a su dato (los de insumos van en cada insumo).
const CAMPOS_CON_LUGAR = new Set(["lote_id", "fecha", "tipo", "cultivo_id", "distancia_surcos_cm", "notas", "descripcion", "ha", "costo_real.importe"]);

/** Cómo se pulverizó: el final del código del tipo de labor. La selectiva va con mosquito, con su propio precio. */
type Pulverizacion = "mosquito" | "selectiva" | "dron" | "avion";
const EQUIPOS: { valor: Pulverizacion; texto: string }[] = [
  { valor: "mosquito", texto: "Mosquito" }, { valor: "selectiva", texto: "Selectiva" }, { valor: "dron", texto: "Dron" }, { valor: "avion", texto: "Avión" },
];

/** Distancias entre surcos más comunes, en cm (pedido del 17/12/2026). Cualquier otra se escribe. */
const DISTANCIAS = ["17.5", "38", "52", "70"];

/** Un número escrito o el texto del error para mostrar. */
function numero(texto: string, error: string): { ok: string } | { error: string } {
  if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
  const n = normalizarNumero(texto);
  return n === null ? { error } : { ok: n };
}

interface Props {
  alGuardar: (labor: Labor) => void;
}

export function FormLabor({ alGuardar }: Props) {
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
  const ayer = sumarDias(hoyAr, -1);
  const [otroDia, setOtroDia] = useState(false);
  const [grupo, setGrupo] = useState(""); // código del tipo; "pulverizacion" agrupa los equipos y "resiembra" es una siembra marcada
  const [equipo, setEquipo] = useState<Pulverizacion>("mosquito");
  const [haEscrita, setHaEscrita] = useState<string | null>(null);
  const [cultivoElegido, setCultivoElegido] = useState("");
  const [distancia, setDistancia] = useState<string>(""); // una de DISTANCIAS, "otra" (se escribe) o "" (no se dice)
  const [distanciaEscrita, setDistanciaEscrita] = useState("");
  const [notas, setNotas] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [contratado, setContratado] = useState(false);
  const [importe, setImporte] = useState("");
  const [por, setPor] = useState<"ha" | "total">("ha");
  const [moneda, setMoneda] = useState<"USD" | "ARS">("USD");
  const [insumos, setInsumos] = useState<InsumoForm[]>([]);
  const [agregando, setAgregando] = useState(false);
  const siguiente = useRef(1);

  // Un error vale solo mientras el formulario no cambie: apenas la persona corrige algo, deja de mostrarse.
  const [fallo, setFallo] = useState<{ firma: string; errores: Errores; caso: string | null } | null>(null);
  const [revision, setRevision] = useState<{ firma: string; datos: DatosLabor; r: RevisionLabor } | null>(null);
  const clave = useRef<{ firma: string; clave: string } | null>(null);
  useMarcarCarga("labor", !!(loteId || fechaElegida || grupo || haEscrita || cultivoElegido || distancia || notas || descripcion || contratado
    || importe || insumos.length > 0));

  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => ({ campo: c.nombre, lote: l })));
  const lote = lotes.find((x) => x.lote.id === loteId)?.lote;
  const tipos = config.data?.tipos_labor ?? [];
  const esPulverizacion = grupo === "pulverizacion";
  const esResiembra = grupo === "resiembra";
  const codigo = esPulverizacion ? `pulverizacion_${equipo}` : esResiembra ? "siembra" : grupo;
  const tipo = tipos.find((t) => t.codigo === codigo);
  const esSiembra = codigo === "siembra";
  // La carpida manual y "otra" se costean con lo que cuesta, sin "contraté el servicio" (17/12/2026): la carpida, si no
  // se dice, con su precio por ha de referencia; "otra", sin valor de referencia.
  const costoDicho = tipo?.costeo === "costo_dicho";
  const sinContratar = costoDicho || codigo === "carpida";

  const haDefecto = lote ? formatearSinCeros(lote.ciclo?.ha_limpias ?? lote.ha_limpias) : "";
  // Una resiembra suele ser de una parte del lote: las ha se escriben, no se proponen todas.
  const ha = haEscrita ?? (esResiembra ? "" : haDefecto);
  const semilla = insumos.find((i) => i.producto.categoria === "semilla")?.producto;
  const cultivoId = esSiembra ? cultivoElegido || semilla?.cultivo?.id || "" : "";

  // "Pulverización" es una sola opción; el equipo se elige aparte (RN-11).
  const opcionesTipo = tipos.filter((t) => !t.equipo).map((t) => ({ valor: t.codigo, texto: t.nombre }));
  const siembra = opcionesTipo.findIndex((o) => o.valor === "siembra");
  if (siembra >= 0) opcionesTipo.splice(siembra + 1, 0, { valor: "resiembra", texto: "Resiembra" });
  const antesDe = opcionesTipo.findIndex((o) => o.valor === "fertilizacion");
  opcionesTipo.splice(antesDe < 0 ? 1 : antesDe, 0, { valor: "pulverizacion", texto: "Pulverización" });

  const firmaForm = JSON.stringify([loteId, fecha, grupo, equipo, ha, cultivoId, distancia, distanciaEscrita, notas, descripcion, contratado, importe, por, moneda, insumos.map((i) => [i.producto.nombre, i.modo, i.valor, i.unidad])]);
  const errores: Errores = fallo?.firma === firmaForm ? fallo.errores : {};
  const caso = fallo?.firma === firmaForm ? fallo.caso : null;
  useIrAlError(errores);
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
    let surcos: string | null = null;
    if (esSiembra && distancia === "otra" && distanciaEscrita.trim()) {
      const s = numero(distanciaEscrita, "Escribí los cm, por ejemplo 42 o 52,5.");
      if ("error" in s) e.distancia_surcos_cm = s.error;
      else surcos = s.ok;
    } else if (esSiembra && distancia !== "otra") surcos = distancia || null;
    if (codigo === "otra" && !descripcion.trim()) e.descripcion = "Contá qué se hizo.";

    let costoReal: CostoRealCarga | null = null;
    const quiereCosto = importe.trim() !== "" && (sinContratar || contratado);
    if (quiereCosto) {
      const i = numero(importe, "Escribí el importe, por ejemplo 12 o 12,5.");
      if ("error" in i) e["costo_real.importe"] = i.error;
      // En pesos, la base usa el tipo de cambio actual: no se pide (RN-01, RN-16).
      else costoReal = { importe: i.ok, por, moneda };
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
        lote_id: loteId, fecha, tipo: codigo, ha: haN, cultivo_id: esSiembra ? cultivoId : null, distancia_surcos_cm: surcos, resiembra: esResiembra,
        notas: esSiembra ? notas.trim() || null : null,
        descripcion: codigo === "otra" ? descripcion.trim() : null, contratado: !sinContratar && contratado, costo_real: costoReal, insumos: lista,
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
      // Un campo sin lugar propio en el formulario (por ejemplo costo_real.moneda) se muestra arriba, nunca se pierde.
      const campo = err.campo && (CAMPOS_CON_LUGAR.has(err.campo) || /^insumos\.\d+\./.test(err.campo)) ? err.campo : "general";
      setErrores({ [campo]: err.message }, err.caso ?? null);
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
        // Siempre se revisa antes de guardar (decisión del 4/12/2026), haya avisos o no.
        setRevision({ firma, datos, r });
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

  const haLimpias = lote ? formatearSinCeros(lote.ciclo?.ha_limpias ?? lote.ha_limpias) : null;
  if (revisionVigente) {
    const r = revisionVigente.r;
    const d = revisionVigente.datos;
    return (
      <section className="hoja" aria-label="Revisá antes de guardar">
        <h2>Revisá antes de guardar</h2>
        <p className="lista__principal" style={{ margin: 0 }}>{r.tipo.nombre}</p>
        <p style={{ marginTop: 0 }}>{r.lote.nombre}, {formatearSinCeros(r.ha)} ha{r.distancia_surcos_cm && ` a ${formatearSinCeros(r.distancia_surcos_cm)} cm`}, {fechaCorta(r.fecha)}</p>
        {r.notas && <p className="suave">Notas: {r.notas}</p>}
        {r.insumos.length > 0 && (
          <ul className="lista" aria-label="Insumos de la labor">
            {r.insumos.map((i, n) => (
              <li key={`${n}-${i.producto.id}`} className="lista__item">
                {i.producto.nombre}: {i.dosis_ha && `${formatearSinCeros(i.dosis_ha)} ${ETIQUETA_UNIDAD[i.producto.unidad]}/ha, `}{formatearSinCeros(i.cantidad_producto)} {ETIQUETA_UNIDAD[i.producto.unidad]} en total
              </li>
            ))}
          </ul>
        )}
        {/* El costo tal como se escribió (el encargado lo carga aunque después no lo vea). */}
        {d.costo_real && (
          <p>{d.contratado ? "Servicio" : "Costo"}: {d.costo_real.moneda === "ARS" ? "$" : "US$"} {formatearSinCeros(d.costo_real.importe)} {d.costo_real.por === "ha" ? "por ha" : "en total"}</p>
        )}
        {r.avisos.length > 0 && <Aviso tipo="atencion"><ul>{r.avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
        <div className="botones">
          <button type="button" className="boton" onClick={() => setRevision(null)} disabled={ocupado}>Corregir</button>
          <button type="button" className="boton boton--principal" disabled={ocupado} onClick={() => void unaVez(() => guardar(revisionVigente.datos, revisionVigente.firma))}>
            {cargar.isPending ? "Guardando…" : r.avisos.length > 0 ? "Guardar igual" : "Guardar labor"}
          </button>
        </div>
      </section>
    );
  }

  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar labor" className="pasos">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}

      <fieldset className="hoja seccion hoja--paso">
        <legend className="seccion__titulo paso">¿En qué lote?</legend>
        <div className="lotes">
          {lotes.length === 0 && campos.isPending && <span className="suave">Cargando lotes…</span>}
          {lotes.map((x) => (
            <button key={x.lote.id} type="button" className="lote-opcion" aria-pressed={x.lote.id === loteId} aria-label={`${x.campo} · ${x.lote.nombre}`}
              onClick={() => { setLoteId(x.lote.id); setHaEscrita(null); }}>
              <span className={`surco surco--${surcoDe(x.lote)}`} aria-hidden="true" />
              <span className="lote-opcion__textos">
                <strong>{x.lote.nombre}</strong>
                <span className="suave">{x.campo} · {cicloDe(x.lote)}</span>
              </span>
              <strong className="lote-opcion__ha">{formatearSinCeros(x.lote.ciclo?.ha_limpias ?? x.lote.ha_limpias)} ha</strong>
            </button>
          ))}
        </div>
        {errorDe("lote_id")}
        {caso === "otro_ciclo_abierto" && (
          <button type="button" className="boton boton--chico" onClick={cerrarYSeguir} disabled={ocupado}>Cerrar el lote y seguir</button>
        )}
      </fieldset>

      <fieldset className="hoja seccion hoja--paso">
        <legend className="seccion__titulo paso">¿Cuándo?</legend>
        <div className="opciones">
          <button type="button" className={`boton boton--chico${!otroDia && fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={!otroDia && fecha === hoyAr} onClick={() => { setOtroDia(false); setFechaElegida(null); }}>Hoy</button>
          <button type="button" className={`boton boton--chico${!otroDia && fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={!otroDia && fecha === ayer} onClick={() => { setOtroDia(false); setFechaElegida(ayer); }}>Ayer</button>
          <button type="button" className={`boton boton--chico${otroDia ? " boton--elegido" : ""}`} aria-pressed={otroDia} onClick={() => setOtroDia(true)}>Otro día</button>
        </div>
        {otroDia && (
          <div className="campo" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
            <label htmlFor="labor-fecha">Fecha de la labor</label>
            <input id="labor-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)} aria-invalid={!!errores.fecha} />
          </div>
        )}
        {errorDe("fecha")}
      </fieldset>

      <section className="hoja seccion hoja--paso">
        <div className="campo">
          <label htmlFor="labor-tipo" className="seccion__titulo paso">¿Qué se hizo?</label>
          <select id="labor-tipo" value={grupo} onChange={(e) => setGrupo(e.target.value)} aria-invalid={!!errores.tipo}>
            <option value="">Elegí la labor…</option>
            {opcionesTipo.map((o) => <option key={o.valor} value={o.valor}>{o.texto}</option>)}
          </select>
          {errorDe("tipo")}
        </div>

        {esPulverizacion && (
          <fieldset className="campo">
            <legend>Equipo</legend>
            <div className="opciones">
              {EQUIPOS.map((q) => (
                <button key={q.valor} type="button" className={`boton boton--chico${equipo === q.valor ? " boton--elegido" : ""}`} aria-pressed={equipo === q.valor} onClick={() => setEquipo(q.valor)}>
                  {q.texto}
                </button>
              ))}
            </div>
          </fieldset>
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

        {esSiembra && (
          <fieldset className="campo">
            <legend>Distancia entre surcos, en cm (opcional)</legend>
            <div className="opciones">
              {/* Tocar la elegida la saca: el dato es opcional. */}
              {[...DISTANCIAS, "otra"].map((d) => (
                <button key={d} type="button" className={`boton boton--chico${distancia === d ? " boton--elegido" : ""}`} aria-pressed={distancia === d} onClick={() => setDistancia(distancia === d ? "" : d)}>
                  {d === "otra" ? "Otra" : formatearSinCeros(d)}
                </button>
              ))}
            </div>
            {distancia === "otra" && (
              <div className="campo" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
                <label htmlFor="labor-distancia">Otra distancia, en cm</label>
                <input id="labor-distancia" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={distanciaEscrita}
                  onChange={(e) => setDistanciaEscrita(e.target.value)} aria-invalid={!!errores.distancia_surcos_cm} />
              </div>
            )}
            {errorDe("distancia_surcos_cm")}
          </fieldset>
        )}

        {esSiembra && (
          <div className="campo">
            <label htmlFor="labor-notas">Notas (opcional)</label>
            <input id="labor-notas" value={notas} onChange={(e) => setNotas(e.target.value)} autoComplete="off" maxLength={500}
              placeholder="Por ejemplo, 11 semillas por metro" aria-invalid={!!errores.notas} />
            {errorDe("notas")}
          </div>
        )}

        {codigo === "otra" && (
          <div className="campo">
            <label htmlFor="labor-descripcion">Contá qué se hizo</label>
            <input id="labor-descripcion" value={descripcion} onChange={(e) => setDescripcion(e.target.value)} autoComplete="off" aria-invalid={!!errores.descripcion} />
            {errorDe("descripcion")}
          </div>
        )}

        <div className="campo" style={{ marginBottom: 0 }}>
          <label htmlFor="labor-ha">Hectáreas trabajadas</label>
          <input id="labor-ha" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={ha} onChange={(e) => setHaEscrita(e.target.value)}
            aria-invalid={!!errores.ha} aria-describedby={haLimpias ? "labor-ha-ayuda" : undefined} />
          {haLimpias && !errores.ha && <span id="labor-ha-ayuda" className="suave">El lote tiene {haLimpias} ha limpias.</span>}
          {errorDe("ha")}
        </div>
      </section>

      <section className="hoja seccion hoja--paso" aria-label="Insumos">
        <h2 className="seccion__titulo paso">Insumos</h2>
        {insumos.map((i, n) => {
          const esSemilla = i.producto.categoria === "semilla";
          const etiqueta = i.modo === "dosis" ? `Dosis por ha de ${i.producto.nombre}` : `Cantidad total de ${i.producto.nombre}`;
          const prefijo = `insumos.${n}.`;
          const erroresInsumo = Object.entries(errores).filter(([k]) => k.startsWith(prefijo));
          const unidad = ETIQUETA_UNIDAD[esSemilla ? i.unidad : i.producto.unidad];
          const dosis = normalizarNumero(i.valor), haN = normalizarNumero(ha);
          const total = i.modo === "dosis" && dosis && haN ? multiplicarTextos([dosis, haN], 3) : null;
          return (
            <div key={i.id} className="insumo" role="group" aria-label={`Insumo ${i.producto.nombre}`}>
              <div className="lista__item" style={{ borderBottom: 0, paddingTop: 0 }}>
                <strong>{i.producto.nombre}</strong>
                <button type="button" className="boton boton--chico boton--peligro" onClick={() => setInsumos(insumos.filter((x) => x.id !== i.id))} aria-label={`Quitar ${i.producto.nombre}`}>Quitar</button>
              </div>
              <div className="opciones" style={{ marginBottom: "0.5rem" }}>
                <button type="button" className={`boton boton--chico${i.modo === "dosis" ? " boton--elegido" : ""}`} aria-pressed={i.modo === "dosis"} onClick={() => cambiarInsumo(i.id, { modo: "dosis" })}>Por ha</button>
                <button type="button" className={`boton boton--chico${i.modo === "cantidad" ? " boton--elegido" : ""}`} aria-pressed={i.modo === "cantidad"} onClick={() => cambiarInsumo(i.id, { modo: "cantidad" })}>Total</button>
              </div>
              <div className="campo" style={{ marginBottom: "0.25rem" }}>
                <label htmlFor={`insumo-${i.id}`}>{etiqueta}</label>
                <input id={`insumo-${i.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={i.valor} onChange={(e) => cambiarInsumo(i.id, { valor: e.target.value })} />
              </div>
              {esSemilla && (
                <div className="campo">
                  <label htmlFor={`unidad-${i.id}`}>Unidad de la semilla</label>
                  <select id={`unidad-${i.id}`} value={i.unidad} onChange={(e) => cambiarInsumo(i.id, { unidad: e.target.value as UnidadInsumo })}>
                    <option value="kg">kg</option>
                    <option value="bolsa">bolsas</option>
                    {i.producto.semillas_por_bolsa ? <option value="semilla">semillas</option> : null}
                  </select>
                </div>
              )}
              <span className="suave">
                {unidad}{i.modo === "dosis" ? " por ha" : " en total"}
                {total && ` · ${formatearSinCeros(total)} ${unidad} en total`}
              </span>
              {erroresInsumo.map(([k, m]) => <span key={k} className="campo__error" role="alert">{m}</span>)}
            </div>
          );
        })}
        {agregando ? (
          <div className="insumo">
            <BuscadorProducto admite={admiteProducto} alElegir={elegirProducto} />
            <button type="button" className="boton boton--chico" onClick={() => setAgregando(false)}>Cancelar</button>
          </div>
        ) : (
          <button type="button" className="boton" style={{ width: "100%" }} onClick={() => setAgregando(true)}>Agregar insumo</button>
        )}
      </section>

      {tipo && !sinContratar && (
        <section className="hoja seccion hoja--paso" aria-label="Servicio">
          <h2 className="seccion__titulo paso">Servicio</h2>
          <label className="opciones" style={{ alignItems: "center", fontWeight: 600 }}>
            <input type="checkbox" checked={contratado} onChange={(e) => setContratado(e.target.checked)} style={{ width: "1.5rem", height: "1.5rem" }} />
            Contraté el servicio
          </label>
          {contratado && (
            <CostoDicho
              etiqueta="Cuánto costó (opcional)" importe={importe} setImporte={setImporte} por={por} setPor={setPor} moneda={moneda} setMoneda={setMoneda}
              error={errores["costo_real.importe"]} ayuda="Si lo dejás vacío se usa el precio de referencia."
            />
          )}
        </section>
      )}

      {tipo && sinContratar && (
        <section className="hoja seccion hoja--paso" aria-label="Costo">
          <h2 className="seccion__titulo paso">Costo</h2>
          <CostoDicho
            etiqueta="Cuánto costó (opcional)" importe={importe} setImporte={setImporte} por={por} setPor={setPor} moneda={moneda} setMoneda={setMoneda}
            error={errores["costo_real.importe"]}
            ayuda={costoDicho ? "Si lo dejás vacío, queda con costo incompleto hasta que se cargue." : "Si lo dejás vacío se usa el precio por ha de referencia de la carpida."}
          />
        </section>
      )}

      <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Guardando…" : "Revisar y guardar"}</button>
    </form>
  );
}

function cicloDe(lote: Lote): string {
  if (!lote.ciclo) return "Sin ciclo";
  return lote.ciclo.estado === "abierto" ? lote.ciclo.nombre : "En preparación";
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
  etiqueta: string;
  importe: string; setImporte: (t: string) => void;
  por: "ha" | "total"; setPor: (p: "ha" | "total") => void;
  moneda: Moneda; setMoneda: (m: Moneda) => void;
  error?: string; ayuda?: string;
}

/** Costo real dicho: importe, por ha o total, en US$ o en pesos; en pesos, con el tipo de cambio actual (RN-01, RF-10). */
function CostoDicho({ etiqueta, importe, setImporte, por, setPor, moneda, setMoneda, error, ayuda }: PropsCosto) {
  return (
    <>
      <Num id="costo-importe" etiqueta={etiqueta} valor={importe} poner={setImporte} error={error} ayuda={ayuda} />
      <div className="opciones">
        <button type="button" className={`boton boton--chico${por === "ha" ? " boton--elegido" : ""}`} aria-pressed={por === "ha"} onClick={() => setPor("ha")}>Por hectárea</button>
        <button type="button" className={`boton boton--chico${por === "total" ? " boton--elegido" : ""}`} aria-pressed={por === "total"} onClick={() => setPor("total")}>Total</button>
        <button type="button" className={`boton boton--chico${moneda === "USD" ? " boton--elegido" : ""}`} aria-pressed={moneda === "USD"} onClick={() => setMoneda("USD")}>Dólares</button>
        <button type="button" className={`boton boton--chico${moneda === "ARS" ? " boton--elegido" : ""}`} aria-pressed={moneda === "ARS"} onClick={() => setMoneda("ARS")}>Pesos</button>
      </div>
    </>
  );
}
