import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useCargarCombustible, useRevisarCombustible } from "../api/combustible";
import { ErrorApi, nuevaClave } from "../api/cliente";
import type { Combustible, DatosCombustible, Moneda } from "../api/tipos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, Encabezado, useIrAlError, useUnaVez } from "../ui/comunes";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, normalizarNumero } from "../util/numeros";
import { litros, precioDe } from "./Gasoil";

// Cargar gasoil (RF-45): fecha, litros y, si se quiere, el precio, por litro o el total de la factura, en pesos o en
// dólares. Revisar y guardar, como las lluvias: sin avisos se guarda directo. El precio es una nota: no suma a los costos,
// porque el de cada labor ya incluye el gasoil (decisión del 21/12/2026). Tampoco es stock.

type Cobro = "litro" | "total";
type Errores = { fecha?: string; litros?: string; precio?: string; general?: string };

/** El campo del formulario al que pertenece un error de validación del backend. */
const CAMPO_DE_ERROR: Record<string, keyof Errores> = { fecha: "fecha", litros: "litros", precio_litro: "precio", importe_total: "precio", moneda: "precio" };

export function CargarGasoil() {
  const [hecha, setHecha] = useState<Combustible | null>(null);
  // Cambia con "Cargar otro": el formulario arranca de cero.
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/gasoil", texto: "Gasoil" });
  const origen = useOrigen();

  return (
    <>
      <Encabezado titulo="Cargar gasoil" volver={volver} />
      <section className="hoja">
        {hecha ? (
          <div aria-label="Listo">
            <Aviso tipo="ok">
              Listo: {litros(hecha.litros)} el {fechaCorta(hecha.fecha)}{precioDe(hecha) ? ` (${precioDe(hecha)})` : ""}.
            </Aviso>
            <div className="botones">
              <Link className="boton" to="/gasoil" state={origen()}>Ver el gasoil cargado</Link>
              <button type="button" className="boton boton--principal" onClick={() => { setHecha(null); setVuelta(vuelta + 1); }}>Cargar otro</button>
            </div>
          </div>
        ) : (
          <FormGasoil key={vuelta} alGuardar={setHecha} />
        )}
      </section>
    </>
  );
}

function FormGasoil({ alGuardar }: { alGuardar: (c: Combustible) => void }) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  // null = "hoy", que se calcula al guardar: si la pantalla queda abierta y pasa la medianoche, sigue siendo hoy (RB-25).
  const [fechaElegida, setFechaElegida] = useState<string | null>(null);
  const fecha = fechaElegida ?? hoyAr;
  const [litrosTexto, setLitros] = useState("");
  const [cobro, setCobro] = useState<Cobro>("litro");
  const [importe, setImporte] = useState("");
  const [moneda, setMoneda] = useState<Moneda>("ARS");
  useMarcarCarga("gasoil", litrosTexto.trim() !== "" || importe.trim() !== "");
  const [errores, setErrores] = useState<Errores>({});
  useIrAlError(errores);
  const revisar = useRevisarCombustible();
  const cargar = useCargarCombustible();
  const ocupado = revisar.isPending || cargar.isPending;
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

  /** Lo escrito como número para mandar, o el error a mostrar si no se entiende. */
  function leer(texto: string, falta: string, ejemplo: string): { valor: string } | { error: string } {
    if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
    const valor = normalizarNumero(texto);
    return valor === null ? { error: `${falta}, por ejemplo ${ejemplo}.` } : { valor };
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setErrores({});
      const l = leer(litrosTexto, "Escribí los litros", "5000");
      if ("error" in l) return setErrores({ litros: l.error });
      // El precio es opcional; si se escribió algo, tiene que entenderse.
      const p = importe.trim() === "" ? { valor: null }
        : leer(importe, cobro === "litro" ? "Escribí el precio por litro" : "Escribí el total de la factura", cobro === "litro" ? "2050" : "10250000");
      if ("error" in p) return setErrores({ precio: p.error });
      const datos: DatosCombustible = {
        fecha: fechaElegida ?? hoy(), litros: l.valor, moneda,
        precio_litro: cobro === "litro" ? p.valor : null, importe_total: cobro === "total" ? p.valor : null,
      };
      try {
        // Mismas validaciones que el bot: primero se revisa; sin avisos, se guarda (decisión del 3/12).
        const r = await revisar.mutateAsync(datos);
        const aGuardar: DatosCombustible = { fecha: r.fecha, litros: r.litros, moneda: r.moneda, precio_litro: r.precio_litro, importe_total: r.importe_total };
        alGuardar(await cargar.mutateAsync({ datos: aGuardar, clave: claveDe(aGuardar) }));
        clave.current = null; // guardada: una carga igual después es otra
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar gasoil">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}

      <div className="campo">
        <fieldset>
          <legend>Fecha</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFechaElegida(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => setFechaElegida(ayer)}>Ayer</button>
          </div>
          <label htmlFor="gasoil-fecha" className="solo-lector">Fecha de la carga</label>
          <input
            id="gasoil-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)}
            aria-invalid={!!errores.fecha} aria-describedby={errores.fecha ? "gasoil-fecha-error" : undefined}
          />
        </fieldset>
        {errores.fecha && <span id="gasoil-fecha-error" className="campo__error">{errores.fecha}</span>}
      </div>

      <div className="campo">
        <label htmlFor="gasoil-litros">Litros</label>
        <input
          id="gasoil-litros" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0"
          value={litrosTexto} onChange={(e) => setLitros(e.target.value)}
          aria-invalid={!!errores.litros} aria-describedby={errores.litros ? "gasoil-litros-error" : undefined}
        />
        {errores.litros && <span id="gasoil-litros-error" className="campo__error">{errores.litros}</span>}
      </div>

      <div className="campo">
        <fieldset>
          <legend>Precio (opcional)</legend>
          <div className="opciones">
            <button type="button" className={`boton boton--chico${cobro === "litro" ? " boton--elegido" : ""}`} aria-pressed={cobro === "litro"} onClick={() => setCobro("litro")}>Por litro</button>
            <button type="button" className={`boton boton--chico${cobro === "total" ? " boton--elegido" : ""}`} aria-pressed={cobro === "total"} onClick={() => setCobro("total")}>Total de la factura</button>
          </div>
        </fieldset>
      </div>

      <div className="campo">
        <label htmlFor="gasoil-precio">{cobro === "litro" ? "Precio por litro" : "Total de la factura"}</label>
        <input
          id="gasoil-precio" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0"
          value={importe} onChange={(e) => setImporte(e.target.value)}
          aria-invalid={!!errores.precio} aria-describedby={errores.precio ? "gasoil-precio-ayuda gasoil-precio-error" : "gasoil-precio-ayuda"}
        />
        <span id="gasoil-precio-ayuda" className="campo__ayuda">Es solo para tenerlo anotado: no suma a los costos.</span>
        {errores.precio && <span id="gasoil-precio-error" className="campo__error">{errores.precio}</span>}
      </div>

      <div className="campo">
        <fieldset>
          <legend>En</legend>
          <div className="opciones">
            <button type="button" className={`boton boton--chico${moneda === "ARS" ? " boton--elegido" : ""}`} aria-pressed={moneda === "ARS"} onClick={() => setMoneda("ARS")}>Pesos</button>
            <button type="button" className={`boton boton--chico${moneda === "USD" ? " boton--elegido" : ""}`} aria-pressed={moneda === "USD"} onClick={() => setMoneda("USD")}>Dólares</button>
          </div>
        </fieldset>
      </div>

      <button type="submit" className="boton boton--principal" disabled={ocupado}>
        {ocupado ? "Guardando…" : "Guardar gasoil"}
      </button>
    </form>
  );
}
