import { useRef } from "react";
import { nuevaClave } from "../../api/cliente";
import { puedeVerTodo, useYo } from "../../sesion";
import { hoy, sumarDias } from "../../util/fechas";
import { leerNumero } from "../../util/numeros";

// Lo que comparten cargar una cosecha y sacar grano: la fecha, el acopio y los datos de una venta.

export type Errores = Partial<Record<string, string>>;

/**
 * Clave contra duplicados: la misma carga reintentada (por ejemplo, tras un corte) lleva la misma clave y el backend no la
 * carga dos veces. Va atada a los datos; si cambian, es otra carga (RNF-01, RB-02).
 */
export function useClaveDe() {
  const ultima = useRef<{ datos: string; clave: string } | null>(null);
  return (datos: unknown) => {
    const firma = JSON.stringify(datos);
    if (ultima.current?.datos !== firma) ultima.current = { datos: firma, clave: nuevaClave() };
    return ultima.current.clave;
  };
}

/** Lo que ata un control con su error y su ayuda. */
export const atar = (id: string, error?: string, ayuda = false) => ({
  id, "aria-invalid": !!error, "aria-describedby": [ayuda && `${id}-ayuda`, error && `${id}-error`].filter(Boolean).join(" ") || undefined,
});
export const ErrorDe = ({ id, error }: { id: string; error?: string }) => (error ? <span id={`${id}-error`} className="campo__error">{error}</span> : null);

export function CampoFecha({ id, fecha, elegir, error, etiqueta }: { id: string; fecha: string; elegir: (f: string | null) => void; error?: string; etiqueta: string }) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  return (
    <div className="campo">
      <fieldset>
        <legend>Fecha</legend>
        <div className="opciones" style={{ marginBottom: "0.5rem" }}>
          <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => elegir(null)}>Hoy</button>
          <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => elegir(ayer)}>Ayer</button>
        </div>
        <label htmlFor={id} className="solo-lector">{etiqueta}</label>
        <input {...atar(id, error)} type="date" value={fecha} max={hoyAr} onChange={(e) => elegir(e.target.value)} />
      </fieldset>
      <ErrorDe id={id} error={error} />
    </div>
  );
}

export function CampoNumero({ id, etiqueta, unidad, valor, cambiar, error, ayuda }: {
  id: string; etiqueta: string; unidad: string; valor: string; cambiar: (v: string) => void; error?: string; ayuda?: string;
}) {
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      <div className="con-unidad">
        <input {...atar(id, error, !!ayuda)} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={valor} onChange={(e) => cambiar(e.target.value)} />
        <span className="con-unidad__texto" aria-hidden="true">{unidad}</span>
      </div>
      {ayuda && <span id={`${id}-ayuda`} className="campo__ayuda">{ayuda}</span>}
      <ErrorDe id={id} error={error} />
    </div>
  );
}

export const ACOPIO_NUEVO = "nuevo";

/** Uno de los acopios ya usados o el nombre de otro. Sin ninguno cargado, se escribe directo. */
export function CampoAcopio({ id, etiqueta, acopios, elegido, elegir, nombre, escribir, error }: {
  id: string; etiqueta: string; acopios: { id: string; nombre: string }[]; elegido: string; elegir: (v: string) => void; nombre: string; escribir: (v: string) => void; error?: string;
}) {
  const nuevo = acopios.length === 0 || elegido === ACOPIO_NUEVO;
  return (
    <div className="campo">
      <label htmlFor={acopios.length ? id : `${id}-nombre`}>{etiqueta}</label>
      {acopios.length > 0 && (
        <select {...atar(id, error)} value={elegido} onChange={(e) => elegir(e.target.value)}>
          <option value="">Elegí…</option>
          {acopios.map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)}
          <option value={ACOPIO_NUEVO}>Otro…</option>
        </select>
      )}
      {nuevo && (
        <>
          {acopios.length > 0 && <label htmlFor={`${id}-nombre`} className="solo-lector">Nombre del acopio</label>}
          <input {...atar(`${id}-nombre`, acopios.length ? undefined : error)} autoComplete="off" maxLength={60} placeholder="Por ejemplo: Unión Agrícola" value={nombre} onChange={(e) => escribir(e.target.value)} style={acopios.length ? { marginTop: "0.5rem" } : undefined} />
        </>
      )}
      <ErrorDe id={acopios.length ? id : `${id}-nombre`} error={error} />
    </div>
  );
}

export interface Venta { comprador: string; precio: string; condicion2: boolean }
export const VENTA_VACIA: Venta = { comprador: "", precio: "", condicion2: false };

/** El precio puede faltar: se pone cuando se sepa. Solo lo ve quien ve todo (RB-18). */
export function CamposVenta({ id, venta, cambiar, errores }: { id: string; venta: Venta; cambiar: (v: Venta) => void; errores: { precio?: string; comprador?: string } }) {
  const yo = useYo();
  return (
    <>
      <div className="campo">
        <label htmlFor={`${id}-comprador`}>A quién (opcional)</label>
        <input {...atar(`${id}-comprador`, errores.comprador)} autoComplete="off" maxLength={120} value={venta.comprador} onChange={(e) => cambiar({ ...venta, comprador: e.target.value })} />
        <ErrorDe id={`${id}-comprador`} error={errores.comprador} />
      </div>
      {!!yo.data && puedeVerTodo(yo.data) && (
        <CampoNumero id={`${id}-precio`} etiqueta="Precio (opcional)" unidad="US$ por t" valor={venta.precio} cambiar={(precio) => cambiar({ ...venta, precio })} error={errores.precio}
          ayuda="Si todavía no se sabe, dejalo vacío y ponelo después." />
      )}
      <div className="campo">
        <label style={{ display: "flex", alignItems: "center", gap: "0.625rem", minHeight: "var(--toque)" }}>
          <input type="checkbox" checked={venta.condicion2} onChange={(e) => cambiar({ ...venta, condicion2: e.target.checked })} style={{ width: "1.5rem", height: "1.5rem" }} />
          Condición 2
        </label>
      </div>
    </>
  );
}

/** Los datos de la venta para mandar, o el error del precio. */
export function leerVenta(v: Venta): { error: string } | { precio_t: string | null; condicion: number; comprador: string | null } {
  const precio = v.precio.trim() === "" ? { ok: null } : leerNumero(v.precio, "Escribí el precio, por ejemplo 350.");
  return "error" in precio ? precio : { precio_t: precio.ok, condicion: v.condicion2 ? 2 : 1, comprador: v.comprador.trim() || null };
}
