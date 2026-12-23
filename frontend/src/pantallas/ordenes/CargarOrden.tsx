import { useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useCampos } from "../../api/campos";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { useGuardarOrden } from "../../api/ordenes";
import type { DatosOrden, EquipoOrden, ResultadoProducto } from "../../api/tipos";
import { useValores } from "../../api/valores";
import { useYo } from "../../sesion";
import { useMarcarCarga, useSalirAlGuardar } from "../../ui/cargaEnCurso";
import { Aviso, Encabezado, useIrAlError, useUnaVez } from "../../ui/comunes";
import { CampoNumero, EJEMPLO, EQUIPOS_ORDEN, paraEscribir, TablaTachadas, useDesdeArriba } from "../../ui/ordenes";
import { surcoDe } from "../../ui/surco";
import { useVolver } from "../../ui/volver";
import { formatearSinCeros, leerNumero } from "../../util/numeros";
import { calcularTachadas } from "../../util/tachadas";
import { BuscadorProducto, ETIQUETA_UNIDAD } from "../labores/Insumos";

// Armar una orden para el plaguero (mejoras de diciembre, punto B): lote, con qué se aplica y productos con su dosis. La
// cuenta de cada tachada se ve mientras se escribe. No mueve stock ni costos: se guarda directo, sin revisión.

type Errores = Record<string, string>;
interface ProductoElegido { id: number; producto: ResultadoProducto; dosis: string }

const enLitrosOKilos = (p: ResultadoProducto) => p.unidad === "l" || p.unidad === "kg";
const mismo = (a: ResultadoProducto, b: ResultadoProducto) =>
  (a.producto_id !== null && a.producto_id === b.producto_id) || (a.catalogo_id !== null && a.catalogo_id === b.catalogo_id);
const CAMPOS_CON_LUGAR = new Set(["lote_id", "ha", "tanque", "caldo", "insumos"]);

export function CargarOrden() {
  const volver = useVolver({ a: "/ordenes", texto: "Órdenes" });
  useDesdeArriba();
  return (
    <>
      <Encabezado titulo="Orden para el plaguero" volver={volver} />
      <FormOrden />
    </>
  );
}

function FormOrden() {
  const navegar = useNavigate();
  const salir = useSalirAlGuardar();
  const yo = useYo();
  const campos = useCampos();
  const valores = useValores();
  const guardar = useGuardarOrden();
  const unaVez = useUnaVez();

  const [loteId, setLoteId] = useState("");
  const [equipo, setEquipo] = useState<EquipoOrden>("mosquito");
  // null = lo que se propone (las ha limpias, el tanque y el caldo del equipo), hasta que la persona escribe otra cosa.
  const [haEscrita, setHa] = useState<string | null>(null);
  const [tanqueEscrito, setTanque] = useState<string | null>(null);
  const [caldoEscrito, setCaldo] = useState<string | null>(null);
  const [productos, setProductos] = useState<ProductoElegido[]>([]);
  const [agregando, setAgregando] = useState(false);
  const [noVa, setNoVa] = useState<string | null>(null);
  const siguiente = useRef(1);
  // Un error vale solo mientras el formulario no cambie.
  const [fallo, setFallo] = useState<{ firma: string; errores: Errores } | null>(null);
  const clave = useRef<{ firma: string; clave: string } | null>(null);
  useMarcarCarga("orden", !!loteId || equipo !== "mosquito" || productos.length > 0 || [haEscrita, tanqueEscrito, caldoEscrito].some((x) => x !== null));

  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => ({ campo: c.nombre, lote: l })));
  const lote = lotes.find((x) => x.lote.id === loteId)?.lote;
  const limpias = lote && (lote.ciclo?.ha_limpias ?? lote.ha_limpias);
  const cargado = valores.data?.equipos?.find((e) => e.equipo === equipo);
  const ha = haEscrita ?? (limpias ? formatearSinCeros(limpias).replace(/\./g, "") : "");
  const tanque = tanqueEscrito ?? (cargado?.tanque ? paraEscribir(cargado.tanque) : "");
  const caldo = caldoEscrito ?? (cargado?.caldo ? paraEscribir(cargado.caldo) : "");
  const ayudaTanque = !valores.data ? null
    : cargado?.tanque ? "Salen de Valores de referencia. Si los cambiás acá, valen solo para esta orden."
    : yo.data?.rol === "dueno" ? "Los ponés una vez: quedan para las próximas órdenes."
    : "El dueño puede dejarlos puestos en Valores de referencia.";

  const leidos = {
    ha: leerNumero(ha, "Escribí las ha, por ejemplo 80 o 12,5."),
    tanque: leerNumero(tanque, "Escribí cuántos litros lleva el tanque."),
    caldo: leerNumero(caldo, "Escribí los litros de caldo por ha."),
  };
  const dosis = productos.map((p) => leerNumero(p.dosis, "Escribí la dosis, por ejemplo 2,5."));
  const numeros = "ok" in leidos.ha && "ok" in leidos.tanque && "ok" in leidos.caldo ? { ha: leidos.ha.ok, tanque: leidos.tanque.ok, caldo: leidos.caldo.ok } : null;
  const sinDosis = dosis.findIndex((d) => "error" in d);
  const cuenta = loteId && numeros && productos.length > 0 && sinDosis < 0
    ? calcularTachadas(numeros.ha, numeros.tanque, numeros.caldo, productos.map((p, n) => {
        const d = dosis[n];
        return { nombre: p.producto.nombre, unidad: p.producto.unidad, dosis_ha: "ok" in d ? d.ok : "" };
      }))
    : null;

  const firma = JSON.stringify([loteId, equipo, ha, tanque, caldo, productos.map((p) => [p.id, p.dosis])]);
  const errores: Errores = fallo?.firma === firma ? fallo.errores : {};
  const setErrores = (e: Errores) => setFallo({ firma, errores: e });
  useIrAlError(errores);

  /** Lo que se manda, o los errores para mostrar. */
  function armar(): { datos: DatosOrden } | { errores: Errores } {
    const e: Errores = {};
    if (!loteId) e.lote_id = "Elegí el lote.";
    // Sin lote las ha todavía no se proponen: alcanza con pedir el lote.
    for (const [campo, x] of Object.entries(leidos)) if ("error" in x && !(campo === "ha" && !loteId && !ha)) e[campo] = x.error;
    if (productos.length === 0) e.insumos = "Agregá al menos un producto.";
    dosis.forEach((d, n) => { if ("error" in d) e[`insumos.${n}.dosis_ha`] = d.error; });
    if (cuenta && "error" in cuenta) e.caldo = cuenta.error;
    if (Object.keys(e).length > 0 || !numeros) return { errores: e };
    return {
      datos: {
        lote_id: loteId, equipo, ...numeros,
        insumos: productos.map((p, n) => {
          const d = dosis[n];
          return { producto_id: p.producto.producto_id, catalogo_id: p.producto.producto_id ? null : p.producto.catalogo_id, dosis_ha: "ok" in d ? d.ok : "" };
        }),
      },
    };
  }

  function enviar(ev: FormEvent) {
    ev.preventDefault();
    void unaVez(async () => {
      const armado = armar();
      if ("errores" in armado) return setErrores(armado.errores);
      // Clave contra duplicados atada a los datos: la misma orden reintentada lleva la misma clave (RNF-01).
      const f = JSON.stringify(armado.datos);
      if (clave.current?.firma !== f) clave.current = { firma: f, clave: nuevaClave() };
      try {
        const o = await guardar.mutateAsync({ datos: armado.datos, clave: clave.current.clave });
        // A la orden y no a un "Listo" acá: se copia, se pasa a WhatsApp y al volver tiene que seguir a la vista.
        salir(() => navegar(`/ordenes/${o.id}`, { replace: true }));
      } catch (err) {
        const campo = err instanceof ErrorApi && err.campo && (CAMPOS_CON_LUGAR.has(err.campo) || /^insumos\.\d+\./.test(err.campo)) ? err.campo : "general";
        setErrores({ [campo]: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  function elegirProducto(p: ResultadoProducto) {
    setAgregando(false);
    if (!enLitrosOKilos(p)) return setNoVa(`${p.nombre} se cuenta en ${ETIQUETA_UNIDAD[p.unidad]}: en una orden van productos en litros o en kilos.`);
    setNoVa(null);
    setProductos([...productos, { id: siguiente.current++, producto: p, dosis: "" }]);
  }

  const errorDe = (k: string) => errores[k] && <span className="campo__error" role="alert">{errores[k]}</span>;

  return (
    <form onSubmit={enviar} noValidate aria-label="Orden para el plaguero" className="pasos">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      {campos.isError && !campos.data && (
        <Aviso tipo="error">
          No se pudieron traer los lotes.{" "}
          <button type="button" className="boton boton--chico" onClick={() => void campos.refetch()}>Reintentar</button>
        </Aviso>
      )}

      <div>
        <fieldset className="hoja seccion">
          <legend className="seccion__titulo paso">¿En qué lote?</legend>
          <div className="lotes">
            {lotes.length === 0 && campos.isPending && <span className="suave">Cargando lotes…</span>}
            {lotes.map((x) => (
              <button key={x.lote.id} type="button" className="lote-opcion" aria-pressed={x.lote.id === loteId} aria-label={`${x.campo} · ${x.lote.nombre}`}
                onClick={() => { setLoteId(x.lote.id); setHa(null); }}>
                <span className={`surco surco--${surcoDe(x.lote)}`} aria-hidden="true" />
                <span className="lote-opcion__textos">
                  <strong>{x.lote.nombre}</strong>
                  <span className="suave">{x.campo}{x.lote.ciclo?.cultivo && ` · ${x.lote.ciclo.cultivo.nombre}`}</span>
                </span>
                <strong className="lote-opcion__ha">{formatearSinCeros(x.lote.ciclo?.ha_limpias ?? x.lote.ha_limpias)} ha</strong>
              </button>
            ))}
          </div>
          {errorDe("lote_id")}
        </fieldset>

        <fieldset className="hoja seccion">
          <legend className="seccion__titulo paso">¿Con qué se aplica?</legend>
          <div className="opciones" style={{ marginBottom: "1rem" }}>
            {EQUIPOS_ORDEN.map((q) => (
              <button key={q.valor} type="button" className={`boton boton--chico${equipo === q.valor ? " boton--elegido" : ""}`} aria-pressed={equipo === q.valor}
                onClick={() => { if (q.valor !== equipo) { setEquipo(q.valor); setTanque(null); setCaldo(null); } }}>
                {q.texto}
              </button>
            ))}
          </div>
          <CampoNumero id="orden-ha" etiqueta="Hectáreas" unidad="ha" valor={ha} poner={setHa} error={errores.ha}
            ayuda={limpias && !errores.ha ? `El lote tiene ${formatearSinCeros(limpias)} ha limpias.` : undefined} />
          <div className="par">
            <CampoNumero id="orden-tanque" etiqueta="Tanque" aclaracion="en litros" unidad="litros" valor={tanque} poner={setTanque} error={errores.tanque}
              ejemplo={EJEMPLO[equipo].tanque} descripto={ayudaTanque ? "orden-tanque-ayuda" : undefined} />
            <CampoNumero id="orden-caldo" etiqueta="Caldo" aclaracion="en litros por ha" unidad="l/ha" valor={caldo} poner={setCaldo} error={errores.caldo}
              ejemplo={EJEMPLO[equipo].caldo} descripto={ayudaTanque ? "orden-tanque-ayuda" : undefined} />
          </div>
          {ayudaTanque && <span id="orden-tanque-ayuda" className="campo__ayuda">{ayudaTanque}</span>}
        </fieldset>
      </div>

      <div>
        <section className="hoja seccion" aria-label="Productos">
          <h2 className="seccion__titulo paso">Productos</h2>
          {productos.map((p, n) => {
            const problemas = Object.entries(errores).filter(([k]) => k.startsWith(`insumos.${n}.`));
            return (
              <div key={p.id} className="insumo">
                <label className="lista__principal dosis__nombre" htmlFor={`orden-dosis-${p.id}`}>
                  {p.producto.nombre}<span className="solo-lector">, {p.producto.unidad === "l" ? "litros" : "kilos"} por ha</span>
                </label>
                <div className="dosis">
                  <div className="con-unidad">
                    <input id={`orden-dosis-${p.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={p.dosis} aria-invalid={problemas.length > 0}
                      onChange={(e) => setProductos(productos.map((x) => (x.id === p.id ? { ...x, dosis: e.target.value } : x)))} />
                    <span className="con-unidad__texto" aria-hidden="true">{p.producto.unidad}/ha</span>
                  </div>
                  <button type="button" className="boton boton--chico boton--peligro" aria-label={`Quitar ${p.producto.nombre}`} onClick={() => setProductos(productos.filter((x) => x.id !== p.id))}>Quitar</button>
                </div>
                {problemas.map(([k, m]) => <span key={k} className="campo__error" role="alert">{m}</span>)}
              </div>
            );
          })}
          {noVa && <Aviso tipo="atencion">{noVa}</Aviso>}
          {agregando ? (
            <div className="insumo">
              <BuscadorProducto admite={(p) => enLitrosOKilos(p) && !productos.some((x) => mismo(x.producto, p))} alElegir={elegirProducto} />
              <button type="button" className="boton boton--chico" style={{ marginTop: "0.5rem" }} onClick={() => setAgregando(false)}>Cancelar</button>
            </div>
          ) : (
            <button type="button" className="boton boton--ancho" onClick={() => { setNoVa(null); setAgregando(true); }}>Agregar producto</button>
          )}
          {errorDe("insumos")}
        </section>

        <section className="hoja" aria-label="Qué va en cada tachada">
          <h2 className="hoja__titulo">Qué va en cada tachada</h2>
          {!cuenta ? (
            <p className="suave" style={{ marginTop: 0 }}>
              {loteId && numeros && sinDosis >= 0 ? `Falta la dosis de ${productos[sinDosis].producto.nombre}.` : "Aparece cuando pongas el lote, el tanque, el caldo y los productos."}
            </p>
          ) : "error" in cuenta ? <Aviso tipo="atencion">{cuenta.error}</Aviso> : <TablaTachadas tachadas={cuenta} />}
          <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar orden"}</button>
        </section>
      </div>
    </form>
  );
}
