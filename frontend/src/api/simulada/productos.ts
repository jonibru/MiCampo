// API simulada: productos y catálogo (docs/api-panel.md, "Productos y catálogo"). Mensajes del contrato.
import { http, HttpResponse } from "msw";
import type { CategoriaProducto, TipoRepuesto, ResultadoProducto, UnidadProducto } from "../tipos";
import { esObjeto, invalido, leerCuerpo, noExiste, quienDe, sinPermiso } from "./comun";
import { aBig, aTexto } from "./decimal";
import { CULTIVOS, nuevoId, normalizarEscala, type CatalogoSim, type EstadoSim, type ProductoSim, type UsuarioSim } from "./estado";

/** RB-18: el encargado sin costos habilitados no ve precios ni importes. */
export function veCostos(estado: EstadoSim, u: UsuarioSim): boolean {
  return u.rol === "dueno" || estado.establecimiento.visibilidad_encargado !== "sin_costos";
}

/** Stock de un producto del establecimiento: el inicial menos lo que usaron las labores vigentes (en milésimas). */
export function stockDe(estado: EstadoSim, p: ProductoSim): bigint {
  let stock = aBig(p.stock, 3)!;
  for (const l of estado.labores) {
    if (l.anulada_en) continue;
    for (const i of l.insumos) if (i.producto_id === p.id) stock -= aBig(i.cantidad_producto, 3)!;
  }
  // Las compras vigentes suman stock (RF-04).
  for (const c of estado.compras) {
    if (c.anulada_en) continue;
    for (const i of c.items) if (i.producto_id === p.id) stock += aBig(i.cantidad, 3)!;
  }
  // Y los usos vigentes lo restan (RF-19).
  for (const x of estado.usos) if (!x.anulada_en && x.producto_id === p.id) stock -= aBig(x.cantidad, 3)!;
  return stock;
}

const normal = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim().replace(/\s+/g, " ");
/** Como app.clave_nombre: sin mayúsculas ni tildes y sin distinguir singular de plural. */
export const claveNombre = (s: string) => normal(s).split(" ")
  .map((p) => (/\d/.test(p) || p.length < 3 ? p : p.replace(/s$/, "").replace(/e$/, "").replace(/c$/, "z"))).join(" ");
/** Lo que no es insumo de agroquímico o semilla: se suma al comprarlo de nuevo y se le carga el uso. */
export const SE_SUMAN: CategoriaProducto[] = ["silobolsa", "repuesto", "otro"];

const CATEGORIAS: CategoriaProducto[] = ["herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante", "semilla", "silobolsa", "repuesto", "otro"];
const UNIDADES: UnidadProducto[] = ["l", "kg", "bolsa", "unidad", "m"];
const TIPOS_REPUESTO: TipoRepuesto[] = ["cubierta", "filtro", "correa", "otro"];
const POR_UNIDAD: Partial<Record<CategoriaProducto, string>> = { repuesto: "Los repuestos", silobolsa: "Las silobolsas" };
const POR: Record<UnidadProducto, string> = { l: "litro", kg: "kilo", bolsa: "bolsa", unidad: "unidad", m: "metro" };

/**
 * Las reglas de un producto nuevo, las mismas en el alta y dentro de una compra, con los mensajes del backend
 * (operaciones/productos.py). Devuelve el producto sin precio, o el error y su campo. Con `sumarSiExiste` (al comprar),
 * un repuesto, una silobolsa u otro que ya está se devuelve ese, para sumarle la compra.
 */
export function productoNuevo(estado: EstadoSim, d: Record<string, unknown>, sumarSiExiste = false): ProductoSim | { mensaje: string; campo: string } {
  const error = (mensaje: string, campo: string) => ({ mensaje, campo });
  const escrito = (v: unknown) => (typeof v === "string" ? v.trim() : "");
  const nombre = escrito(d.nombre);
  if (!nombre) return error("Falta el nombre.", "nombre");
  if (!d.categoria) return error("Falta la categoría.", "categoria");
  if (!d.unidad) return error("Falta la unidad.", "unidad");
  if (!CATEGORIAS.includes(d.categoria as CategoriaProducto)) return error("Esa categoría no existe.", "categoria");
  if (!UNIDADES.includes(d.unidad as UnidadProducto)) return error("La unidad tiene que ser litros, kilos, bolsas, unidades o metros.", "unidad");
  const categoria = d.categoria as CategoriaProducto;
  const unidad = d.unidad as UnidadProducto;
  let cultivo_id: string | null = null;
  let kg: string | null = null;
  if (categoria === "semilla") {
    if (unidad !== "bolsa") return error("La semilla va en bolsas.", "unidad");
    if (typeof d.cultivo_id !== "string" || !CULTIVOS.some((c) => c.id === d.cultivo_id)) return error("Falta el cultivo de la semilla.", "cultivo_id");
    cultivo_id = d.cultivo_id;
    const n = typeof d.kg_por_bolsa === "string" ? normalizarEscala(d.kg_por_bolsa, 2) : null;
    if (n === null || n.startsWith("-") || Number(n) === 0) return error("Falta el peso por bolsa.", "kg_por_bolsa");
    kg = n;
  } else if (unidad === "bolsa") return error("Solo las semillas se cuentan en bolsas.", "unidad");
  if (POR_UNIDAD[categoria] && unidad !== "unidad") return error(`${POR_UNIDAD[categoria]} se cuentan por unidad.`, "unidad");
  if (unidad === "unidad" && !POR_UNIDAD[categoria] && categoria !== "otro") return error("Por unidad se cuentan solo los repuestos, las silobolsas y los otros.", "unidad");
  if (unidad === "m" && categoria !== "otro") return error("En metros se cuentan solo los otros.", "unidad");
  let tipo_repuesto: TipoRepuesto | null = null;
  let modelo: string | null = null;
  let rodado: string | null = null;
  if (categoria === "repuesto") {
    if (!TIPOS_REPUESTO.includes(d.tipo_repuesto as TipoRepuesto)) return error("Falta el tipo de repuesto.", "tipo_repuesto");
    tipo_repuesto = d.tipo_repuesto as TipoRepuesto;
    modelo = escrito(d.modelo);
    if (!modelo) return error("Falta el modelo.", "modelo");
    rodado = escrito(d.rodado) || null;
    if ((tipo_repuesto === "cubierta") !== (rodado !== null)) return error("El rodado va solo en las cubiertas, y en todas.", "rodado");
  }
  // Lo mismo escrito de otra forma (decisión del dueño del 26/12/2026). En un repuesto tienen que coincidir nombre,
  // modelo y rodado; en una silobolsa u otro, el nombre.
  if (SE_SUMAN.includes(categoria)) {
    const igual = estado.productos.find((p) => p.categoria === categoria && claveNombre(p.nombre) === claveNombre(nombre)
      && (categoria !== "repuesto" || (claveNombre(p.modelo ?? "") === claveNombre(modelo!) && normal(p.rodado ?? "") === normal(rodado ?? ""))));
    if (igual) {
      if (sumarSiExiste && igual.unidad === unidad) return igual;
      if (categoria === "repuesto") return error(`Ya está «${igual.nombre}» como repuesto para ese modelo.`, "modelo");
      return error(`Ya hay un producto con ese nombre${igual.unidad !== unidad ? `, que se cuenta por ${POR[igual.unidad]}` : ""}.`, "nombre");
    }
  }
  if (categoria !== "repuesto") {
    const igual = estado.productos.find((p) => p.categoria !== "repuesto" && normal(p.nombre) === normal(nombre));
    if (igual) return error(`Ya hay un producto con ese nombre${igual.unidad !== unidad ? `, que se cuenta por ${POR[igual.unidad]}` : ""}.`, "nombre");
  }
  return {
    id: nuevoId(), catalogo_id: null, nombre, categoria, unidad, cultivo_id, kg_por_bolsa: kg, semillas_por_bolsa: null,
    tipo_repuesto, modelo, rodado, precio: null, stock: "0.000",
  };
}

/** Lo que se puede elegir: en una compra todo; en una labor, nada de lo que se cuenta por unidad (RN-36). */
const seElige = (url: URL) => (p: { unidad: string; categoria: string }) => {
  const categoria = url.searchParams.get("categoria");
  if (categoria) return p.categoria === categoria;
  return url.searchParams.get("para") === "compra" || (p.unidad !== "unidad" && p.unidad !== "m");
};

export function aResultado(_estado: EstadoSim, _u: UsuarioSim, p: ProductoSim | CatalogoSim, propio: boolean): ResultadoProducto {
  const cultivo = CULTIVOS.find((c) => c.id === p.cultivo_id);
  const r: ResultadoProducto = {
    producto_id: propio ? p.id : null,
    catalogo_id: propio ? ((p as ProductoSim).catalogo_id ?? null) : p.id,
    origen: propio ? "propio" : "catalogo",
    nombre: p.nombre,
    categoria: p.categoria,
    unidad: p.unidad,
    cultivo: cultivo ? { id: cultivo.id, nombre: cultivo.nombre } : null,
    kg_por_bolsa: p.kg_por_bolsa,
    semillas_por_bolsa: p.semillas_por_bolsa,
  };
  // El precio de referencia va para todos (HU-08; decisión del 14/12/2026). Los costos totales siguen ocultos (RB-18).
  if (p.categoria === "repuesto") {
    r.modelo = (p as ProductoSim).modelo ?? null;
    r.rodado = (p as ProductoSim).rodado ?? null;
  }
  r.precio_usd = p.precio;
  r.precio_pendiente = p.precio === null;
  return r;
}

export function handlersProductos(obtener: () => EstadoSim) {
  return [
    // Lista con stock (RN-32: puede quedar negativo), por categoría y nombre, como el backend.
    http.get("*/api/productos", ({ request }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      const productos = [...estado.productos]
        .sort((a, b) => a.categoria.localeCompare(b.categoria) || a.nombre.localeCompare(b.nombre, "es"))
        .map((p) => ({ ...aResultado(estado, u, p, true), stock: aTexto(stockDe(estado, p), 3) }));
      return HttpResponse.json({ productos });
    }),

    // Cambio del precio de referencia (RN-30, decisión del 13/12/2026). Mensajes del backend (operaciones/comun.py).
    http.post("*/api/productos/:id/precio", async ({ request, params }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      const c = await leerCuerpo(request);
      if (!esObjeto(c)) return invalido("El pedido no es válido.");
      const v = c.precio_usd;
      if (v === undefined || v === null || (typeof v === "string" && !v.trim())) return invalido("Falta el precio.", "precio_usd");
      const n = typeof v === "string" || typeof v === "number" ? normalizarEscala(String(v), 4) : null;
      if (n === null) return invalido("El precio tiene que ser un número.", "precio_usd");
      if (n.startsWith("-")) return invalido("El precio no puede ser negativo.", "precio_usd");
      if (Number(n) > 9999999999) return invalido("El precio es demasiado grande.", "precio_usd");
      const p = estado.productos.find((x) => x.id === params.id);
      if (!p) return noExiste("El producto no existe.");
      if (!veCostos(estado, u)) return sinPermiso("Solo el dueño o quien ve los costos puede cambiar el precio de un producto.");
      p.precio = n;
      return new HttpResponse(null, { status: 204 });
    }),

    http.get("*/api/productos/buscar", ({ request }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      const url = new URL(request.url);
      const texto = normal((url.searchParams.get("texto") ?? "").trim());
      const elegible = seElige(url);
      if (texto.length < 2) return HttpResponse.json({ resultados: [] });
      const coincide = (p: { nombre: string; categoria: string; unidad: string }) => normal(p.nombre).includes(texto) && elegible(p);
      const propios = estado.productos.filter(coincide).sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
      // Lo del catálogo que ya está en el establecimiento no se repite.
      const delCatalogo = estado.catalogo
        .filter((c) => coincide(c) && !estado.productos.some((p) => p.catalogo_id === c.id))
        .sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
      const resultados = [
        ...propios.map((p) => aResultado(estado, u, p, true)),
        ...delCatalogo.map((c) => aResultado(estado, u, c, false)),
      ].slice(0, 8);
      return HttpResponse.json({ resultados });
    }),

    // Los insumos para elegir de la lista, por categoría y nombre, sin repetir lo del catálogo que ya está.
    http.get("*/api/productos/para-elegir", ({ request }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      const elegible = seElige(new URL(request.url));
      const productos = [
        ...estado.productos.filter(elegible).map((p) => aResultado(estado, u, p, true)),
        ...estado.catalogo.filter((c) => elegible(c) && !estado.productos.some((p) => p.catalogo_id === c.id)).map((c) => aResultado(estado, u, c, false)),
      ].sort((a, b) => a.categoria.localeCompare(b.categoria) || a.nombre.localeCompare(b.nombre, "es"));
      return HttpResponse.json({ productos });
    }),

    http.post("*/api/productos", async ({ request }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      const c = await leerCuerpo(request);
      if (!esObjeto(c)) return invalido("El pedido no es válido.");
      const nuevo = productoNuevo(estado, c);
      if ("mensaje" in nuevo) return invalido(nuevo.mensaje, nuevo.campo);
      if (c.precio_usd !== undefined && c.precio_usd !== null && c.precio_usd !== "") {
        // RN-30: el precio lo fija quien ve los costos (el dueño, o el encargado con costos habilitados).
        if (!veCostos(estado, u)) return sinPermiso("Solo quien ve los costos puede poner el precio de un producto.");
        const n = typeof c.precio_usd === "string" ? normalizarEscala(c.precio_usd, 4) : null;
        if (n === null) return invalido("El precio tiene que ser un número.", "precio_usd");
        if (n.startsWith("-")) return invalido("El precio no puede ser negativo.", "precio_usd");
        nuevo.precio = n;
      }
      estado.productos.push(nuevo);
      return HttpResponse.json(aResultado(estado, u, nuevo, true), { status: 201 });
    }),
  ];
}

