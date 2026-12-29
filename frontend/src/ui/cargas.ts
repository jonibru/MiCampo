import type { TipoCarga } from "./cargaEnCurso";
import type { NombreIcono } from "./iconos";

/** Lo que abre "Cargar"; el buscador también lo encuentra. */
export interface Carga { tipo: TipoCarga; a: string; titulo: string; detalle: string; icono: NombreIcono }

export const CARGAS: Carga[] = [
  { tipo: "labor", a: "/labores/nueva", titulo: "Labor", detalle: "Siembra, pulverización, carpida", icono: "labor" },
  { tipo: "orden", a: "/ordenes/nueva", titulo: "Orden para el plaguero", detalle: "Qué va en cada tachada, para mandarle", icono: "pulverizacion" },
  { tipo: "cosecha", a: "/cosecha/nueva", titulo: "Cosecha", detalle: "Cuánto salió de un lote y a dónde fue", icono: "cosecha" },
  { tipo: "lluvia", a: "/lluvias", titulo: "Lluvia", detalle: "Milímetros del día", icono: "lluvia" },
  { tipo: "gasoil", a: "/gasoil/nuevo", titulo: "Gasoil que trajeron", detalle: "Litros que llegaron o retiraste", icono: "gasoil" },
  { tipo: "compra", a: "/compras/nueva", titulo: "Compra", detalle: "Insumos o gasoil que compraste", icono: "compra" },
  { tipo: "silobolsa", a: "/silobolsas/nueva", titulo: "Silobolsa", detalle: "Una que ya estaba llena, sin cargar la cosecha", icono: "silobolsa" },
  { tipo: "uso", a: "/usos/nuevo", titulo: "Uso de insumo", detalle: "Silobolsas, repuestos y otros que usaste", icono: "producto" },
];
