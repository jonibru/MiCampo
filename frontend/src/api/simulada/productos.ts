// API simulada: productos y catálogo (docs/api-panel.md, "Productos y catálogo"). Mensajes del contrato.
import { http, HttpResponse } from "msw";
import type { CategoriaProducto, ResultadoProducto, UnidadProducto } from "../tipos";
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
  return stock;
}

const normal = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

const CATEGORIAS: CategoriaProducto[] = ["herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante", "semilla", "otro"];
const UNIDADES: UnidadProducto[] = ["l", "kg", "bolsa", "unidad"];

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
      const categoria = url.searchParams.get("categoria");
      if (texto.length < 2) return HttpResponse.json({ resultados: [] });
      const coincide = (p: { nombre: string; categoria: string }) =>
        normal(p.nombre).includes(texto) && (!categoria || p.categoria === categoria);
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
      const productos = [
        ...estado.productos.map((p) => aResultado(estado, u, p, true)),
        ...estado.catalogo.filter((c) => !estado.productos.some((p) => p.catalogo_id === c.id)).map((c) => aResultado(estado, u, c, false)),
      ].sort((a, b) => a.categoria.localeCompare(b.categoria) || a.nombre.localeCompare(b.nombre, "es"));
      return HttpResponse.json({ productos });
    }),

    http.post("*/api/productos", async ({ request }) => {
      const estado = obtener();
      const u = quienDe(estado, request);
      if (u instanceof Response) return u;
      const c = await leerCuerpo(request);
      if (!esObjeto(c)) return invalido("El pedido no es válido.");
      if (typeof c.nombre !== "string" || !c.nombre.trim()) return invalido("Falta el nombre.", "nombre");
      const nombre = c.nombre.trim();
      if (estado.productos.some((p) => normal(p.nombre) === normal(nombre))) return invalido("Ya hay un producto con ese nombre.", "nombre");
      if (!CATEGORIAS.includes(c.categoria as CategoriaProducto)) return invalido("Falta la categoría.", "categoria");
      if (!UNIDADES.includes(c.unidad as UnidadProducto)) return invalido("Falta la unidad.", "unidad");
      const categoria = c.categoria as CategoriaProducto;
      let cultivo_id: string | null = null;
      let kg: string | null = null;
      if (categoria === "semilla") {
        if (c.unidad !== "bolsa") return invalido("La semilla va en bolsas.", "unidad");
        if (typeof c.cultivo_id !== "string" || !CULTIVOS.some((x) => x.id === c.cultivo_id)) return invalido("Falta el cultivo de la semilla.", "cultivo_id");
        cultivo_id = c.cultivo_id;
        const n = typeof c.kg_por_bolsa === "string" ? normalizarEscala(c.kg_por_bolsa, 2) : null;
        if (n === null || n.startsWith("-") || Number(n) === 0) return invalido("Falta el peso por bolsa.", "kg_por_bolsa");
        kg = n;
      }
      let precio: string | null = null;
      if (c.precio_usd !== undefined && c.precio_usd !== null && c.precio_usd !== "") {
        // RN-30: el precio lo fija quien ve los costos (el dueño, o el encargado con costos habilitados).
        if (!veCostos(estado, u)) return sinPermiso("Solo quien ve los costos puede poner el precio de un producto.");
        const n = typeof c.precio_usd === "string" ? normalizarEscala(c.precio_usd, 4) : null;
        if (n === null) return invalido("El precio tiene que ser un número.", "precio_usd");
        if (n.startsWith("-")) return invalido("El precio no puede ser negativo.", "precio_usd");
        precio = n;
      }
      const nuevo: ProductoSim = {
        id: nuevoId(), catalogo_id: null, nombre, categoria, unidad: c.unidad as UnidadProducto, cultivo_id,
        kg_por_bolsa: kg, semillas_por_bolsa: null, precio, stock: "0.000",
      };
      estado.productos.push(nuevo);
      return HttpResponse.json(aResultado(estado, u, nuevo, true), { status: 201 });
    }),
  ];
}

