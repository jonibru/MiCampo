/** Para comparar lo que se escribe: sin tildes, sin mayúsculas y sin espacios de más. */
export const sinTildes = (t: string): string => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();

/** Si `texto` tiene todas las palabras de lo buscado, en cualquier orden: "molino casa" encuentra "Lote molino, Campo Casa". */
export function coincide(texto: string, buscado: string): boolean {
  const donde = sinTildes(texto);
  return sinTildes(buscado).split(/\s+/).every((palabra) => donde.includes(palabra));
}
