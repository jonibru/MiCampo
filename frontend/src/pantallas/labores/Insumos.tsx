import { useEffect, useId, useMemo, useState, type FocusEvent, type FormEvent, type KeyboardEvent } from "react";
import { useConfiguracion } from "../../api/campos";
import { ErrorApi } from "../../api/cliente";
import { useLabores } from "../../api/labores";
import { useBuscarProductos, useCrearProducto, useProductos, useProductosParaElegir } from "../../api/productos";
import type { CategoriaProducto, ItemDatosCompra, ResultadoProducto, TipoRepuesto, UnidadProducto } from "../../api/tipos";
import { puedeVerCostos, useYo } from "../../sesion";
import { Aviso, useUnaVez } from "../../ui/comunes";
import { Icono } from "../../ui/iconos";
import { hoy, sumarDias } from "../../util/fechas";
import { esAmbiguo, formatearSinCeros, normalizarNumero } from "../../util/numeros";

// Búsqueda de productos del catálogo y alta de uno nuevo (RF-03, HU-13, RN-30, RN-36).

export const ETIQUETA_UNIDAD: Record<string, string> = { l: "l", kg: "kg", bolsa: "bolsas", unidad: "unidades", m: "m", semilla: "semillas" };

/** Lo que se cuenta por unidad o por metro se compra y se usa, pero no es insumo de una labor (RN-36). */
export const soloStock = (unidad: string) => unidad === "unidad" || unidad === "m";

/** La unidad que acompaña a una cantidad: "1 unidad", "20 unidades". */
export const unidadDe = (cantidad: string, unidad: string) => (unidad === "unidad" && Number(cantidad) === 1 ? "unidad" : ETIQUETA_UNIDAD[unidad] ?? unidad);

/** El nombre con lo que distingue a un repuesto de otro de nombre parecido (RF-19). */
export function nombreConModelo(p: { nombre: string; modelo?: string | null; rodado?: string | null }): string {
  const detalle = [p.modelo, p.rodado].filter(Boolean).join(", ");
  return detalle ? `${p.nombre} (${detalle})` : p.nombre;
}

/** Enter dentro del buscador o del alta de un producto no envía el formulario de la labor que los contiene. */
function sinEnviar(e: KeyboardEvent<HTMLElement>) {
  if (e.key === "Enter" && e.target instanceof HTMLInputElement) e.preventDefault();
}

function useRetrasado(valor: string, ms = 250): string {
  const [v, setV] = useState(valor);
  useEffect(() => {
    const t = setTimeout(() => setV(valor), ms);
    return () => clearTimeout(t);
  }, [valor, ms]);
  return v;
}

/**
 * Los productos que el establecimiento ya usó en alguna labor del último año, el de uso más reciente primero: para
 * elegir con un toque sin tener que escribir el nombre.
 */
function useProductosUsados(): ResultadoProducto[] {
  const hastaHoy = hoy();
  const labores = useLabores(sumarDias(hastaHoy, -365), hastaHoy);
  const productos = useProductos();
  return useMemo(() => {
    const porId = new Map((productos.data?.productos ?? []).map((p) => [p.producto_id, p]));
    const vistos = new Set<string>();
    const usados: ResultadoProducto[] = [];
    // Las labores vienen de la más nueva a la más vieja.
    for (const l of labores.data?.labores ?? []) {
      for (const i of l.insumos) {
        const p = porId.get(i.producto.id);
        if (!p || vistos.has(i.producto.id) || soloStock(p.unidad)) continue;
        vistos.add(i.producto.id);
        usados.push(p);
      }
    }
    return usados;
  }, [labores.data, productos.data]);
}

interface PropsBuscador {
  /** Esconde las semillas que no van en esta labor (RN-36): solo en una siembra y del cultivo elegido. */
  admite: (p: ResultadoProducto) => boolean;
  alElegir: (p: ResultadoProducto) => void;
  /**
   * En una compra, un producto que no está se arma acá y se manda como `nuevo` dentro de la compra (RB-28): se crea en la
   * misma transacción, sin precio. Sin esto (en una labor), se crea enseguida con `POST /api/productos`.
   */
  alArmarNuevo?: (datos: NonNullable<ItemDatosCompra["nuevo"]>) => void;
  /** Avisa cuando se abre y se cierra el alta de un producto, que trae sus propios botones. */
  alCrearNuevo?: (abierta: boolean) => void;
  /** Por qué no se puede elegir uno que `admite` esconde. Sin esto se dice que no hay ninguno con ese nombre. */
  porQueNo?: (p: ResultadoProducto) => string;
}

export function BuscadorProducto({ admite, alElegir, alArmarNuevo, alCrearNuevo, porQueNo }: PropsBuscador) {
  const [texto, setTexto] = useState("");
  const buscado = useRetrasado(texto);
  // En una compra se busca todo, también silobolsas, repuestos y lo demás que se cuenta por unidad.
  const compra = !!alArmarNuevo;
  const consulta = useBuscarProductos(buscado, compra);
  const [nuevo, setNuevo] = useState(false);
  const verNuevo = (abierta: boolean) => { setNuevo(abierta); alCrearNuevo?.(abierta); };
  const encontrados = consulta.data?.resultados ?? [];
  const resultados = encontrados.filter(admite);
  // Al tocar el campo, antes de escribir, se despliegan los que ya se usaron alguna vez.
  const [abierto, setAbierto] = useState(false);
  const usados = useProductosUsados().filter(admite);
  // Los usados en labores ayudan a cargar una labor; en una compra se busca por nombre.
  const muestraUsados = !compra && abierto && texto.trim().length < 2 && usados.length > 0;
  const esperando = texto.trim() !== buscado.trim() || consulta.isFetching;
  // Sin señal no se sabe si está: no se dice que no existe ni se ofrece darlo de alta.
  const fallo = !esperando && consulta.isError && !consulta.data;

  if (nuevo) return <ProductoNuevo nombreInicial={texto.trim()} alCrear={alElegir} alArmar={alArmarNuevo} alCancelar={() => verNuevo(false)} />;

  return (
    <div className="buscador" onKeyDown={sinEnviar}>
      <div className="campo">
        <label htmlFor="buscar-producto">Buscar producto</label>
        <input id="buscar-producto" value={texto} onChange={(e) => setTexto(e.target.value)} autoComplete="off" placeholder="Por ejemplo: glifosato"
          role="combobox" aria-expanded={muestraUsados} aria-controls="productos-usados" aria-autocomplete="list"
          onFocus={() => setAbierto(true)} onClick={() => setAbierto(true)}
          onBlur={(e: FocusEvent<HTMLInputElement>) => { if (!e.relatedTarget) setAbierto(false); }} />
      </div>
      {muestraUsados && (
        // Sin quitarle el foco al campo al tocar: si no, la lista se cerraría antes de registrar el toque.
        <div id="productos-usados" onMouseDown={(e) => e.preventDefault()}>
          <p className="suave" style={{ margin: "0 0 0.25rem" }}>Los que ya usaste</p>
          <ul className="lista" aria-label="Productos que ya usaste">
            {usados.map((p) => (
              <li key={p.producto_id} className="lista__item">
                <button type="button" className="boton boton--chico boton--texto" style={{ width: "100%", justifyContent: "space-between" }} onClick={() => { setAbierto(false); alElegir(p); }}>
                  <span>
                    {p.nombre}
                    <span className="lista__secundario" style={{ display: "block" }}>
                      {ETIQUETA_UNIDAD[p.unidad]}{p.precio_usd != null && ` · US$ ${formatearSinCeros(p.precio_usd)}`}{p.precio_pendiente && " · precio pendiente"}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {texto.trim().length >= 2 && (
        <>
          {resultados.length > 0 && (
            <ul className="lista" aria-label="Productos encontrados">
              {resultados.map((p) => (
                <li key={p.producto_id ?? p.catalogo_id} className="lista__item">
                  <button type="button" className="boton boton--chico boton--texto" style={{ width: "100%", justifyContent: "space-between" }} onClick={() => alElegir(p)}>
                    <span>
                      {nombreConModelo(p)}
                      <span className="lista__secundario" style={{ display: "block" }}>
                        {p.origen === "catalogo" ? "Del catálogo" : "En tu establecimiento"} · {ETIQUETA_UNIDAD[p.unidad]}
                        {/* El precio de referencia lo ve también el encargado (HU-08; decisión del 14/12/2026). */}
                        {p.precio_usd != null && ` · US$ ${formatearSinCeros(p.precio_usd)}`}
                        {p.precio_pendiente && " · precio pendiente"}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {fallo && (
            <Aviso tipo="error">
              No se pudo buscar. Fijate si tenés señal.
              <button type="button" className="boton boton--chico" onClick={() => void consulta.refetch()}>Reintentar</button>
            </Aviso>
          )}
          {!esperando && !fallo && resultados.length === 0 && (
            <p className="suave">{porQueNo && encontrados.length > 0 ? porQueNo(encontrados[0]) : "No hay ningún producto con ese nombre."}</p>
          )}
          {!esperando && !fallo && (
            <button type="button" className="boton boton--chico boton--texto" onClick={() => verNuevo(true)}>
              No está: agregar «{texto.trim()}»
            </button>
          )}
        </>
      )}
      {texto.trim().length < 2 && <ElegirDeLaLista admite={admite} alElegir={alElegir} compra={compra} />}
    </div>
  );
}

const TITULO_CATEGORIA: Partial<Record<CategoriaProducto, string>> = {
  semilla: "Semillas", herbicida: "Herbicidas", insecticida: "Insecticidas", fungicida: "Fungicidas",
  coadyuvante: "Coadyuvantes", fertilizante: "Fertilizantes", silobolsa: "Silobolsas", repuesto: "Repuestos", otro: "Otros",
};

/**
 * Para elegir sin escribir (pedido del 20/12/2026): una lista cerrada que se abre al tocarla, con una categoría por
 * renglón que también se abre al tocarla. Así nunca queda una lista larga a la vista. Las categorías vacías no van.
 */
function ElegirDeLaLista({ admite, alElegir, compra }: Pick<PropsBuscador, "admite" | "alElegir"> & { compra: boolean }) {
  const id = useId();
  const [abierta, setAbierta] = useState(false);
  const [categoria, setCategoria] = useState<CategoriaProducto | null>(null);
  const consulta = useProductosParaElegir(abierta, compra);
  const productos = (consulta.data?.productos ?? []).filter(admite);
  const grupos = (Object.keys(TITULO_CATEGORIA) as CategoriaProducto[])
    .map((c) => ({ c, titulo: TITULO_CATEGORIA[c]!, productos: productos.filter((p) => p.categoria === c) }))
    .filter((g) => g.productos.length > 0);
  return (
    <div className="elegir">
      <button type="button" className="elegir__boton" aria-expanded={abierta} aria-controls={id} onClick={() => setAbierta(!abierta)}>
        Elegir de la lista<span className="plegable__flecha"><Icono nombre="seguir" tamano={20} /></span>
      </button>
      {abierta && (
        <div id={id} className="elegir__categorias">
          {consulta.isPending && <p className="suave">Cargando productos…</p>}
          {consulta.isError && !consulta.data && <p className="campo__error" role="alert">No se pudo cargar la lista. Buscá el producto por su nombre.</p>}
          {grupos.map((g) => (
            <div key={g.c}>
              <button type="button" className="elegir__boton" aria-expanded={categoria === g.c} aria-controls={`${id}-${g.c}`} onClick={() => setCategoria(categoria === g.c ? null : g.c)}>
                {g.titulo}<span className="plegable__flecha"><Icono nombre="seguir" tamano={20} /></span>
              </button>
              {categoria === g.c && (
                <ul id={`${id}-${g.c}`} className="lista" aria-label={g.titulo}>
                  {g.productos.map((p) => (
                    <li key={p.producto_id ?? p.catalogo_id} className="lista__item">
                      <button type="button" className="boton boton--chico boton--texto" style={{ width: "100%", justifyContent: "space-between" }} onClick={() => alElegir(p)}>
                        <span>
                          {nombreConModelo(p)}
                          <span className="lista__secundario" style={{ display: "block" }}>
                            {ETIQUETA_UNIDAD[p.unidad]}{p.precio_usd != null && ` · US$ ${formatearSinCeros(p.precio_usd)}`}{p.precio_pendiente && " · precio pendiente"}
                          </span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

type Opcion<T> = { valor: T; texto: string };

const CATEGORIAS: Opcion<CategoriaProducto>[] = [
  { valor: "herbicida", texto: "Herbicida" }, { valor: "insecticida", texto: "Insecticida" }, { valor: "fungicida", texto: "Fungicida" },
  { valor: "coadyuvante", texto: "Coadyuvante" }, { valor: "fertilizante", texto: "Fertilizante" }, { valor: "semilla", texto: "Semilla" },
];
const OTRO: Opcion<CategoriaProducto> = { valor: "otro", texto: "Otro" };
/** En una compra se agrega además lo que se cuenta por unidad, que no es insumo de una labor (RN-36). */
const CATEGORIAS_COMPRA: Opcion<CategoriaProducto>[] = [
  ...CATEGORIAS, { valor: "silobolsa", texto: "Silobolsas" }, { valor: "repuesto", texto: "Repuestos" }, { valor: "otro", texto: "Otros" },
];
const UNIDADES: Opcion<UnidadProducto>[] = [
  { valor: "l", texto: "Litros" }, { valor: "kg", texto: "Kilos" }, { valor: "bolsa", texto: "Bolsas" }, { valor: "unidad", texto: "Unidades" }, { valor: "m", texto: "Metros" },
];
const TIPOS_REPUESTO: Opcion<TipoRepuesto>[] = [
  { valor: "cubierta", texto: "Cubierta" }, { valor: "filtro", texto: "Filtro" }, { valor: "correa", texto: "Correa" }, { valor: "otro", texto: "Otro" },
];

/** Las unidades en que puede ir un producto de esa categoría; "otro" admite la que corresponda. */
function unidadesDe(categoria: CategoriaProducto | "", compra: boolean): UnidadProducto[] {
  if (categoria === "semilla") return ["bolsa"];
  if (categoria === "silobolsa" || categoria === "repuesto") return ["unidad"];
  if (categoria === "") return compra ? ["l", "kg", "bolsa", "unidad", "m"] : ["l", "kg", "bolsa"];
  return categoria === "otro" && compra ? ["l", "kg", "unidad", "m"] : ["l", "kg"];
}

/** Alta de un producto que no está en el catálogo: a la vista solo nombre, categoría y unidad (RF-03). */
function ProductoNuevo({ nombreInicial, alCrear, alArmar, alCancelar }: {
  nombreInicial: string; alCrear: (p: ResultadoProducto) => void; alCancelar: () => void;
  /** Si viene, no se crea: se devuelven los datos para mandarlos dentro de la compra. */
  alArmar?: (datos: NonNullable<ItemDatosCompra["nuevo"]>) => void;
}) {
  const yo = useYo();
  // En una compra el producto nuevo va sin precio: el precio es el de la compra o queda pendiente (RB-28, RN-30).
  const verCostos = yo.data && !alArmar ? puedeVerCostos(yo.data) : false;
  const config = useConfiguracion();
  const crear = useCrearProducto();
  const unaVez = useUnaVez();
  const [nombre, setNombre] = useState(nombreInicial);
  const [categoria, setCategoria] = useState<CategoriaProducto | "">("");
  const [unidad, setUnidad] = useState<UnidadProducto | "">("");
  const [cultivo, setCultivo] = useState("");
  const [kg, setKg] = useState("");
  const [precio, setPrecio] = useState("");
  const [tipo, setTipo] = useState<TipoRepuesto | "">("");
  const [modelo, setModelo] = useState("");
  const [rodado, setRodado] = useState("");
  const [errores, setErrores] = useState<Record<string, string>>({});
  const esSemilla = categoria === "semilla";
  const esRepuesto = categoria === "repuesto";
  const esCubierta = esRepuesto && tipo === "cubierta";
  const compra = !!alArmar;
  const unidades = unidadesDe(categoria, compra);

  function elegirCategoria(c: CategoriaProducto | "") {
    setCategoria(c);
    const posibles = unidadesDe(c, compra);
    // Si la categoría tiene una sola unidad (semilla en bolsas, RN-13), queda puesta.
    setUnidad(posibles.length === 1 ? posibles[0] : unidad && posibles.includes(unidad) ? unidad : "");
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      const nuevos: Record<string, string> = {};
      if (!nombre.trim()) nuevos.nombre = "Escribí el nombre del producto.";
      if (!categoria) nuevos.categoria = "Elegí la categoría.";
      if (!unidad) nuevos.unidad = "Elegí la unidad.";
      if (esSemilla && !cultivo) nuevos.cultivo_id = "Elegí el cultivo de la semilla.";
      if (esRepuesto && !tipo) nuevos.tipo_repuesto = "Elegí el tipo de repuesto.";
      if (esRepuesto && !modelo.trim()) nuevos.modelo = "Escribí el modelo o para qué máquina es.";
      if (esCubierta && !rodado.trim()) nuevos.rodado = "Escribí el rodado.";
      let kgN: string | null = null;
      if (esSemilla) {
        kgN = esAmbiguo(kg) ? null : normalizarNumero(kg);
        if (kgN === null) nuevos.kg_por_bolsa = "Escribí el peso de la bolsa en kg, por ejemplo 40.";
      }
      let precioN: string | null = null;
      if (precio.trim()) {
        precioN = esAmbiguo(precio) ? null : normalizarNumero(precio);
        if (precioN === null) nuevos.precio_usd = "Escribí el precio en US$, por ejemplo 4,5, o dejalo vacío.";
      }
      setErrores(nuevos);
      if (Object.keys(nuevos).length) return;
      const repuesto = esRepuesto ? { tipo_repuesto: tipo as TipoRepuesto, modelo: modelo.trim(), rodado: esCubierta ? rodado.trim() : null } : {};
      if (alArmar) {
        alArmar({ nombre: nombre.trim(), categoria: categoria as CategoriaProducto, unidad: unidad as UnidadProducto, ...(esSemilla ? { cultivo_id: cultivo, kg_por_bolsa: kgN } : {}), ...repuesto });
        return;
      }
      try {
        const p = await crear.mutateAsync({
          nombre: nombre.trim(), categoria: categoria as CategoriaProducto, unidad: unidad as UnidadProducto,
          precio_usd: precioN, cultivo_id: esSemilla ? cultivo : null, kg_por_bolsa: esSemilla ? kgN : null, ...repuesto,
        });
        alCrear(p);
      } catch (err) {
        if (err instanceof ErrorApi && err.campo) setErrores({ [err.campo]: err.message });
        else setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  const error = (k: string) => errores[k] && <span className="campo__error">{errores[k]}</span>;
  return (
    <div className="tarjeta" role="group" aria-label="Producto nuevo" onKeyDown={sinEnviar}>
      <h3 style={{ marginTop: 0 }}>Producto nuevo</h3>
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      <div className="campo">
        <label htmlFor="prod-nombre">Nombre del producto</label>
        <input id="prod-nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} autoComplete="off" />
        {error("nombre")}
      </div>
      <div className="campo">
        <label htmlFor="prod-categoria">Categoría</label>
        <select id="prod-categoria" value={categoria} onChange={(e) => elegirCategoria(e.target.value as CategoriaProducto | "")}>
          <option value="">Elegí…</option>
          {(compra ? CATEGORIAS_COMPRA : [...CATEGORIAS, OTRO]).map((c) => <option key={c.valor} value={c.valor}>{c.texto}</option>)}
        </select>
        {error("categoria")}
      </div>
      <div className="campo">
        <label htmlFor="prod-unidad">Unidad</label>
        <select id="prod-unidad" value={unidad} disabled={unidades.length === 1} onChange={(e) => setUnidad(e.target.value as UnidadProducto | "")}>
          <option value="">Elegí…</option>
          {UNIDADES.filter((u) => unidades.includes(u.valor)).map((u) => <option key={u.valor} value={u.valor}>{u.texto}</option>)}
        </select>
        {error("unidad")}
      </div>
      {esRepuesto && (
        <>
          <div className="campo">
            <label htmlFor="prod-tipo">Tipo de repuesto</label>
            <select id="prod-tipo" value={tipo} onChange={(e) => setTipo(e.target.value as TipoRepuesto | "")}>
              <option value="">Elegí…</option>
              {TIPOS_REPUESTO.map((t) => <option key={t.valor} value={t.valor}>{t.texto}</option>)}
            </select>
            {error("tipo_repuesto")}
          </div>
          <div className="campo">
            <label htmlFor="prod-modelo">Modelo o máquina</label>
            <input id="prod-modelo" value={modelo} onChange={(e) => setModelo(e.target.value)} autoComplete="off" placeholder="Por ejemplo: John Deere 5075" />
            {error("modelo")}
          </div>
          {esCubierta && (
            <div className="campo">
              <label htmlFor="prod-rodado">Rodado</label>
              <input id="prod-rodado" value={rodado} onChange={(e) => setRodado(e.target.value)} autoComplete="off" placeholder="Por ejemplo: 18.4-34" />
              {error("rodado")}
            </div>
          )}
        </>
      )}
      {esSemilla && (
        <>
          <div className="campo">
            <label htmlFor="prod-cultivo">Cultivo</label>
            <select id="prod-cultivo" value={cultivo} onChange={(e) => setCultivo(e.target.value)}>
              <option value="">Elegí…</option>
              {config.data?.cultivos.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
            </select>
            {error("cultivo_id")}
          </div>
          <div className="campo">
            <label htmlFor="prod-kg">Kg por bolsa</label>
            <input id="prod-kg" className="campo__numero" inputMode="decimal" autoComplete="off" value={kg} onChange={(e) => setKg(e.target.value)} />
            {error("kg_por_bolsa")}
          </div>
        </>
      )}
      {verCostos && (
        <div className="campo">
          <label htmlFor="prod-precio">Precio en US$ por {({ l: "litro", kg: "kilo", bolsa: "bolsa", unidad: "unidad", m: "metro" } as Record<string, string>)[unidad] ?? "unidad de medida"} (opcional)</label>
          <input id="prod-precio" className="campo__numero" inputMode="decimal" autoComplete="off" value={precio} onChange={(e) => setPrecio(e.target.value)} />
          <span className="suave">Si no lo sabés, queda pendiente para el dueño.</span>
          {error("precio_usd")}
        </div>
      )}
      <div className="botones">
        <button type="button" className="boton" onClick={alCancelar} disabled={crear.isPending}>Volver</button>
        <button type="button" className="boton boton--principal" onClick={enviar} disabled={crear.isPending}>{crear.isPending ? "Guardando…" : "Agregar producto"}</button>
      </div>
    </div>
  );
}
