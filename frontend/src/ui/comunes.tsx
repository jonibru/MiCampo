import { useEffect, useId, useRef, type ReactNode } from "react";

type TipoAviso = "atencion" | "ok" | "error";

export function Aviso({ tipo, titulo, children }: { tipo: TipoAviso; titulo?: string; children: ReactNode }) {
  // Los errores y las confirmaciones se anuncian a los lectores de pantalla.
  return (
    <div className={`aviso aviso--${tipo}`} role={tipo === "error" ? "alert" : "status"}>
      {titulo && <div>{titulo}</div>}
      {children}
    </div>
  );
}

/** Diálogo que sube desde abajo, cómodo para el pulgar. */
export function Dialogo({ titulo, children, alCerrar }: { titulo: string; children: ReactNode; alCerrar: () => void }) {
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.focus();
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && alCerrar();
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [alCerrar]);
  return (
    <div className="fondo-dialogo" onClick={(e) => e.target === e.currentTarget && alCerrar()}>
      <div className="dialogo" role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} ref={ref}>
        <h2 id={id}>{titulo}</h2>
        {children}
      </div>
    </div>
  );
}

export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  return <p className="vacio" role="status">{texto}</p>;
}
