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
  origen: Origen;
  creado_por: Persona;
  creado_en: string;
  puede_anular: boolean;
}

export interface ListaLluvias {
  desde: string;
  hasta: string;
  total_mm: string;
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

export type CodigoError =
  | "sin_sesion" | "sin_acceso" | "sin_permiso" | "no_existe" | "validacion" | "no_disponible" | "sin_conexion" | "servidor";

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
  costeo: "por_ha" | "temporales";
}

export interface Configuracion {
  equipos_pulverizacion: Equipo[];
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
}

export interface Campo {
  id: string;
  nombre: string;
  archivado: boolean;
  lotes: Lote[];
}

export interface ListaCampos {
  campos: Campo[];
}

export interface DatosLote {
  nombre?: string;
  ha_limpias?: string;
  ha_monte?: string;
}

export interface ValorReferencia {
  valor: string | null;
  vigente_desde: string | null;
}

export interface ValoresReferencia {
  servicios: (ValorReferencia & { tipo_labor: { codigo: string; nombre: string } })[];
  pago_hora_temporal: ValorReferencia;
  horas_dia_temporal: ValorReferencia;
}

export type ConceptoValor = "servicio_labor" | "pulverizacion" | "pago_hora_temporal" | "horas_dia_temporal";

export interface CambioValor {
  concepto: ConceptoValor;
  tipo_labor?: string;
  valor: string;
}
