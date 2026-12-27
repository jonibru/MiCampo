import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorApi, nuevaClave } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { useProductos } from "../api/productos";
import type { CategoriaProducto, DatosUso, ProductoConStock, Uso } from "../api/tipos";
import { useCargarUso } from "../api/usos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, Cargando, Encabezado, useIrAlError, useUnaVez } from "../ui/comunes";
import { useOrigen, useVolver } from "../ui/volver";
import { hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, formatearSinCeros, normalizarNumero, sumarTextos } from "../util/numeros";
import { ETIQUETA_UNIDAD, nombreConModelo, unidadDe } from "./labores/Insumos";

// Uso de silobolsas, repuestos y otros (RF-19; pedido del dueño del 26/12/2026): sale del stock. Puede quedar en negativo:
// se avisa antes y después de guardar, sin frenar (RN-32). Para corregir se anula desde el historial (RN-09).

type Campo = "fecha" | "producto" | "cantidad";
type Errores = Partial<Record<Campo | "general", string>>;

/** El campo del formulario al que pertenece un error de validación del backend. */
const CAMPO_DE_ERROR: Record<string, Campo> = { fecha: "fecha", producto_id: "producto", cantidad: "cantidad" };
const GRUPOS: [CategoriaProducto, string][] = [["silobolsa", "Silobolsas"], ["repuesto", "Repuestos"], ["otro", "Otros"]];

const conUnidad = (cantidad: string, unidad: string) => `${formatearSinCeros(cantidad)} ${unidadDe(cantidad, unidad)}`;

/** Cuánto quedaría, o null si todavía no se puede saber. */
function quedaria(p: ProductoConStock | undefined, cantidad: string): string | null {
  const n = esAmbiguo(cantidad) ? null : normalizarNumero(cantidad);
  return p && n !== null && Number(n) > 0 ? sumarTextos([p.stock, `-${n}`]) : null;
}

export function CargarUso() {
  const [hecho, setHecho] = useState<Uso | null>(null);
  // Cambia con "Cargar otro": el formulario arranca de cero.
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/productos", texto: "Stock" });
  const origen = useOrigen();

  return (
    <>
      <Encabezado titulo="Cargar un uso" detalle="Lo que sacaste del stock" volver={volver} />
      <section className="hoja">
        {hecho ? (
          <div aria-label="Listo">
            <Aviso tipo="ok">
              Listo: usaste {conUnidad(hecho.cantidad, hecho.producto.unidad)} de {nombreConModelo(hecho.producto)}.
              {/* En negativo lo que queda lo dice el aviso de abajo. */}
              {!hecho.aviso && ` Quedan ${conUnidad(hecho.stock, hecho.producto.unidad)}.`}
            </Aviso>
            {hecho.aviso && <Aviso tipo="atencion">{hecho.aviso}</Aviso>}
            <div className="botones">
              <Link className="boton" to="/productos" state={origen()}>Ver el stock</Link>
              <button type="button" className="boton boton--principal" onClick={() => { setHecho(null); setVuelta(vuelta + 1); }}>Cargar otro</button>
            </div>
          </div>
        ) : (
          <FormUso key={vuelta} alGuardar={setHecho} />
        )}
      </section>
    </>
  );
}

function FormUso({ alGuardar }: { alGuardar: (u: Uso) => void }) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  const productos = useProductos();
  const origenPantalla = useOrigen();
  const todos = (productos.data?.productos ?? []).filter((p) => p.producto_id && GRUPOS.some(([c]) => c === p.categoria));

  // null = "hoy", que se calcula al guardar (RB-25).
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const fecha = fechaElegida ?? hoyAr;
  const [productoId, setProductoId] = useState("");
  const [cantidad, setCantidad] = useState("");
  const [errores, setErrores] = useState<Errores>({});
  useMarcarCarga("uso", productoId !== "" || cantidad.trim() !== "");
  useIrAlError(errores);
  const cargar = useCargarUso();
  const unaVez = useUnaVez();

  const elegido = todos.find((p) => p.producto_id === productoId);
  const queda = quedaria(elegido, cantidad);

  // Clave contra duplicados: la misma carga reintentada lleva la misma clave y no descuenta dos veces (RNF-01, RB-02).
  const clave = useRef<{ datos: string; clave: string } | null>(null);
  function claveDe(datos: DatosUso) {
    const firma = JSON.stringify(datos);
    if (clave.current?.datos !== firma) clave.current = { datos: firma, clave: nuevaClave() };
    return clave.current.clave;
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      const nuevos: Errores = {};
      if (!productoId) nuevos.producto = "Elegí qué usaste.";
      const n = esAmbiguo(cantidad) ? null : normalizarNumero(cantidad);
      if (esAmbiguo(cantidad)) nuevos.cantidad = `¿${cantidad.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.`;
      else if (n === null || Number(n) <= 0) nuevos.cantidad = "Escribí cuánto usaste, por ejemplo 1.";
      setErrores(nuevos);
      if (n === null || Object.keys(nuevos).length > 0) return;
      const datos: DatosUso = { fecha: fechaElegida ?? hoy(), producto_id: productoId, cantidad: n };
      try {
        alGuardar(await cargar.mutateAsync({ datos, clave: claveDe(datos) }));
        clave.current = null; // guardada: una carga igual después es otra
      } catch (err) {
        const campo = err instanceof ErrorApi && err.campo ? CAMPO_DE_ERROR[err.campo] : undefined;
        setErrores({ [campo ?? "general"]: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  /** Lo que ata un control con su error. */
  const atar = (campo: Campo) => ({
    id: `uso-${campo}`, "aria-invalid": !!errores[campo], "aria-describedby": errores[campo] ? `uso-${campo}-error` : undefined,
  });
  const errorDe = (campo: Campo) => errores[campo] && <span id={`uso-${campo}-error`} className="campo__error">{errores[campo]}</span>;

  if (productos.isPending) return <Cargando />;
  if (falloSinDatos(productos)) {
    return (
      <Aviso tipo="error">
        {productos.error.message}{" "}
        <button type="button" className="boton boton--chico" onClick={() => void productos.refetch()}>Reintentar</button>
      </Aviso>
    );
  }
  if (todos.length === 0) {
    return (
      <>
        <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no tenés silobolsas, repuestos ni otros cargados.</p>
        <p className="suave" style={{ textAlign: "center" }}>Se agregan con una compra.</p>
        <Link className="boton boton--principal boton--ancho" to="/compras/nueva" state={origenPantalla()}>Cargar una compra</Link>
      </>
    );
  }

  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar un uso">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}

      <div className="campo">
        <fieldset>
          <legend>Fecha</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFechaElegida(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => setFechaElegida(ayer)}>Ayer</button>
          </div>
          <label htmlFor="uso-fecha" className="solo-lector">Fecha del uso</label>
          <input {...atar("fecha")} type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)} />
        </fieldset>
        {errorDe("fecha")}
      </div>

      <div className="campo">
        <label htmlFor="uso-producto">Qué usaste</label>
        <select {...atar("producto")} value={productoId} onChange={(e) => setProductoId(e.target.value)}>
          <option value="">Elegí…</option>
          {GRUPOS.map(([categoria, titulo]) => {
            const delGrupo = todos.filter((p) => p.categoria === categoria);
            return delGrupo.length > 0 && (
              <optgroup key={categoria} label={titulo}>
                {delGrupo.map((p) => (
                  <option key={p.producto_id!} value={p.producto_id!}>{nombreConModelo(p)} · quedan {conUnidad(p.stock, p.unidad)}</option>
                ))}
              </optgroup>
            );
          })}
        </select>
        {errorDe("producto")}
      </div>

      <div className="campo">
        <label htmlFor="uso-cantidad">Cuánto</label>
        <div className="con-unidad">
          <input {...atar("cantidad")} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0"
            value={cantidad} onChange={(e) => setCantidad(e.target.value)} />
          {elegido && <span className="con-unidad__texto" aria-hidden="true">{ETIQUETA_UNIDAD[elegido.unidad]}</span>}
        </div>
        {errorDe("cantidad")}
      </div>

      {queda !== null && elegido && (
        Number(queda) < 0
          ? <Aviso tipo="atencion">Ojo: el stock de {nombreConModelo(elegido)} va a quedar en {conUnidad(queda, elegido.unidad)}. Se guarda igual.</Aviso>
          : <p className="suave" role="status">Van a quedar {conUnidad(queda, elegido.unidad)}.</p>
      )}

      <button type="submit" className="boton boton--principal boton--ancho" disabled={cargar.isPending}>
        {cargar.isPending ? "Guardando…" : "Guardar"}
      </button>
    </form>
  );
}
