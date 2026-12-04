import { useState, type FormEvent } from "react";
import { ErrorApi } from "../api/cliente";
import type { CambioValor, ValorReferencia } from "../api/tipos";
import { useGuardarValores, useValores } from "../api/valores";
import { useYo } from "../sesion";
import { Aviso, Cargando, Encabezado, useUnaVez } from "../ui/comunes";
import { fechaCorta } from "../util/fechas";
import { esAmbiguo, formatearSinCeros, normalizarNumero } from "../util/numeros";

// Valores de referencia (RF-37, RN-29): lo que se usa solo al costear. Todos en US$. Los ve cualquiera; los cambia el
// dueño, y un cambio crea un valor nuevo que rige desde hoy (no se pisa el anterior).

interface Fila {
  clave: string;
  etiqueta: string;
  unidad: string;
  actual: ValorReferencia;
  cambio: (valor: string) => CambioValor;
}

/** Lo escrito normalizado, sin ceros de más, para saber si cambió respecto del valor vigente. */
function canonico(texto: string | null): string | null {
  const n = texto === null ? null : normalizarNumero(texto);
  return n === null ? null : n.includes(".") ? n.replace(/\.?0+$/, "") : n;
}

export function Valores() {
  const yo = useYo();
  const esDueno = yo.data?.rol === "dueno";
  const consulta = useValores();
  const guardar = useGuardarValores();
  const unaVez = useUnaVez();
  // Solo lo que la persona tocó: clave → texto escrito.
  const [escritos, setEscritos] = useState<Record<string, string>>({});
  const [errores, setErrores] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [listo, setListo] = useState(false);

  if (consulta.isPending) return <Cargando />;
  if (consulta.isError) {
    return (
      <Aviso tipo="error">
        {consulta.error.message}{" "}
        <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
      </Aviso>
    );
  }

  const v = consulta.data;
  const filas: Fila[] = [
    ...v.servicios.map((s): Fila => ({
      clave: `servicio:${s.tipo_labor.codigo}`,
      etiqueta: s.tipo_labor.nombre,
      unidad: "US$ por ha",
      actual: s,
      cambio: (valor) => ({ concepto: s.tipo_labor.codigo.startsWith("pulverizacion") ? "pulverizacion" : "servicio_labor", tipo_labor: s.tipo_labor.codigo, valor }),
    })),
    { clave: "pago_hora_temporal", etiqueta: "Pago por hora de temporales", unidad: "US$ por hora", actual: v.pago_hora_temporal, cambio: (valor) => ({ concepto: "pago_hora_temporal", valor }) },
    { clave: "horas_dia_temporal", etiqueta: "Horas por día de temporales", unidad: "horas", actual: v.horas_dia_temporal, cambio: (valor) => ({ concepto: "horas_dia_temporal", valor }) },
  ];

  const texto = (f: Fila) => escritos[f.clave] ?? (f.actual.valor === null ? "" : formatearSinCeros(f.actual.valor));

  function escribir(clave: string, valor: string) {
    setEscritos({ ...escritos, [clave]: valor });
    setErrores({ ...errores, [clave]: "" });
    setListo(false);
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setGeneral(null);
      setListo(false);
      const nuevos: Record<string, string> = {};
      const cambios: { fila: Fila; valor: string }[] = [];
      for (const f of filas) {
        const t = escritos[f.clave];
        if (t === undefined || !t.trim()) continue; // sin tocar o en blanco: no cambia
        if (esAmbiguo(t)) {
          nuevos[f.clave] = `¿${t.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.`;
          continue;
        }
        const n = normalizarNumero(t);
        if (n === null) {
          nuevos[f.clave] = "Escribí el valor, por ejemplo 45 o 12,5.";
          continue;
        }
        if (canonico(n) !== canonico(f.actual.valor)) cambios.push({ fila: f, valor: n });
      }
      setErrores(nuevos);
      if (Object.keys(nuevos).length) return;
      if (cambios.length === 0) return setGeneral("No cambiaste ningún valor.");
      try {
        await guardar.mutateAsync(cambios.map((c) => c.fila.cambio(c.valor)));
        setEscritos({});
        setListo(true);
      } catch (err) {
        // El backend marca el campo como "valores.<n>.valor": se lo lleva a la fila que se mandó en ese lugar.
        const m = err instanceof ErrorApi ? /^valores\.(\d+)\./.exec(err.campo ?? "") : null;
        const fila = m ? cambios[Number(m[1])]?.fila : undefined;
        if (fila && err instanceof Error) setErrores({ [fila.clave]: err.message });
        else setGeneral(err instanceof Error ? err.message : "No se pudo guardar.");
      }
    });
  }

  return (
    <>
      <Encabezado titulo="Valores de referencia" volver={{ a: "/configurar", texto: "Configurar" }} />
      <form className="hoja" onSubmit={enviar} noValidate aria-label="Valores de referencia">
        <p className="suave" style={{ marginTop: 0 }}>Se usan solos para costear cada labor. Un cambio rige desde hoy y no modifica los costos ya cargados.</p>
        {listo && <Aviso tipo="ok">Listo: los valores nuevos rigen desde hoy.</Aviso>}
        {general && <Aviso tipo="error">{general}</Aviso>}
        {filas.map((f) => {
          const id = `valor-${f.clave.replace(/\W+/g, "-")}`;
          const error = errores[f.clave];
          return (
            <div key={f.clave} className="campo">
              <label htmlFor={id}>{f.etiqueta}</label>
              {esDueno ? (
                <input id={id} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="Sin cargar" value={texto(f)}
                  onChange={(e) => escribir(f.clave, e.target.value)} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : `${id}-ayuda`} />
              ) : (
                <div id={id} className="campo__numero">{f.actual.valor === null ? "Sin cargar" : formatearSinCeros(f.actual.valor)}</div>
              )}
              <span id={`${id}-ayuda`} className="suave">
                {f.unidad}{f.actual.vigente_desde && ` · desde el ${fechaCorta(f.actual.vigente_desde)}`}
              </span>
              {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
            </div>
          );
        })}
        {esDueno ? (
          <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>
            {guardar.isPending ? "Guardando…" : "Guardar cambios"}
          </button>
        ) : (
          <p className="suave">Los cambia el dueño.</p>
        )}
      </form>
    </>
  );
}
