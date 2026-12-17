import { useState, type FormEvent } from "react";
import { ErrorApi } from "../api/cliente";
import type { CambioValor, ValorReferencia } from "../api/tipos";
import { useGuardarValores, useValores } from "../api/valores";
import { useYo } from "../sesion";
import { Aviso, Cargando, Encabezado, useUnaVez } from "../ui/comunes";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { fechaCorta } from "../util/fechas";
import { esAmbiguo, formatearSinCeros, normalizarNumero } from "../util/numeros";
import { useVolver } from "../ui/volver";

// Valores de referencia (RF-37, RN-29): lo que se usa solo al costear; los servicios van en US$ por ha. El pago por día
// de los temporales se sacó del panel (16/12/2026): se estudia trabajar solo con la carpida manual y su costo, sin
// modelar a los temporales (docs/tareas-piloto.md). Los ve cualquiera; los cambia el dueño, y un cambio crea un valor nuevo que rige
// desde hoy (no se pisa el anterior).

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

/** Para un campo que se edita: sin punto de miles (si no, "30.000" se confundiría con 30), "12.50" → "12,5". */
function paraEditar(valor: string): string {
  return canonico(valor)?.replace(".", ",") ?? valor;
}

export function Valores() {
  const volver = useVolver({ a: "/mas", texto: "Más" });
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
  // Cambios escritos sin guardar: no se pierden sin preguntar al salir (critique del 14/12/2026, F1).
  useMarcarCarga("valores", Object.keys(escritos).length > 0);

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
  ];
  const vigente = (f: Fila) => f.actual.valor;

  const texto = (f: Fila) => escritos[f.clave] ?? (vigente(f) === null ? "" : paraEditar(vigente(f)!));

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
        if (canonico(n) !== canonico(vigente(f))) cambios.push({ fila: f, valor: n });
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
      <Encabezado titulo="Valores de referencia" volver={volver} />
      <form onSubmit={enviar} noValidate aria-label="Valores de referencia">
        <section className="hoja" aria-label="Servicios">
            <p className="suave" style={{ marginTop: 0 }}>Se usan solos para costear cada labor. Un cambio rige desde hoy y no modifica los costos ya cargados.</p>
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
                    <div id={id} className="campo__numero">{vigente(f) === null ? "Sin cargar" : formatearSinCeros(vigente(f)!)}</div>
                  )}
                  <span id={`${id}-ayuda`} className="suave">
                    {f.unidad}
                    {f.actual.vigente_desde && ` · desde el ${fechaCorta(f.actual.vigente_desde)}`}
                  </span>
                  {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
                </div>
              );
            })}
        </section>
        <section className="hoja">
        {/* El resultado va junto al botón: el formulario es largo y arriba no se vería (critique del 14/12/2026, F2). */}
        {listo && <Aviso tipo="ok">Listo: los valores nuevos rigen desde hoy.</Aviso>}
        {general && <Aviso tipo="error">{general}</Aviso>}
        {esDueno ? (
          <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>
            {guardar.isPending ? "Guardando…" : "Guardar cambios"}
          </button>
        ) : (
          <p className="suave">Los cambia el dueño.</p>
        )}
        </section>
      </form>
    </>
  );
}
