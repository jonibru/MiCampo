import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorApi } from "../api/cliente";
import { useCombustible } from "../api/combustible";
import { falloSinDatos } from "../api/consultas";
import { useLaboresDelAnio } from "../api/labores";
import { useCambiarPrecio, useProductos } from "../api/productos";
import type { CategoriaProducto, Labor, ProductoConStock } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, useUnaVez } from "../ui/comunes";
import { FiltroActivo, useFiltro } from "../ui/filtro";
import { Icono } from "../ui/iconos";
import { useOrigen, useVolver } from "../ui/volver";
import { cobertura } from "../util/cobertura";
import { masRecientes, ultimaDosis } from "../util/dosis";
import { hoy } from "../util/fechas";
import { esAmbiguo, formatearImporte, formatearSinCeros, multiplicarTextos, normalizarNumero, sumarTextos } from "../util/numeros";
import { litros, sinSigno } from "./gasoil/comunes";
import { ETIQUETA_UNIDAD, nombreConModelo, unidadDe } from "./labores/Insumos";

// Stock de insumos (RF-03, RF-48, RN-30, RN-32; pedido del 26/12/2026): todo lo que hay en una sola pantalla, por tipo.
// Cada tipo se abre al tocarlo y dice cuánto vale; cada producto, cuánto queda, para cuántas ha da con la última dosis y su
// precio de referencia, que se cambia tocándolo. Lo que está en negativo vale cero y queda marcado. El precio lo ven todos
// (HU-08; decisión del 14/12/2026) y lo cambian el dueño y el encargado con costos, los únicos que ven los totales (RB-18).

const GRUPO: Record<CategoriaProducto, string> = {
  semilla: "Semillas", herbicida: "Herbicidas", insecticida: "Insecticidas", fungicida: "Fungicidas", coadyuvante: "Coadyuvantes",
  fertilizante: "Fertilizantes", silobolsa: "Silobolsas", repuesto: "Repuestos", otro: "Otros",
};

const POR_UNIDAD: Record<string, string> = { l: "litro", kg: "kilo", bolsa: "bolsa", unidad: "unidad", m: "metro" };

interface Grupo { categoria: CategoriaProducto; titulo: string; productos: ProductoConStock[] }

function agrupar(productos: ProductoConStock[]): Grupo[] {
  return (Object.entries(GRUPO) as [CategoriaProducto, string][])
    .map(([categoria, titulo]) => ({ categoria, titulo, productos: productos.filter((p) => p.categoria === categoria) }))
    .filter((g) => g.productos.length > 0);
}

/** Las alertas de Inicio cuentan con estas mismas reglas, y llevan acá filtrado por ellas. */
export const conStockNegativo = (p: ProductoConStock) => Number(p.stock) < 0;
export const sinPrecio = (p: ProductoConStock) => p.precio_pendiente || !p.precio_usd;

/** Lo que vale lo que hay, a precio de referencia. Lo que está en negativo o no tiene precio no suma. */
function valorDe(productos: ProductoConStock[]): string {
  const total = sumarTextos(productos.filter((p) => !conStockNegativo(p) && p.precio_usd).map((p) => multiplicarTextos([p.stock, p.precio_usd!], 2) ?? "0"));
  return formatearImporte(multiplicarTextos([total], 0) ?? "0", "USD").replace(/,00$/, "");
}

const sinTildes = (t: string) => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();

const FILTROS = {
  negativos: { regla: conStockNegativo, aviso: "Solo los productos con stock negativo", vacio: "No hay productos con stock negativo." },
  "sin-precio": { regla: sinPrecio, aviso: "Solo los productos sin precio", vacio: "No hay productos sin precio." },
} as const;

export function Stock() {
  const yo = useYo();
  const costos = yo.data ? puedeVerCostos(yo.data) : false;
  const consulta = useProductos();
  // Sin las labores o el gasoil la pantalla sirve igual: falta para cuántas ha da, o el renglón del gasoil.
  const recientes = masRecientes(useLaboresDelAnio(hoy()).data?.labores ?? []);
  const [editando, setEditando] = useState<ProductoConStock | null>(null);
  const [listo, setListo] = useState<string | null>(null);
  const [buscado, setBuscado] = useState("");
  const [abiertos, setAbiertos] = useState<CategoriaProducto[]>([]);
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const [filtro, quitarFiltro] = useFiltro(Object.keys(FILTROS) as (keyof typeof FILTROS)[]);
  const todos = consulta.data?.productos ?? [];
  const texto = sinTildes(buscado);
  const elegidos = todos.filter((p) => (!filtro || FILTROS[filtro].regla(p)) && sinTildes(nombreConModelo(p)).includes(texto));
  const grupos = agrupar(elegidos);
  // Si se buscó algo o se vino por una alerta, lo encontrado está a la vista: no hay que abrir nada.
  const todoAbierto = !!filtro || !!texto || grupos.length === 1;

  return (
    <>
      <Encabezado titulo="Stock de insumos" detalle={costos && !todos.every(sinPrecio) ? `${valorDe(todos)} a precio de referencia` : "Cuánto queda de cada producto"} volver={volver} />
      {filtro && <FiltroActivo texto={FILTROS[filtro].aviso} alQuitar={quitarFiltro} />}

      {consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : todos.length === 0 ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay productos.</p>
          <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>Se agregan solos al cargar una labor con insumos o una compra.</p>
        </section>
      ) : (
        <>
          {listo && <Aviso tipo="ok">{listo}</Aviso>}
          <div className="campo">
            <label htmlFor="stock-buscar">Buscar un producto</label>
            <input id="stock-buscar" type="search" autoComplete="off" placeholder="Glifosato, soja…" value={buscado} onChange={(e) => setBuscado(e.target.value)} />
          </div>
          {grupos.length === 0 && (
            <section className="hoja" role="status"><p className="vacio" style={{ paddingBottom: 0 }}>{texto ? "No hay ningún producto con ese nombre." : FILTROS[filtro!].vacio}</p></section>
          )}
          {grupos.map((g) => (
            <GrupoDeStock key={g.categoria} grupo={g} costos={costos} recientes={recientes} fijo={todoAbierto} abierto={todoAbierto || abiertos.includes(g.categoria)}
              alTocar={() => setAbiertos(abiertos.includes(g.categoria) ? abiertos.filter((c) => c !== g.categoria) : [...abiertos, g.categoria])}
              alCambiar={(p) => { setListo(null); setEditando(p); }} />
          ))}
          {!filtro && !texto && <GasoilAFavor />}
          <p className="nota-fondo">Las hectáreas salen de la última dosis que usaste.{costos && " Tocando un producto se cambia su precio de referencia: vale para lo que se cargue sin precio y no toca los costos ya cargados."}</p>
        </>
      )}

      {editando && (
        <DialogoPrecio producto={editando} alCerrar={() => setEditando(null)}
          alGuardar={(aviso) => { setEditando(null); setListo(aviso); }} />
      )}
    </>
  );
}

function GrupoDeStock({ grupo: g, costos, recientes, abierto, fijo, alTocar, alCambiar }: {
  grupo: Grupo; costos: boolean; recientes: Labor[]; abierto: boolean;
  /** Está todo a la vista: no hay nada para abrir ni cerrar. */
  fijo: boolean;
  alTocar: () => void; alCambiar: (p: ProductoConStock) => void;
}) {
  const id = useId();
  const negativos = g.productos.filter(conStockNegativo).length;
  const faltaPrecio = g.productos.filter(sinPrecio).length;
  const cabeza = (
    <>
      <span className="stock__textos">
        <strong>{g.titulo}</strong>
        <span className="stock__detalle">
          {g.productos.length} {g.productos.length === 1 ? "producto" : "productos"}
          {negativos > 0 && <span className="stock__alerta"> · {negativos} en negativo</span>}
          {faltaPrecio > 0 && ` · ${faltaPrecio} sin precio`}
        </span>
      </span>
      {/* Sin ningún precio no se sabe cuánto vale: no es US$ 0. */}
      {costos && faltaPrecio < g.productos.length && <span className="stock__dato numero">{valorDe(g.productos)}</span>}
    </>
  );
  return (
    <section className="hoja stock" aria-label={g.titulo}>
      <h2 className="stock__titulo">
        {fijo ? <span className="stock__cabeza">{cabeza}</span> : (
          <button type="button" className="stock__cabeza" aria-expanded={abierto} aria-controls={id} onClick={alTocar}>
            {cabeza}<span className="plegable__flecha"><Icono nombre="seguir" tamano={20} /></span>
          </button>
        )}
      </h2>
      {abierto && (
        <ul id={id} className="filas stock__productos" aria-label={g.titulo}>
          {g.productos.map((p) => (
            <li key={p.producto_id ?? p.nombre}><Producto producto={p} dosis={ultimaDosis(recientes, p)} alCambiar={costos && p.producto_id ? () => alCambiar(p) : undefined} /></li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Producto({ producto: p, dosis, alCambiar }: { producto: ProductoConStock; dosis: string | null; alCambiar?: () => void }) {
  const unidad = ETIQUETA_UNIDAD[p.unidad] ?? p.unidad;
  const bajoCero = conStockNegativo(p);
  // Lo que nunca se usó no tiene con qué calcularse: no se inventa.
  const alcanza = !bajoCero && dosis ? cobertura({ tenes: p.stock, unidad: p.unidad, dosis, por: p.unidad }, "1")?.alcanza : null;
  const renglon = (
    <>
      <span className="stock__textos">
        <strong>{nombreConModelo(p)}</strong>
        {p.precio_usd && <span className="stock__detalle">US$ {formatearSinCeros(p.precio_usd)} por {POR_UNIDAD[p.unidad] ?? p.unidad}</span>}
        {sinPrecio(p) && <span className="etiqueta etiqueta--atencion">Sin precio</span>}
      </span>
      <span className="stock__cuanto">
        <span className={`stock__dato numero${bajoCero ? " stock__alerta" : ""}`}>{formatearSinCeros(p.stock)}&nbsp;{unidadDe(p.stock, p.unidad)}</span>
        {bajoCero && <span className="stock__detalle stock__alerta">En negativo: falta cargar una compra</span>}
        {alcanza && <span className="stock__detalle">para {formatearSinCeros(alcanza)}&nbsp;ha, a&nbsp;{formatearSinCeros(dosis!)}&nbsp;{unidad}/ha</span>}
      </span>
    </>
  );
  return alCambiar
    ? <button type="button" className="stock__producto" onClick={alCambiar}>{renglon}<span className="solo-lector">. {p.precio_usd ? "Cambiar precio" : "Poner precio"}</span></button>
    : <div className="stock__producto">{renglon}</div>;
}

/** El gasoil comprado que falta que traigan: va en litros, sin ha ni US$ (RF-45). */
function GasoilAFavor() {
  const origen = useOrigen();
  const saldo = useCombustible().data?.saldo;
  if (!saldo) return null;
  const deMas = Number(saldo.a_favor) < 0;
  return (
    <section className="hoja stock" aria-label="Gasoil">
      <Link className="stock__cabeza" to="/gasoil" state={origen()}>
        <span className="stock__textos">
          <strong>{deMas ? "Gasoil de más" : "Gasoil a favor"}</strong>
          <span className="stock__detalle">{deMas ? "Trajeron más de lo comprado" : "Lo que falta que traigan"}</span>
        </span>
        <span className="stock__dato numero">{litros(sinSigno(saldo.a_favor))}</span>
        <span className="flecha"><Icono nombre="seguir" /></span>
      </Link>
    </section>
  );
}

function DialogoPrecio({ producto: p, alCerrar, alGuardar }: { producto: ProductoConStock; alCerrar: () => void; alGuardar: (aviso: string) => void }) {
  const cambiar = useCambiarPrecio();
  const unaVez = useUnaVez();
  const anterior = p.precio_usd ? formatearSinCeros(p.precio_usd) : null;
  const [texto, setTexto] = useState(p.precio_usd ? formatearSinCeros(p.precio_usd).replace(/\./g, "") : "");
  const [error, setError] = useState<string | null>(null);
  const [general, setGeneral] = useState<string | null>(null);
  const por = POR_UNIDAD[p.unidad] ?? p.unidad;

  function guardar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setError(null);
      setGeneral(null);
      if (!texto.trim()) return setError("Escribí el precio, por ejemplo 4,5.");
      if (esAmbiguo(texto)) return setError(`¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.`);
      const n = normalizarNumero(texto);
      if (n === null) return setError("Escribí el precio, por ejemplo 4,5.");
      try {
        await cambiar.mutateAsync({ id: p.producto_id!, precio_usd: n });
        const nuevo = formatearSinCeros(n);
        alGuardar(anterior
          ? `Listo: el precio de referencia de ${p.nombre} pasa de US$ ${anterior} a US$ ${nuevo} por ${por}.`
          : `Listo: el precio de referencia de ${p.nombre} es US$ ${nuevo} por ${por}.`);
      } catch (err) {
        if (err instanceof ErrorApi && err.campo === "precio_usd") setError(err.message);
        else setGeneral(err instanceof Error ? err.message : "No se pudo guardar el precio.");
      }
    });
  }

  return (
    <Dialogo titulo={`Precio de ${p.nombre}`} alCerrar={alCerrar} bloqueado={cambiar.isPending}>
      <form onSubmit={guardar} noValidate>
        {general && <Aviso tipo="error">{general}</Aviso>}
        <div className="campo">
          <label htmlFor="precio-referencia">Precio de referencia, en US$ por {por}</label>
          <div className="con-unidad">
            <input id="precio-referencia" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0"
              value={texto} onChange={(e) => { setTexto(e.target.value); setError(null); }}
              aria-invalid={!!error} aria-describedby={error ? "precio-error" : "precio-ayuda"} />
            <span className="con-unidad__texto" aria-hidden="true">US$/{por}</span>
          </div>
          <span id="precio-ayuda" className="suave">
            {anterior ? `Hoy: US$ ${anterior}. ` : "Todavía no tiene precio. "}Rige desde hoy: lo cargado sin precio lo toma y los costos ya cargados no cambian.
          </span>
          {error && <span id="precio-error" className="campo__error">{error}</span>}
        </div>
        <div className="botones">
          <button type="button" className="boton" onClick={alCerrar} disabled={cambiar.isPending}>Cancelar</button>
          <button type="submit" className="boton boton--principal" disabled={cambiar.isPending}>
            {cambiar.isPending ? "Guardando…" : "Guardar"}
          </button>
        </div>
      </form>
    </Dialogo>
  );
}
