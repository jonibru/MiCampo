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
}
