import { useRef, useState } from "react";
import { useCargarCombustible, useCombustible, useRevisarCombustible } from "../../api/combustible";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import type { Combustible, DatosCombustible, TipoCombustible } from "../../api/tipos";
import { Aviso, useIrAlError, useUnaVez } from "../../ui/comunes";
import { hoy, sumarDias } from "../../util/fechas";
import { esAmbiguo, normalizarNumero } from "../../util/numeros";
import { comoQueda, litros, sinSigno } from "./comunes";

// Lo que comparten "Gasoil que trajeron" y la compra de gasoil: la fecha, los litros, cómo queda el saldo y el guardado.

export type Errores = { fecha?: string; litros?: string; precio?: string; proveedor?: string; general?: string };

/** El campo del formulario al que pertenece un error de validación del backend. */
const CAMPO_DE_ERROR: Record<string, keyof Errores> = {
  fecha: "fecha", litros: "litros", precio_litro: "precio", importe_total: "precio", moneda: "precio", precio_con_iva: "precio", proveedor: "proveedor",
};

/** Lo escrito como número para mandar, o el error a mostrar si no se entiende. */
export function leerNumero(texto: string, falta: string, ejemplo: string): { valor: string } | { error: string } {
  if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
  const valor = normalizarNumero(texto);
  return valor === null ? { error: `${falta}, por ejemplo ${ejemplo}.` } : { valor };
}

/** null = "hoy", que se calcula al guardar: si la pantalla queda abierta y pasa la medianoche, sigue siendo hoy (RB-25). */
export function useFechaCarga() {
  const [elegida, setElegida] = useState<string | null>(null);
  return { elegida, setElegida, alGuardar: () => elegida ?? hoy() };
}

/** Revisa y guarda con las mismas validaciones que el bot, con clave contra duplicados y una sola vez por toque. */
export function useGuardarGasoil(alGuardar: (c: Combustible) => void) {
  const [errores, setErrores] = useState<Errores>({});
  useIrAlError(errores);
  const revisar = useRevisarCombustible();
  const cargar = useCargarCombustible();
  const unaVez = useUnaVez();

  // Clave contra duplicados: la misma carga reintentada (por ejemplo, tras un corte) lleva la misma clave y el backend
  // no la carga dos veces. Va atada a los datos que se mandan; si cambian, es otra carga (RNF-01, RB-02).
  const clave = useRef<{ datos: string; clave: string } | null>(null);
  function claveDe(datos: DatosCombustible) {
    const firma = JSON.stringify(datos);
    if (clave.current?.datos !== firma) clave.current = { datos: firma, clave: nuevaClave() };
    return clave.current.clave;
  }

  function mostrarError(err: unknown) {
    const campo = err instanceof ErrorApi && err.codigo === "validacion" && err.campo ? CAMPO_DE_ERROR[err.campo] : undefined;
    if (campo && err instanceof ErrorApi) setErrores({ [campo]: err.message });
    else setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
  }

  /** `armar` lee el formulario al tocar Guardar: devuelve los datos o los errores a mostrar. */
  function guardar(armar: () => { datos: DatosCombustible } | { errores: Errores }) {
    void unaVez(async () => {
      const a = armar();
      if ("errores" in a) return setErrores(a.errores);
      setErrores({});
      try {
        // Sin costos, la revisión vuelve sin importes (RB-18): se completan con lo que escribió la persona.
        const { iva: _, ...revisado } = await revisar.mutateAsync(a.datos); // el IVA es para mostrar: no se manda
        const aGuardar: DatosCombustible = { ...a.datos, ...revisado };
        alGuardar(await cargar.mutateAsync({ datos: aGuardar, clave: claveDe(aGuardar) }));
        clave.current = null; // guardada: una carga igual después es otra
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  return { errores, guardar, ocupado: revisar.isPending || cargar.isPending };
}

export function CampoFecha({ id, rotulo, elegida, setElegida, error }: {
  id: string; rotulo: string; elegida: string | null; setElegida: (f: string | null) => void; error?: string;
}) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  const fecha = elegida ?? hoyAr;
  return (
    <div className="campo">
      <fieldset>
        <legend>Fecha</legend>
        <div className="opciones" style={{ marginBottom: "0.5rem" }}>
          <Eleccion elegido={fecha === hoyAr} alElegir={() => setElegida(null)}>Hoy</Eleccion>
          <Eleccion elegido={fecha === ayer} alElegir={() => setElegida(ayer)}>Ayer</Eleccion>
        </div>
        <label htmlFor={id} className="solo-lector">{rotulo}</label>
        <input id={id} type="date" value={fecha} max={hoyAr} onChange={(e) => setElegida(e.target.value)}
          aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined} />
      </fieldset>
      {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
    </div>
  );
}

export function CampoLitros({ id, valor, setValor, error }: { id: string; valor: string; setValor: (v: string) => void; error?: string }) {
  return (
    <div className="campo">
      <label htmlFor={id}>Litros</label>
      <input id={id} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={valor} onChange={(e) => setValor(e.target.value)}
        aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined} />
      {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
    </div>
  );
}

/** Un botón de una elección corta ("Hoy", "Por litro"): el elegido queda marcado. */
export function Eleccion({ elegido, alElegir, children }: { elegido: boolean; alElegir: () => void; children: string }) {
  return (
    <button type="button" className={`boton boton--chico${elegido ? " boton--elegido" : ""}`} aria-pressed={elegido} onClick={alElegir}>{children}</button>
  );
}

/** Cómo queda el saldo con lo que se está escribiendo; se actualiza solo. `deMas` cambia el botón a "Guardar igual". */
export function useComoQueda(tipo: TipoCombustible, litrosTexto: string) {
  const saldo = useCombustible().data?.saldo;
  const cuantos = normalizarNumero(litrosTexto);
  const conLitros = saldo && cuantos !== null && Number(cuantos) > 0 ? comoQueda(tipo, saldo.a_favor, cuantos) : null;
  const deMas = !!conLitros?.deMas;
  const sinLitros = saldo && tipo === "entrega" && cuantos === null
    ? Number(saldo.a_favor) > 0 ? `Tenés ${litros(saldo.a_favor)} a favor.`
      : Number(saldo.a_favor) < 0 ? `Ya trajeron ${litros(sinSigno(saldo.a_favor))} más de lo que figura comprado.` : "No tenés gasoil a favor."
    : null;
  const texto = conLitros?.texto ?? sinLitros;
  return { deMas, aviso: <div aria-live="polite">{texto && <Aviso tipo={deMas ? "atencion" : "ok"}>{texto}</Aviso>}</div> };
}
