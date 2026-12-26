import { useCallback, useEffect, useId, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useYo } from "../sesion";
import { Paisaje } from "./dibujos";
import { Icono } from "./iconos";
import { useCompu } from "./pantalla";
import type { Origen } from "./volver";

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

/** Los diálogos a la vista, el de más arriba al final: solo ese atiende el teclado (la pregunta de salida puede ir encima de otro). */
const abiertos: symbol[] = [];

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
      <div className="dialogo" role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} ref={ref}>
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
          <Link className="pantalla__volver" to={volver.a} state={volver.estado}>
            <Icono nombre="volver" tamano={20} />{volver.texto}
          </Link>
        ) : lugar && <p className="pantalla__donde">{lugar}</p>}
        <h1>{titulo}</h1>
        {detalle && <p className="pantalla__detalle">{detalle}</p>}
      </div>
      {paisaje && <Paisaje />}
    </header>
  );
}

/**
 * Mientras se espera: un chimango que carga soja en la tolva de un camión (pedido del 14/12/2026), con el texto abajo. El dibujo es
 * decorativo; lo que se anuncia es el texto. Con "reducir movimiento" queda quieto.
 */
export function Cargando({ texto = "Cargando…" }: { texto?: string }) {
  // Id propio: puede haber dos a la vez (por ejemplo, labores y lluvias en el Historial).
  const recorte = `tolva-${useId().replace(/:/g, "")}`;
  return (
    <div className="cargando" role="status">
      <svg className="cargando__dibujo" viewBox="0 0 160 80" width="192" height="96" aria-hidden="true" focusable="false">
        <defs>
          <clipPath id={recorte}><path d="M44 28h80l-6 28H50z" /></clipPath>
        </defs>
        {/* Chimango: tubo inclinado con el sinfín que gira, pata y boca que cae sobre la tolva */}
        <line x1="22" y1="74" x2="30" y2="48" className="cargando__pata" />
        <line x1="4" y1="74" x2="58" y2="12" className="cargando__tubo" />
        <line x1="4" y1="74" x2="58" y2="12" className="cargando__sinfin" />
        <path d="M56 10l7 3-3 9h-5z" className="cargando__boca" />
        {/* Tolva horizontal: se va llenando de soja */}
        <path d="M44 28h80l-6 28H50z" className="cargando__fondo-tolva" />
        <g clipPath={`url(#${recorte})`}>
          <rect x="40" y="28" width="90" height="28" className="cargando__soja" />
        </g>
        {/* Granos que caen de la boca a la tolva */}
        <circle cx="58" cy="24" r="2.6" className="cargando__grano" />
        <circle cx="60" cy="24" r="2.6" className="cargando__grano cargando__grano--2" />
        <circle cx="57" cy="24" r="2.6" className="cargando__grano cargando__grano--3" />
        <path d="M44 28h80l-6 28H50z" className="cargando__tolva" />
        <line x1="42" y1="28" x2="126" y2="28" className="cargando__borde" />
        {/* Camión adelante: chasis, cabina con su ventana y ruedas */}
        <line x1="48" y1="61" x2="154" y2="61" className="cargando__borde" />
        <path d="M126 61V38a5 5 0 0 1 5-5h12l11 13v15z" className="cargando__cabina" />
        <path d="M132 38h10l7 8h-17z" className="cargando__ventana" />
        <circle cx="60" cy="66" r="6" className="cargando__rueda" />
        <circle cx="75" cy="66" r="6" className="cargando__rueda" />
        <circle cx="112" cy="66" r="6" className="cargando__rueda" />
        <circle cx="145" cy="66" r="6" className="cargando__rueda" />
      </svg>
      <span>{texto}</span>
    </div>
  );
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
