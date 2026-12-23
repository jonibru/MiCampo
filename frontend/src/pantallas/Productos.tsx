import { falloSinDatos } from "../api/consultas";
import { useState, type FormEvent } from "react";
import { ErrorApi } from "../api/cliente";
import { useCambiarPrecio, useProductos } from "../api/productos";
import type { CategoriaListada, ProductoConStock } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, useUnaVez } from "../ui/comunes";
import { FiltroActivo, useFiltro } from "../ui/filtro";
import { useVolver } from "../ui/volver";
import { esAmbiguo, formatearSinCeros, normalizarNumero } from "../util/numeros";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";

// Productos (RF-03, RN-30, RN-32; decisión del 13/12/2026): el stock de cada producto y su precio de referencia, que
// se cambia acá. El stock es la suma de movimientos y puede quedar negativo: se muestra y se marca para revisar. El
// precio de referencia lo ven todos (HU-08; decisión del 14/12/2026: el encargado ve los precios, no los costos totales)
// y lo cambian el dueño y el encargado con costos habilitados.

const GRUPO: Record<CategoriaListada, string> = {
  herbicida: "Herbicidas", insecticida: "Insecticidas", fungicida: "Fungicidas", coadyuvante: "Coadyuvantes",
  fertilizante: "Fertilizantes", semilla: "Semillas", repuesto: "Repuestos", otro: "Otros",
};

const POR_UNIDAD: Record<string, string> = { l: "litro", kg: "kilo", bolsa: "bolsa", unidad: "unidad" };

/** Agrupa por categoría respetando el orden en que vienen (el backend los ordena por categoría y nombre). */
function agrupar(productos: ProductoConStock[]): [CategoriaListada, ProductoConStock[]][] {
  const grupos = new Map<CategoriaListada, ProductoConStock[]>();
  for (const p of productos) grupos.set(p.categoria, [...(grupos.get(p.categoria) ?? []), p]);
  return [...grupos];
}

const negativo = (stock: string) => stock.trim().startsWith("-") && Number(stock) !== 0;

/** Las alertas de Inicio cuentan con estas mismas reglas, y llevan acá filtrado por ellas. */
export const conStockNegativo = (p: ProductoConStock) => negativo(p.stock);
export const sinPrecio = (p: ProductoConStock) => p.precio_pendiente;

const FILTROS = {
  negativos: { regla: conStockNegativo, aviso: "Solo los productos con stock negativo", vacio: "No hay productos con stock negativo." },
  "sin-precio": { regla: sinPrecio, aviso: "Solo los productos sin precio", vacio: "No hay productos sin precio." },
} as const;

export function Productos() {
  const yo = useYo();
  const costos = yo.data ? puedeVerCostos(yo.data) : false;
  const consulta = useProductos();
  const [editando, setEditando] = useState<ProductoConStock | null>(null);
  const [listo, setListo] = useState<string | null>(null);
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const [filtro, quitarFiltro] = useFiltro(Object.keys(FILTROS) as (keyof typeof FILTROS)[]);
  const elegidos = (consulta.data?.productos ?? []).filter((p) => !filtro || FILTROS[filtro].regla(p));

  return (
    <>
      <Encabezado titulo="Productos" detalle="Stock y precio de referencia" volver={volver} />
      {filtro && <FiltroActivo texto={FILTROS[filtro].aviso} alQuitar={quitarFiltro} />}

      {consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : filtro && elegidos.length === 0 ? (
        <section className="hoja"><p className="vacio" style={{ paddingBottom: 0 }}>{FILTROS[filtro].vacio}</p></section>
      ) : consulta.data.productos.length === 0 ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay productos.</p>
          <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>Se agregan solos al cargar una labor con insumos o una compra.</p>
        </section>
      ) : (
        <>
          {listo && <Aviso tipo="ok">{listo}</Aviso>}
          <p className="nota-fondo">El precio de referencia se usa para costear lo que se carga sin precio. Cambiarlo no toca los costos ya cargados.</p>
          <div className="tablero">{agrupar(elegidos).map(([categoria, lista]) => (
            <section key={categoria} className="hoja" aria-labelledby={`grupo-${categoria}`}>
              <h2 id={`grupo-${categoria}`} className="hoja__titulo">{GRUPO[categoria] ?? categoria}</h2>
              <ul className="lista" aria-label={GRUPO[categoria] ?? categoria}>
                {lista.map((p) => (
                  <ItemProducto key={p.producto_id ?? p.nombre} producto={p} costos={costos}
                    alCambiar={() => { setListo(null); setEditando(p); }} />
                ))}
              </ul>
            </section>
          ))}</div>
        </>
      )}

      {editando && (
        <DialogoPrecio producto={editando} alCerrar={() => setEditando(null)}
          alGuardar={(texto) => { setEditando(null); setListo(texto); }} />
      )}
    </>
  );
}

function ItemProducto({ producto: p, costos, alCambiar }: { producto: ProductoConStock; costos: boolean; alCambiar: () => void }) {
  const unidad = ETIQUETA_UNIDAD[p.unidad] ?? p.unidad;
  const bajoCero = negativo(p.stock);
  const precio = p.precio_usd ? p.precio_usd : null;
  const pendiente = p.precio_pendiente || !p.precio_usd;
  return (
    <li className="lista__item producto">
      <div className="producto__textos">
        <div className="lista__principal">{p.nombre}</div>
        <div className={`producto__stock${bajoCero ? " producto__stock--negativo" : ""}`}>
          <span className="numero">{formatearSinCeros(p.stock)}</span> {unidad} en stock
        </div>
        {bajoCero && <span className="etiqueta etiqueta--alerta">Stock negativo: revisar</span>}
        {precio && (
          <div className="lista__secundario">
            <span className="numero">US$ {formatearSinCeros(precio)}</span> por {POR_UNIDAD[p.unidad] ?? p.unidad}
          </div>
        )}
        {pendiente && <span className="etiqueta etiqueta--atencion">Precio pendiente</span>}
      </div>
      {costos && p.producto_id && (
        <button type="button" className="boton boton--chico" onClick={alCambiar} aria-label={`Cambiar precio de ${p.nombre}`}>
          {precio ? "Cambiar precio" : "Poner precio"}
        </button>
      )}
    </li>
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
