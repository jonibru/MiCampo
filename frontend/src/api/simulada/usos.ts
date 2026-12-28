// API simulada: uso de silobolsas, repuestos y otros (docs/api-panel.md, "Uso de insumos"; RF-19, RN-09, RN-32).
// Mismos mensajes que el backend (operaciones/usos.py).
import { http, HttpResponse } from "msw";
import type { ListaUsos, Uso } from "../tipos";
import { esObjeto, horaArgentina, invalido, leerCuerpo, motivoDe, noExiste, periodo, quienDe, sinPermiso, validarFecha } from "./comun";
import { aBig, aTexto, mulDiv, pot10 } from "./decimal";
import { nuevoId, normalizarEscala, type EstadoSim, type ProductoSim, type UsoSim, type UsuarioSim } from "./estado";
import { SE_SUMAN, stockDe } from "./productos";

const NO_EXISTE = "El uso no existe o ya está anulado.";
const PLURAL: Record<string, [string, string]> = { l: ["litro", "litros"], kg: ["kilo", "kilos"], unidad: ["unidad", "unidades"], m: ["metro", "metros"], bolsa: ["bolsa", "bolsas"] };
/** "2,5": sin ceros de más y con coma, como lo dice el backend. */
const legible = (x: bigint) => aTexto(x, 3).replace(/\.?0+$/, "").replace(".", ",");
const sinCeros = (s: string) => (s.includes(".") ? s.replace(/\.?0+$/, "") : s);
const vacio = (v: unknown) => v === undefined || v === null || (typeof v === "string" && !v.trim());

/** El costo del momento (RN-10). */
export const costoDe = (p: ProductoSim, cantidad: string) =>
  p.precio === null ? null : aTexto(mulDiv(aBig(cantidad, 3)!, aBig(p.precio, 4)!, pot10(5)), 2);

export function aUso(estado: EstadoSim, x: UsoSim, u: UsuarioSim): Uso {
  const p = estado.productos.find((q) => q.id === x.producto_id)!;
  const stock = stockDe(estado, p);
  const [una, varias] = PLURAL[p.unidad];
  return {
    id: x.id, fecha: x.fecha,
    producto: { id: p.id, nombre: p.nombre, categoria: p.categoria, unidad: p.unidad, modelo: p.categoria === "repuesto" ? p.modelo ?? null : null, rodado: p.rodado ?? null },
    cantidad: sinCeros(x.cantidad), stock: sinCeros(aTexto(stock, 3)),
    aviso: stock < 0n ? `Ojo: el stock de ${p.nombre} queda en ${legible(stock)} ${stock === 1000n ? una : varias}. Revisalo.` : null,
    origen: x.origen, creado_por: { id: x.creado_por, nombre: estado.usuarios[x.creado_por]?.nombre ?? "?" }, creado_en: x.creado_en,
    // El dueño anula cualquiera; el encargado, solo los suyos (app.reglas_carga).
    puede_anular: !x.silobolsa_id && (u.rol === "dueno" || x.creado_por === u.id),
    silobolsa: x.silobolsa_id ? { id: x.silobolsa_id, nombre: estado.silobolsas.find((s) => s.id === x.silobolsa_id)!.nombre } : null,
  };
}

function validar(estado: EstadoSim, c: unknown): { fecha: string; producto: ProductoSim; cantidad: string } | Response {
  if (!esObjeto(c)) return invalido("El pedido no es válido.");
  if (vacio(c.fecha)) return invalido("Falta la fecha.", "fecha");
  const fecha = validarFecha(c.fecha, "fecha");
  if (fecha instanceof Response) return fecha;
  if (fecha > estado.hoy) return invalido("La fecha del uso no puede ser futura.", "fecha");
  if (vacio(c.producto_id)) return invalido("Falta el producto.", "producto_id");
  if (vacio(c.cantidad)) return invalido("Falta la cantidad.", "cantidad");
  const cantidad = typeof c.cantidad === "string" ? normalizarEscala(c.cantidad, 3) : null;
  if (cantidad === null) return invalido("La cantidad tiene que ser un número.", "cantidad");
  if (cantidad.startsWith("-")) return invalido("La cantidad no puede ser negativa.", "cantidad");
  if (aBig(cantidad, 3)! <= 0n) return invalido("La cantidad tiene que ser más que cero.", "cantidad");
  const producto = estado.productos.find((p) => p.id === c.producto_id);
  if (!producto) return invalido("El producto no existe.", "producto_id");
  if (!SE_SUMAN.includes(producto.categoria)) return invalido("Ese producto se usa en una labor: acá van las silobolsas, los repuestos y los otros.", "producto_id");
  return { fecha, producto, cantidad };
}

export function handlersUsos(obtener: () => EstadoSim) {
  const vigentes = () => obtener().usos.filter((x) => x.anulada_en === null);

  return [
    http.get("*/api/usos", ({ request }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const p = periodo(request, e.hoy, 30);
      if (p instanceof Response) return p;
      const usos = vigentes()
        .filter((x) => x.fecha >= p.desde && x.fecha <= p.hasta)
        .sort((a, b) => (a.fecha === b.fecha ? b.creado_en.localeCompare(a.creado_en) || b.id.localeCompare(a.id) : b.fecha.localeCompare(a.fecha)))
        .map((x) => aUso(e, x, u));
      return HttpResponse.json({ ...p, usos } satisfies ListaUsos);
    }),

    http.post("*/api/usos", async ({ request }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      // Clave contra duplicados: si ya se usó, no se descuenta de nuevo.
      const clave = request.headers.get("Idempotency-Key");
      const ya = clave ? e.claves[`${u.id}:${clave}`] : undefined;
      if (ya) return HttpResponse.json(aUso(e, e.usos.find((x) => x.id === ya)!, u), { status: 201 });
      const v = validar(e, await leerCuerpo(request));
      if (v instanceof Response) return v;
      const nuevo: UsoSim = {
        id: nuevoId(), fecha: v.fecha, producto_id: v.producto.id, cantidad: v.cantidad, costo_usd: costoDe(v.producto, v.cantidad),
        origen: "panel", creado_por: u.id, creado_en: horaArgentina(), anulada_en: null, anulada_por: null, motivo_anulacion: null,
      };
      e.usos.push(nuevo);
      if (clave) e.claves[`${u.id}:${clave}`] = nuevo.id;
      return HttpResponse.json(aUso(e, nuevo, u), { status: 201 });
    }),

    http.post("*/api/usos/:id/anular", async ({ request, params }) => {
      const e = obtener();
      const u = quienDe(e, request);
      if (u instanceof Response) return u;
      const x = vigentes().find((y) => y.id === params.id);
      if (!x) return noExiste(NO_EXISTE);
      if (x.silobolsa_id) return sinPermiso("Ese uso es de una silobolsa armada: para anularlo, anulá la silobolsa.");
      if (u.rol !== "dueno" && x.creado_por !== u.id) return sinPermiso("Solo podés anular los usos que cargaste vos.");
      const motivo = motivoDe(await leerCuerpo(request));
      if (motivo instanceof Response) return motivo;
      x.anulada_en = horaArgentina();
      x.anulada_por = u.id;
      x.motivo_anulacion = motivo;
      return new HttpResponse(null, { status: 204 });
    }),
  ];
}
