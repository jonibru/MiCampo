import { useId, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { falloSinDatos } from "../api/consultas";
import { useLaboresDelAnio } from "../api/labores";
import { useOrdenes } from "../api/ordenes";
import { useProductos } from "../api/productos";
import type { CategoriaListada, CategoriaProducto, Labor, Orden, ProductoConStock, ResultadoProducto, UnidadInsumo } from "../api/tipos";
import { Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { Icono } from "../ui/iconos";
import { cultivoDelLote, lotesDe, type LoteDeCampo } from "../ui/lotes";
import { CampoNumero, paraEscribir } from "../ui/ordenes";
import { haDelLote, SelectorLote } from "../ui/SelectorLote";
import { useOrigen, useVolver, type Origen } from "../ui/volver";
import { cobertura } from "../util/cobertura";
import { masRecientes, sinCeros, ultimaDosis } from "../util/dosis";
import { fechaCorta, hoy } from "../util/fechas";
import { formatearSinCeros, leerNumero, multiplicarTextos, sumarTextos } from "../util/numeros";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";
import type { OrdenEmpezada } from "./ordenes/CargarOrden";

// Calcular aplicación (RF-48; pedido del 26/12/2026): las ha del lote por la dosis da cuánto lleva de cada producto. Al lado
// va lo que hay en stock, solo para saber: no frena nada. De ahí sale la orden para el plaguero con todo puesto. La cuenta
// no carga nada ni descuenta stock. Sin costos: la ven todos (RB-18).

interface Renglon { id: number; producto: ProductoConStock; dosis: string; por: UnidadInsumo }
/** Lo escrito, para encontrarlo igual al volver de la orden. */
interface CuentaHecha { loteId: string; ha: string; renglones: Renglon[] }
type EstadoRuta = { de?: Origen; cuenta?: CuentaHecha } | null;

const CATEGORIAS: [CategoriaListada, string][] = [
  ["herbicida", "Herbicidas"], ["insecticida", "Insecticidas"], ["fungicida", "Fungicidas"], ["coadyuvante", "Coadyuvantes"],
  ["fertilizante", "Fertilizantes"], ["semilla", "Semillas"], ["otro", "Otros"],
];

export function Aplicacion() {
  const productos = useProductos();
  const campos = useCampos();
  const labores = useLaboresDelAnio(hoy());
  const ordenes = useOrdenes();
  const volver = useVolver({ a: "/lotes", texto: "Lotes" });
  const pedido = useSearchParams()[0].get("lote");
  const lotes = lotesDe(campos.data?.campos ?? []);
  const lote = lotes.find((l) => l.id === pedido);
  const pendiente = [productos, campos, labores, ordenes].find((c) => c.isPending);
  // Sin las labores ni las órdenes se puede hacer igual la cuenta; sin los productos o los lotes, no.
  const fallo = [productos, campos].find(falloSinDatos);
  return (
    <>
      <Encabezado titulo="Calcular aplicación" detalle={lote ? `${lote.nombre} · ${cultivoDelLote(lote)}` : "Cuánto lleva de cada producto"} volver={volver} />
      {fallo ? <AvisoReintentar consulta={fallo} /> : pendiente ? <Cargando /> : (
        <Cuenta delEnlace={lote} lotes={lotes} productos={(productos.data?.productos ?? []).filter((p) => p.categoria !== "repuesto" && p.producto_id)}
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
const enLitrosOKilos = (p: ProductoConStock) => p.unidad === "l" || p.unidad === "kg";

function Cuenta({ delEnlace, lotes, productos, recientes, pendientes }: {
  /** El lote desde el que se entró: ya está dicho arriba y no se vuelve a elegir. */
  delEnlace?: LoteDeCampo;
  lotes: LoteDeCampo[]; productos: ProductoConStock[]; recientes: Labor[]; pendientes: Orden[];
}) {
  const navegar = useNavigate();
  const origen = useOrigen();
  const { pathname, search, state } = useLocation();
  const [previa] = useState(() => (state as EstadoRuta)?.cuenta);
  const [loteId, setLoteId] = useState(delEnlace?.id ?? previa?.loteId ?? "");
  const [ha, setHa] = useState(previa?.ha ?? (delEnlace ? paraEscribir(sinCeros(haDelLote(delEnlace))) : ""));
  // El stock es el de ahora, no el de cuando se armó la cuenta.
  const [renglones, setRenglones] = useState<Renglon[]>(() => (previa?.renglones ?? []).flatMap((r) => {
    const producto = productos.find((p) => p.producto_id === r.producto.producto_id);
    return producto ? [{ ...r, producto }] : [];
  }));
  const proximo = useRef(Math.max(0, ...renglones.map((r) => r.id)) + 1);
  const [revisar, setRevisar] = useState(false);

  /** Con la dosis de la última vez, que casi siempre es la misma. */
  function renglonDe(p: ProductoConStock, labores = recientes): Renglon {
    const dosis = ultimaDosis(labores, p);
    return { id: proximo.current++, producto: p, dosis: dosis ? paraEscribir(dosis) : "", por: p.unidad };
  }
  const cambiar = (id: number, c: Partial<Renglon>) => setRenglones((r) => r.map((x) => (x.id === id ? { ...x, ...c } : x)));
  const agregar = (id: string) => {
    const p = productos.find((x) => x.producto_id === id);
    if (p) setRenglones([...renglones, renglonDe(p)]);
  };

  // La última pulverización del lote elegido o, si no tiene, la última de todas: para no volver a escribir la mezcla.
  const pulverizaciones = recientes.filter((l) => l.tipo.codigo.startsWith("pulverizacion") && l.insumos.some((i) => productos.some((p) => p.producto_id === i.producto.id)));
  const ultima = pulverizaciones.find((l) => l.lote.id === loteId) ?? pulverizaciones[0];
  const usarUltima = () => setRenglones(productos.filter((p) => ultima.insumos.some((i) => i.producto.id === p.producto_id)).map((p) => renglonDe(p, [ultima])));

  const sup = numero(ha);
  const sinAgregar = productos.filter((p) => !renglones.some((r) => r.producto.producto_id === p.producto_id));
  const conOrden = renglones.length > 0 && renglones.every((r) => enLitrosOKilos(r.producto));

  function crearOrden() {
    if (!sup || renglones.some((r) => !numero(r.dosis))) return setRevisar(true);
    // La cuenta queda en esta pantalla: volver de la orden, con el enlace o con el botón atrás, la encuentra como estaba.
    const cuenta: CuentaHecha = { loteId, ha, renglones };
    const estado = { ...(state as EstadoRuta), cuenta };
    navegar(pathname + search, { replace: true, state: estado });
    const orden: OrdenEmpezada = {
      lote_id: loteId, ha: sinComaSuelta(ha),
      insumos: renglones.map((r) => ({ producto: { ...r.producto, categoria: r.producto.categoria as CategoriaProducto } satisfies ResultadoProducto, dosis: sinComaSuelta(r.dosis) })),
    };
    const { de } = origen() as { de: Origen };
    navegar("/ordenes/nueva", { state: { de: { ...de, estado }, orden } });
  }

  const pide = (t: string, texto: string) => errorDe(t) ?? (revisar && !t.trim() ? texto : undefined);
  return (
    <>
      <section className="hoja" aria-label="Superficie">
        {!delEnlace && (
          <SelectorLote id="aplicacion-lote" lotes={lotes} valor={loteId} sinLote="Otra superficie" poner={(id) => {
            setLoteId(id);
            const l = lotes.find((x) => x.id === id);
            if (l) setHa(paraEscribir(sinCeros(haDelLote(l))));
          }} />
        )}
        <CampoNumero id="aplicacion-ha" etiqueta="Hectáreas a hacer" unidad="ha" ejemplo="50" valor={ha} poner={setHa} error={pide(ha, "Escribí las ha.")} ultimo />
      </section>

      <section className="hoja" aria-label="Qué vas a echar">
        <h2 className="hoja__titulo">Qué vas a echar</h2>
        {renglones.map((r) => (
          <Insumo key={r.id} renglon={r} sup={sup} loteId={loteId} pendientes={pendientes} error={pide(r.dosis, "Escribí la dosis.")}
            cambiar={(c) => cambiar(r.id, c)} sacar={() => setRenglones(renglones.filter((x) => x.id !== r.id))} />
        ))}
        {productos.length === 0 ? <p className="vacio">Todavía no hay productos cargados. Cargá una compra y aparecen acá.</p> : (
          <>
            {renglones.length === 0 && ultima && (
              <button type="button" className="boton boton--ancho boton--texto" style={{ marginBottom: "0.875rem" }} onClick={usarUltima}>
                Usar la mezcla de la última pulverización ({ultima.lote.nombre}, {fechaCorta(ultima.fecha)})
              </button>
            )}
            {sinAgregar.length > 0 && (
              <div className={`campo${renglones.length > 0 ? " aplicacion__agregar" : ""}`} style={{ marginBottom: 0 }}>
                <label htmlFor="aplicacion-agregar">{renglones.length === 0 ? "Elegí un producto" : "Agregar otro producto"}</label>
                <select id="aplicacion-agregar" value="" onChange={(e) => agregar(e.target.value)}>
                  <option value="">Elegir…</option>
                  {CATEGORIAS.map(([c, titulo]) => {
                    const suyos = sinAgregar.filter((p) => p.categoria === c);
                    return suyos.length > 0 && (
                      <optgroup key={c} label={titulo}>
                        {suyos.map((p) => <option key={p.producto_id} value={p.producto_id!}>{p.nombre} · {conUnidad(p.stock, p.unidad)}</option>)}
                      </optgroup>
                    );
                  })}
                </select>
              </div>
            )}
          </>
        )}
      </section>

      {conOrden && <button type="button" className="boton boton--principal boton--ancho" onClick={crearOrden}>Crear orden de trabajo</button>}
      <p className="nota-fondo">
        {renglones.length > 0 && !conOrden && "La orden para el plaguero lleva solo productos en litros o en kilos. "}
        El stock es solo para que sepas.{conOrden ? " La orden se crea igual aunque falte producto, y no descuenta nada hasta que esté hecha." : " Esta cuenta no carga nada ni descuenta stock."}
      </p>
    </>
  );
}

const contenidoDe = (p: ProductoConStock, por: UnidadInsumo) =>
  por === "kg" ? p.kg_por_bolsa : por === "semilla" && p.semillas_por_bolsa ? String(p.semillas_por_bolsa) : null;

/** Cuánto de ese producto llevan esas órdenes; null si no lo llevan. */
function llevan(ordenes: Orden[], productoId: string): string | null {
  const partes = ordenes.flatMap((o) => o.insumos.filter((i) => i.producto.id === productoId).map((i) => multiplicarTextos([i.dosis_ha, o.ha], 2) ?? "0"));
  return partes.length > 0 ? sinCeros(sumarTextos(partes)) : null;
}

function Insumo({ renglon: r, sup, loteId, pendientes, error, cambiar, sacar }: {
  renglon: Renglon; sup: string | null; loteId: string; pendientes: Orden[]; error?: string; cambiar: (c: Partial<Renglon>) => void; sacar: () => void;
}) {
  const id = useId();
  const p = r.producto;
  // Una bolsa de semilla se puede sembrar "a 60 kg/ha" o "a 300.000 semillas/ha": se ofrece lo que se sabe de la bolsa.
  const maneras = ([p.unidad, "kg", "semilla"] as UnidadInsumo[]).filter((u, n, t) => t.indexOf(u) === n && (u === p.unidad || (p.unidad === "bolsa" && contenidoDe(p, u))));
  const negativo = Number(p.stock) < 0;
  const dosis = numero(r.dosis);
  const cuenta = sup && dosis ? cobertura({ tenes: negativo ? "0" : p.stock, unidad: p.unidad, dosis, por: r.por, contenido: contenidoDe(p, r.por) }, sup) : null;
  const falta = cuenta && Number(cuenta.falta) > 0 ? conUnidad(sinCeros(cuenta.falta), p.unidad) : null;
  // Lo de las órdenes pendientes no se resta: se avisa, y la de este mismo lote se dice distinto para no armarla dos veces.
  const conEste = pendientes.filter((o) => o.insumos.some((i) => i.producto.id === p.producto_id));
  const deOtros = conEste.filter((o) => o.lote.id !== loteId);
  const deEste = llevan(conEste.filter((o) => o.lote.id === loteId), p.producto_id!);
  const enOtras = llevan(deOtros, p.producto_id!);
  return (
    <div className="mezcla" role="group" aria-label={p.nombre}>
      <div className="mezcla__cabeza">
        <b>{p.nombre}</b>
        <button type="button" className="mezcla__sacar" aria-label={`Sacar ${p.nombre}`} onClick={sacar}><Icono nombre="cerrar" tamano={20} /></button>
      </div>
      <div className="par aplicacion__cuenta">
        <CampoNumero id={`${id}-dosis`} etiqueta="Dosis" aclaracion={`por ha de ${p.nombre}`} unidad={r.por === "semilla" ? "sem./ha" : `${r.por === "bolsa" ? "bol." : ETIQUETA_UNIDAD[r.por]}/ha`}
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
