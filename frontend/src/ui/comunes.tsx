import { useCallback, useEffect, useId, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useYo } from "../sesion";
import { Paisaje } from "./dibujos";
import { Icono } from "./iconos";
import { useCompu } from "./pantalla";
import type { Origen } from "./volver";

type TipoAviso = "atencion" | "ok" | "error";

/** `chico`: el que acompaña a un dato y no pide hacer nada, como el de la inversión térmica (30/12/2026). */
export function Aviso({ tipo, titulo, chico, children }: { tipo: TipoAviso; titulo?: string; chico?: boolean; children: ReactNode }) {
  // Los errores y las confirmaciones se anuncian a los lectores de pantalla.
  return (
    <div className={`aviso aviso--${tipo}${chico ? " aviso--chico" : ""}`} role={tipo === "error" ? "alert" : "status"}>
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
  /** Un estilo propio, por ejemplo "firme" (esquinas de 10 px, en el medio de la pantalla). */
  clase?: string;
}

/** Los diálogos a la vista, el de más arriba al final: solo ese atiende el teclado (la pregunta de salida puede ir encima de otro). */
const abiertos: symbol[] = [];

/** Diálogo que sube desde abajo, cómodo para el pulgar. Retiene el foco y al cerrar lo devuelve a quien lo abrió. */
export function Dialogo({ titulo, children, alCerrar, bloqueado = false, clase }: PropsDialogo) {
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
    const yo = Symbol();
    abiertos.push(yo);
    const tecla = (e: KeyboardEvent) => {
      if (abiertos.at(-1) !== yo) return;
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
      abiertos.splice(abiertos.indexOf(yo), 1);
      if (previo && document.contains(previo)) previo.focus();
    };
  }, []);

  return (
    <div className="fondo-dialogo" onClick={(e) => e.target === e.currentTarget && !bloqueado && alCerrar()}>
      <div className={clase ? `dialogo ${clase}` : "dialogo"} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} ref={ref}>
        <h2 id={id}>{titulo}</h2>
        {children}
      </div>
    </div>
  );
}

/**
 * Encabezado de una pantalla (26/12/2026): una franja verde finita, con el enlace para regresar (`volver`) al lado del
 * título y el detalle debajo. Si no hay a dónde volver, en la compu arriba va `donde` o el establecimiento; en
 * el celular solo lo ve quien tiene más de un establecimiento, para saber en cuál está. El `paisaje`, solo en Inicio.
 */
export function Encabezado({ titulo, detalle, volver, donde, paisaje = false }: {
  titulo: ReactNode; detalle?: ReactNode; volver?: Origen; donde?: string; paisaje?: boolean;
}) {
  const yo = useYo().data;
  const compu = useCompu();
  const establecimiento = yo?.establecimiento.nombre;
  const lugar = donde ?? (compu || (yo?.establecimientos ?? []).length > 1 ? establecimiento : "");
  return (
    <header className={`pantalla__encabezado${paisaje ? " pantalla__encabezado--paisaje" : ""}`}>
      <div className="pantalla__textos">
        {volver ? (
          <Link className="pantalla__volver" title="Volver" to={volver.a} state={volver.estado}>
            <Icono nombre="volver" tamano={compu ? 20 : 28} />
            {/* En el celular va solo la flecha, en la esquina: a dónde vuelve lo dice el lector de pantalla. */}
            <span className={compu ? undefined : "solo-lector"}>{volver.texto}</span>
          </Link>
        ) : lugar && <p className="pantalla__donde">{lugar}</p>}
        <h1>{titulo}</h1>
        {detalle && <p className="pantalla__detalle">{detalle}</p>}
      </div>
      {paisaje && <Paisaje />}
    </header>
  );
}

/** El lugar de lo que está por llegar, en renglones grises, para que la pantalla no salte. Lo que se anuncia es "Cargando…". */
export function Hueco({ alto = 3 }: { alto?: number }) {
  return (
    <span className="hueco" role="status">
      <span className="solo-lector">Cargando…</span>
      {Array.from({ length: alto }, (_, i) => <span key={i} aria-hidden="true" />)}
    </span>
  );
}

/**
 * Una pantalla que espera: renglones grises, igual que cada dato suelto (29/12/2026). El chimango queda solo para cuando se abre el panel
 * (EsperaInicial, en App.tsx).
 */
export const Cargando = () => <div className="cargando"><Hueco alto={6} /></div>;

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

/**
 * Cuando un formulario devuelve errores, lleva la vista al primero (el aviso de arriba o el campo con problema)
 * para que quien carga se entere de que no se guardó y por qué. Corre con cada juego nuevo de errores,
 * también si el mensaje es el mismo que la vez anterior.
 */
export function useIrAlError(errores: object) {
  useEffect(() => {
    if (Object.keys(errores).length === 0) return;
    // Sin los de un formulario escondido (Cargar compra tiene dos).
    const primero = [...document.querySelectorAll<HTMLElement>('.aviso--error, [aria-invalid="true"], .campo__error')].find((x) => !x.closest("[hidden]"));
    if (!primero) return;
    primero.scrollIntoView?.({ block: "center", behavior: "smooth" });
    if (primero.matches("input, select, textarea")) primero.focus({ preventScroll: true });
  }, [errores]);
}

/** Una de varias opciones a la vista: la elegida queda marcada. */
export function Opcion({ elegida, elegir, children }: { elegida: boolean; elegir: () => void; children: ReactNode }) {
  return <button type="button" className={`boton boton--chico${elegida ? " boton--elegido" : ""}`} aria-pressed={elegida} onClick={elegir}>{children}</button>;
}
