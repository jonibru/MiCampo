// Tipos del contrato de la API del panel (docs/api-panel.md). Los números NUMERIC viajan como texto.

export type Rol = "dueno" | "encargado";
export type Visibilidad = "sin_costos" | "costos" | "todo";
export type Origen = "bot" | "panel";

export interface Yo {
  usuario: { id: string; nombre: string };
  establecimiento: { id: string; nombre: string };
  rol: Rol;
  visibilidad: Visibilidad;
  es_administrador: boolean;
  /** Los de sus membresías activas (RF-28). Con más de uno, Inicio ofrece cambiar. */
  establecimientos: { id: string; nombre: string; rol: Rol }[];
  /** El WhatsApp que falta activar en una cuenta nueva; null si no hay nada que activar (RF-23). */
  telefono_por_verificar: string | null;
  /** Si se le muestra el IVA de insumos y gasoil: está prendido y ve costos (RB-18). Un backend anterior no lo manda. */
  muestra_iva?: boolean;
}

/** El código que la persona le manda al bot para activar su WhatsApp (POST /api/cuenta/codigo-telefono). */
export interface CodigoTelefono {
  codigo: string;
  vence_en: string;
  /** El número del bot, o null si el backend no lo tiene configurado. */
  bot_telefono: string | null;
}

export interface Persona {
  id: string;
  /** Puede venir null: la base no siempre deja ver el nombre (contrato). */
  nombre: string | null;
}

export interface Lluvia {
  id: string;
  fecha: string;
  mm: string;
  /** Dónde se midió; null (o sin el dato) es la lluvia general. */
  punto?: { id: string; nombre: string } | null;
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
}

/** Un lugar donde se mide la lluvia (RF-35). */
export interface PuntoLluvia {
  id: string;
  nombre: string;
  archivado: boolean;
  ubicacion?: Ubicacion | null;
}

/** Una zona de lluvia (un punto), como la de un campo o un lote. */
export type ZonaLluvia = Pick<PuntoLluvia, "id" | "nombre">;

/** Las zonas que valen para un lote: las propias o las de su campo. Sin ninguna, el promedio de todas. */
export interface ZonasDeLote {
  propias: boolean;
  zonas: ZonaLluvia[];
}

/** Los mm de un día en varios puntos; punto_id null es la general. */
export interface DatosMediciones {
  fecha: string;
  mediciones: { punto_id: string | null; mm: string }[];
}

export interface RevisionMediciones extends DatosMediciones {
  /** Cómo queda el día, con lo que ya tenía, y entre cuántos puntos se promedia. */
  promedio_mm: string;
  puntos: number;
  avisos: string[];
}

export interface MedicionesGuardadas {
  fecha: string;
  /** Cómo queda el día, con lo que ya tenía, y entre cuántos puntos se promedia. */
  promedio_mm: string;
  puntos: number;
  lluvias: Lluvia[];
}

export interface ListaLluvias {
  desde: string;
  hasta: string;
  total_mm: string;
  /** Los mm de cada día con lluvia y cuántos puntos se promedian (0: solo general). Los calcula el backend. */
  dias?: { fecha: string; mm: string; puntos?: number }[];
  /** Id y nombre de las zonas que entraron en el promedio de cada fecha con mediciones por zona. */
  zonas_por_dia?: Record<string, Record<string, string>>;
  /** Los mm de cada día para cada grupo de zonas que usa algún lote. Falta en lo guardado en el celular de antes. */
  por_zonas?: { zonas: string[]; dias: { fecha: string; mm: string; sin_medir: string[] }[] }[];
  /** Totales de los últimos 30 días del rango. Las respuestas anteriores solo traen lo propio y la general. */
  comparacion_zonas?: { general_mm: string | null; zonas: { id: string; mm: string | null; total_mm?: string | null; sin_medir: string[] }[] };
  lluvias: Lluvia[];
}

export interface DatosLluvia {
  fecha: string;
  mm: string;
}

export interface RevisionLluvia {
  fecha: string;
  mm: string;
  avisos: string[];
}

// Combustible (RF-45) y desmonte (RF-02). Contrato: docs/api-panel.md. Los importes no los recibe quien no ve costos (RB-18).

export type Moneda = "USD" | "ARS";

/** compra: se compró y falta que lo traigan. entrega: lo trajeron o se retiró. compra_entregada: las dos cosas a la vez. */
export type TipoCombustible = "compra" | "entrega" | "compra_entregada";

/** El IVA de una alícuota (docs/api-panel.md, "IVA"). Los pesos, solo en una carga en pesos. */
export interface LineaIva {
  alicuota: "21" | "10.5";
  base_usd: string | null;
  iva_usd: string | null;
  base_ars: string | null;
  iva_ars: string | null;
}

/** El IVA de lo que se muestra, nunca sumado al costo. No viene si está apagado o si la persona no ve costos (RB-18). */
export interface Iva {
  lineas: LineaIva[];
  iva_usd: string | null;
}

/** El de una compra lleva también el costo sin IVA y el total con IVA; en una lista, solo en US$. */
export interface IvaCompra extends Iva {
  costo_usd: string | null;
  total_usd: string | null;
  costo_ars?: string | null;
  total_ars?: string | null;
}

export interface Combustible {
  id: string;
  tipo: TipoCombustible;
  fecha: string;
  litros: string;
  proveedor: string | null;
  /** Los litros que quedaban a favor después de esta carga; nulo si está anulada. */
  saldo: string | null;
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
  /** Desde acá, solo para quien ve costos: el encargado sin costos no los recibe. */
  moneda?: Moneda;
  /** Los importes van nulos si se cargó sin precio. */
  precio_litro?: string | null;
  importe_total?: string | null;
  tipo_cambio?: string | null;
  total_usd?: string | null;
  precio_litro_usd?: string | null;
  /** Si el precio dicho trae el IVA adentro. Con `iva`. */
  precio_con_iva?: boolean;
  iva?: IvaCompra;
}

/** Lo comprado que falta que traigan (decisión del 23/12/2026): de siempre, no del período. Negativo si trajeron de más. */
export interface SaldoCombustible {
  a_favor: string;
  comprado: string;
  traido: string;
  /** Lo que había a favor después de la última compra, y cuánto queda de eso, de 0 a 100: qué tan lleno va el camión. */
  tope: string;
  nivel: number;
}

export interface ListaCombustible {
  desde: string;
  hasta: string;
  saldo: SaldoCombustible;
  /** Del período pedido. */
  comprado: string;
  traido: string;
  total_usd?: string;
  iva?: IvaCompra;
  cargas: Combustible[];
}

/** El precio es opcional y va solo en la compra: por litro o el total de la factura, uno de los dos. No suma a los costos. */
export interface DatosCombustible {
  tipo: TipoCombustible;
  fecha: string;
  litros: string;
  precio_litro: string | null;
  importe_total: string | null;
  moneda: Moneda;
  proveedor: string | null;
  /** Sin decirlo, el precio del gasoil trae el IVA adentro. */
  precio_con_iva?: boolean;
}

export type RevisionCombustible = DatosCombustible & { iva?: IvaCompra };

export interface CostoDesmonte {
  importe: string;
  por: "ha" | "total";
  moneda: Moneda;
}

export interface Desmonte {
  id: string;
  lote: { id: string; nombre: string; campo: string };
  fecha: string;
  ha: string;
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
  /** Solo para quien ve costos. */
  costo?: CostoDesmonte & { tipo_cambio: string | null };
  costo_usd?: string;
}

export interface ListaDesmontes {
  desde: string;
  hasta: string;
  ha: string;
  costo_usd?: string;
  desmontes: Desmonte[];
}

export interface DatosDesmonte {
  lote_id: string;
  fecha: string;
  ha: string;
  costo: CostoDesmonte;
}

export type CodigoError =
  | "sin_sesion" | "sin_acceso" | "sin_permiso" | "no_existe" | "validacion" | "no_disponible" | "demasiados_pedidos" | "sin_conexion" | "servidor";

export interface CuerpoError {
  error: CodigoError;
  mensaje: string;
  campo?: string;
  /** Caso concreto que el panel puede resolver (docs/api-panel.md, "Errores"). */
  codigo?: string;
}

// Configuración, campos y lotes, valores de referencia (docs/api-panel.md).

export type Equipo = "mosquito" | "dron" | "avion";

export interface Cultivo {
  id: string;
  codigo: number;
  nombre: string;
}

export interface TipoLabor {
  id: string;
  codigo: string;
  nombre: string;
  equipo: Equipo | null;
  costeo: "por_ha" | "costo_dicho";
}

export interface Configuracion {
  cultivos: Cultivo[];
  tipos_labor: TipoLabor[];
}

export interface CicloResumen {
  id: string;
  estado: "en_preparacion" | "abierto";
  nombre: string;
  cultivo: { id: string; nombre: string } | null;
  fecha_inicio: string;
  ha_limpias: string;
}

export interface Lote {
  id: string;
  nombre: string;
  ha_limpias: string;
  ha_monte: string;
  ha_totales: string;
  ciclo: CicloResumen | null;
  /** Falta en lo guardado en el celular de antes. */
  zonas_lluvia?: ZonasDeLote;
}

/** El lote de una silobolsa, con su campo. */
export interface LoteDeSilobolsa {
  id: string;
  nombre: string;
  campo: string;
}

/** Una silobolsa (RN-33): cada una por separado. Sin importes. Contrato: docs/api-panel.md, "Silobolsas". */
export interface Silobolsa {
  id: string;
  nombre: string;
  fecha: string;
  /** Dónde está; null es la casa. */
  lote: LoteDeSilobolsa | null;
  cultivo: { id: string; nombre: string };
  toneladas: string;
  variedad: string | null;
  humedad: string | null;
  /** De qué lote salió el grano, si se sabe y es uno solo (D9). */
  lote_origen: LoteDeSilobolsa | null;
  /** La silobolsa vacía que se descontó del stock al armarla (28/12/2026). */
  vacia: { id: string; nombre: string } | null;
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
}

export interface ListaSilobolsas {
  /** El primer "Silobolsa N" que no usa ninguna vigente. */
  nombre_sugerido: string;
  /** Por grano y campaña; `ids`, las silobolsas de cada uno. */
  totales: { cultivo: { id: string; nombre: string }; campana: string | null; toneladas: string; silobolsas: number; ids: string[] }[];
  silobolsas: Silobolsa[];
}

// Cosecha y granos (RF-14, RF-16, RF-30). Contrato: docs/api-panel.md, "Cosecha y granos". Las cantidades, en toneladas.

/** `ajuste`: grano que salió sin venderse ni mandarse (consumo, pérdida). */
export type TipoGrano = "cosecha" | "envio" | "venta" | "alquiler" | "ajuste" | "vaciado";
export type DestinoCosecha = "bolson" | "acopio" | "directa";

/** Una cosecha o una salida de grano. Los precios van en null a quien no ve todo (RB-18). */
export interface CargaGrano {
  id: string;
  tipo: TipoGrano;
  fecha: string;
  cultivo: string;
  toneladas: string;
  /** La carga en una frase: "Cosecha de 60 t de girasol a la Silobolsa Casa-01". */
  que_fue: string;
  lote: LoteDeSilobolsa | null;
  campo: string | null;
  silobolsa: string | null;
  acopio: string | null;
  vendido: boolean;
  precio_t?: string | null;
  /** Si se dijo en pesos: ese precio y el dólar que se usó. */
  precio_dicho_t?: string | null;
  precio_tipo_cambio?: string | null;
  condicion: number | null;
  comprador: string | null;
  humedad: string | null;
  /** Salió más de lo que había (RN-32). */
  revisar: boolean;
  motivo: string | null;
  camiones: number | null;
  patente: string | null;
  carta_porte: string | null;
  kg_brutos: string | null;
  tara_kg: string | null;
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
  anulada: boolean;
}

interface ConNombre { id: string; nombre: string }

/** Lo que hay de una campaña ("2026/27"); null si no se sabe de qué lote salió. */
export interface DeCampana { campana: string | null; toneladas: string }

export interface SilobolsaConGrano extends ConNombre {
  cultivo: ConNombre;
  fecha: string;
  /** Dónde está; null es la casa. */
  donde: { nombre: string; campo: string } | null;
  toneladas: string;
  /** Lo que salió de más: falta cargar algo o hay algo mal (RN-32). */
  faltante: string;
  campanas: DeCampana[];
  /** De qué lotes es lo que tiene; sin nombre si no se sabe. */
  lotes: { id: string | null; nombre: string | null; campo: string | null; toneladas: string }[];
}

export interface Granos {
  silobolsas: SilobolsaConGrano[];
  acopios: { acopio: ConNombre; cultivo: ConNombre; toneladas: string; faltante: string; campanas: DeCampana[] }[];
  /** Lo guardado de cada grano, por campaña: no se suma el de un año con el de otro. */
  totales: { cultivo: ConNombre; campana: string | null; toneladas: string; en_silobolsas: string; en_acopios: string }[];
  sin_precio: { id: string; fecha: string; cultivo: string; toneladas: string; de: string; comprador: string | null; condicion: number | null }[];
  lista_acopios: ConNombre[];
}

/** Lo que el formulario de cosecha necesita del lote elegido. */
export interface OpcionesCosecha {
  ciclo: ConNombre & { ha: string; cultivo: ConNombre };
  cosechado: string;
  rinde: string | null;
  silobolsas: SilobolsaConGrano[];
  nombre_en_lote: string;
  nombre_en_casa: string;
  acopios: ConNombre[];
  vacias: (ConNombre & { stock: string })[];
}

export interface ParteCosecha {
  destino: DestinoCosecha;
  toneladas: string;
  silobolsa_id?: string;
  silobolsa?: string;
  lote_silobolsa_id?: string | null;
  vacia_id?: string | null;
  acopio_id?: string;
  acopio?: string;
  precio_t?: string | null;
  moneda?: "ARS";
  tipo_cambio?: string | null;
  condicion?: number;
  comprador?: string | null;
  /** Lo contestado si esos kilos parecían ya cargados: `misma` los une con los que la silobolsa ya tenía. */
  repetida?: "otra" | "misma";
}

/** `ciclo_id`: la siembra que mostraba la pantalla; si cambió, el backend lo dice en vez de cargarla en otra. */
export interface DatosCosecha { fecha: string; lote_id: string; ciclo_id: string; humedad: string | null; partes: ParteCosecha[] }

export type FaltaDelMargen = "precio" | "flete" | "cosecha" | "alquiler" | "precio_alquiler";

/** Cómo le fue a un lote en su último ciclo cosechado. */
export interface ResultadoLote {
  ciclo: ConNombre;
  ha: string;
  cosechado: string;
  rinde: string | null;
  vendido: string;
  vendido_sin_precio: string;
  alquiler: string;
  guardado: string;
  /** Consumo, pérdidas y lo que sobró al vaciar una silobolsa. Falta en lo guardado en el celular de antes. */
  ajustado?: string;
  precio_promedio_t?: string | null;
  precio_referencia_t?: string | null;
  margen?: { entra: string; flete: string; alquiler: string; gastos: string; cosecha: string; queda: string; queda_ha: string; estimado: boolean } | null;
  faltan: FaltaDelMargen[];
}

export interface DatosSalida {
  tipo: Exclude<TipoGrano, "cosecha">;
  fecha: string;
  toneladas?: string;
  silobolsa_id?: string;
  acopio_id?: string;
  cultivo_id?: string;
  acopio_destino_id?: string;
  acopio_destino?: string;
  precio_t?: string | null;
  moneda?: "ARS";
  tipo_cambio?: string | null;
  condicion?: number;
  comprador?: string | null;
  campo_id?: string;
  motivo?: string | null;
  humedad?: string;
  patente?: string;
  carta_porte?: string;
  kg_brutos?: string;
  tara_kg?: string;
}

/** Lo que se manda al cargarla: `lote_id` en null es la casa. */
export interface DatosSilobolsa {
  fecha: string;
  nombre: string;
  lote_id: string | null;
  cultivo_id: string;
  toneladas: string;
  variedad: string | null;
  humedad: string | null;
  lote_origen_id: string | null;
  /** El producto que se descuenta del stock; null: ninguno. */
  vacia_id: string | null;
}

// Órdenes para el plaguero (docs/api-panel.md, "Órdenes para el plaguero"). Sin importes: las ven todos (RB-18).

export type EquipoOrden = "mosquito" | "dron";

/** Cuánto va de cada cosa, y al final el agua, si se sabe. `partes`: en una tachada de cada medida de `grupos`. `llena` o `ultima` en null: esa clase de tachada no existe en la orden. */
export interface FilaTachadas {
  nombre: string;
  unidad: string;
  dosis_ha: string;
  /** Si se dijo por tachada, cuánto va en cada una, y en cuántas bolsas o bidones («1 bolsa»). `dosis_ha` es la que resulta. */
  por_tachada?: string | null;
  envases?: string | null;
  /** Falta en lo guardado en el celular de antes del 31/12/2026, igual que lo nuevo de Tachadas. */
  partes?: string[];
  llena: string | null;
  ultima: string | null;
  total: string;
}

export interface Tachadas {
  /** "2 tachadas de 30 ha y 1 de 20 ha". */
  resumen: string;
  /** Las ha de cada una se dijeron; si no, salen del tanque y el caldo. */
  dichas?: boolean;
  con_agua?: boolean;
  grupos?: { cantidad: number; ha: string }[];
  llenas: number;
  ha_llena: string | null;
  ha_ultima: string | null;
  filas: FilaTachadas[];
}

export interface Orden {
  id: string;
  numero: number;
  /** "Orden 001". */
  nombre: string;
  fecha: string;
  lote: { id: string; nombre: string; campo: string };
  ha: string;
  equipo: { codigo: EquipoOrden; nombre: string };
  /** Con las tachadas dichas pueden faltar los dos. */
  tanque: string | null;
  caldo: string | null;
  estado: "pendiente" | "hecha";
  /** La labor con la que se hizo; null si está pendiente. */
  labor: { id: string; fecha: string } | null;
  insumos: { producto: { id: string; nombre: string; unidad: "l" | "kg" }; dosis_ha: string; por_tachada?: string | null }[];
  tachadas: Tachadas;
  texto_whatsapp: string;
  origen: Origen | "administrador";
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
  /** Solo al abrir una orden, no en la lista. Null si no corresponde: no se ven los márgenes, ya se hizo o el lote no tiene cultivo. */
  para_pagar?: ParaPagar | null;
}

/** Cuántos kilos por ha hay que sacar para pagar la labor de una orden (docs/api-panel.md, "¿Cuánto me deja?"). */
export interface ParaPagar {
  /** US$ por ha: los productos y el servicio. Null si falta algún precio. */
  costo_ha: string | null;
  kg_ha: string | null;
  /** "Soja". */
  grano: string;
  /** Lo que falta cargar para hacer la cuenta: "el precio de Glifosato". */
  falta: string[];
}

/** Un día con sus tramos para pulverizar (docs/api-panel.md, "GET /api/ordenes/{id}/ventana"). */
export interface DiaVentana {
  fecha: string;
  /** "jueves 3/12". */
  nombre: string;
  /** Por qué no hay ninguno de día. */
  motivo: string | null;
  tramos: { horario: string; desde: string; hasta: string; de_noche: boolean; con_cuidado: boolean; avisos: string[]; resumen: string }[];
}

export type VentanaOrden =
  | { estado: "no_corresponde" | "sin_ubicacion" | "no_disponible" }
  | { estado: "tramos"; dias: DiaVentana[]; nota: string; actualizado_en: string; fuente: FuentePronostico; aviso: string };

export interface FuentePronostico {
  nombre: string;
  url: string;
}

/** El dibujo de cada momento. */
export type Cielo = "sol" | "solnube" | "nube" | "lluvia" | "tormenta" | "luna" | "nubenoche";

/** Lo opcional falta mientras el backend publicado sea anterior al 30/12/2026. */
interface DatosPronostico {
  lluvia_mm: string | null;
  prob_lluvia: number | null;
  viento_max_kmh: number | null;
  rafaga_max_kmh: number | null;
  viento_direccion: string | null;
  temp_min_c: number | null;
  temp_max_c: number | null;
  /** El más severo del rato. Null si WeatherAPI manda una condición sin dibujo. */
  cielo?: Cielo | null;
}

export interface DiaPronostico extends DatosPronostico {
  fecha: string;
  /** Desde que se pone el sol. */
  cielo_noche?: Cielo | null;
  /** Estimadas por el backend con la nubosidad de cada hora. */
  horas_sol?: number | null;
  /** El de la hora más calma. */
  viento_min_kmh?: number | null;
  humedad_min?: number | null;
  humedad_max?: number | null;
}

/** Una hora del día, para el gráfico. */
export interface HoraPronostico {
  hora: string;
  temp_c: number | null;
  prob_lluvia: number | null;
  lluvia_mm: string | null;
  viento_kmh?: number | null;
}

/** 3 horas de la Argentina, de 0 a 3 y así hasta las 24. `desde` y `hasta` son momentos ISO con su zona. */
export interface FranjaPronostico extends DatosPronostico {
  desde: string;
  hasta: string;
  humedad_min?: number | null;
  humedad_max?: number | null;
  delta_t_min?: string | null;
  delta_t_max?: string | null;
  /** Manda la peor hora, con los límites de la ventana para pulverizar. */
  delta_t_estado?: "bueno" | "cuidado" | "alto" | "bajo" | null;
}

/** El de un campo o el de una zona de lluvia: viene uno de los dos. */
export type PronosticoLugar =
  | { estado: "sin_ubicacion" | "no_disponible" }
  | {
    estado: "listo";
    campo?: { id: string; nombre: string };
    zona?: ZonaLluvia;
    actualizado_en: string;
    desactualizado: boolean;
    dias: DiaPronostico[];
    /** Falta mientras el backend publicado sea el anterior. */
    franjas?: FranjaPronostico[];
    horas?: HoraPronostico[];
    delta_t_limites?: { minimo: number; bueno_hasta: number; maximo: number };
    fuente: FuentePronostico;
    aviso: string;
  };

export interface ListaOrdenes {
  ordenes: Orden[];
}

export interface DatosOrden {
  lote_id: string;
  ha: string;
  equipo: EquipoOrden;
  /** Lo que se escribió. Con `tachadas` puede ir null: el backend usa lo cargado para ese equipo, si entra. */
  tanque: string | null;
  caldo: string | null;
  /** Null o vacío en lo que no se dijo de cada una. */
  tachadas?: { cantidad: string | null; ha: string | null }[];
  /** Va una de las dos: la dosis por ha o lo que lleva cada tachada. */
  insumos: { producto_id: string | null; catalogo_id: string | null; dosis_ha: string | null; por_tachada?: string | null }[];
}

/** La orden recién marcada como hecha, con los avisos de la labor que se cargó (stock en negativo, costo incompleto). */
export interface OrdenHecha extends Orden {
  avisos: string[];
}

// ¿Cuánto me deja? (docs/api-panel.md). Es un margen: la ve quien ve todo y la guarda solo el dueño (RB-18).

export type TipoCampo = "propio" | "alquilado_kg" | "alquilado_pct";

/** La cuenta hecha a mano. Rindes en kg por ha, lo demás en US$ por ha; `alquiler` en kilos por ha o %, según el campo. */
export interface ProyeccionGuardada {
  malo: string;
  normal: string;
  bueno: string;
  /** US$ por tonelada, solo para esta cuenta. */
  precio: string;
  flete: string;
  /** Uno de los dos: lo que falta, que se suma a lo ya gastado, o todo a mano. */
  falta_gastar: string | null;
  gastos_a_mano: string | null;
  cosecha: string;
  campo: TipoCampo;
  alquiler: string | null;
}

export interface ResultadoMargen {
  /** Malo, normal y bueno, en ese orden. */
  escenarios: { nombre: "malo" | "normal" | "bueno"; rinde: string; por_ha: string; lote: string }[];
  /** null si no hay rinde que alcance. */
  para_no_perder: string | null;
}

export type DatoQueFalta = "precio" | "flete" | "rindes" | "gasto_total" | "cosecha" | "alquiler" | "precio_alquiler";

/** Lo que se sabe del lote sin escribir nada: las referencias del cultivo y el alquiler del campo. null: sin cargar. */
export interface DatosDelLote {
  /** Sin alguno de estos no hay margen. */
  faltan: DatoQueFalta[];
  /** Cuándo se cargó el precio de venta. */
  precio_desde: string | null;
  malo: string | null;
  normal: string | null;
  bueno: string | null;
  gasto_total: string | null;
  /** El gasto total menos lo ya gastado; 0 en un lote cerrado. */
  falta_gastar: string | null;
  cosecha: string | null;
  /** `usd_ha`: lo que valen los kilos cuando se pagan en otro grano. */
  alquiler: { modo: TipoCampo; alquiler: string | null; cultivo: { id: string; nombre: string } | null; usd_ha: string | null } | null;
  resultado: ResultadoMargen | null;
}

export interface Calculadora {
  lote: { id: string; nombre: string; campo: string; campo_id: string };
  /** "Soja 2026/27"; `campana` es el año en que empieza. */
  ciclo: { id: string; nombre: string; campana: number };
  /** El día que se cerró el ciclo; null si sigue en curso. Cerrado, el precio es el que regía ese día. */
  cerrado?: string | null;
  cultivo: { id: string; nombre: string };
  ha: string;
  /** Por ha, de las labores cargadas. */
  gastado_ha: string;
  /** Labores con el costo incompleto: el gasto puede ser mayor. */
  incompletas: number;
  /** US$ por tonelada, de los valores de referencia: son del grano. */
  precio: string | null;
  flete: string | null;
  datos: DatosDelLote;
  guardada: ProyeccionGuardada | null;
  /** Lo que se cargó por ha desde que se guardó: puede estar contado también en lo que faltaba gastar. */
  cargado_despues: string | null;
  /** El de la hecha a mano. */
  resultado: ResultadoMargen | null;
}

export interface ListaCalculadoras {
  /** Los que tienen cultivo, juntos por grano. */
  lotes: Calculadora[];
  sin_cultivo: { id: string; nombre: string; campo: string }[];
  /** Las de los ciclos ya cerrados que tienen cuenta, primero el último que se cerró. Una respuesta vieja no las trae. */
  cerrados?: Calculadora[];
}

export interface DatosCalculadora extends ProyeccionGuardada {
  ciclo_id: string;
}

/** Lo que se espera de un cultivo, por ha: rindes en kg, lo demás en US$. Lo que el dueño no puso es lo predeterminado. */
export interface ReferenciaCultivo {
  cultivo: { id: string; nombre: string };
  /** Los tres o ninguno. */
  malo: string | null;
  normal: string | null;
  bueno: string | null;
  cosecha: string | null;
  /** De venta, por tonelada, y desde cuándo. */
  precio: string | null;
  precio_desde: string | null;
  /** Flete y comisión, por tonelada. */
  flete: string | null;
  /** De toda la campaña, sin la cosecha ni el alquiler. */
  gasto_total: string | null;
  /** null si el dueño todavía no puso los suyos. */
  vigente_desde: string | null;
}

export interface Referencias {
  cultivos: ReferenciaCultivo[];
}

export type DatosReferencia = Record<"malo" | "normal" | "bueno" | "cosecha" | "precio" | "flete" | "gasto_total", string | null>;

/** Cómo se trabaja un campo en una campaña. El que no está, está sin definir. */
export interface AlquilerCampo {
  campo_id: string;
  /** El año en que empieza: 2026 es la 2026/27. */
  campana: number;
  modo: TipoCampo;
  /** Kilos por ha o %, según el modo. */
  alquiler: string | null;
  /** El grano en que se pagan los kilos. */
  cultivo: { id: string; nombre: string } | null;
}

export interface Alquileres {
  /** La campaña de hoy. */
  campana: number;
  alquileres: AlquilerCampo[];
}

export interface DatosAlquiler {
  campana: number;
  modo: TipoCampo;
  alquiler: string | null;
  cultivo_id: string | null;
}

/** Las cargas de un lote (GET /api/lotes/{id}/historial): cada una trae el cuerpo de su listado. */
export type CargaDeLote =
  | { tipo: "lluvia"; fecha: string; lluvia: Lluvia }
  | { tipo: "labor"; fecha: string; labor: Labor }
  | { tipo: "desmonte"; fecha: string; desmonte: Desmonte }
  | { tipo: "silobolsa"; fecha: string; silobolsa: Silobolsa }
  | { tipo: "grano"; fecha: string; grano: CargaGrano };

/** Desde dónde se hizo: el administrador es el equipo, cuando corrige un dato (RF-42). */
export type OrigenAnulacion = Origen | "administrador";

// Uso de silobolsas, repuestos y otros (RF-19). Contrato: docs/api-panel.md, "Usos".

export interface DatosUso {
  fecha: string;
  producto_id: string;
  cantidad: string;
}

export interface Uso {
  id: string;
  fecha: string;
  producto: { id: string; nombre: string; categoria: CategoriaProducto; unidad: UnidadProducto; modelo: string | null; rodado: string | null };
  cantidad: string;
  /** El stock del producto hoy, ya descontado; puede ser negativo (RN-32). */
  stock: string;
  aviso: string | null;
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  /** El de una silobolsa armada va en false: se anula con ella. */
  puede_anular: boolean;
  /** La silobolsa de grano que se armó con esta vacía; null si el uso se cargó a mano. */
  silobolsa: { id: string; nombre: string } | null;
}

export interface ListaUsos {
  desde: string;
  hasta: string;
  usos: Uso[];
}

/** Quién anuló la carga, cuándo, desde dónde y por qué (RF-38). Solo le llega al dueño. */
export interface AnulacionCarga {
  anulada_en: string;
  anulada_por: Persona;
  origen: OrigenAnulacion | null;
  motivo: string | null;
}

export type TipoCargaHistorial = "labor" | "lluvia" | "gasoil" | "desmonte" | "compra" | "silobolsa" | "uso" | "grano";

/** Una carga del historial: el mismo cuerpo que en su listado y, si está anulada, los datos de la anulación. */
export type CargaHistorial = { fecha: string; anulacion?: AnulacionCarga } & (
  | { tipo: "labor"; labor: Labor }
  | { tipo: "lluvia"; lluvia: Lluvia }
  | { tipo: "gasoil"; gasoil: Combustible }
  | { tipo: "desmonte"; desmonte: Desmonte }
  | { tipo: "compra"; compra: Compra }
  | { tipo: "silobolsa"; silobolsa: Silobolsa }
  | { tipo: "uso"; uso: Uso }
  | { tipo: "grano"; grano: CargaGrano }
);

/** Los filtros del historial, como van a la API: lo que no está no filtra. */
export type FiltrosHistorial = {
  desde?: string;
  hasta?: string;
  tipo?: TipoCargaHistorial;
  lote?: string;
  persona?: string;
  anuladas?: "con" | "solo";
  ver?: "costo-incompleto";
};

export interface HistorialFiltrado {
  desde: string;
  hasta: string;
  /** Todas las que cumplen los filtros, no solo las de esta página. */
  total: number;
  cargas: CargaHistorial[];
  /** Para pedir la página que sigue; null en la última. */
  siguiente: string | null;
}

export interface PersonaHistorial {
  id: string;
  nombre: string | null;
  /** false si ya no tiene acceso: lo que cargó sigue en el historial. */
  activa: boolean;
}

export interface ListaPersonas {
  personas: PersonaHistorial[];
}

export interface DetalleLaborApi {
  labor: Labor;
  anulacion: AnulacionCarga | null;
  /** Si se editó: quién la había cargado primero y qué cambió la última vez. Falta en lo que se vio en una lista. */
  edicion?: EdicionLabor | null;
}

export interface EdicionLabor {
  cargada_por: Persona;
  cargada_en: string;
  cargada_desde: Origen;
  cambios: CambioLabor[];
}

/** Un dato de una labor antes y después de editarla, ya escrito para mostrar. null: no lo tenía o se sacó. */
export interface CambioLabor {
  dato: string;
  antes: string | null;
  despues: string | null;
}

export interface HistorialLote {
  lote: { id: string; campo_id: string; campo: string; nombre: string; ha_limpias: string; ha_monte: string; ha_totales: string; ciclo: CicloResumen | null; zonas_lluvia?: ZonasDeLote };
  desde: string;
  hasta: string;
  cargas: CargaDeLote[];
}

/** Lo que le falta a una labor para tener su costo completo (por ejemplo "el valor de referencia de Disco"). */
export interface PendienteGasto {
  labor_id: string;
  fecha: string;
  /** El nombre del tipo de labor, listo para mostrar. */
  tipo_labor: string;
  lote: { id: string; nombre: string };
  falta: string[];
}

/** Gasto de un tipo de labor; `total_ha_usd` es sobre las mismas ha que el total. */
export interface GastoPorLabor {
  tipo_labor: string;
  nombre: string;
  labores: number;
  total_usd: string;
  total_ha_usd: string | null;
  incompletas: number;
}

export interface DesmonteDeGasto { id: string; fecha: string; ha: string; costo_usd: string }

/** Gasto de un ciclo (GET /api/lotes/{id}/gasto): servicio e insumos de sus labores vigentes, en US$ (RN-10, RN-18). */
export interface GastoCiclo {
  id: string;
  nombre: string;
  estado: "en_preparacion" | "abierto" | "cerrado";
  lote?: { id: string; nombre: string; campo: string };
  cultivo: { id: string; nombre: string } | null;
  campana: number | null;
  fecha_inicio: string;
  fecha_cierre: string | null;
  servicios_usd: string;
  insumos_usd: string;
  embolsado_usd: string;
  total_usd: string;
  /** Sobre las ha limpias del ciclo; null con 0 ha. */
  total_ha_usd: string | null;
  /** El de los insumos, aparte: no está en el total. */
  iva?: Iva;
  ha_limpias: string;
  labores: number;
  /** Cuántas labores tienen el costo incompleto: el total puede ser mayor. */
  incompletas: number;
  por_labor: GastoPorLabor[];
  pendientes: PendienteGasto[];
  /** El desmonte no suma al gasto del lote (RN-18): viene aparte. */
  desmontes: DesmonteDeGasto[];
}

export interface GastoLote {
  lote: { id: string; campo: string; nombre: string };
  ciclos: GastoCiclo[];
}

/** Todos los ciclos de un grano en un año agrícola (GET /api/campanas/gasto, RF-39). */
export interface GastoCampana {
  cultivo: { id: string; nombre: string };
  campana: number;
  nombre: string;
  servicios_usd: string;
  insumos_usd: string;
  embolsado_usd: string;
  total_usd: string;
  total_ha_usd: string | null;
  /** El de los insumos, aparte: no está en el total. */
  iva?: Iva;
  ha_limpias: string;
  labores: number;
  incompletas: number;
  por_labor: GastoPorLabor[];
  /** No viene dentro del gasto del establecimiento. */
  ciclos?: GastoCiclo[];
}

/** Todo lo gastado en un año agrícola, del 1/5 al 30/4 (GET /api/establecimiento/gasto). Los desmontes suman; el gasoil no. */
export interface GastoEstablecimiento {
  campana: number;
  nombre: string;
  desde: string;
  hasta: string;
  produccion_usd: string;
  desmontes_usd: string;
  desmontes_ha: string;
  /** Lo usado de silobolsas, repuestos y otros, del establecimiento (RF-19). */
  usos_usd: string;
  usos: number;
  /** De esos, los que siguen sin precio: el total puede ser mayor. */
  usos_sin_precio: number;
  total_usd: string;
  /** Las ha de los ciclos con cultivo. */
  ha: string;
  /** Solo lo de los cultivos: lotes en preparación, desmontes y lo usado suman en el total pero no acá. */
  total_ha_usd: string | null;
  /** El de los insumos, aparte: no está en el total. */
  iva?: Iva;
  incompletas: number;
  pendientes: PendienteGasto[];
  campanas: GastoCampana[];
  en_preparacion: GastoCiclo[];
}

/** Lo gastado entre dos fechas (GET /api/gasto). Con lote, los desmontes vienen aparte y no suman. */
export interface GastoPeriodo {
  desde: string;
  hasta: string;
  lote: { id: string; nombre: string; campo: string } | null;
  servicios_usd: string;
  insumos_usd: string;
  embolsado_usd: string;
  labores_usd: string;
  desmontes_usd: string;
  /** Lo usado de silobolsas, repuestos y otros; con lote, en cero. */
  usos_usd: string;
  usos: number;
  /** De esos, los que siguen sin precio: el total puede ser mayor. */
  usos_sin_precio: number;
  total_usd: string;
  ha: string;
  total_ha_usd: string | null;
  /** El de los insumos, aparte: no está en el total. */
  iva?: Iva;
  labores: number;
  incompletas: number;
  por_labor: GastoPorLabor[];
  pendientes: PendienteGasto[];
  desmontes: DesmonteDeGasto[];
}

export interface Campo {
  id: string;
  nombre: string;
  archivado: boolean;
  lotes: Lote[];
  /** Una, dos o ninguna. Falta en lo guardado en el celular de antes. */
  zonas_lluvia?: ZonaLluvia[];
  /** Un punto en grados decimales, para el pronóstico. Null sin cargar; falta en lo guardado en el celular de antes. */
  ubicacion?: Ubicacion | null;
  ubicacion_heredada_de?: ZonaLluvia[];
}

export interface Ubicacion {
  latitud: string;
  longitud: string;
}

export interface ListaCampos {
  campos: Campo[];
}

export interface DatosLote {
  nombre?: string;
  ha_limpias?: string;
  ha_monte?: string;
  /** Las zonas de lluvia propias del lote; vacía, las del campo. */
  zonas_lluvia?: string[];
}

export interface ValorReferencia {
  valor: string | null;
  vigente_desde: string | null;
}

export interface ValoresReferencia {
  servicios: (ValorReferencia & { tipo_labor: { codigo: string; nombre: string } })[];
  /** El tanque y el caldo de cada equipo, para las órdenes del plaguero. Falta en lo guardado en el celular de antes. */
  equipos?: { equipo: EquipoOrden; nombre: string; tanque: string | null; caldo: string | null }[];
}

export interface CambioEquipo {
  equipo: EquipoOrden;
  tanque: string;
  caldo: string;
}

export type ConceptoValor = "servicio_labor" | "pulverizacion";

export interface CambioValor {
  concepto: ConceptoValor;
  tipo_labor?: string;
  valor: string;
}

// Productos y labores (docs/api-panel.md, "Productos y catálogo" y "Labores").

export type CategoriaProducto = "herbicida" | "insecticida" | "fungicida" | "coadyuvante" | "fertilizante" | "semilla" | "silobolsa" | "repuesto" | "otro";
export type TipoRepuesto = "cubierta" | "filtro" | "correa" | "otro";
/** Lo que un producto de repuesto lleva además (RF-19). */
export interface DatosRepuesto {
  tipo_repuesto?: TipoRepuesto | null;
  modelo?: string | null;
  rodado?: string | null;
}
export type UnidadProducto = "l" | "kg" | "bolsa" | "unidad" | "m";
/** Unidad en que se dice una dosis o cantidad: la del producto o, en semillas, kg o semillas por ha. */
export type UnidadInsumo = UnidadProducto | "semilla";

export interface ResultadoProducto {
  /** null si todavía no está en el establecimiento (viene del catálogo). */
  producto_id: string | null;
  catalogo_id: string | null;
  origen: "propio" | "catalogo";
  nombre: string;
  categoria: CategoriaProducto;
  unidad: UnidadProducto;
  cultivo: { id: string; nombre: string } | null;
  kg_por_bolsa: string | null;
  semillas_por_bolsa: number | null;
  /** Solo en repuestos. */
  modelo?: string | null;
  rodado?: string | null;
  /** Se omiten si el rol no ve costos (RB-18). */
  precio_usd?: string | null;
  precio_pendiente?: boolean;
}

/** Un producto del establecimiento con su stock (`GET /api/productos`). El stock es texto y puede ser negativo (RN-32). */
export interface ProductoConStock extends ResultadoProducto {
  stock: string;
}

/** Un renglón de una compra (RF-04). Sin costos (RB-18) no llegan los importes. */
export interface ItemCompra {
  /** `modelo` y `rodado`, solo en los repuestos: distinguen dos con el mismo nombre. */
  producto: { id: string | null; nombre: string; unidad: UnidadProducto; modelo?: string | null; rodado?: string | null };
  cantidad: string;
  /** Por unidad del producto y en la moneda de la compra. */
  precio_unitario?: string | null;
  /** El que se dijo, si traía el IVA adentro; `precio_unitario` va siempre sin IVA. */
  precio_con_iva?: string | null;
  precio_unitario_usd?: string | null;
  /** true si no se dijo precio y el renglón se valuó al de referencia. */
  precio_de_referencia?: boolean;
  /** Cómo queda el stock (en la revisión) o el de ahora (en la compra guardada). */
  stock: string;
  precio_promedio_usd?: string | null;
  /** Solo en la revisión: el precio de referencia de antes, para mostrar "pasa de US$ 4 a US$ 4,5". */
  referencia_anterior_usd?: string | null;
  /** Solo en la revisión: de dónde sale el producto (RB-19, RB-28); "existente", lo cargado como nuevo que ya estaba. */
  alta?: "catalogo" | "nuevo" | "existente" | null;
}

export interface Compra {
  id: string;
  fecha: string;
  moneda?: Moneda;
  proveedor: string | null;
  tipo_cambio?: string | null;
  monto_ars?: string | null;
  total_usd?: string;
  /** El total en pesos y el cambio de una factura que se cargó en dólares (RN-01). Es un dato: no entra en ninguna cuenta. */
  original?: { monto_ars: string; tipo_cambio: string; fuente: "factura" } | null;
  iva?: IvaCompra;
  items: ItemCompra[];
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
}

export interface ListaCompras {
  desde: string;
  hasta: string;
  total_usd?: string;
  iva?: IvaCompra;
  compras: Compra[];
}

/** Un renglón para mandar: un producto del establecimiento, uno del catálogo o uno nuevo (RB-19, RB-28). */
export interface ItemDatosCompra {
  producto_id?: string;
  catalogo_id?: string;
  nuevo?: { nombre: string; categoria: CategoriaProducto; unidad: UnidadProducto; cultivo_id?: string | null; kg_por_bolsa?: string | null } & DatosRepuesto;
  cantidad: string;
  precio_unitario?: string | null;
}

export interface DatosCompra {
  fecha: string;
  moneda?: Moneda;
  /** Si los precios traen el IVA adentro; sin decirlo, van sin IVA. */
  precios_con_iva?: boolean;
  proveedor?: string | null;
  items: ItemDatosCompra[];
}

export interface RevisionCompra {
  fecha: string;
  moneda?: Moneda;
  proveedor: string | null;
  tipo_cambio?: string | null;
  monto_ars?: string | null;
  total_usd?: string;
  iva?: IvaCompra;
  items: ItemCompra[];
  /** Un precio que se aleja más de 5 veces del promedio (RB-29): avisa y no frena la carga. */
  avisos: { producto: string; texto: string }[];
}

export interface DatosProducto extends DatosRepuesto {
  nombre: string;
  categoria: CategoriaProducto;
  unidad: UnidadProducto;
  precio_usd?: string | null;
  cultivo_id?: string | null;
  kg_por_bolsa?: string | null;
}

export interface InsumoCarga {
  producto_id: string | null;
  catalogo_id: string | null;
  dosis_ha: string | null;
  cantidad: string | null;
  unidad: UnidadInsumo;
}

/** Costo dicho en la carga. Nunca lleva tipo de cambio: en pesos la base usa el actual (RN-01, RN-16). */
export interface CostoRealCarga {
  importe: string;
  por: "ha" | "total";
  moneda: Moneda;
}

/** Como vuelve en una labor: con el tipo de cambio que se usó, para ver el original en pesos. */
export interface CostoReal extends CostoRealCarga {
  tipo_cambio: string | null;
}

/** Temporales de una labor cargada antes del 17/12/2026, solo para leer (RN-10). Sin importes si el rol no ve costos (RB-18). */
export interface TemporalesLabor {
  personas: number;
  dias: string;
  pago_dia?: string | null;
  moneda?: Moneda;
  tipo_cambio?: string | null;
  costo_usd?: string | null;
}

export interface DatosLabor {
  lote_id: string;
  fecha: string;
  tipo: string;
  ha: string;
  cultivo_id: string | null;
  /** En cm, opcional y solo en la siembra. */
  distancia_surcos_cm: string | null;
  /** Una siembra que se nombra "Resiembra": `tipo.nombre` ya viene así. */
  resiembra: boolean;
  /** Solo en la siembra, si hay. */
  notas: string | null;
  descripcion: string | null;
  contratado: boolean;
  costo_real: CostoRealCarga | null;
  insumos: InsumoCarga[];
}

/** Los datos de una labor ya cargada, todos. `mantener_costo`: no se tocó el costo, vale el que tenía (con `costo_real` en null). */
export interface DatosEdicion extends DatosLabor {
  mantener_costo: boolean;
}

/** La misma labor en varios lotes (RF-08): queda una carga por lote. Los totales se reparten según las ha. */
export interface DatosVariasLabores extends Omit<DatosLabor, "lote_id" | "ha"> {
  lotes: { lote_id: string; ha: string }[];
}

export interface CostosLabor {
  precio_servicio_ha_usd?: string | null;
  costo_servicio_usd: string | null;
  costo_insumos_usd: string;
  costo_total_usd: string;
  costo_total_ha_usd: string;
  costo_incompleto: boolean;
  iva?: Iva;
}

export interface TipoLaborResumen {
  codigo: string;
  nombre: string;
  equipo: Equipo | null;
}

export interface InsumoRevisado {
  producto: { id: string | null; catalogo_id: string | null; nombre: string; unidad: UnidadProducto };
  dosis_ha: string | null;
  unidad_dosis: UnidadInsumo;
  cantidad_producto: string;
  stock_despues: string;
  precio_unitario_usd?: string | null;
  costo_usd?: string | null;
}

export interface RevisionLabor {
  lote: { id: string; nombre: string; campo: string };
  fecha: string;
  tipo: TipoLaborResumen;
  ha: string;
  distancia_surcos_cm: string | null;
  /** Una siembra que se nombra "Resiembra": `tipo.nombre` ya viene así. */
  resiembra: boolean;
  /** Solo en la siembra, si hay. */
  notas: string | null;
  ciclo: { nombre: string; ha_limpias: string; nuevo: boolean };
  contratado: boolean;
  insumos: InsumoRevisado[];
  /** Se omite si el rol no ve costos. */
  costos?: CostosLabor;
  /** Lo dicho, con la parte de este lote si era un total; se omite si el rol no ve costos. */
  costo_real?: CostoReal | null;
  avisos: string[];
}

export interface RevisionEdicion extends RevisionLabor {
  cambios: CambioLabor[];
}

/** La revisión de una labor en varios lotes: una por lote, sin avisos propios, y los de todas juntos. */
export interface RevisionVarias {
  labores: RevisionLabor[];
  avisos: string[];
}

export interface LaboresCargadas {
  labores: Labor[];
  avisos: string[];
}

export interface Labor {
  id: string;
  fecha: string;
  lote: { id: string; nombre: string; campo: string };
  ciclo: { id: string; nombre: string; estado: "en_preparacion" | "abierto" | "cerrado" };
  tipo: TipoLaborResumen;
  ha: string;
  /** En cm; solo en una siembra, si se dijo. */
  distancia_surcos_cm: string | null;
  /** Una siembra que se nombra "Resiembra": `tipo.nombre` ya viene así. */
  resiembra: boolean;
  /** Solo en la siembra, si hay. */
  notas: string | null;
  descripcion: string | null;
  contratado: boolean;
  personal_propio: boolean;
  temporales: TemporalesLabor | null;
  insumos: {
    producto: { id: string; nombre: string; unidad: UnidadProducto };
    dosis_ha: string | null;
    /** La unidad en que se cargó, que es la de la dosis; el total va en la del producto (RN-13). */
    unidad_dosis: UnidadInsumo;
    cantidad_producto: string;
    precio_unitario_usd?: string | null;
    costo_usd?: string | null;
  }[];
  costos?: CostosLabor;
  costo_real?: CostoReal | null;
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
}

export interface ListaLabores {
  desde: string;
  hasta: string;
  labores: Labor[];
}
