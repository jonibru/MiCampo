import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useCampos, useConfiguracion } from "../api/campos";
import { ErrorApi, nuevaClave } from "../api/cliente";
import { useProductos } from "../api/productos";
import { useCargarSilobolsa, useSilobolsas } from "../api/silobolsas";
import type { DatosSilobolsa, ProductoConStock, Silobolsa } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, Encabezado, useIrAlError, useUnaVez } from "../ui/comunes";
import { conRotulo, toneladas, useDonde } from "../ui/silobolsas";
import { useOrigen, useVolver } from "../ui/volver";
import { hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, formatearImporte, formatearSinCeros, multiplicarTextos, normalizarNumero, restarTextos } from "../util/numeros";

// Cargar silobolsa (RN-33, RF-43): dónde está, qué grano tiene y cuánto; la variedad, la humedad y el lote del que salió
// el grano son opcionales (decisiones D2 y D9, 23/12/2026). Sin avisos que revisar: se guarda directo.

type Campo = "fecha" | "nombre" | "lugar" | "grano" | "variedad" | "toneladas" | "humedad" | "origen" | "vacia";
type Errores = Partial<Record<Campo | "general", string>>;

/** El campo del formulario al que pertenece un error de validación del backend. */
const CAMPO_DE_ERROR: Record<string, Campo> = {
  fecha: "fecha", nombre: "nombre", lote_id: "lugar", cultivo_id: "grano", variedad: "variedad", toneladas: "toneladas",
  humedad: "humedad", lote_origen_id: "origen", vacia_id: "vacia",
};
const CASA = "casa";
const NO_DESCONTAR = "no";
const MAX_VARIEDADES = 6;

function efectoVacia(p: ProductoConStock, verCostos: boolean): string {
  const saldo = restarTextos(p.stock, "1");
  const gasto = !verCostos || p.precio_usd === undefined ? "Su costo suma al gasto del establecimiento."
    : p.precio_usd === null ? "Sin precio. El importe queda pendiente en los gastos del establecimiento."
    : `Gasto del establecimiento: ${formatearImporte(multiplicarTextos([p.precio_usd], 2)!, "USD")}.`;
  return `Sale 1 unidad del stock. ${gasto}` + (saldo.startsWith("-") ? ` Ojo, el stock queda en ${formatearSinCeros(saldo)}.` : "");
}

export function CargarSilobolsa() {
  const [hecha, setHecha] = useState<Silobolsa | null>(null);
  // Cambia con "Cargar otra": el formulario arranca de cero.
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/silobolsas", texto: "Silobolsas" });
  const origen = useOrigen();
  const donde = useDonde();

  return (
    <>
      <Encabezado titulo="Cargar silobolsa" volver={volver} />
      <section className="hoja">
        {hecha ? (
          <div aria-label="Listo">
            <Aviso tipo="ok">
              Listo: {conRotulo(hecha.nombre)}, {toneladas(hecha.toneladas)} de {hecha.cultivo.nombre.toLowerCase()} {donde(hecha)}.
            </Aviso>
            <div className="botones">
              <Link className="boton" to="/silobolsas" state={origen()}>Ver las silobolsas</Link>
              <button type="button" className="boton boton--principal" onClick={() => { setHecha(null); setVuelta(vuelta + 1); }}>Cargar otra</button>
            </div>
          </div>
        ) : (
          <FormSilobolsa key={vuelta} alGuardar={setHecha} />
        )}
      </section>
    </>
  );
}

function FormSilobolsa({ alGuardar }: { alGuardar: (s: Silobolsa) => void }) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  const campos = useCampos();
  const config = useConfiguracion();
  const productos = useProductos();
  const yo = useYo();
  const lista = useSilobolsas();
  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => ({ id: l.id, texto: `${l.nombre} · ${c.nombre}` })));

  // null = "hoy", que se calcula al guardar: si la pantalla queda abierta y pasa la medianoche, sigue siendo hoy (RB-25).
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const fecha = fechaElegida ?? hoyAr;
  // null = el que sigue, hasta que la persona escribe otro.
  const [nombreEscrito, setNombre] = useState<string | null>(null);
  const nombre = nombreEscrito ?? lista.data?.nombre_sugerido ?? "";
  const [lugar, setLugar] = useState("");
  const [cultivoId, setCultivoId] = useState("");
  const [variedad, setVariedad] = useState("");
  const [cantidad, setCantidad] = useState("");
  const [humedad, setHumedad] = useState("");
  // null = el que se propone: el mismo lote donde está la bolsa (D9).
  const [origenElegido, setOrigen] = useState<string | null>(null);
  const propuesto = lugar && lugar !== CASA ? lugar : "";
  const origen = origenElegido ?? propuesto;
  // La vacía que sale del stock (RF-19, 28/12/2026). null = la que se propone: la única clase que hay.
  const vacias = (productos.data?.productos ?? []).filter((p) => p.producto_id && p.categoria === "silobolsa");
  const [vaciaElegida, setVacia] = useState<string | null>(null);
  const vacia = vacias.length === 0 ? "" : vaciaElegida ?? (vacias.length === 1 ? vacias[0].producto_id! : "");
  const producto = vacias.find((p) => p.producto_id === vacia);
  const [errores, setErrores] = useState<Errores>({});
  useMarcarCarga("silobolsa", [cantidad, variedad, humedad, nombreEscrito ?? ""].some((t) => t.trim() !== "") || lugar !== "" || cultivoId !== "");
  useIrAlError(errores);
  const cargar = useCargarSilobolsa();
  const unaVez = useUnaVez();

  // Las semillas de ese grano que ya usa el establecimiento, para no escribir la variedad.
  const variedades = cultivoId === "" ? [] : (productos.data?.productos ?? [])
    .filter((p) => p.producto_id && p.categoria === "semilla" && p.cultivo?.id === cultivoId).map((p) => p.nombre).slice(0, MAX_VARIEDADES);

  // Clave contra duplicados: la misma carga reintentada (por ejemplo, tras un corte) lleva la misma clave y el backend
  // no la carga dos veces. Va atada a los datos que se mandan; si cambian, es otra carga (RNF-01, RB-02).
  const clave = useRef<{ datos: string; clave: string } | null>(null);
  function claveDe(datos: DatosSilobolsa) {
    const firma = JSON.stringify(datos);
    if (clave.current?.datos !== firma) clave.current = { datos: firma, clave: nuevaClave() };
    return clave.current.clave;
  }

  /** Lo escrito como número para mandar, o el error a mostrar si no se entiende. */
  function leer(texto: string, falta: string): { valor: string } | { error: string } {
    if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
    const valor = normalizarNumero(texto);
    return valor === null ? { error: falta } : { valor };
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      const nuevos: Errores = {};
      if (!nombre.trim()) nuevos.nombre = "Escribí el nombre, por ejemplo Silobolsa 1.";
      if (!lugar) nuevos.lugar = "Elegí dónde está la bolsa.";
      if (!cultivoId) nuevos.grano = "Elegí el grano.";
      const t = leer(cantidad, "Escribí las toneladas, por ejemplo 120.");
      if ("error" in t) nuevos.toneladas = t.error;
      // La humedad es opcional; si se escribió algo, tiene que entenderse.
      const h = humedad.trim() === "" ? { valor: null } : leer(humedad, "Escribí la humedad, por ejemplo 10,5.");
      if ("error" in h) nuevos.humedad = h.error;
      // Sin saber qué hay en stock no se guarda: se dejaría de descontar sin decirlo.
      if (!productos.data) nuevos.general = "Todavía no se pudo traer el stock de silobolsas vacías. Probá de nuevo.";
      if (vacias.length && vacia !== NO_DESCONTAR && !producto) nuevos.vacia = "Elegí qué silobolsa vacía se usó.";
      setErrores(nuevos);
      if ("error" in t || "error" in h || Object.keys(nuevos).length > 0) return;
      const datos: DatosSilobolsa = {
        fecha: fechaElegida ?? hoy(), nombre: nombre.trim(), lote_id: lugar === CASA ? null : lugar, cultivo_id: cultivoId,
        toneladas: t.valor, variedad: variedad.trim() || null, humedad: h.valor, lote_origen_id: origen || null,
        vacia_id: vacia && vacia !== NO_DESCONTAR ? vacia : null,
      };
      try {
        alGuardar(await cargar.mutateAsync({ datos, clave: claveDe(datos) }));
        clave.current = null; // guardada: una carga igual después es otra
      } catch (err) {
        const campo = err instanceof ErrorApi && err.campo ? CAMPO_DE_ERROR[err.campo] : undefined;
        setErrores({ [campo ?? "general"]: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  /** Lo que ata un control con su error y su ayuda. */
  const atar = (campo: Campo, ayuda = false) => ({
    id: `silo-${campo}`, "aria-invalid": !!errores[campo],
    "aria-describedby": [ayuda && `silo-${campo}-ayuda`, errores[campo] && `silo-${campo}-error`].filter(Boolean).join(" ") || undefined,
  });
  const errorDe = (campo: Campo) => errores[campo] && <span id={`silo-${campo}-error`} className="campo__error">{errores[campo]}</span>;

  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar silobolsa">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      {(campos.isError && !campos.data) || (config.isError && !config.data) || (productos.isError && !productos.data) ? (
        <Aviso tipo="error">
          No se pudieron traer los lotes, los granos y el stock.{" "}
          <button type="button" className="boton boton--chico" onClick={() => { void campos.refetch(); void config.refetch(); void productos.refetch(); }}>Reintentar</button>
        </Aviso>
      ) : null}

      <div className="campo">
        <fieldset>
          <legend>Fecha</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFechaElegida(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => setFechaElegida(ayer)}>Ayer</button>
          </div>
          <label htmlFor="silo-fecha" className="solo-lector">Fecha de la silobolsa</label>
          <input {...atar("fecha")} type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)} />
        </fieldset>
        {errorDe("fecha")}
      </div>

      <div className="campo">
        <label htmlFor="silo-nombre">Nombre</label>
        <input {...atar("nombre", true)} autoComplete="off" maxLength={60} value={nombre} onChange={(e) => setNombre(e.target.value)} />
        <span id="silo-nombre-ayuda" className="campo__ayuda">Es el que sigue. Cambialo si la bolsa tiene otro.</span>
        {errorDe("nombre")}
      </div>

      <div className="campo">
        <label htmlFor="silo-lugar">Dónde está</label>
        <select {...atar("lugar")} value={lugar} onChange={(e) => setLugar(e.target.value)}>
          <option value="">Elegí…</option>
          <option value={CASA}>En la casa</option>
          {lotes.map((l) => <option key={l.id} value={l.id}>{l.texto}</option>)}
        </select>
        {errorDe("lugar")}
      </div>

      <div className="campo">
        <label htmlFor="silo-grano">Grano</label>
        <select {...atar("grano")} value={cultivoId} onChange={(e) => setCultivoId(e.target.value)}>
          <option value="">Elegí…</option>
          {config.data?.cultivos.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
        </select>
        {errorDe("grano")}
      </div>

      <div className="campo">
        <label htmlFor="silo-variedad">Variedad (opcional)</label>
        <input {...atar("variedad")} autoComplete="off" maxLength={120} placeholder="Por ejemplo: SYN 3970" value={variedad} onChange={(e) => setVariedad(e.target.value)} />
        {variedades.length > 0 && (
          <div className="opciones" role="group" aria-label="Variedades que ya usás" style={{ marginTop: "0.5rem" }}>
            {variedades.map((v) => (
              <button key={v} type="button" className={`boton boton--chico${variedad === v ? " boton--elegido" : ""}`} aria-pressed={variedad === v}
                onClick={() => setVariedad(variedad === v ? "" : v)}>{v}</button>
            ))}
          </div>
        )}
        {errorDe("variedad")}
      </div>

      <div className="campo">
        <label htmlFor="silo-toneladas">Cantidad<span className="solo-lector"> en toneladas</span></label>
        <div className="con-unidad">
          <input {...atar("toneladas")} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={cantidad} onChange={(e) => setCantidad(e.target.value)} />
          <span className="con-unidad__texto" aria-hidden="true">toneladas</span>
        </div>
        {errorDe("toneladas")}
      </div>

      <div className="campo">
        <label htmlFor="silo-humedad">Humedad (opcional)</label>
        <div className="con-unidad">
          <input {...atar("humedad")} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={humedad} onChange={(e) => setHumedad(e.target.value)} />
          <span className="con-unidad__texto" aria-hidden="true">%</span>
        </div>
        {errorDe("humedad")}
      </div>

      <div className="campo">
        <label htmlFor="silo-origen">De qué lote salió el grano (opcional)</label>
        <select {...atar("origen", true)} value={origen} onChange={(e) => setOrigen(e.target.value)}>
          <option value="">Sin anotar</option>
          {lotes.map((l) => <option key={l.id} value={l.id}>{l.texto}</option>)}
        </select>
        <span id="silo-origen-ayuda" className="campo__ayuda">
          {origenElegido === null && propuesto ? "Pusimos el mismo lote donde está la bolsa. " : ""}Si el grano es de varios, dejalo sin anotar.
        </span>
        {errorDe("origen")}
      </div>

      {productos.data && vacias.length === 0 && (
        <p className="suave">No hay silobolsas vacías cargadas. No se descuenta stock ni se suma gasto.</p>
      )}
      {vacias.length > 0 && (
        <div className="campo">
          <label htmlFor="silo-vacia">Silobolsa vacía que se usó</label>
          <select {...atar("vacia", true)} value={vacia} onChange={(e) => setVacia(e.target.value)}>
            {vacias.length > 1 && <option value="">Elegí…</option>}
            {vacias.map((p) => <option key={p.producto_id} value={p.producto_id!}>{p.nombre} · {formatearSinCeros(p.stock)} en stock</option>)}
            <option value={NO_DESCONTAR}>No descontar del stock</option>
          </select>
          <span id="silo-vacia-ayuda" className="campo__ayuda">
            {producto ? efectoVacia(producto, !!yo.data && puedeVerCostos(yo.data)) : vacia === NO_DESCONTAR ? "No se descuenta del stock ni se suma otro gasto."
              : "Si la bolsa es ajena o ya cargaste el uso, elegí «No descontar del stock»."}
          </span>
          {errorDe("vacia")}
        </div>
      )}

      <button type="submit" className="boton boton--principal" disabled={cargar.isPending}>
        {cargar.isPending ? "Guardando…" : "Guardar silobolsa"}
      </button>
    </form>
  );
}
