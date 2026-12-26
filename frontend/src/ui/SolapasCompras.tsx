import { Link, useLocation } from "react-router-dom";

const PANTALLAS = [["/compras", "Compras"], ["/gasoil", "Gasoil"]] as const;

/** Compras y Gasoil son una sola entrada en Más (26/12/2026): se pasa de una a la otra sin salir, y "volver" no cambia. */
export function SolapasCompras() {
  const { pathname, state } = useLocation();
  return (
    <nav className="solapas" aria-label="Compras y gasoil">
      {PANTALLAS.map(([a, texto]) => (
        <Link key={a} to={a} state={state} replace className={`boton${pathname === a ? " boton--elegido" : ""}`} aria-current={pathname === a ? "page" : undefined}>{texto}</Link>
      ))}
    </nav>
  );
}
