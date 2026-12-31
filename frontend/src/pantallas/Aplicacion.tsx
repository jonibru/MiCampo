import { useId, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { ErrorApi, nuevaClave } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { useLaboresDelAnio } from "../api/labores";
import { useGuardarOrden, useOrdenes } from "../api/ordenes";
import { useProductos } from "../api/productos";
import { useCalculadora } from "../api/proyecciones";
import type { CategoriaProducto, DatosOrden, EquipoOrden, Labor, Orden, ProductoConStock, ResultadoProducto, UnidadInsumo } from "../api/tipos";
import { useValores } from "../api/valores";
import { puedeVerTodo, useYo } from "../sesion";
import { useMarcarCarga, useSalirAlGuardar } from "../ui/cargaEnCurso";
import { Aviso, Cargando, Encabezado, useIrAlError, useUnaVez } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { Icono } from "../ui/iconos";
import { lotesDe, type LoteDeCampo } from "../ui/lotes";
import { ParaPagarLabor } from "../ui/margen";
import { CampoNumero, EJEMPLO, EQUIPOS_ORDEN, paraEscribir, useDesdeArriba } from "../ui/ordenes";
import { haDelLote, SelectorLote } from "../ui/SelectorLote";
import { useVolver, type Origen } from "../ui/volver";
import { cobertura } from "../util/cobertura";
import { masRecientes, sinCeros, ultimaDosis } from "../util/dosis";
import { fechaCorta, hoy } from "../util/fechas";
import { pagoDeLabor } from "../util/margen";
import { formatearSinCeros, leerNumero, multiplicarTextos, sumarTextos } from "../util/numeros";
import { calcularTachadas, dosisQueResulta, litrosConTachadas, repartir } from "../util/tachadas";
import { ETIQUETA_UNIDAD, soloStock } from "./labores/Insumos";
import { BuscarInsumo, enLitrosOKilos } from "./ordenes/BuscarInsumo";

// Calcular aplicación y armar la orden para el plaguero, en una sola pantalla (RF-48; pedido del 26/12/2026). El lote pone
// las ha; por la dosis, da cuánto lleva de cada producto. Al lado va lo que hay en stock, solo para saber: no frena nada.
// "Crear orden" la guarda ahí mismo, sin otro formulario: no mueve stock ni costos hasta que esté hecha. Desde un lote es
// "Calcular aplicación" y admite semillas, que son solo la cuenta; desde Cargar es la orden (`orden`).

interface Renglon { id: number; producto: ProductoConStock; dosis: string; por: UnidadInsumo; /** La cantidad es de cada tachada, no por ha. */ deTachada?: boolean }
type Errores = Record<string, string>;

const CATEGORIAS: [CategoriaProducto, string][] = [
  ["herbicida", "Herbicidas"], ["insecticida", "Insecticidas"], ["fungicida", "Fungicidas"], ["coadyuvante", "Coadyuvantes"],
  ["fertilizante", "Fertilizantes"], ["semilla", "Semillas"], ["otro", "Otros"],
];
/** La orden tiene que entrar en una hoja: es el mismo tope del backend. */
const MAX_INSUMOS = 12;
const BUSCAR = "buscar";

export function Aplicacion({ orden = false }: { orden?: boolean }) {
  const productos = useProductos();
  const campos = useCampos();
  const labores = useLaboresDelAnio(hoy());
  const ordenes = useOrdenes();
  const volver = useVolver(orden ? { a: "/ordenes", texto: "Órdenes" } : { a: "/lotes", texto: "Lotes" });
  const pedido = useSearchParams()[0].get("lote");
  useDesdeArriba();
  const lotes = lotesDe(campos.data?.campos ?? []);
  const pendiente = [productos, campos, labores, ordenes].find((c) => c.isPending);
  // Sin las labores ni las órdenes se puede hacer igual la cuenta; sin los productos o los lotes, no.
  const fallo = [productos, campos].find(falloSinDatos);
  return (
    <>
      <Encabezado titulo={orden ? "Orden para el plaguero" : "Calcular aplicación"} detalle="Cuánto lleva de cada producto" volver={volver} />
      {fallo ? <AvisoReintentar consulta={fallo} /> : pendiente ? <Cargando /> : (
        <Cuenta orden={orden} delEnlace={lotes.find((l) => l.id === pedido)?.id ?? ""} lotes={lotes}
          productos={(productos.data?.productos ?? []).filter((p) => !soloStock(p.unidad) && p.producto_id && (!orden || enLitrosOKilos(p)))}
          recientes={masRecientes(labores.data?.labores ?? [])} pendientes={(ordenes.data?.ordenes ?? []).filter((o) => o.estado === "pendiente")} />
      )}
    </>
  );
}

/** Mientras se escribe "1,5" se pasa por "1,": eso todavía no es un error. */
const sinComaSuelta = (t: string) => t.trim().replace(/[.,]$/, "");
const leer = (t: string) => leerNumero(sinComaSuelta(t), "Escribí un número, por ejemplo 1,5.");
const numero = (t: string) => { const n = leer(t); return "ok" in n && Number(n.ok) > 0 ? n.ok : null; };
const errorDe = (t: string) => {
  const n = leer(t);
  return !t.trim() ? undefined : "error" in n ? n.error : Number(n.ok) > 0 ? undefined : "Tiene que ser más que cero.";
};
const conUnidad = (n: string, unidad: string) => `${formatearSinCeros(n)}\u00a0${n === "1" && unidad === "bolsa" ? "bolsa" : n === "1" && unidad === "unidad" ? "unidad" : ETIQUETA_UNIDAD[unidad]}`;
/** Una dosis se guarda con 4 decimales: una más chica quedaría en cero. */
const numeroDeDosis = (t: string) => { const n = numero(t); return n && Number(multiplicarTextos([n], 4)) > 0 ? n : null; };
/** El mismo producto, del establecimiento o del catálogo. */
const mismo = (a: ResultadoProducto | ProductoConStock, b: ResultadoProducto | ProductoConStock) =>
  (a.producto_id !== null && a.producto_id === b.producto_id) || (a.catalogo_id !== null && a.catalogo_id === b.catalogo_id);

function Cuenta({ orden, delEnlace, lotes, productos, recientes, pendientes }: {
  orden: boolean;
  /** El lote desde el que se entró, ya elegido. */
  delEnlace: string;
  lotes: LoteDeCampo[]; productos: ProductoConStock[]; recientes: Labor[]; pendientes: Orden[];
}) {
  const navegar = useNavigate();
  const salir = useSalirAlGuardar();
  const { state } = useLocation();
  const yo = useYo();
  const valores = useValores();
  const guardar = useGuardarOrden();
  const unaVez = useUnaVez();
  const clave = useRef<{ firma: string; clave: string } | null>(null);
  const proximo = useRef(1);

  const [loteId, setLoteId] = useState(delEnlace);
  // null = el lote entero.
  const [parte, setParte] = useState<string | null>(null);
  const [renglones, setRenglones] = useState<Renglon[]>([]);
  const [buscando, setBuscando] = useState(false);
  const [equipo, setEquipo] = useState<EquipoOrden>("mosquito");
  // null = lo de Valores de referencia, hasta que se escribe otra cosa.
  const [tanqueEscrito, setTanque] = useState<string | null>(null);
  const [caldoEscrito, setCaldo] = useState<string | null>(null);
  const [cambiando, setCambiando] = useState(false);
  // Las tachadas se dicen por sus ha («2 de 55», 31/12/2026). Vacías, salen del tanque y el caldo.
  const [filas, setFilas] = useState([{ id: 0, cantidad: "", ha: "" }]);
  // Un error al crear vale solo mientras lo escrito no cambie.
  const [fallo, setFallo] = useState<{ firma: string; errores: Errores } | null>(null);
  useMarcarCarga("orden", orden && (loteId !== delEnlace || parte !== null || renglones.length > 0 || equipo !== "mosquito" || tanqueEscrito !== null || caldoEscrito !== null || filas.some((f) => f.cantidad || f.ha)));

  /** Con la dosis de la última vez, que casi siempre es la misma. */
  function renglonDe(p: ProductoConStock, labores = recientes): Renglon {
    const dosis = ultimaDosis(labores, p);
    return { id: proximo.current++, producto: p, dosis: dosis ? paraEscribir(dosis) : "", por: p.unidad };
  }
  const agregar = (p: ProductoConStock) => setRenglones([...renglones, renglonDe(p)]);
  const cambiar = (id: number, c: Partial<Renglon>) => setRenglones((r) => r.map((x) => (x.id === id ? { ...x, ...c } : x)));

  // La última pulverización del lote elegido o, si no tiene, la última de todas: para no volver a escribir la mezcla.
  const pulverizaciones = recientes.filter((l) => l.tipo.codigo.startsWith("pulverizacion") && l.insumos.some((i) => productos.some((p) => p.producto_id === i.producto.id)));
  const ultima = pulverizaciones.find((l) => l.lote.id === loteId) ?? pulverizaciones[0];
  const usarUltima = () => setRenglones(productos.filter((p) => ultima.insumos.some((i) => i.producto.id === p.producto_id)).map((p) => renglonDe(p, [ultima])));

  const lote = lotes.find((l) => l.id === loteId);
  const entero = lote ? paraEscribir(sinCeros(haDelLote(lote))) : "";
  const ha = parte ?? entero;
  const sup = numero(ha);
  const sinAgregar = productos.filter((p) => !renglones.some((r) => mismo(r.producto, p)));
  // Una semilla o algo que va por unidad es solo la cuenta: el plaguero no lo lleva.
  const conOrden = renglones.length > 0 && renglones.every((r) => enLitrosOKilos(r.producto));

  const cargado = valores.data?.equipos?.find((e) => e.equipo === equipo);
  const tanque = tanqueEscrito ?? (cargado?.tanque ? paraEscribir(cargado.tanque) : "");
  const caldo = caldoEscrito ?? (cargado?.caldo ? paraEscribir(cargado.caldo) : "");
  const litrosTanque = numero(tanque), litrosCaldo = numero(caldo);
  const conLitros = !!cargado?.tanque && !!cargado.caldo;
  const editaEquipo = cambiando || !conLitros;
  const ayudaTanque = !valores.data ? null
    : cargado?.tanque ? "Salen de Valores de referencia. Si los cambiás acá, valen solo para esta orden."
    : yo.data?.rol === "dueno" ? "Si los ponés, quedan para las próximas órdenes."
    : "El dueño puede dejarlos puestos en Valores de referencia.";

  const conDosis = renglones.every((r) => numeroDeDosis(r.dosis));
  const pedidas = filas.filter((f) => f.cantidad.trim() || f.ha.trim()).map((f) => ({ cantidad: f.cantidad.trim(), ha: f.ha.trim() && (numero(f.ha) ?? "0") }));
  const errorDeCantidad = (t: string) => (!t.trim() || /^[1-9]\d*$/.test(t.trim()) ? undefined : "Escribí un número entero, por ejemplo 2.");
  const reparto = pedidas.length > 0 && sup ? repartir(sup, pedidas) : null;
  const lasDichas = Array.isArray(reparto) ? reparto : null;
  // Con las tachadas dichas, del tanque y el caldo cuenta solo lo que se escribió acá: lo cargado va si entra.
  const dichos = { tanque: tanqueEscrito === null ? null : litrosTanque, caldo: caldoEscrito === null ? null : litrosCaldo };
  const litros = lasDichas ? litrosConTachadas(lasDichas, dichos, cargado) : { tanque: litrosTanque, caldo: litrosCaldo };
  const noCierra = reparto && "error" in reparto ? reparto.error : "error" in litros ? litros.error : null;
  const tachadas = conOrden && sup && conDosis && !noCierra && !("error" in litros) && (lasDichas || pedidas.length === 0)
    ? calcularTachadas(sup, litros.tanque, litros.caldo, renglones.map((r) => ({ nombre: r.producto.nombre, unidad: r.producto.unidad, dosis_ha: numeroDeDosis(r.dosis)!, por_tachada: r.deTachada ? numeroDeDosis(r.dosis) : null })), lasDichas)
    : null;
  // Cuántas son, aunque falte alguna dosis: con eso, lo dicho por tachada da el total.
  const sinProductos = sup && !noCierra && !("error" in litros) && (lasDichas || pedidas.length === 0) ? calcularTachadas(sup, litros.tanque, litros.caldo, [], lasDichas) : null;
  const cuantasSon = sinProductos && !("error" in sinProductos) ? sinProductos.grupos!.reduce((s, g) => s + g.cantidad, 0) : null;
  // Cuánto hay que sacar para pagarla (24/12/2026): es un margen, solo para quien ve todo (RB-18).
  const calculadora = useCalculadora(loteId, !!loteId && !!yo.data && puedeVerTodo(yo.data)).data;
  const pago = calculadora && valores.data && tachadas && !("error" in tachadas)
    ? pagoDeLabor(calculadora, equipo, valores.data.servicios.find((s) => s.tipo_labor.codigo === `pulverizacion_${equipo}`)?.valor ?? null,
        renglones.map((r) => ({ nombre: r.producto.nombre, dosis_ha: r.deTachada ? dosisQueResulta(numeroDeDosis(r.dosis)!, cuantasSon!, sup!) : numeroDeDosis(r.dosis)!, precio: r.producto.precio_usd ?? null })))
    : null;

  const firma = JSON.stringify([loteId, ha, equipo, tanque, caldo, filas, renglones.map((r) => [r.id, r.dosis, r.deTachada])]);
  const errores: Errores = fallo?.firma === firma ? fallo.errores : {};
  useIrAlError(errores);

  /** Lo que falta para crearla, cada cosa junto a su casillero. */
  function loQueFalta(): Errores {
    const e: Errores = {};
    if (!loteId) e.lote_id = "Elegí el lote.";
    else if (!sup) e.ha = "Escribí las ha, por ejemplo 80 o 12,5.";
    for (const r of renglones) if (!numeroDeDosis(r.dosis)) e[`dosis.${r.id}`] = "Escribí la dosis, por ejemplo 2,5.";
    if (pedidas.length > 0) {
      if (sup && !lasDichas) e.tachadas = noCierra ?? "Revisá cuántas son y de cuántas ha.";
      else if (noCierra) e.tachadas = noCierra;
      if (tanque.trim() && !litrosTanque) e.tanque = "Escribí cuántos litros lleva el tanque.";
      if (caldo.trim() && !litrosCaldo) e.caldo = "Escribí los litros de caldo por ha.";
    } else if (!litrosTanque && !litrosCaldo) e.tachadas = "Escribí de cuántas ha es cada tachada.";
    else if (!litrosTanque) e.tanque = "Escribí cuántos litros lleva el tanque.";
    else if (!litrosCaldo) e.caldo = "Escribí los litros de caldo por ha.";
    if (tachadas && "error" in tachadas) e[lasDichas ? "tachadas" : "caldo"] = lasDichas ? tachadas.error : "Revisá las dosis o el caldo.";
    if (renglones.length > MAX_INSUMOS) e.general = `Una orden lleva hasta ${MAX_INSUMOS} productos.`;
    return e;
  }

  /** El error del backend, junto a su dato. Abre el casillero que estaba resumido. */
  function ubicar(err: unknown): Errores {
    const mensaje = err instanceof Error ? err.message : "No se pudo guardar.";
    const campo = (err instanceof ErrorApi && err.campo) || "";
    const renglon = renglones[Number(/^insumos\.(\d+)\./.exec(campo)?.[1] ?? NaN)];
    if (renglon) return { [`dosis.${renglon.id}`]: mensaje };
    if (campo === "tanque" || campo === "caldo") setCambiando(true);
    return { [["lote_id", "ha", "tanque", "caldo"].includes(campo) ? campo : campo.startsWith("tachadas") ? "tachadas" : "general"]: mensaje };
  }

  function crear() {
    void unaVez(async () => {
      const falta = loQueFalta();
      if (Object.keys(falta).length > 0) return setFallo({ firma, errores: falta });
      const datos: DatosOrden = {
        lote_id: loteId, equipo, ha: sup!, ...(lasDichas ? dichos : { tanque: litrosTanque, caldo: litrosCaldo }),
        ...(lasDichas && { tachadas: pedidas.map((p) => ({ cantidad: p.cantidad || null, ha: p.ha || null })) }),
        insumos: renglones.map(({ producto: p, dosis, deTachada }) => ({ producto_id: p.producto_id, catalogo_id: p.producto_id ? null : p.catalogo_id, ...(deTachada ? { dosis_ha: null, por_tachada: numeroDeDosis(dosis)! } : { dosis_ha: numeroDeDosis(dosis)! }) })),
      };
      // Clave contra duplicados atada a los datos: la misma orden reintentada lleva la misma clave (RNF-01).
      const f = JSON.stringify(datos);
      if (clave.current?.firma !== f) clave.current = { firma: f, clave: nuevaClave() };
      try {
        const o = await guardar.mutateAsync({ datos, clave: clave.current.clave });
        // A la orden y no a un "Listo" acá: se copia, se pasa a WhatsApp y al volver tiene que seguir a la vista.
        const de = (state as { de?: Origen } | null)?.de;
        salir(() => navegar(`/ordenes/${o.id}`, { replace: true, state: !orden && de ? { de } : undefined }));
      } catch (err) {
        setFallo({ firma, errores: ubicar(err) });
      }
    });
  }

  return (
    <>
      <section className="hoja" aria-label="Dónde">
        <SelectorLote id="aplicacion-lote" lotes={lotes} valor={loteId} sinLote="Elegir…" error={errores.lote_id} ultimo
          poner={(id) => { setLoteId(id); setParte(null); }} />
        {/* Las ha son las del lote; solo si no se hace entero se escriben. */}
        {lote && (parte !== null || errores.ha ? (
          <div className="aplicacion__ha">
            <CampoNumero id="aplicacion-ha" etiqueta="Hectáreas a hacer" unidad="ha" valor={ha} poner={setParte} error={errores.ha ?? errorDe(ha)} ayuda={`El lote tiene ${entero} ha limpias.`} ultimo enfocar />
          </div>
        ) : (
          <div className="aplicacion__equipo aplicacion__ha">
            <p><strong>{formatearSinCeros(haDelLote(lote))}&nbsp;ha</strong><span>El lote entero</span></p>
            <button type="button" className="boton boton--chico" onClick={() => setParte(entero)}>Hacer una parte</button>
          </div>
        ))}
      </section>

      <section className="hoja" aria-label="Qué vas a echar">
        <h2 className="hoja__titulo">Qué vas a echar</h2>
        {renglones.map((r) => (
          // El stock es el de ahora; uno del catálogo todavía no tiene.
          <Insumo key={r.id} renglon={{ ...r, producto: productos.find((p) => p.producto_id === r.producto.producto_id) ?? r.producto }} sup={sup} cuantasSon={cuantasSon} loteId={loteId} pendientes={pendientes}
            error={errores[`dosis.${r.id}`] ?? errorDe(r.dosis)} cambiar={(c) => cambiar(r.id, c)} sacar={() => setRenglones(renglones.filter((x) => x.id !== r.id))} />
        ))}
        {renglones.length === 0 && ultima && (
          <button type="button" className="boton boton--ancho boton--texto" style={{ marginBottom: "0.875rem" }} onClick={usarUltima}>
            Usar la mezcla de la última pulverización ({ultima.lote.nombre}, {fechaCorta(ultima.fecha)})
          </button>
        )}
        {orden && renglones.length >= MAX_INSUMOS ? <p className="suave" style={{ margin: 0 }}>Una orden lleva hasta {MAX_INSUMOS} productos.</p> : (
          <div className={`campo${renglones.length > 0 ? " aplicacion__agregar" : ""}`} style={{ marginBottom: 0 }}>
            <label htmlFor="aplicacion-agregar">{renglones.length === 0 ? "Elegí un producto" : "Agregar otro producto"}</label>
            <select id="aplicacion-agregar" value="" onChange={(e) => {
              if (e.target.value === BUSCAR) return setBuscando(true);
              const p = productos.find((x) => x.producto_id === e.target.value);
              if (p) agregar(p);
            }}>
              <option value="">Elegir…</option>
              {CATEGORIAS.map(([c, titulo]) => {
                const suyos = sinAgregar.filter((p) => p.categoria === c);
                return suyos.length > 0 && (
                  <optgroup key={c} label={titulo}>
                    {suyos.map((p) => <option key={p.producto_id} value={p.producto_id!}>{p.nombre} · {conUnidad(p.stock, p.unidad)}</option>)}
                  </optgroup>
                );
              })}
              <option value={BUSCAR}>No está en la lista: buscarlo o agregarlo</option>
            </select>
          </div>
        )}
      </section>

      {conOrden && (
        <section className="hoja" aria-label="Orden para el plaguero">
          <h2 className="hoja__titulo">{orden ? "Con qué se aplica" : "Orden para el plaguero"}</h2>
          {valores.isPending ? <p className="suave">Cargando el equipo…</p> : editaEquipo ? (
            <>
              <div className="opciones" style={{ marginBottom: "1rem" }}>
                {EQUIPOS_ORDEN.map((q) => (
                  <button key={q.valor} type="button" className={`boton boton--chico${equipo === q.valor ? " boton--elegido" : ""}`} aria-pressed={equipo === q.valor}
                    onClick={() => { if (q.valor !== equipo) { setEquipo(q.valor); setTanque(null); setCaldo(null); if (conLitros) setCambiando(true); } }}>
                    {q.texto}
                  </button>
                ))}
              </div>
              {cambiando && <>
              <div className="par">
                <CampoNumero id="orden-tanque" etiqueta="Tanque" aclaracion="en litros" unidad="litros" valor={tanque} poner={setTanque} error={errores.tanque ?? errorDe(tanque)}
                  ejemplo={EJEMPLO[equipo].tanque} descripto={ayudaTanque ? "orden-tanque-ayuda" : undefined} />
                <CampoNumero id="orden-caldo" etiqueta="Caldo" aclaracion="en litros por ha" unidad="l/ha" valor={caldo} poner={setCaldo} error={errores.caldo ?? errorDe(caldo)}
                  ejemplo={EJEMPLO[equipo].caldo} descripto={ayudaTanque ? "orden-tanque-ayuda" : undefined} />
              </div>
              {ayudaTanque && <span id="orden-tanque-ayuda" className="campo__ayuda">{ayudaTanque}</span>}
              </>}
            </>
          ) : (
            <div className="aplicacion__equipo">
              <p><strong>{EQUIPOS_ORDEN.find((q) => q.valor === equipo)!.texto}</strong><span>Tanque de {formatearSinCeros(cargado.tanque!)}&nbsp;l</span><span>Caldo de {formatearSinCeros(cargado.caldo!)}&nbsp;l/ha</span></p>
              <button type="button" className="boton boton--chico" onClick={() => setCambiando(true)}>Cambiar<span className="solo-lector"> el equipo, el tanque o el caldo</span></button>
            </div>
          )}
          <div className="aplicacion__por-ha" role="group" aria-label="Tachadas">
            <h3 className="aplicacion__subtitulo">¿De cuántas ha es cada tachada?</h3>
            {filas.map((f, n) => {
              const cual = filas.length > 1 ? `, medida ${n + 1}` : "";
              const poner = (c: Partial<typeof f>) => setFilas(filas.map((x) => (x.id === f.id ? { ...x, ...c } : x)));
              return (
                <div key={f.id} className="aplicacion__medida">
                  <CampoNumero id={`tachadas-${f.id}-cantidad`} etiqueta="Cuántas" aclaracion={`tachadas${cual}`} unidad="" valor={f.cantidad} ejemplo="2" error={errorDeCantidad(f.cantidad)} ultimo poner={(cantidad) => poner({ cantidad })} />
                  <CampoNumero id={`tachadas-${f.id}-ha`} etiqueta="De" aclaracion={`cuántas ha${cual}`} unidad="ha" valor={f.ha} ejemplo="55" error={errorDe(f.ha)} ultimo poner={(ha) => poner({ ha })} />
                  {filas.length > 1 && <button type="button" className="mezcla__sacar" aria-label={`Sacar la medida ${n + 1}`} onClick={() => setFilas(filas.filter((x) => x.id !== f.id))}><Icono nombre="cerrar" tamano={20} /></button>}
                </div>
              );
            })}
            {filas.length < 4 && <button type="button" className="boton boton--chico" onClick={() => setFilas([...filas, { id: proximo.current++, cantidad: "", ha: "" }])}>Agregar otra medida</button>}
            {conLitros && pedidas.length === 0 && <span className="campo__ayuda">Si lo dejás vacío, sale de tu tanque y tu caldo.</span>}
            {errores.tachadas && errores.tachadas !== noCierra && !(tachadas && "error" in tachadas) && <span className="campo__error" role="alert">{errores.tachadas}</span>}
          </div>
          {editaEquipo && !cambiando && <button type="button" className="boton boton--chico" style={{ margin: "0.75rem 0" }} onClick={() => setCambiando(true)}>Poner tanque y caldo (opcional)</button>}
          {noCierra ? <Aviso tipo="atencion">{noCierra}</Aviso>
            : tachadas && ("error" in tachadas ? <Aviso tipo="atencion">{tachadas.error}</Aviso> : <p className="aplicacion__tachadas">Son {tachadas.resumen}</p>)}
          {pago && <><h3 className="para-pagar__titulo">Para pagar esta labor</h3><ParaPagarLabor pago={pago} /></>}
          {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
          <button type="button" className="boton boton--principal boton--ancho aplicacion__crear" disabled={guardar.isPending} onClick={crear}>{guardar.isPending ? "Creando…" : "Crear orden"}</button>
        </section>
      )}
      <p className="nota-fondo">
        {renglones.length > 0 && !conOrden && "La orden para el plaguero lleva solo productos en litros o en kilos. "}
        El stock es solo para que sepas.{conOrden ? " La orden se crea igual aunque falte producto, y no descuenta nada hasta que esté hecha."
          : orden ? " Cuando pongas un producto, abajo aparece «Crear orden»." : " Esta cuenta no carga nada ni descuenta stock."}
      </p>

      {buscando && (
        <BuscarInsumo soloOrden={orden} yaEsta={(p) => renglones.some((r) => mismo(r.producto, p))} alCerrar={() => setBuscando(false)}
          alElegir={(p) => { setBuscando(false); agregar(productos.find((x) => mismo(x, p)) ?? { ...p, stock: "0" }); }} />
      )}
    </>
  );
}

const contenidoDe = (p: ProductoConStock, por: UnidadInsumo) =>
  por === "kg" ? p.kg_por_bolsa : por === "semilla" && p.semillas_por_bolsa ? String(p.semillas_por_bolsa) : null;

/** Cuánto de ese producto llevan esas órdenes; null si no lo llevan. */
function llevan(ordenes: Orden[], productoId: string | null): string | null {
  const partes = ordenes.flatMap((o) => o.insumos.filter((i) => i.producto.id === productoId).map((i) => (i.por_tachada ? o.tachadas.filas[o.insumos.indexOf(i)].total : multiplicarTextos([i.dosis_ha, o.ha], 2) ?? "0")));
  return partes.length > 0 ? sinCeros(sumarTextos(partes)) : null;
}

function Insumo({ renglon: r, sup, cuantasSon, loteId, pendientes, error, cambiar, sacar }: {
  renglon: Renglon; sup: string | null; cuantasSon: number | null; loteId: string; pendientes: Orden[]; error?: string; cambiar: (c: Partial<Renglon>) => void; sacar: () => void;
}) {
  const id = useId();
  const p = r.producto;
  // Una bolsa de semilla se puede sembrar "a 60 kg/ha" o "a 300.000 semillas/ha": se ofrece lo que se sabe de la bolsa.
  const maneras = ([p.unidad, "kg", "semilla"] as UnidadInsumo[]).filter((u, n, t) => t.indexOf(u) === n && (u === p.unidad || (p.unidad === "bolsa" && contenidoDe(p, u))));
  const negativo = Number(p.stock) < 0;
  const dosis = numeroDeDosis(r.dosis);
  const tenes = negativo ? "0" : p.stock;
  const cuenta = r.deTachada ? (dosis && cuantasSon ? cobertura({ tenes, unidad: p.unidad, dosis, por: r.por, contenido: null }, String(cuantasSon)) : null) : sup && dosis ? cobertura({ tenes, unidad: p.unidad, dosis, por: r.por, contenido: contenidoDe(p, r.por) }, sup) : null;
  const falta = cuenta && Number(cuenta.falta) > 0 ? conUnidad(sinCeros(cuenta.falta), p.unidad) : null;
  // Lo de las órdenes pendientes no se resta: se avisa, y la de este mismo lote se dice distinto para no armarla dos veces.
  const conEste = pendientes.filter((o) => o.insumos.some((i) => i.producto.id === p.producto_id));
  const deOtros = conEste.filter((o) => o.lote.id !== loteId);
  const deEste = llevan(conEste.filter((o) => o.lote.id === loteId), p.producto_id);
  const enOtras = llevan(deOtros, p.producto_id);
  return (
    <div className="mezcla" role="group" aria-label={p.nombre}>
      <div className="mezcla__cabeza">
        <b>{p.nombre}</b>
        <button type="button" className="mezcla__sacar" aria-label={`Sacar ${p.nombre}`} onClick={sacar}><Icono nombre="cerrar" tamano={20} /></button>
      </div>
      <div className="par aplicacion__cuenta">
        <CampoNumero id={`${id}-dosis`} etiqueta={r.deTachada ? "Por tachada" : "Dosis"} aclaracion={`${r.deTachada ? "" : "por ha "}de ${p.nombre}`} unidad={r.deTachada ? ETIQUETA_UNIDAD[r.por] : r.por === "semilla" ? "sem./ha" : `${r.por === "bolsa" ? "bol." : ETIQUETA_UNIDAD[r.por]}/ha`}
          valor={r.dosis} poner={(d) => cambiar({ dosis: d })} error={error} />
        <p className="aplicacion__lleva" role="status">
          <span>Lleva</span>
          <strong className="numero">{cuenta ? conUnidad(sinCeros(cuenta.necesita), p.unidad) : "—"}</strong>
        </p>
      </div>
      {maneras.length > 1 && (
        <div className="opciones" role="group" aria-label={`Cómo decís la dosis de ${p.nombre}`}>
          {maneras.map((u) => (
            <button key={u} type="button" className={`boton boton--chico${r.por === u ? " boton--elegido" : ""}`} aria-pressed={r.por === u} onClick={() => r.por !== u && cambiar({ por: u, dosis: "" })}>
              {u === "kg" ? "kg/ha" : u === "semilla" ? "semillas/ha" : "bolsas/ha"}
            </button>
          ))}
        </div>
      )}
      {enLitrosOKilos(p) && (
        <div className="opciones aplicacion__manera" role="group" aria-label={`Cómo decís cuánto va de ${p.nombre}`}>
          {[false, true].map((t) => (
            <button key={String(t)} type="button" className={`boton boton--chico${!!r.deTachada === t ? " boton--elegido" : ""}`} aria-pressed={!!r.deTachada === t}
              onClick={() => !!r.deTachada !== t && cambiar({ deTachada: t, dosis: "" })}>{t ? "Por tachada" : "Por ha"}</button>
          ))}
        </div>
      )}
      <div className="aplicacion__stock">
        <span className={negativo || falta ? "corto" : undefined}>
          {negativo ? `El stock figura en ${conUnidad(p.stock, p.unidad)}: falta cargar una compra` : `Tenés ${conUnidad(p.stock, p.unidad)}`}{falta && !negativo && ` · faltan ${falta}`}
        </span>
        {deEste && <strong className="corto">Este lote ya tiene una orden pendiente con {conUnidad(deEste, p.unidad)}</strong>}
        {enOtras && <span>Hay {conUnidad(enOtras, p.unidad)} en {deOtros.length === 1 ? "otra orden pendiente" : `otras ${deOtros.length} órdenes pendientes`}</span>}
      </div>
    </div>
  );
}
