/** Íconos de trazo. Siempre decorativos: el texto va al lado o en aria-label. */
const TRAZOS = {
  inicio: <path d="M3 11L12 3L21 11V21H15V15H9V21H3Z" />,
  historial: <path d="M4 11a8 8 0 1 1 2 7M4 4v7h6M12 7v5l3 2" />,
  mas: <path d="M4 12h16M12 4v16" />,
  /** El buscador: una lupa. */
  buscar: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5L21 21" /></>,
  seguir: <path d="M9 5L16 12L9 19" />,
  volver: <path d="M15 5l-7 7 7 7" />,
  /** Se despliega una lista (el nombre del establecimiento, con varios). */
  abajo: <path d="M6 9l6 6 6-6" />,
  /** Filtrar una lista: un embudo. */
  filtrar: <path d="M4 5h16l-6.2 7.4V19l-3.6-2v-4.6z" />,
  /** Sacar un filtro. */
  cerrar: <path d="M6 6l12 12M18 6L6 18" />,
  /** El elegido de una lista. */
  listo: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  labor: <><circle cx="7" cy="16" r="4" /><circle cx="18" cy="17" r="3" /><path d="M7 12V6h6l2 6h3a2 2 0 0 1 2 2v1M11 16h4M13 6v6" /></>,
  lluvia: <path d="M6 15C0 15 1 6 7 7C9 0 19 3 18 9C24 8 24 15 18 15M9 14L7 19M14 14L12 19M18 18L17 21" />,
  /** Análisis: comparar lotes. */
  analisis: <path d="M3 20H22M4 15L10 9L14 13L21 5M15 5H21V11" />,
  campo: <path d="M2 20h20L18 6H6L2 20zM5.5 15h13M8 10h8M12 6v14" />,
  precio: <><path d="M3 12V4h8l10 10-8 8L3 12z" /><circle cx="7.5" cy="8.5" r="1.5" /></>,
  dolar: <path d="M12 2v20M17 5H10a3.5 3.5 0 0 0 0 7h4a3.5 3.5 0 0 1 0 7H7" />,
  /** Cuentas de rendimiento: una calculadora. */
  calculadora: <><rect x="5" y="3" width="14" height="18" rx="2" /><path d="M8.5 7h7M8.5 12h.01M12 12h.01M15.5 12h.01M8.5 16.5h.01M12 16.5h.01M15.5 16.5h.01" /></>,
  producto: <><path d="M4 8l8-4 8 4v8l-8 4-8-4V8z" /><path d="M4 8l8 4 8-4M12 12v8" /></>,
  /** "Más" en la barra: tres puntos (el "+" es del botón Cargar). */
  puntos: <><circle cx="5" cy="12" r="1.4" /><circle cx="12" cy="12" r="1.4" /><circle cx="19" cy="12" r="1.4" /></>,
  /** Lotes: un campo dividido en parcelas. */
  lotes: <path d="M3 4H21V20H3ZM10 4V20M10 11H21" />,
  /** Gasoil: bidón con su pico. */
  gasoil: <><path d="M5 8l3-4h8a2 2 0 0 1 2 2v14H5V8z" /><path d="M9 4v3M18 9l2-1v6" /><path d="M9 13h5" /></>,
  /** Desmonte: un árbol y el suelo limpio al lado. */
  desmonte: <><path d="M7 21V12M7 12a4 4 0 1 1 0-8 4 4 0 0 1 0 8z" /><path d="M2 21h20M14 17h7" /></>,
  /** Compra: una bolsa con su manija. */
  compra: <><path d="M5 8h14l-1.2 12.2a1 1 0 0 1-1 .8H7.2a1 1 0 0 1-1-.8L5 8z" /><path d="M9 11V6a3 3 0 0 1 6 0v5" /></>,
  /** Cosecha: una espiga. */
  cosecha: <path d="M12 21V9M12 9c0-3 1.6-5 0-7-1.6 2 0 4 0 7ZM12 14c-3.5 0-5-1.6-5-4.5 3 0 5 1.6 5 4.5ZM12 14c3.5 0 5-1.6 5-4.5-3 0-5 1.6-5 4.5ZM12 19c-3.5 0-5-1.6-5-4.5 3 0 5 1.6 5 4.5ZM12 19c3.5 0 5-1.6 5-4.5-3 0-5 1.6-5 4.5Z" />,
  /** Silobolsa: la bolsa larga apoyada en el suelo. */
  silobolsa: <path d="M2 19h20M3.5 19v-4a7 7 0 0 1 7-7h6a4 4 0 0 1 4 4v7M8 8.6V19M13 8v11" />,
  /** Siembra: un brote que sale de la tierra. */
  siembra: <><path d="M12 21v-8M5 21h14" /><path d="M12 13c0-4 3-6.5 7-6.5 0 4-3 6.5-7 6.5z" /><path d="M12 16c0-3-2.2-5-6-5 0 3 2.2 5 6 5z" /></>,
  /** Aplicación o fumigación: la barra del pulverizador con sus gotas. */
  pulverizacion: <><path d="M3 5h18M6 5v3M12 5v3M18 5v3" /><path d="M6 11c-1.1 1.7-1.5 2.4-1.5 3.1a1.5 1.5 0 0 0 3 0c0-.7-.4-1.4-1.5-3.1zM12 11c-1.1 1.7-1.5 2.4-1.5 3.1a1.5 1.5 0 0 0 3 0c0-.7-.4-1.4-1.5-3.1zM18 11c-1.1 1.7-1.5 2.4-1.5 3.1a1.5 1.5 0 0 0 3 0c0-.7-.4-1.4-1.5-3.1z" /><path d="M9 18.5v.5M15 18.5v.5" /></>,
} as const;

export type NombreIcono = keyof typeof TRAZOS;

export function Icono({ nombre, tamano = 26 }: { nombre: NombreIcono; tamano?: number }) {
  return (
    <svg width={tamano} height={tamano} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" data-icono={nombre}>
      {TRAZOS[nombre]}
    </svg>
  );
}
