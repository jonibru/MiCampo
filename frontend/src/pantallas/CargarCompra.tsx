import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useCargarCompra, useRevisarCompra } from "../api/compras";
import { ErrorApi, nuevaClave } from "../api/cliente";
import type { Combustible, Compra, DatosCompra, ItemDatosCompra, Moneda, ResultadoProducto, RevisionCompra, UnidadProducto } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, Encabezado, useIrAlError, useUnaVez } from "../ui/comunes";
import { IvaFinal, llevaIva } from "../ui/iva";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, formatearImporte, formatearSinCeros, normalizarNumero } from "../util/numeros";
import { costoDe, POR_UNIDAD, resumenDe } from "./Compras";
import { litros, precioDe } from "./gasoil/comunes";
import { FormCompraGasoil } from "./gasoil/FormCompraGasoil";
import { Eleccion } from "./gasoil/formulario";
import { BuscadorProducto, ETIQUETA_UNIDAD, nombreConModelo, unidadDe } from "./labores/Insumos";

// Cargar una compra de insumos (RF-04, RF-05, RB-19, RB-28, RB-29): fecha, proveedor opcional y uno o más productos con su
// cantidad y, si se sabe, su precio por unidad, en pesos o en dólares (RN-01). Un producto que no está se agrega ahí
// mismo y se crea con la compra, sin precio. Siempre se revisa antes de guardar, con los mismos avisos que el bot. El
// encargado sin costos carga cantidades y no ve ni pone precios (RB-18).
// Arriba se elige qué se compró: el gasoil también se compra acá, con sus propios datos (FormCompraGasoil, 23/12/2026).

interface Renglon {
  id: number;
  nombre: string;
  unidad: UnidadProducto;
  /** Lo que se manda para identificar el producto. */
  referencia: Pick<ItemDatosCompra, "producto_id" | "catalogo_id" | "nuevo">;
  cantidad: string;
  precio: string;
}

type Errores = Record<string, string>;

type Que = "insumos" | "gasoil";

export function CargarCompra() {
  const [parametros] = useSearchParams();
  const [que, setQue] = useState<Que>(parametros.get("que") === "gasoil" ? "gasoil" : "insumos");
  const [hecha, setHecha] = useState<{ insumos: Compra } | { gasoil: Combustible } | null>(null);
  const [revisando, setRevisando] = useState(false);
  // Cambia al guardar: ese formulario arranca de cero. El otro queda como estaba.
  const [vueltas, setVueltas] = useState({ insumos: 0, gasoil: 0 });
  const volver = useVolver({ a: "/compras", texto: "Compras" });
  const origen = useOrigen();
  const yo = useYo();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  function guardada(cual: Que, h: NonNullable<typeof hecha>) {
    setHecha(h);
    setVueltas((v) => ({ ...v, [cual]: v[cual] + 1 }));
  }

  return (
    <>
      <Encabezado titulo="Cargar compra" volver={volver} />
      <section className="hoja">
        {hecha && (
          <div aria-label="Listo">
            {"insumos" in hecha ? (
              <Aviso tipo="ok">
                Listo: compra del {fechaCorta(hecha.insumos.fecha)}, {resumenDe(hecha.insumos)}{verCostos && costoDe(hecha.insumos) ? ` (${costoDe(hecha.insumos)})` : ""}.
              </Aviso>
            ) : (
              <Aviso tipo="ok">
                Listo: compra de {litros(hecha.gasoil.litros)} de gasoil el {fechaCorta(hecha.gasoil.fecha)}{verCostos && precioDe(hecha.gasoil) ? ` (${precioDe(hecha.gasoil)})` : ""}.
              </Aviso>
            )}
            <div className="botones">
              {"insumos" in hecha ? <Link className="boton" to="/compras" state={origen()}>Ver las compras</Link>
                : <Link className="boton" to="/gasoil" state={origen()}>Ver el gasoil</Link>}
              <button type="button" className="boton boton--principal" onClick={() => setHecha(null)}>Cargar otra</button>
            </div>
          </div>
        )}
        {!hecha && !revisando && (
          <div className="campo">
            <fieldset>
              <legend>¿Qué compraste?</legend>
              <div className="opciones">
                <Eleccion elegido={que === "insumos"} alElegir={() => setQue("insumos")}>Insumos</Eleccion>
                <Eleccion elegido={que === "gasoil"} alElegir={() => setQue("gasoil")}>Gasoil</Eleccion>
              </div>
            </fieldset>
          </div>
        )}
        {/* Los dos quedan montados: si se cambia de uno a otro, lo escrito no se pierde. */}
        <div hidden={!!hecha || que !== "insumos"}>
          <FormCompra key={vueltas.insumos} verCostos={verCostos} conIva={verCostos && !!yo.data?.muestra_iva} alRevisar={setRevisando} alGuardar={(c) => guardada("insumos", { insumos: c })} />
        </div>
        <div hidden={!!hecha || que !== "gasoil"}>
          <FormCompraGasoil key={vueltas.gasoil} conIva={verCostos && !!yo.data?.muestra_iva} alGuardar={(c) => guardada("gasoil", { gasoil: c })} />
        </div>
      </section>
    </>
  );
}

function FormCompra({ verCostos, conIva, alRevisar, alGuardar }: { verCostos: boolean; conIva: boolean; alRevisar: (revisando: boolean) => void; alGuardar: (c: Compra) => void }) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  // null = "hoy", que se calcula al guardar: si la pantalla queda abierta y pasa la medianoche, sigue siendo hoy (RB-25).
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const fecha = fechaElegida ?? hoyAr;
  const [proveedor, setProveedor] = useState("");
  const [moneda, setMoneda] = useState<Moneda>("USD");
  // Los insumos se suelen decir sin IVA; el gasoil, con el IVA incluido (FormCompraGasoil).
  const [incluido, setIncluido] = useState(false);
  const [renglones, setRenglones] = useState<Renglon[]>([]);
  const [agregando, setAgregando] = useState(false);
  const siguiente = useRef(1);
  const [errores, setErrores] = useState<Errores>({});
  useIrAlError(errores);
  const [revision, setRevision] = useState<{ datos: DatosCompra; rev: RevisionCompra } | null>(null);
  // Mientras se revisa no se elige de nuevo qué se compró.
  useEffect(() => {
    alRevisar(!!revision);
    return () => alRevisar(false);
  }, [revision, alRevisar]);
  const revisar = useRevisarCompra();
  const cargar = useCargarCompra();
  const unaVez = useUnaVez();
  const ocupado = revisar.isPending || cargar.isPending;
  useMarcarCarga("compra", renglones.length > 0 || proveedor.trim() !== "");

  // Clave contra duplicados atada a los datos que se mandan: la misma compra reintentada lleva la misma clave (RB-02).
  const clave = useRef<{ datos: string; clave: string } | null>(null);
  function claveDe(datos: DatosCompra) {
    const firma = JSON.stringify(datos);
    if (clave.current?.datos !== firma) clave.current = { datos: firma, clave: nuevaClave() };
    return clave.current.clave;
  }

  const cambiar = (id: number, cambio: Partial<Renglon>) => setRenglones(renglones.map((r) => (r.id === id ? { ...r, ...cambio } : r)));

  function agregar(p: ResultadoProducto) {
    // Un producto que ya está en la compra no se repite: se suma al renglón que tiene.
    const referencia = p.producto_id ? { producto_id: p.producto_id } : { catalogo_id: p.catalogo_id ?? undefined };
    setRenglones([...renglones, { id: siguiente.current++, nombre: nombreConModelo(p), unidad: p.unidad, referencia, cantidad: "", precio: "" }]);
    setAgregando(false);
  }
  function agregarNuevo(n: NonNullable<ItemDatosCompra["nuevo"]>) {
    setRenglones([...renglones, { id: siguiente.current++, nombre: nombreConModelo(n), unidad: n.unidad, referencia: { nuevo: n }, cantidad: "", precio: "" }]);
    setAgregando(false);
  }

  function leer(texto: string, mensaje: string): { valor: string } | { error: string } {
    if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
    const valor = normalizarNumero(texto);
    return valor === null ? { error: mensaje } : { valor };
  }

  /** Lo escrito listo para mandar, o los errores para mostrar. */
  function armar(): { datos: DatosCompra } | { errores: Errores } {
    const e: Errores = {};
    if (renglones.length === 0) e.items = "Agregá al menos un producto.";
    const items: ItemDatosCompra[] = [];
    renglones.forEach((r, n) => {
      const c = leer(r.cantidad, `Escribí la cantidad, por ejemplo 200 o 12,5.`);
      if ("error" in c) e[`items.${n}.cantidad`] = c.error;
      let precio: string | null = null;
      if (verCostos && r.precio.trim()) {
        const p = leer(r.precio, `Escribí el precio por ${POR_UNIDAD[r.unidad]}, por ejemplo 4,5, o dejalo vacío.`);
        if ("error" in p) e[`items.${n}.precio_unitario`] = p.error;
        else precio = p.valor;
      }
      if (!("error" in c)) items.push({ ...r.referencia, cantidad: c.valor, ...(precio ? { precio_unitario: precio } : {}) });
    });
    if (Object.keys(e).length) return { errores: e };
    return { datos: { fecha: fechaElegida ?? hoy(), ...(verCostos ? { moneda } : {}), ...(conIva ? { precios_con_iva: incluido } : {}), proveedor: proveedor.trim() || null, items } };
  }

  function mostrarError(err: unknown) {
    setRevision(null);
    if (err instanceof ErrorApi && err.codigo === "validacion" && err.campo) setErrores({ [err.campo]: err.message });
    else setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      const a = armar();
      if ("errores" in a) return setErrores(a.errores);
      setErrores({});
      try {
        setRevision({ datos: a.datos, rev: await revisar.mutateAsync(a.datos) });
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  function guardar(datos: DatosCompra) {
    void unaVez(async () => {
      try {
        alGuardar(await cargar.mutateAsync({ datos, clave: claveDe(datos) }));
        clave.current = null; // guardada: una compra igual después es otra
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  if (revision) return <Revision rev={revision.rev} verCostos={verCostos} ocupado={ocupado} alCorregir={() => setRevision(null)} alGuardar={() => guardar(revision.datos)} />;

  // Los errores de un renglón van en su tarjeta; el resto, arriba.
  const deRenglon = (n: number) => Object.entries(errores).filter(([k]) => k === `items.${n}` || k.startsWith(`items.${n}.`));
  const arriba = Object.entries(errores).filter(([k]) => !/^items(\.\d+|$)/.test(k) && !["fecha", "moneda"].includes(k));

  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar compra">
      {arriba.map(([k, m]) => <Aviso key={k} tipo="error">{m}</Aviso>)}

      <div className="campo">
        <fieldset>
          <legend>Fecha</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFechaElegida(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => setFechaElegida(ayer)}>Ayer</button>
          </div>
          <label htmlFor="compra-fecha" className="solo-lector">Fecha de la compra</label>
          <input id="compra-fecha" type="date" value={fecha} max={hoyAr} onChange={(ev) => setFechaElegida(ev.target.value)}
            aria-invalid={!!errores.fecha} aria-describedby={errores.fecha ? "compra-fecha-error" : undefined} />
        </fieldset>
        {errores.fecha && <span id="compra-fecha-error" className="campo__error">{errores.fecha}</span>}
      </div>

      <div className="campo">
        <label htmlFor="compra-proveedor">Proveedor (opcional)</label>
        <input id="compra-proveedor" value={proveedor} onChange={(ev) => setProveedor(ev.target.value)} autoComplete="off" placeholder="Por ejemplo: Agro Sur" />
      </div>

      {verCostos && (
        <div className="campo">
          <fieldset>
            <legend>Los precios son en</legend>
            <div className="opciones">
              <button type="button" className={`boton boton--chico${moneda === "USD" ? " boton--elegido" : ""}`} aria-pressed={moneda === "USD"} onClick={() => setMoneda("USD")}>Dólares</button>
              <button type="button" className={`boton boton--chico${moneda === "ARS" ? " boton--elegido" : ""}`} aria-pressed={moneda === "ARS"} onClick={() => setMoneda("ARS")}>Pesos</button>
            </div>
          </fieldset>
          {errores.moneda && <span className="campo__error">{errores.moneda}</span>}
        </div>
      )}

      {conIva && (
        <div className="campo">
          <fieldset>
            <legend>Los precios son</legend>
            <div className="opciones">
              <Eleccion elegido={!incluido} alElegir={() => setIncluido(false)}>Sin IVA</Eleccion>
              <Eleccion elegido={incluido} alElegir={() => setIncluido(true)}>Con IVA incluido</Eleccion>
            </div>
          </fieldset>
        </div>
      )}

      <h2 className="hoja__titulo">Productos</h2>
      {errores.items && <span className="campo__error" role="alert">{errores.items}</span>}
      {renglones.map((r, n) => (
        <div key={r.id} className="insumo" role="group" aria-label={r.nombre}>
          <div className="hoja__cabeza">
            <strong>{r.nombre}</strong>
            <button type="button" className="boton boton--chico" onClick={() => setRenglones(renglones.filter((x) => x.id !== r.id))} aria-label={`Sacar ${r.nombre}`}>Sacar</button>
          </div>
          {"nuevo" in r.referencia && <p className="suave" style={{ margin: "0 0 0.5rem" }}>Producto nuevo: se agrega con la compra.</p>}
          <div className="campo">
            <label htmlFor={`compra-cantidad-${r.id}`}>Cantidad ({ETIQUETA_UNIDAD[r.unidad]})</label>
            <input id={`compra-cantidad-${r.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={r.cantidad}
              onChange={(ev) => cambiar(r.id, { cantidad: ev.target.value })} aria-invalid={!!errores[`items.${n}.cantidad`]} />
            {errores[`items.${n}.cantidad`] && <span className="campo__error">{errores[`items.${n}.cantidad`]}</span>}
          </div>
          {verCostos && (
            <div className="campo" style={{ marginBottom: 0 }}>
              <label htmlFor={`compra-precio-${r.id}`}>Precio por {POR_UNIDAD[r.unidad]} (opcional)</label>
              <input id={`compra-precio-${r.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={r.precio}
                onChange={(ev) => cambiar(r.id, { precio: ev.target.value })} aria-invalid={!!errores[`items.${n}.precio_unitario`]} />
              <span className="suave">Si lo dejás vacío se usa el precio de referencia.</span>
              {errores[`items.${n}.precio_unitario`] && <span className="campo__error">{errores[`items.${n}.precio_unitario`]}</span>}
            </div>
          )}
          {deRenglon(n).filter(([k]) => !/\.(cantidad|precio_unitario)$/.test(k)).map(([k, m]) => <span key={k} className="campo__error">{m}</span>)}
        </div>
      ))}
      {agregando ? (
        <div className="insumo">
          <BuscadorProducto admite={() => true} alElegir={agregar} alArmarNuevo={agregarNuevo} />
          <button type="button" className="boton boton--chico" onClick={() => setAgregando(false)}>Cancelar</button>
        </div>
      ) : (
        <button type="button" className="boton" style={{ width: "100%", marginBottom: "var(--espacio)" }} onClick={() => setAgregando(true)}>Agregar producto</button>
      )}

      <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Revisando…" : "Revisar y guardar"}</button>
    </form>
  );
}

/** Lo que se va a guardar: cada producto con cómo queda el stock y, si ve costos, el precio y lo que cambia (RB-29). */
function Revision({ rev, verCostos, ocupado, alCorregir, alGuardar }: {
  rev: RevisionCompra; verCostos: boolean; ocupado: boolean; alCorregir: () => void; alGuardar: () => void;
}) {
  const total = rev.total_usd ? (rev.moneda === "ARS" && rev.monto_ars ? `${formatearImporte(rev.monto_ars, "ARS")} (${formatearImporte(rev.total_usd, "USD")})` : formatearImporte(rev.total_usd, "USD")) : null;
  return (
    <section aria-label="Revisá antes de guardar">
      <h2 className="hoja__titulo">Revisá antes de guardar</h2>
      <p className="suave" style={{ marginTop: 0 }}>Compra del {fechaCorta(rev.fecha)}{rev.proveedor && ` · ${rev.proveedor}`}</p>
      {rev.avisos.length > 0 && <Aviso tipo="atencion"><ul>{rev.avisos.map((a) => <li key={a.texto}>{a.texto}</li>)}</ul></Aviso>}
      <ul className="lista" aria-label="Productos de la compra">
        {rev.items.map((i, n) => (
          <li key={`${i.producto.nombre}-${n}`} className="lista__item">
            <div>
              <div className="lista__principal">{formatearSinCeros(i.cantidad)} {unidadDe(i.cantidad, i.producto.unidad)} de {nombreConModelo(i.producto)}</div>
              {i.alta === "catalogo" && <div className="lista__secundario">Se agrega al establecimiento desde el catálogo.</div>}
              {i.alta === "existente" && <div className="lista__secundario">Ya lo tenías: se suma a ese.</div>}
              {i.alta === "nuevo" && <div className="lista__secundario">Producto nuevo{i.precio_unitario ? "" : ": queda sin precio hasta que lo cargue el dueño"}.</div>}
              <div className="lista__secundario">Stock después: {formatearSinCeros(i.stock)} {unidadDe(i.stock, i.producto.unidad)}</div>
              {verCostos && i.precio_unitario && rev.moneda && (
                <div className="lista__secundario">
                  {i.precio_con_iva ? `${formatearImporte(i.precio_con_iva, rev.moneda)} por ${POR_UNIDAD[i.producto.unidad]} con IVA: ${formatearImporte(i.precio_unitario, rev.moneda)} sin IVA`
                    : `${formatearImporte(i.precio_unitario, rev.moneda)} por ${POR_UNIDAD[i.producto.unidad]}`}
                </div>
              )}
              {verCostos && i.precio_de_referencia && i.precio_promedio_usd && (
                <div className="lista__secundario">Sin precio: se valúa al de referencia, {formatearImporte(i.precio_promedio_usd, "USD")}.</div>
              )}
              {verCostos && !i.precio_de_referencia && i.precio_promedio_usd && i.referencia_anterior_usd !== i.precio_promedio_usd && (
                <div className="lista__secundario">
                  {i.referencia_anterior_usd
                    ? `El precio de referencia pasa de ${formatearImporte(i.referencia_anterior_usd, "USD")} a ${formatearImporte(i.precio_promedio_usd, "USD")}.`
                    : `El precio de referencia queda en ${formatearImporte(i.precio_promedio_usd, "USD")}.`}
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>
      {verCostos && (llevaIva(rev.iva) ? <IvaFinal iva={rev.iva} /> : total && <p className="total">Total: {total}</p>)}
      <div className="botones">
        <button type="button" className="boton" onClick={alCorregir} disabled={ocupado}>Corregir</button>
        <button type="button" className="boton boton--principal" disabled={ocupado} onClick={alGuardar}>
          {ocupado ? "Guardando…" : rev.avisos.length > 0 ? "Guardar igual" : "Guardar compra"}
        </button>
      </div>
    </section>
  );
}
