/** Íconos de trazo, de los prototipos (docs/prototipos). Siempre decorativos: el texto va al lado o en aria-label. */
const TRAZOS = {
  configurar: <><path d="M4 7h10M18 7h2M4 17h4M12 17h8" /><circle cx="16" cy="7" r="2" /><circle cx="10" cy="17" r="2" /></>,
  inicio: <path d="M3 11l9-8 9 8M5 10v10h14V10" />,
  historial: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 4v4h4M12 8v4l3 2" /></>,
  mas: <path d="M12 5v14M5 12h14" />,
  seguir: <path d="M9 6l6 6-6 6" />,
  volver: <path d="M15 6l-6 6 6 6" />,
  labor: <><circle cx="7" cy="16" r="4" /><circle cx="18" cy="17" r="3" /><path d="M7 12V6h6l2 6h3a2 2 0 0 1 2 2v1M11 16h4M13 6v6" /></>,
  lluvia: <path d="M7 15a4 4 0 0 1 0-8 5 5 0 0 1 9.6 1.5A3.5 3.5 0 0 1 17 15zM8 18l-1 3M12 18l-1 3M16 18l-1 3" />,
  campo: <path d="M2 20h20L18 6H6L2 20zM5.5 15h13M8 10h8M12 6v14" />,
  precio: <><path d="M3 12V4h8l10 10-8 8L3 12z" /><circle cx="7.5" cy="8.5" r="1.5" /></>,
  producto: <><path d="M4 8l8-4 8 4v8l-8 4-8-4V8z" /><path d="M4 8l8 4 8-4M12 12v8" /></>,
} as const;

export type NombreIcono = keyof typeof TRAZOS;

export function Icono({ nombre, tamano = 26 }: { nombre: NombreIcono; tamano?: number }) {
  return (
    <svg width={tamano} height={tamano} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {TRAZOS[nombre]}
    </svg>
  );
}
