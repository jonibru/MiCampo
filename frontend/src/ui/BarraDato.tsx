import type { CSSProperties, ReactNode } from "react";

/** Un renglón con su barra debajo: qué es, cuánto (siempre escrito) y la barra contra el mayor de la lista. */
export function BarraDato({ titulo, dato, nota, valor, mayor, clase = "" }: {
  titulo: ReactNode; dato: ReactNode; nota?: ReactNode; valor: number; mayor: number; clase?: string;
}) {
  const parte = mayor > 0 ? Math.max(0, Math.min(100, (valor / mayor) * 100)) : 0;
  return (
    <div className="barra-dato">
      <span className="barra-dato__cabeza"><b>{titulo}</b><b className="numero">{dato}</b></span>
      <span className={`medidor ${clase}`.trim()} aria-hidden="true"><span style={{ "--parte": `${parte}%` } as CSSProperties} /></span>
      {nota && <small>{nota}</small>}
    </div>
  );
}
