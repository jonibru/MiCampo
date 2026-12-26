import { useRef, useState, type FormEvent } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useCampos } from "../../api/campos";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { useGuardarOrden } from "../../api/ordenes";
import { useCalculadora } from "../../api/proyecciones";
import type { DatosOrden, EquipoOrden, ResultadoProducto } from "../../api/tipos";
import { useValores } from "../../api/valores";
import { puedeVerTodo, useYo } from "../../sesion";
import { useMarcarCarga, useSalirAlGuardar } from "../../ui/cargaEnCurso";
import { Aviso, Encabezado, useIrAlError, useUnaVez } from "../../ui/comunes";
import { ParaPagarLabor } from "../../ui/margen";
import { lotesDe } from "../../ui/lotes";
import { CampoNumero, EJEMPLO, EQUIPOS_ORDEN, paraEscribir, TablaTachadas, useDesdeArriba } from "../../ui/ordenes";
import { haDelLote, SelectorLote } from "../../ui/SelectorLote";
import { useVolver } from "../../ui/volver";
import { pagoDeLabor } from "../../util/margen";
import { formatearSinCeros, leerNumero } from "../../util/numeros";
import { calcularTachadas } from "../../util/tachadas";
import { DialogoInsumo, type InsumoElegido } from "./DialogoInsumo";

// Armar una orden para el plaguero (mejoras de diciembre, punto B): lote, con qué se aplica y productos con su dosis. La
// cuenta de cada tachada se ve mientras se escribe. No mueve stock ni costos: se guarda directo, sin revisión.

type Errores = Record<string, string>;
type ProductoElegido = InsumoElegido & { id: number };
/** Lo que ya viene puesto desde Calcular aplicación, en el estado del enlace. */
export interface OrdenEmpezada { lote_id: string; ha: string; insumos: InsumoElegido[] }

const mismo = (a: ResultadoProducto, b: ResultadoProducto) =>
  (a.producto_id !== null && a.producto_id === b.producto_id) || (a.catalogo_id !== null && a.catalogo_id === b.catalogo_id);
/** La orden tiene que entrar en una hoja: es el mismo tope del backend. */
const MAX_INSUMOS = 12;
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

  // Desde el lote viene elegido el lote; desde Calcular aplicación, también las ha y los productos con su dosis.
  const { state } = useLocation();
  const delEnlace = useSearchParams()[0].get("lote");
  const [previa] = useState(() => (state as { orden?: OrdenEmpezada } | null)?.orden);

  const [elegido, setLoteId] = useState(previa?.lote_id ?? delEnlace ?? "");
  const [equipo, setEquipo] = useState<EquipoOrden>("mosquito");
  // null = lo que se propone (las ha limpias, el tanque y el caldo del equipo), hasta que la persona escribe otra cosa.
  const [haEscrita, setHa] = useState<string | null>(previa?.ha ?? null);
  const [tanqueEscrito, setTanque] = useState<string | null>(null);
  const [caldoEscrito, setCaldo] = useState<string | null>(null);
  const [productos, setProductos] = useState<ProductoElegido[]>(() => (previa?.insumos ?? []).map((i, n) => ({ ...i, id: n + 1 })));
  // La pestaña del insumo: cerrada, con uno nuevo o con el que se está cambiando.
  const [insumo, setInsumo] = useState<"nuevo" | ProductoElegido | null>(null);
  const [insumoEmpezado, setInsumoEmpezado] = useState(false);
  const siguiente = useRef(productos.length + 1);
  // Un error vale solo mientras el formulario no cambie.
  const [fallo, setFallo] = useState<{ firma: string; errores: Errores } | null>(null);
  const clave = useRef<{ firma: string; clave: string } | null>(null);

  const lotes = lotesDe(campos.data?.campos ?? []);
  const lote = lotes.find((l) => l.id === elegido);
  // Un lote del enlace que ya no está queda sin elegir.
  const loteId = lote?.id ?? "";
  // Lo que vino puesto no se pierde al salir: vuelve a venir. Cuenta solo lo que la persona cambió.
  const inicial = useRef(productos);
  useMarcarCarga("orden", elegido !== (previa?.lote_id ?? delEnlace ?? "") || equipo !== "mosquito" || productos !== inicial.current
    || (insumo !== null && insumoEmpezado) || haEscrita !== (previa?.ha ?? null) || tanqueEscrito !== null || caldoEscrito !== null);

  const limpias = lote && haDelLote(lote);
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
  const cuenta = loteId && numeros && productos.length > 0
    ? calcularTachadas(numeros.ha, numeros.tanque, numeros.caldo, productos.map((p, n) => {
        const d = dosis[n];
        return { nombre: p.producto.nombre, unidad: p.producto.unidad, dosis_ha: "ok" in d ? d.ok : "" };
      }))
    : null;

  // Cuánto hay que sacar para pagarla (24/12/2026): es un margen, solo para quien ve todo (RB-18).
  const calculadora = useCalculadora(loteId, !!loteId && !!yo.data && puedeVerTodo(yo.data)).data;
  const pago = calculadora && valores.data && cuenta && !("error" in cuenta)
    ? pagoDeLabor(calculadora, equipo, valores.data.servicios.find((s) => s.tipo_labor.codigo === `pulverizacion_${equipo}`)?.valor ?? null,
        productos.map((p, n) => ({ nombre: p.producto.nombre, dosis_ha: (dosis[n] as { ok: string }).ok, precio: p.producto.precio_usd ?? null })))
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
    if (productos.length === 0) e.insumos = "Cargá al menos un insumo.";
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

  const cambiando = insumo === "nuevo" ? null : insumo;
  function confirmarInsumo(i: InsumoElegido) {
    setProductos(cambiando ? productos.map((x) => (x.id === cambiando.id ? { ...i, id: x.id } : x)) : [...productos, { ...i, id: siguiente.current++ }]);
    setInsumo(null);
  }

  const errorDe = (k: string) => errores[k] && <span className="campo__error" role="alert">{errores[k]}</span>;

  return (
    <>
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
            {/* Las ha son las del lote, salvo las que se trajeron calculadas sin elegir uno. */}
            <SelectorLote id="orden-lote" lotes={lotes} valor={loteId} sinLote="Elegir…" cargando={campos.isPending} error={errores.lote_id} ultimo
              poner={(id) => { if (loteId || !previa?.ha) setHa(null); setLoteId(id); }} />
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
          <section className="hoja seccion" aria-label="Insumos">
            <h2 className="seccion__titulo paso">Insumos</h2>
            <ul className="insumos">
              {productos.map((p, n) => (
                <li key={p.id} className="insumo">
                  <p className="insumos__datos"><strong>{p.producto.nombre}</strong><span>{p.dosis.trim()} {p.producto.unidad}/ha</span></p>
                  <div className="opciones">
                    <button type="button" className="boton boton--chico" aria-label={`Cambiar ${p.producto.nombre}`} onClick={() => setInsumo(p)}>Cambiar</button>
                    <button type="button" className="boton boton--chico boton--peligro" aria-label={`Quitar ${p.producto.nombre}`} onClick={() => setProductos(productos.filter((x) => x.id !== p.id))}>Quitar</button>
                  </div>
                  {Object.entries(errores).filter(([k]) => k.startsWith(`insumos.${n}.`)).map(([k, m]) => <span key={k} className="campo__error" role="alert">{m}</span>)}
                </li>
              ))}
            </ul>
            {productos.length < MAX_INSUMOS
              ? <button type="button" className="boton boton--ancho" onClick={() => setInsumo("nuevo")}>{productos.length > 0 ? "Cargar otro insumo" : "Cargar insumo"}</button>
              : <p className="suave" style={{ margin: 0 }}>Una orden lleva hasta {MAX_INSUMOS} insumos.</p>}
            {errorDe("insumos")}
          </section>

          <section className="hoja" aria-label="Qué va en cada tachada">
            <h2 className="hoja__titulo">Qué va en cada tachada</h2>
            {!cuenta ? (
              <p className="suave" style={{ marginTop: 0 }}>
                Aparece cuando pongas el lote, el tanque, el caldo y los insumos.
              </p>
            ) : "error" in cuenta ? <Aviso tipo="atencion">{cuenta.error}</Aviso> : <TablaTachadas tachadas={cuenta} />}
            {pago && <><h3 className="para-pagar__titulo">Para pagar esta labor</h3><ParaPagarLabor pago={pago} /></>}
            <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar orden"}</button>
          </section>
        </div>
      </form>
      {/* Afuera del formulario de la orden: tiene el suyo, y confirmar un insumo no guarda la orden. */}
      {insumo && (
        <DialogoInsumo inicial={cambiando ?? undefined} alConfirmar={confirmarInsumo} alCerrar={() => setInsumo(null)} alEmpezar={setInsumoEmpezado}
          admite={(p) => !productos.some((x) => x.id !== cambiando?.id && mismo(x.producto, p))} />
      )}
    </>
  );
}
