import { useCallback, useEffect, useId, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Icono } from "./iconos";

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

interface PropsDialogo {
  titulo: string;
  children: ReactNode;
  alCerrar: () => void;
  /** Mientras algo está en curso (por ejemplo, anulando), no se cierra con Escape ni tocando el fondo. */
  bloqueado?: boolean;
}

/** Diálogo que sube desde abajo, cómodo para el pulgar. Retiene el foco y al cerrar lo devuelve a quien lo abrió. */
export function Dialogo({ titulo, children, alCerrar, bloqueado = false }: PropsDialogo) {
  const id = useId();
  const ref = useRef<HTMLDivElement>(null);
  // Lo último recibido, sin volver a correr el efecto en cada dibujo (si no, el foco saltaría mientras se escribe).
  const cerrar = useRef(alCerrar);
  cerrar.current = alCerrar;
  const trabado = useRef(bloqueado);
  trabado.current = bloqueado;

  useEffect(() => {
    const previo = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const tecla = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !trabado.current) cerrar.current();
      if (e.key === "Tab" && ref.current) {
        // El foco no se escapa del diálogo.
        const enfocables = ref.current.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled), textarea, select, [href]");
        if (enfocables.length === 0) return;
        const primero = enfocables[0];
        const ultimo = enfocables[enfocables.length - 1];
        if (e.shiftKey && (document.activeElement === primero || document.activeElement === ref.current)) {
          e.preventDefault();
          ultimo.focus();
        } else if (!e.shiftKey && document.activeElement === ultimo) {
          e.preventDefault();
          primero.focus();
        }
      }
    };
    window.addEventListener("keydown", tecla);
    return () => {
      window.removeEventListener("keydown", tecla);
      if (previo && document.contains(previo)) previo.focus();
    };
  }, []);

  return (
    <div className="fondo-dialogo" onClick={(e) => e.target === e.currentTarget && !bloqueado && alCerrar()}>
      <div className="dialogo" role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} ref={ref}>
        <h2 id={id}>{titulo}</h2>
        {children}
      </div>
    </div>
  );
}

/**
 * Encabezado de una pantalla sobre el fondo verde. Con `volver`, un enlace arriba para regresar (por ejemplo, a
 * Configurar). El contenido va después, en una o varias `.hoja` blancas.
 */
export function Encabezado({ titulo, saludo, detalle, volver }: { titulo: string; saludo?: string; detalle?: string; volver?: { a: string; texto: string } }) {
  return (
    <header className="pantalla__encabezado">
      {volver && (
        <Link className="pantalla__volver" to={volver.a}>
          <Icono nombre="volver" tamano={22} />{volver.texto}
        </Link>
      )}
      {saludo && <div className="pantalla__saludo">{saludo}</div>}
      <h1>{titulo}</h1>
      {detalle && <p className="pantalla__detalle">{detalle}</p>}
    </header>
  );
}

export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  return <p className="vacio" role="status">{texto}</p>;
}

/**
 * Freno inmediato contra el doble toque: el estado de React llega tarde si se toca dos veces muy rápido.
 * Devuelve una función que corre la acción solo si no hay otra en curso.
 */
export function useUnaVez(): (accion: () => Promise<void>) => Promise<void> {
  const enCurso = useRef(false);
  return useCallback(async (accion) => {
    if (enCurso.current) return;
    enCurso.current = true;
    try {
      await accion();
    } finally {
      enCurso.current = false;
    }
  }, []);
}
