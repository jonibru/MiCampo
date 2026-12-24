import { useEffect, useState } from "react";

/** El ancho desde el que el panel se ve como en la compu: las opciones arriba y dos columnas (igual que en estilos.css). */
export const COMPU = "(min-width: 900px)";

/** Si se está en la compu. Lo que cambia de orden o de lugar (el menú, Inicio) se dibuja en el orden en que se lee, también para el teclado. */
export function useCompu(): boolean {
  const [si, setSi] = useState(() => window.matchMedia?.(COMPU).matches ?? false);
  useEffect(() => {
    const m = window.matchMedia?.(COMPU);
    if (!m) return;
    const mirar = () => setSi(m.matches);
    mirar();
    m.addEventListener("change", mirar);
    return () => m.removeEventListener("change", mirar);
  }, []);
  return si;
}
