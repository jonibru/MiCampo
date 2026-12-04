import { useState, type FormEvent } from "react";
import { ErrorApi } from "../api/cliente";
import type { CambioValor, Moneda, ValorPagoDia, ValorReferencia } from "../api/tipos";
import { useGuardarValores, useValores } from "../api/valores";
import { useYo } from "../sesion";
import { Aviso, Cargando, Encabezado, useUnaVez } from "../ui/comunes";
import { ElegirMoneda } from "../ui/moneda";
import { fechaCorta } from "../util/fechas";
import { esAmbiguo, formatearSinCeros, normalizarNumero } from "../util/numeros";

// Valores de referencia (RF-37, RN-29): lo que se usa solo al costear. Los servicios van en US$; el pago por día de
// los temporales, en pesos (por defecto) o en US$, y la base lo pasa a US$ al guardarlo con el tipo de cambio actual,
// que nunca se pide (RN-01, RN-16). Los ve cualquiera; los cambia el dueño, y un cambio crea un valor nuevo que rige
// desde hoy (no se pisa el anterior).

interface Fila {
  clave: string;
  etiqueta: string;
  /** La unidad según la moneda (la elegida o, si no tiene, US$). */
  unidad: (moneda: Moneda) => string;
  actual: ValorReferencia;
  /** Solo el pago por día: la moneda en que se cargó (null si nunca). */
  pagoDia?: ValorPagoDia;
  cambio: (valor: string, moneda: Moneda) => CambioValor;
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
  // Moneda elegida para el pago por día, si se tocó.
  const [monedaElegida, setMonedaElegida] = useState<Moneda | null>(null);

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
      unidad: () => "US$ por ha",
      actual: s,
      cambio: (valor) => ({ concepto: s.tipo_labor.codigo.startsWith("pulverizacion") ? "pulverizacion" : "servicio_labor", tipo_labor: s.tipo_labor.codigo, valor }),
    })),
    {
      clave: "pago_dia_temporal", etiqueta: "Pago por día de temporales", actual: v.pago_dia_temporal, pagoDia: v.pago_dia_temporal,
      unidad: (m) => `${m === "ARS" ? "Pesos" : "US$"} por día y por persona`,
      cambio: (valor, moneda) => ({ concepto: "pago_dia_temporal", valor, moneda }),
    },
  ];
  const monedaPago: Moneda = monedaElegida ?? v.pago_dia_temporal.moneda ?? "ARS";
  const monedaDe = (f: Fila): Moneda => (f.pagoDia ? monedaPago : "USD");

  const texto = (f: Fila) => escritos[f.clave] ?? (f.actual.valor === null ? "" : paraEditar(f.actual.valor));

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
        const cambioMoneda = !!f.pagoDia && f.actual.valor !== null && monedaPago !== f.pagoDia.moneda;
        // Cambiar solo la moneda del pago cambia el valor: se manda el mismo número en la otra moneda.
        const t = escritos[f.clave] ?? (cambioMoneda ? paraEditar(f.actual.valor!) : undefined);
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
        if (cambioMoneda || canonico(n) !== canonico(f.actual.valor)) cambios.push({ fila: f, valor: n });
      }
      setErrores(nuevos);
      if (Object.keys(nuevos).length) return;
      if (cambios.length === 0) return setGeneral("No cambiaste ningún valor.");
      try {
        await guardar.mutateAsync(cambios.map((c) => c.fila.cambio(c.valor, monedaDe(c.fila))));
        setEscritos({});
        setMonedaElegida(null);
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
              {f.pagoDia && esDueno && (
                <ElegirMoneda moneda={monedaPago} etiqueta="Moneda del pago por día" poner={(m) => { setMonedaElegida(m); setListo(false); }} />
              )}
              <span id={`${id}-ayuda`} className="suave">
                {f.unidad(f.pagoDia && !esDueno ? (f.pagoDia.moneda ?? "USD") : monedaDe(f))}
                {f.actual.vigente_desde && ` · desde el ${fechaCorta(f.actual.vigente_desde)}`}
                {f.pagoDia?.moneda === "ARS" && f.pagoDia.valor_usd !== null && f.pagoDia.tipo_cambio !== null &&
                  ` · se usa US$ ${formatearSinCeros(f.pagoDia.valor_usd)} (dólar a $ ${formatearSinCeros(f.pagoDia.tipo_cambio)} al cargarlo)`}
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
