import { useEffect, useRef, useState, type FormEvent } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { useHacerOrden, useOrden, useRevisarHecha } from "../../api/ordenes";
import type { CostoRealCarga, DatosOrdenHecha, Moneda, Orden } from "../../api/tipos";
import { useMarcarCarga, useSalirAlGuardar } from "../../ui/cargaEnCurso";
import { Aviso, Cargando, Encabezado, useIrAlError, useUnaVez } from "../../ui/comunes";
import { ElegirFecha } from "../../ui/ElegirFecha";
import { CampoNumero, paraEscribir, useDesdeArriba } from "../../ui/ordenes";
import { useVolver } from "../../ui/volver";
import { hoy } from "../../util/fechas";
import { formatearSinCeros, leerNumero, multiplicarTextos } from "../../util/numeros";
import { CostoDicho } from "../labores/FormLabor";

// "Marcar como hecha" (mejoras de diciembre, punto B): carga la labor de la orden por la operación de siempre, que descuenta
// el stock y toma los costos en la misma transacción (RNF-01). La pantalla es la revisión: se ve lo que se descuenta, con
// los mismos avisos que al cargar una labor, y se corrige lo que haya sido distinto.

type Errores = Record<string, string>;
const CAMPOS_CON_LUGAR = new Set(["fecha", "ha", "costo_real.importe"]);

export function MarcarHecha() {
  const { id = "" } = useParams();
  const consulta = useOrden(id);
  const volver = useVolver({ a: `/ordenes/${id}`, texto: consulta.data?.nombre ?? "Orden" });
  const { state } = useLocation();
  useDesdeArriba();

  // Recién hecha (acá, por el bot o por otra persona) o una que ya no está: lo dice la pantalla de la orden.
  const o = consulta.data;
  return (
    <>
      <Encabezado titulo="Marcar como hecha" detalle={o && `${o.nombre} · ${o.lote.nombre}`} volver={volver} />
      {o?.estado === "hecha" || (!o && consulta.isError) ? <IrALaOrden a={`/ordenes/${id}`} vino={volver.a === `/ordenes/${id}` && !!state} />
        : o ? <FormHecha orden={o} /> : <Cargando />}
    </>
  );
}

/** Si se vino de la orden se vuelve a ella, para que no quede dos veces en el historial; si no, reemplaza a esta pantalla. */
function IrALaOrden({ a, vino }: { a: string; vino: boolean }) {
  const navegar = useNavigate();
  const salir = useSalirAlGuardar();
  const ir = useRef(() => {});
  ir.current = () => salir(() => { if (vino) navegar(-1); else navegar(a, { replace: true }); });
  const fue = useRef(false);
  useEffect(() => {
    if (fue.current) return;
    fue.current = true;
    ir.current();
  }, []);
  return <Cargando />;
}

function FormHecha({ orden: o }: { orden: Orden }) {
  const revisar = useRevisarHecha();
  const hacer = useHacerOrden();
  const unaVez = useUnaVez();
  const [fechaElegida, setFecha] = useState<string | null>(null); // null = hoy (RB-25)
  const [haEscrita, setHa] = useState<string | null>(null);
  const [dosisEscritas, setDosis] = useState<Record<string, string>>({});
  const [corrigiendo, setCorrigiendo] = useState(false);
  const [importe, setImporte] = useState("");
  const [por, setPor] = useState<"ha" | "total">("ha");
  const [moneda, setMoneda] = useState<Moneda>("USD");
  const [fallo, setFallo] = useState<{ firma: string; errores: Errores } | null>(null);
  // Lo que contestó el backend sobre lo que está puesto: vale solo mientras no cambie nada.
  const [revision, setRevision] = useState<{ firma: string; avisos: string[] } | null>(null);
  const clave = useRef<{ firma: string; clave: string } | null>(null);
  useMarcarCarga("labor", fechaElegida !== null || haEscrita !== null || Object.keys(dosisEscritas).length > 0 || importe.trim() !== "");

  const esDron = o.equipo.codigo === "dron";
  const ha = haEscrita ?? paraEscribir(o.ha);
  const haLeida = leerNumero(ha, "Escribí las ha, por ejemplo 80 o 12,5.");
  const insumos = o.insumos.map((i) => {
    const texto = dosisEscritas[i.producto.id] ?? paraEscribir(i.dosis_ha);
    const dosis = leerNumero(texto, "Escribí la dosis, por ejemplo 2,5.");
    const total = "ok" in dosis && "ok" in haLeida ? multiplicarTextos([dosis.ok, haLeida.ok], 3) : null;
    return { ...i.producto, texto, dosis, total: total && `${formatearSinCeros(total)} ${i.producto.unidad}` };
  });

  function armar(): { datos: DatosOrdenHecha } | { errores: Errores } {
    const e: Errores = {};
    if ("error" in haLeida) e.ha = haLeida.error;
    insumos.forEach((i, n) => { if ("error" in i.dosis) e[`insumos.${n}.dosis_ha`] = i.dosis.error; });
    let costo_real: CostoRealCarga | null = null;
    if (esDron && importe.trim()) {
      const i = leerNumero(importe, "Escribí el importe, por ejemplo 12 o 12,5.");
      if ("error" in i) e["costo_real.importe"] = i.error;
      else costo_real = { importe: i.ok, por, moneda };
    }
    if (Object.keys(e).length > 0 || "error" in haLeida) return { errores: e };
    return {
      datos: {
        fecha: fechaElegida ?? hoy(), ha: haLeida.ok, costo_real,
        insumos: insumos.map((i) => ({ producto_id: i.id, dosis_ha: "ok" in i.dosis ? i.dosis.ok : "" })),
      },
    };
  }

  const armado = armar();
  const datos = "datos" in armado ? armado.datos : null;
  const firma = JSON.stringify(datos ?? [ha, dosisEscritas, importe]);
  const errores: Errores = fallo?.firma === firma ? fallo.errores : {};
  const vigente = revision?.firma === firma ? revision : null;
  useIrAlError(errores);

  function mostrarError(err: unknown) {
    const campo = err instanceof ErrorApi && err.campo && (CAMPOS_CON_LUGAR.has(err.campo) || /^insumos\.\d+\./.test(err.campo)) ? err.campo : "general";
    if (campo.startsWith("insumos.")) setCorrigiendo(true);
    setFallo({ firma, errores: { [campo]: err instanceof Error ? err.message : "No se pudo guardar." } });
  }

  // Los avisos (stock en negativo, costo incompleto) se piden solos cuando se deja de escribir. Si no llegan, no se dice
  // nada acá: al tocar "Cargar la labor" se vuelven a pedir.
  const preguntar = useRef(revisar.mutateAsync);
  preguntar.current = revisar.mutateAsync;
  const conDatos = datos !== null;
  useEffect(() => {
    if (!conDatos) return;
    let sigue = true;
    const espera = setTimeout(() => {
      preguntar.current({ id: o.id, datos: JSON.parse(firma) as DatosOrdenHecha })
        .then((r) => { if (sigue) setRevision({ firma, avisos: r.avisos }); }, () => {});
    }, 400);
    return () => { sigue = false; clearTimeout(espera); };
  }, [firma, conDatos, o.id]);

  function enviar(ev: FormEvent) {
    ev.preventDefault();
    void unaVez(async () => {
      if (!datos) {
        const e = "errores" in armado ? armado.errores : {};
        if (Object.keys(e).some((k) => k.startsWith("insumos."))) setCorrigiendo(true);
        return setFallo({ firma, errores: e });
      }
      try {
        // Nada se carga con un aviso que la persona no llegó a ver: si recién aparece, se toca de nuevo.
        if (!vigente) {
          const { avisos } = await revisar.mutateAsync({ id: o.id, datos });
          setRevision({ firma, avisos });
          if (avisos.length > 0) return;
        }
        if (clave.current?.firma !== firma) clave.current = { firma, clave: nuevaClave() };
        await hacer.mutateAsync({ id: o.id, datos, clave: clave.current.clave });
        // Quedó hecha: MarcarHecha lleva a la orden.
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  const ocupado = hacer.isPending;
  return (
    <form onSubmit={enviar} noValidate aria-label="Marcar como hecha" className="pasos">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      <div>
        <ElegirFecha titulo="¿Cuándo se hizo?" id="hecha-fecha" etiqueta="Fecha de la labor" elegida={fechaElegida} poner={setFecha} error={errores.fecha} />
        <fieldset className="hoja seccion">
          <legend className="seccion__titulo paso">¿Cuántas hectáreas?</legend>
          <CampoNumero id="hecha-ha" etiqueta="Hectáreas aplicadas" unidad="ha" valor={ha} poner={setHa} error={errores.ha} ultimo />
        </fieldset>
        {esDron && (
          <section className="hoja seccion" aria-label="Servicio">
            <h2 className="seccion__titulo paso">Servicio</h2>
            <CostoDicho etiqueta="Cuánto costó (opcional)" importe={importe} setImporte={setImporte} por={por} setPor={setPor} moneda={moneda} setMoneda={setMoneda}
              error={errores["costo_real.importe"]} ayuda="Si lo dejás vacío se usa el precio de referencia." />
          </section>
        )}
      </div>
      <div>
        <section className="hoja seccion" aria-label="Lo que se descuenta">
          <h2 className="seccion__titulo paso">Lo que se descuenta</h2>
          {corrigiendo ? insumos.map((i, n) => (
            <div key={i.id} className="insumo">
              <CampoNumero id={`hecha-dosis-${n}`} etiqueta={i.nombre} aclaracion={i.unidad === "l" ? "en litros por ha" : "en kilos por ha"} unidad={`${i.unidad}/ha`} valor={i.texto}
                poner={(t) => setDosis({ ...dosisEscritas, [i.id]: t })} error={errores[`insumos.${n}.dosis_ha`]} ayuda={i.total ? `${i.total} en total` : undefined} ultimo />
            </div>
          )) : (
            <>
              <ul className="lista" aria-label="Productos que se descuentan">
                {insumos.map((i) => (
                  <li key={i.id} className="lista__item">
                    <div>
                      <div className="lista__principal">{i.nombre}</div>
                      <div className="lista__secundario">{"ok" in i.dosis ? formatearSinCeros(i.dosis.ok) : i.texto} {i.unidad}/ha</div>
                    </div>
                    <span className="lista__principal numero">{i.total}</span>
                  </li>
                ))}
              </ul>
              <button type="button" className="boton boton--chico" style={{ margin: "0.5rem 0 1rem" }} onClick={() => setCorrigiendo(true)}>Corregir dosis</button>
            </>
          )}
          {vigente && vigente.avisos.length > 0 && <Aviso tipo="atencion"><ul>{vigente.avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
          <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Cargando…" : "Cargar la labor"}</button>
        </section>
      </div>
    </form>
  );
}
