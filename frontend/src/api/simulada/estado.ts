// Estado en memoria de la API simulada: imita al backend para desarrollar y testear el panel sin él.
// Las reglas y los mensajes copian los de micampo/operaciones (bot y panel usan las mismas).
import { hoy, sumarDias } from "../../util/fechas";
import type { AlquilerCampo, CategoriaProducto, Compra, TipoRepuesto, CostoReal, Cultivo, EquipoOrden, Origen, Moneda, Rol, TemporalesLabor, TipoLabor, UnidadInsumo, UnidadProducto, Visibilidad, PuntoLluvia, ReferenciaCultivo, TipoCombustible, ProyeccionGuardada, TipoGrano, Ubicacion, VentanaOrden } from "../tipos";

export interface UsuarioSim {
  id: string;
  nombre: string;
  rol: Rol;
  activa: boolean;
  /** Otros establecimientos suyos (RF-28). La simulada tiene los datos de uno solo: al cambiar, solo cambian el
   * nombre y el rol que devuelve /api/yo. */
  otros?: { id: string; nombre: string; rol: Rol }[];
  /** El establecimiento elegido; sin valor, el principal. */
  elegido?: string;
  telefono?: string;
  /** Cuenta nueva que todavía no activó su WhatsApp (RF-23). */
  telefono_por_verificar?: boolean;
  /** El establecimiento de una cuenta creada acá, en vez del principal. Igual que con `otros`, los datos que se ven
   * son los del principal: la simulada tiene uno solo. */
  propio?: { id: string; nombre: string };
}

export interface LluviaSim {
  id: string;
  fecha: string;
  /** Décimos de mm, entero: evita la coma flotante también en la simulación. */
  decimos: number;
  /** Dónde se midió; sin punto, general. */
  punto_id?: string | null;
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

/** Una carga de gasoil (RF-45): ni costo ni stock. Sin precio, los importes van nulos. Importes en centavos y décimas de milésima, como texto. */
export interface CombustibleSim {
  id: string;
  tipo: TipoCombustible;
  proveedor: string | null;
  fecha: string;
  litros: string;
  moneda: Moneda;
  precio_litro: string | null;
  importe_total: string | null;
  tipo_cambio: string | null;
  total_usd: string | null;
  precio_litro_usd: string | null;
  /** Sin decirlo, con el IVA adentro. */
  precio_con_iva?: boolean;
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

/** Una compra de insumos (RF-04): suma stock y, con precio, pasa a ser el de referencia del producto (RN-04). */
export interface CompraSim {
  id: string;
  fecha: string;
  moneda: Moneda;
  proveedor: string | null;
  tipo_cambio: string | null;
  monto_ars: string | null;
  total_usd: string;
  /** Solo si el bot cargó en dólares una factura en pesos (RN-01). */
  original?: Compra["original"];
  items: {
    producto_id: string;
    cantidad: string; // 3 decimales
    precio_unitario: string | null; // 4 decimales, en la moneda de la compra, sin IVA
    /** El dicho, si traía el IVA adentro. */
    precio_con_iva?: string | null;
    precio_unitario_usd: string | null;
    precio_de_referencia: boolean;
    /** El precio de referencia del producto antes de la compra, para volver a él al anularla (RN-04). */
    referencia_anterior: string | null;
  }[];
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

/** Un desmonte (RF-02): pasa ha de monte a limpias. Su costo va al establecimiento (RN-18). */
export interface DesmonteSim {
  id: string;
  lote_id: string;
  fecha: string;
  ha: string;
  costo: { importe: string; por: "ha" | "total"; moneda: Moneda; tipo_cambio: string | null };
  costo_usd: string;
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

/** Una silobolsa (RN-33). Las toneladas van sin ceros de más; `lote_id` null es la casa. */
export interface SilobolsaSim {
  id: string;
  nombre: string;
  fecha: string;
  lote_id: string | null;
  cultivo_id: string;
  toneladas: string;
  variedad: string | null;
  humedad: string | null; // 1 decimal
  lote_origen_id: string | null;
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

/** Una cosecha o una salida de grano (RF-14, RF-16). Las toneladas van sin ceros de más; `silobolsa_id` o `acopio`, de dónde o a dónde. */
export interface GranoSim {
  id: string;
  tipo: TipoGrano;
  fecha: string;
  cultivo_id: string;
  /** El lote y el ciclo de una cosecha. */
  lote_id: string | null;
  ciclo_id: string | null;
  toneladas: string;
  silobolsa_id: string | null;
  /** De un consumo o una pérdida. */
  motivo?: string | null;
  /** El acopio de donde sale (venta, alquiler) o a donde va (cosecha, envío). */
  acopio_id: string | null;
  campo_id: string | null;
  vendido: boolean;
  precio: string | null;
  condicion: number | null;
  comprador: string | null;
  humedad: string | null;
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

/** Una orden para el plaguero. Los números van sin ceros de más; está hecha si `labor_id` es de una labor vigente. */
export interface OrdenSim {
  id: string;
  numero: number;
  fecha: string;
  lote_id: string;
  ha: string;
  equipo: EquipoOrden;
  tanque: string | null;
  caldo: string | null;
  /** Las ha de cada tachada, si se dijeron. */
  tachadas_ha?: string[] | null;
  insumos: { producto_id: string; dosis_ha: string; por_tachada?: string | null }[];
  labor_id: string | null;
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

export interface CicloSim {
  id: string;
  estado: "en_preparacion" | "abierto";
  nombre: string;
  cultivo: { id: string; nombre: string } | null;
  fecha_inicio: string;
  ha_limpias: string;
}

/** Un ciclo ya cerrado de un lote. */
export interface CerradoSim {
  id: string;
  nombre: string;
  fecha_inicio: string;
  fecha_cierre: string;
  ha_limpias: string;
  /** Los valores de referencia del cultivo el día del cierre, para su cuenta de margen. */
  referencia?: ReferenciaCultivo;
}

export interface CampoSim {
  id: string;
  nombre: string;
  archivado: boolean;
  /** Los ids de sus zonas de lluvia: una, dos o ninguna. */
  zonas?: string[];
  ubicacion?: Ubicacion | null;
}

export interface LoteSim {
  id: string;
  campo_id: string;
  nombre: string;
  ha_limpias: string;
  ha_monte: string;
  /** El ciclo abierto o en preparación; null si no tiene. */
  ciclo: CicloSim | null;
  cerrados: CerradoSim[];
  /** Las zonas de lluvia propias; sin ninguna, las del campo. */
  zonas?: string[];
}

export interface ProductoSim {
  id: string;
  catalogo_id: string | null;
  nombre: string;
  categoria: CategoriaProducto;
  unidad: UnidadProducto;
  cultivo_id: string | null;
  kg_por_bolsa: string | null;
  semillas_por_bolsa: number | null;
  /** Solo en repuestos (RF-19). */
  tipo_repuesto?: TipoRepuesto | null;
  modelo?: string | null;
  rodado?: string | null;
  /** US$ por unidad, 4 decimales; null = pendiente para el dueño. */
  precio: string | null;
  /** Stock antes de las labores, 3 decimales. */
  stock: string;
}

export interface CatalogoSim extends Omit<ProductoSim, "id" | "catalogo_id" | "stock" | "precio"> {
  id: string;
  precio: string;
}

export interface LaborSim {
  id: string;
  fecha: string;
  lote_id: string;
  ciclo_id: string;
  tipo: string;
  ha: string;
  distancia_surcos_cm: string | null;
  resiembra?: boolean;
  notas?: string | null;
  descripcion: string | null;
  contratado: boolean;
  /** Solo en labores de antes del 17/12/2026 (para leer): las nuevas no los llevan. */
  personal_propio: boolean;
  /** Con todos los importes; el GET los quita si el rol no ve costos. */
  temporales: Required<TemporalesLabor> | null;
  costo_real: CostoReal | null;
  insumos: { producto_id: string; dosis_ha: string | null; unidad_dosis: UnidadInsumo; cantidad_producto: string; precio_unitario: string | null; costo: string | null }[];
  costos: { precio_servicio_ha_usd: string | null; costo_servicio_usd: string | null; costo_insumos_usd: string; costo_total_usd: string; costo_total_ha_usd: string; costo_incompleto: boolean };
  origen: Origen;
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
  /** La labor que esta corrige, si se editó (28/12/2026). */
  corrige_id?: string;
}

/** Tipo de cambio de la simulada: fijo, el "actual" para toda carga en pesos (RN-01, RN-16). */
// Dólar de mentira de la API simulada. Los tests usan 1.000 para que las cuentas den redondo.
const EN_TESTS = import.meta.env.MODE === "test";
export const TC_SIM = EN_TESTS ? "1000.0000" : "1600.0000";

export interface ValorSim {
  /** En US$: lo que usan los costos. */
  valor: string;
  vigente_desde: string;
  /** Valores anteriores, del más viejo al más nuevo: un cambio no pisa el historial (RN-29). */
  anteriores?: { valor: string; vigente_desde: string }[];
}

/** Tablas globales: cultivos y tipos de labor (supabase/migrations). */
export const CULTIVOS: Cultivo[] = [
  { id: "cu-1", codigo: 1, nombre: "Soja" },
  { id: "cu-2", codigo: 2, nombre: "Maíz" },
  { id: "cu-3", codigo: 3, nombre: "Trigo" },
  { id: "cu-4", codigo: 4, nombre: "Girasol" },
  { id: "cu-5", codigo: 5, nombre: "Sorgo" },
  { id: "cu-6", codigo: 6, nombre: "Cebada" },
  { id: "cu-7", codigo: 7, nombre: "Algodón" },
  { id: "cu-8", codigo: 8, nombre: "Vicia" },
  { id: "cu-9", codigo: 9, nombre: "Trébol" },
];

export const TIPOS_LABOR: TipoLabor[] = [
  { id: "tl-siembra", codigo: "siembra", nombre: "Siembra", equipo: null, costeo: "por_ha" },
  { id: "tl-mosquito", codigo: "pulverizacion_mosquito", nombre: "Pulverización con mosquito", equipo: "mosquito", costeo: "por_ha" },
  { id: "tl-dron", codigo: "pulverizacion_dron", nombre: "Pulverización con dron", equipo: "dron", costeo: "por_ha" },
  { id: "tl-avion", codigo: "pulverizacion_avion", nombre: "Pulverización con avión", equipo: "avion", costeo: "por_ha" },
  { id: "tl-selectiva", codigo: "pulverizacion_selectiva", nombre: "Pulverización selectiva", equipo: "mosquito", costeo: "por_ha" },
  { id: "tl-fertilizacion", codigo: "fertilizacion", nombre: "Fertilización", equipo: null, costeo: "por_ha" },
  { id: "tl-carpidor", codigo: "carpidor", nombre: "Carpidor", equipo: null, costeo: "por_ha" },
  { id: "tl-disco", codigo: "disco", nombre: "Disco desencontrado", equipo: null, costeo: "por_ha" },
  { id: "tl-rastra", codigo: "rastra_cadena", nombre: "Rastra cadena", equipo: null, costeo: "por_ha" },
  { id: "tl-rolo", codigo: "rolo_picador", nombre: "Rolo picador", equipo: null, costeo: "por_ha" },
  { id: "tl-desterronador", codigo: "rolo_desterronador", nombre: "Rolo desterronador", equipo: null, costeo: "por_ha" },
  { id: "tl-carpida", codigo: "carpida", nombre: "Carpida manual", equipo: null, costeo: "por_ha" },
  { id: "tl-otra", codigo: "otra", nombre: "Otra", equipo: null, costeo: "costo_dicho" },
];

/** Un uso de silobolsa, repuesto u otro (RF-19). La cantidad va en positivo, con 3 decimales. */
export interface UsoSim {
  id: string;
  fecha: string;
  producto_id: string;
  cantidad: string;
  /** El costo del momento (RN-10), 2 decimales; null si el producto no tenía precio. */
  costo_usd: string | null;
  /** La silobolsa de grano que se armó con esta vacía. */
  silobolsa_id?: string;
  origen: "panel" | "bot";
  creado_por: string;
  creado_en: string;
  anulada_en: string | null;
  anulada_por: string | null;
  motivo_anulacion: string | null;
}

export interface EstadoSim {
  establecimiento: { id: string; nombre: string; visibilidad_encargado: Visibilidad; muestra_iva: boolean };
  usuarios: Record<string, UsuarioSim>;
  /** token → id de usuario */
  tokens: Record<string, string>;
  lluvias: LluviaSim[];
  puntos: PuntoLluvia[];
  combustible: CombustibleSim[];
  desmontes: DesmonteSim[];
  silobolsas: SilobolsaSim[];
  movimientos: GranoSim[];
  acopios: { id: string; nombre: string }[];
  usos: UsoSim[];
  ordenes: OrdenSim[];
  /** El tanque y el caldo que cargó el dueño para cada equipo. */
  equipos: Partial<Record<EquipoOrden, { tanque: string; caldo: string }>>;
  compras: CompraSim[];
  campos: CampoSim[];
  /** Lo que contesta la ventana de una orden con ubicación; sin nada, un ejemplo. */
  ventana?: VentanaOrden;
  lotes: LoteSim[];
  productos: ProductoSim[];
  /** Catálogo base (global): lo que todavía no está en el establecimiento se copia al usarlo. */
  catalogo: CatalogoSim[];
  labores: LaborSim[];
  /** Valor de referencia vigente: "servicio:<código del tipo de labor>". */
  valores: Record<string, ValorSim>;
  /** Precio de venta y flete y comisión de cada cultivo, en US$ por tonelada. */
  granos: Record<string, { precio: string | null; flete: string | null; precio_desde?: string }>;
  /** Lo que se guardó en «¿Cuánto me deja?», por ciclo, con lo que iba gastado por ha en ese momento. */
  proyecciones: Record<string, ProyeccionGuardada & { gastado_al_guardar: string | null }>;
  /** Lo último de cada campo y campaña. */
  alquileres: AlquilerCampo[];
  /** Lo que puso el dueño de cada cultivo; los rindes van los tres o ninguno. */
  referencias: Record<string, Pick<ReferenciaCultivo, "malo" | "normal" | "bueno" | "cosecha" | "gasto_total" | "vigente_desde">>;
  /** "usuario:clave" → id de la carga: la clave contra duplicados (Idempotency-Key). */
  claves: Record<string, string>;
  /** Códigos de invitación, sin guiones. */
  invitaciones: Record<string, "sin_usar" | "usada">;
  hoy: string;
}

export const CUENTAS_PRUEBA: Record<string, string> = {
  "dueno@prueba.com": "sim-dueno",
  "encargado@prueba.com": "sim-encargado",
  "baja@prueba.com": "sim-baja",
  "varios@prueba.com": "sim-varios",
};

/** Con este código se puede crear una cuenta en la simulada, una vez por arranque. */
export const INVITACION_PRUEBA = "CAMP-7878-WXYZ";

let siguiente = 1;
export function nuevoId(): string {
  return `00000000-0000-4000-8000-${String(siguiente++).padStart(12, "0")}`;
}

export function estadoInicial(fechaHoy: string = hoy(), conLluvias = true): EstadoSim {
  const estado: EstadoSim = {
    establecimiento: { id: "est-1", nombre: "La Esperanza", visibilidad_encargado: "sin_costos", muestra_iva: false },
    usuarios: {
      "u-dueno": { id: "u-dueno", nombre: "Juan Pérez", rol: "dueno", activa: true },
      "u-encargado": { id: "u-encargado", nombre: "Pedro Gómez", rol: "encargado", activa: true },
      "u-baja": { id: "u-baja", nombre: "Ana Baja", rol: "encargado", activa: false },
      "u-varios": { id: "u-varios", nombre: "Lucía Varios", rol: "dueno", activa: true,
                    otros: [{ id: "est-2", nombre: "El Ombú", rol: "encargado" }] },
    },
    tokens: { "sim-dueno": "u-dueno", "sim-encargado": "u-encargado", "sim-baja": "u-baja", "sim-varios": "u-varios" },
    lluvias: [],
    puntos: [],
    combustible: [],
    desmontes: [],
    silobolsas: [],
    movimientos: [],
    acopios: [],
    usos: [],
    ordenes: [],
    equipos: {},
    compras: [],
    campos: [
      { id: "ca-1", nombre: "La Loma", archivado: false },
      { id: "ca-2", nombre: "El Bajo", archivado: false },
      { id: "ca-3", nombre: "Campo Viejo", archivado: true },
    ],
    lotes: [
      {
        id: "lo-1", campo_id: "ca-1", nombre: "Lote 1", ha_limpias: "120.00", ha_monte: "30.00",
        ciclo: { id: "ci-1", estado: "abierto", nombre: "Soja 2026/27", cultivo: { id: "cu-1", nombre: "Soja" }, fecha_inicio: sumarDias(fechaHoy, -13), ha_limpias: "120.00" },
        cerrados: [],
      },
      {
        id: "lo-2", campo_id: "ca-1", nombre: "Lote 2", ha_limpias: "80.00", ha_monte: "0.00",
        ciclo: { id: "ci-2", estado: "en_preparacion", nombre: "en preparación", cultivo: null, fecha_inicio: sumarDias(fechaHoy, -30), ha_limpias: "80.00" },
        cerrados: [{ id: "ci-0", nombre: "Maíz 2025/26", fecha_inicio: "2025-10-01", fecha_cierre: "2026-04-10", ha_limpias: "80.00" }],
      },
      { id: "lo-3", campo_id: "ca-2", nombre: "Lote 3", ha_limpias: "50.00", ha_monte: "10.00", ciclo: null, cerrados: [] },
      { id: "lo-4", campo_id: "ca-3", nombre: "Lote Viejo", ha_limpias: "40.00", ha_monte: "0.00", ciclo: null, cerrados: [] },
    ],
    productos: [
      { id: "pr-1", catalogo_id: "cat-1", nombre: "Glifosato 66%", categoria: "herbicida", unidad: "l", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: "4.2000", stock: "500.000" },
      { id: "pr-2", catalogo_id: null, nombre: "Urea granulada", categoria: "fertilizante", unidad: "kg", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: null, stock: "1000.000" },
    ],
    catalogo: [
      { id: "cat-1", nombre: "Glifosato 66%", categoria: "herbicida", unidad: "l", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: "4.2000" },
      { id: "cat-2", nombre: "2,4-D 50%", categoria: "herbicida", unidad: "l", cultivo_id: null, kg_por_bolsa: null, semillas_por_bolsa: null, precio: "3.1000" },
      { id: "cat-3", nombre: "Soja DM 46i20", categoria: "semilla", unidad: "bolsa", cultivo_id: "cu-1", kg_por_bolsa: "40.00", semillas_por_bolsa: null, precio: "55.0000" },
      { id: "cat-4", nombre: "Maíz DK 7210", categoria: "semilla", unidad: "bolsa", cultivo_id: "cu-2", kg_por_bolsa: "20.00", semillas_por_bolsa: 80000, precio: "180.0000" },
    ],
    labores: [],
    valores: {
      "servicio:siembra": { valor: "45.0000", vigente_desde: sumarDias(fechaHoy, -9) },
      "servicio:pulverizacion_mosquito": { valor: "12.0000", vigente_desde: sumarDias(fechaHoy, -9) },
      "servicio:fertilizacion": { valor: "15.5000", vigente_desde: sumarDias(fechaHoy, -9) },
    },
    granos: {},
    proyecciones: {},
    alquileres: [],
    referencias: {},
    claves: {},
    invitaciones: { [INVITACION_PRUEBA.replaceAll("-", "")]: "sin_usar" },
    hoy: fechaHoy,
  };
  if (conLluvias) {
    const lluvia = (dias: number, decimos: number, origen: Origen, por: string): LluviaSim => ({
      id: nuevoId(), fecha: sumarDias(fechaHoy, -dias), decimos, origen, creado_por: por,
      creado_en: `${sumarDias(fechaHoy, -dias)}T20:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
    });
    const insumo = { producto_id: "pr-1", dosis_ha: "2.5000", unidad_dosis: "l" as const, cantidad_producto: "300.000", precio_unitario: "4.2000", costo: "1260.00" };
    estado.labores.push(
      {
        id: "la-1", fecha: sumarDias(fechaHoy, -1), lote_id: "lo-1", ciclo_id: "ci-1", tipo: "pulverizacion_mosquito", ha: "120.00",
        distancia_surcos_cm: null, descripcion: null, contratado: false, personal_propio: false, temporales: null, costo_real: null, insumos: [insumo],
        costos: { precio_servicio_ha_usd: "12.0000", costo_servicio_usd: "1440.00", costo_insumos_usd: "1260.00", costo_total_usd: "2700.00", costo_total_ha_usd: "22.50", costo_incompleto: false },
        origen: "bot", creado_por: "u-dueno", creado_en: `${sumarDias(fechaHoy, -1)}T19:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
      },
      {
        id: "la-2", fecha: sumarDias(fechaHoy, -2), lote_id: "lo-1", ciclo_id: "ci-1", tipo: "disco", ha: "60.00",
        distancia_surcos_cm: null, descripcion: null, contratado: false, personal_propio: false, temporales: null, costo_real: null, insumos: [],
        costos: { precio_servicio_ha_usd: null, costo_servicio_usd: null, costo_insumos_usd: "0.00", costo_total_usd: "0.00", costo_total_ha_usd: "0.00", costo_incompleto: true },
        origen: "panel", creado_por: "u-encargado", creado_en: `${sumarDias(fechaHoy, -2)}T18:00:00-03:00`, anulada_en: null, anulada_por: null, motivo_anulacion: null,
      },
    );
    estado.lluvias.push(lluvia(1, 250, "bot", "u-dueno"), lluvia(6, 125, "panel", "u-encargado"), lluvia(20, 400, "bot", "u-dueno"));
  }
  return estado;
}

// --- Números como texto <-> décimos enteros ---------------------------------------------------------------------

/** Como normalizar_mm del backend: un decimal, redondeo hacia arriba en la mitad. null si no es un número. */
export function aDecimos(texto: unknown): number | null {
  const t = String(texto ?? "").trim().replace(",", ".");
  const m = /^(-?)(\d+)(?:\.(\d*))?$/.exec(t) ?? /^(-?)()\.(\d+)$/.exec(t);
  if (!m) return null;
  const [, signo, entero, frac = ""] = m;
  let decimos = Number(entero || "0") * 10 + Number(frac[0] ?? "0");
  if (Number(frac[1] ?? "0") >= 5) decimos += 1;
  return signo ? -decimos : decimos;
}

export function deDecimos(decimos: number): string {
  const negativo = decimos < 0;
  const a = Math.abs(decimos);
  return `${negativo ? "-" : ""}${Math.floor(a / 10)}.${a % 10}`;
}

/**
 * Un decimal escrito como texto, con la escala dada (redondeo hacia arriba en la mitad), sin pasar por number.
 * null si no es un número. Acepta coma o punto.
 */
export function normalizarEscala(texto: string, escala: number): string | null {
  const m = /^(-?)(\d*)(?:\.(\d*))?$/.exec(texto.trim().replace(",", "."));
  if (!m || (!m[2] && !m[3])) return null;
  const [, signo, entero = "", frac = ""] = m;
  let cifras = BigInt((entero || "0") + frac.padEnd(escala + 1, "0").slice(0, escala));
  if (Number(frac[escala] ?? "0") >= 5) cifras += 1n;
  const digitos = cifras.toString().padStart(escala + 1, "0");
  const t = escala ? `${digitos.slice(0, -escala)}.${digitos.slice(-escala)}` : digitos;
  return (signo && cifras !== 0n ? "-" : "") + t;
}

/** El valor de referencia de una labor: siempre el actual, sin mirar su fecha (RN-29, 28/12/2026). */
export function valorA(estado: EstadoSim, clave: string): string | null {
  return estado.valores[clave]?.valor ?? null;
}
