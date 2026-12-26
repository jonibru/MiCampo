import { useState, type FormEvent } from "react";
import { useParams } from "react-router-dom";
import { ErrorApi } from "../../api/cliente";
import { falloSinDatos } from "../../api/consultas";
import { useCalculadora, useGuardarCalculadora } from "../../api/proyecciones";
import type { Calculadora, TipoCampo } from "../../api/tipos";
import { puedeVerTodo, useYo } from "../../sesion";
import { useMarcarCarga } from "../../ui/cargaEnCurso";
import { Aviso, Cargando, Encabezado, Opcion, useIrAlError, useUnaVez } from "../../ui/comunes";
import { AvisoIncompletas } from "../../ui/gasto";
import { conSigno, enumerar, SIN_PERMISO_MARGEN } from "../../ui/margen";
import { CampoNumero, paraEscribir, useDesdeArriba } from "../../ui/ordenes";
import { useVolver } from "../../ui/volver";
import { calcularMargen } from "../../util/margen";
import { esAmbiguo, formatearImporte, formatearSinCeros, leerNumero, multiplicarTextos } from "../../util/numeros";
import { DatosLote } from "./DatosLote";
import { solapaInicial, Solapas } from "./partes";

// La calculadora de un lote (mejoras de diciembre, punto 2): qué deja con un rinde malo, uno normal y uno bueno. En dos solapas
// (26/12/2026): con los datos del lote, sin escribir nada (DatosLote), y hecha a mano, donde lo que se cambia vale solo para esa
// cuenta. La hecha a mano se calcula acá mientras se escribe, igual que en el backend (util/margen.ts), y se guarda lo que se puso, no el resultado. Es una
// estimación: no cambia costos ni stock. La prueba cualquiera que vea todo; la guarda solo el dueño (RB-18).

export function CalculadoraLote() {
  const { id = "" } = useParams();
  const yo = useYo();
  const volver = useVolver({ a: "/cuanto-me-deja", texto: "Todos los lotes" });
  const veTodo = !!yo.data && puedeVerTodo(yo.data);
  const consulta = useCalculadora(id, veTodo);
  const c = consulta.data;
  useDesdeArriba();
  return (
    <>
      <Encabezado titulo="¿Cuánto me deja?" detalle={c ? `${c.lote.nombre} · ${c.ciclo.nombre} · ${formatearSinCeros(c.ha)} ha` : undefined} volver={volver} />
      {!veTodo ? (
        <Aviso tipo="atencion">{SIN_PERMISO_MARGEN}</Aviso>
      ) : consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          {!(consulta.error instanceof ErrorApi && consulta.error.estado === 404) && (
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          )}
        </Aviso>
      ) : !c ? (
        <section className="hoja"><p style={{ margin: 0 }}>Este lote todavía no tiene cultivo: se le pone al cargar la siembra.</p></section>
      ) : <Cuentas key={c.ciclo.id} calculadora={c} esDueno={yo.data!.rol === "dueno"} />}
    </>
  );
}

function Cuentas({ calculadora: c, esDueno }: { calculadora: Calculadora; esDueno: boolean }) {
  const [solapa, setSolapa] = useState(solapaInicial(c));
  return (
    <>
      <Solapas elegida={solapa} elegir={setSolapa} />
      {solapa === "datos" && <DatosLote calculadora={c} esDueno={esDueno} />}
      {/* Sigue montada al pasar a la otra, para no perder lo escrito. */}
      <Numeros calculadora={c} esDueno={esDueno} oculta={solapa !== "a_mano"} />
    </>
  );
}

// Lo que se escribe -------------------------------------------------------------------------------------------------

const RINDES = ["malo", "normal", "bueno"] as const;

/** Cada número: cómo se nombra si falta, qué se dice al guardar sin él y con cuántos decimales lo guarda la base. */
const NUMEROS = {
  malo: { nombre: "el rinde malo", falta: "Falta el rinde malo.", decimales: 2 },
  normal: { nombre: "el rinde normal", falta: "Falta el rinde normal.", decimales: 2 },
  bueno: { nombre: "el rinde bueno", falta: "Falta el rinde bueno.", decimales: 2 },
  precio: { nombre: "el precio de venta", falta: "Falta el precio de venta.", decimales: 4 },
  flete: { nombre: "el flete y comisión", falta: "Falta el flete y comisión. Si no pagás, poné 0.", decimales: 4 },
  falta_gastar: { nombre: "lo que falta gastar", falta: "Falta lo que queda por gastar. Si no queda nada, poné 0.", decimales: 4 },
  gastos_a_mano: { nombre: "el gasto de toda la campaña", falta: "Falta el gasto por ha.", decimales: 4 },
  cosecha: { nombre: "la cosecha", falta: "Falta la cosecha. Si no cuesta nada, poné 0.", decimales: 4 },
  alquiler: { nombre: "el alquiler", falta: "Falta el alquiler.", decimales: 2 },
} as const;
type Numero = keyof typeof NUMEROS;
type Formulario = Record<Numero, string> & { campo: TipoCampo | null; aMano: boolean };
type Errores = Partial<Record<Numero | "campo" | "general", string>>;
const SIN_ERRORES: Errores = {};

const CAMPOS: { valor: TipoCampo; texto: string }[] = [
  { valor: "propio", texto: "Propio" }, { valor: "alquilado_kg", texto: "Alquilado en kilos" }, { valor: "alquilado_pct", texto: "Alquilado en %" },
];

/** Lo que se guardó o, si nunca se guardó, los datos del lote para arrancar. */
function loGuardado({ precio, flete, datos: d, guardada: g, cultivo }: Calculadora): Formulario {
  const t = (n: string | null | undefined) => (n ? paraEscribir(n) : "");
  // Los kilos de otro grano no son kilos de este: se ponen a mano.
  const a = d.alquiler?.modo === "alquilado_kg" && d.alquiler.cultivo?.id !== cultivo.id ? null : d.alquiler;
  const { malo, normal, bueno, falta_gastar, cosecha } = g ?? d;
  return {
    malo: t(malo), normal: t(normal), bueno: t(bueno), precio: t(g ? g.precio : precio), flete: t(g ? g.flete : flete), falta_gastar: t(falta_gastar),
    gastos_a_mano: t(g?.gastos_a_mano), cosecha: t(cosecha), alquiler: t(g ? g.alquiler : a?.alquiler), campo: g ? g.campo : a?.modo ?? null, aMano: !!g?.gastos_a_mano,
  };
}

function Numeros({ calculadora: c, esDueno, oculta }: { calculadora: Calculadora; esDueno: boolean; oculta: boolean }) {
  const guardar = useGuardarCalculadora(c.lote.id);
  const unaVez = useUnaVez();
  // Solo lo que la persona tocó: si mientras tanto llega algo nuevo del servidor, no pisa lo escrito.
  const [cambios, setCambios] = useState<Partial<Formulario>>({});
  const [fallo, setFallo] = useState<{ errores: Errores; f: Formulario; cambios: Partial<Formulario>; delServidor?: boolean } | null>(null);
  const [listo, setListo] = useState(false);
  const guardado = loGuardado(c);
  const f: Formulario = { ...guardado, ...cambios };
  useMarcarCarga("calculadora", esDueno && (Object.keys(cambios) as (keyof Formulario)[]).some((k) => f[k] !== guardado[k]));
  useIrAlError(fallo?.errores ?? SIN_ERRORES);

  function cambiar(nuevo: Partial<Formulario>) {
    setCambios({ ...cambios, ...nuevo });
    setListo(false);
  }

  const gasto: Numero = f.aMano ? "gastos_a_mano" : "falta_gastar";
  const alquilado = f.campo === "alquilado_kg" || f.campo === "alquilado_pct";
  const pedidos: Numero[] = ["precio", "flete", gasto, "cosecha", ...(alquilado ? ["alquiler" as const] : [])];
  const leer = (k: Numero) => leerNumero(f[k], f[k].trim() ? "Escribí un número, por ejemplo 120 o 12,5." : NUMEROS[k].falta);
  /** Para la cuenta: redondeado como lo guarda la base; null si no es un número de cero o más. */
  const valor = (k: Numero): string | null => {
    const n = leer(k);
    return "ok" in n && !n.ok.startsWith("-") ? multiplicarTextos([n.ok], NUMEROS[k].decimales) : null;
  };
  const faltan = [...pedidos.filter((k) => valor(k) === null).map((k): string => NUMEROS[k].nombre), ...(f.campo ? [] : ["si el campo es propio o alquilado"])];
  const cuenta = faltan.length > 0 ? null : calcularMargen({
    precio: valor("precio")!, flete: valor("flete")!, gastos: f.aMano ? [valor("gastos_a_mano")!] : [c.gastado_ha, valor("falta_gastar")!],
    cosecha: valor("cosecha")!, campo: f.campo!, alquiler: alquilado ? valor("alquiler") : null,
  });
  const minimo = cuenta?.paraNoPerder() ?? null;
  /** El error de guardar vale hasta que se toca ese dato; el del servidor puede ser por otro, así que hasta que se toca algo. */
  const alGuardar = (k: keyof Errores) =>
    fallo && (fallo.cambios === cambios || (!fallo.delServidor && k !== "general" && fallo.f[k] === f[k])) ? fallo.errores[k] : undefined;
  /** Un punto que puede ser de miles se avisa en el momento: la cuenta queda esperando y si no, no se sabría por qué. */
  const errorDe = (k: Numero) => alGuardar(k) ?? (esAmbiguo(f[k]) ? (leer(k) as { error: string }).error : undefined);

  function enviar(ev: FormEvent) {
    ev.preventDefault();
    if (!esDueno) return;
    void unaVez(async () => {
      setListo(false);
      const nuevos: Errores = {};
      const n = {} as Record<Numero, string>;
      for (const k of [...RINDES, ...pedidos]) {
        const leido = leer(k);
        if ("ok" in leido) n[k] = leido.ok;
        else nuevos[k] = leido.error;
      }
      if (!f.campo) nuevos.campo = "Elegí si el campo es propio o alquilado.";
      if (Object.keys(nuevos).length > 0) return setFallo({ errores: nuevos, f, cambios });
      try {
        await guardar.mutateAsync({
          ciclo_id: c.ciclo.id, malo: n.malo, normal: n.normal, bueno: n.bueno, precio: n.precio, flete: n.flete, falta_gastar: n.falta_gastar ?? null,
          gastos_a_mano: n.gastos_a_mano ?? null, cosecha: n.cosecha, campo: f.campo!, alquiler: n.alquiler ?? null,
        });
        setCambios({});
        setFallo(null);
        setListo(true);
      } catch (err) {
        const campo = err instanceof ErrorApi && err.campo && (err.campo in NUMEROS || err.campo === "campo") ? (err.campo as Numero) : "general";
        setFallo({ errores: { [campo]: err instanceof Error ? err.message : "No se pudo guardar." }, f, cambios, delServidor: true });
      }
    });
  }

  const numero = (k: Numero, etiqueta: string, aclaracion: string, unidad: string, descripto?: string) => (
    <CampoNumero id={`margen-${k}`} etiqueta={etiqueta} aclaracion={aclaracion} unidad={unidad} valor={f[k]} poner={(t) => cambiar({ [k]: t })} error={errorDe(k)} descripto={descripto} />
  );
  const importes = (calcular: (rinde: string) => string) => RINDES.map((k) => {
    const rinde = valor(k);
    return <Importe key={k} importe={cuenta && rinde !== null ? calcular(rinde) : null} />;
  });

  return (
    <form hidden={oculta} onSubmit={enviar} noValidate aria-label="Hecho a mano" className="dos-columnas margen">
      <section className="hoja" aria-label="Los tres rindes">
        <h2 className="hoja__titulo" id="margen-rindes">Si el rinde es</h2>
        <table className="escenarios" aria-labelledby="margen-rindes">
          <thead><tr>{["Malo", "Normal", "Bueno"].map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
          <tbody>
            <tr>
              {RINDES.map((k) => (
                <td key={k}>
                  <input className="campo__numero" inputMode="decimal" autoComplete="off" aria-label={`Rinde ${k}, en kilos por ha`} value={f[k]} onChange={(e) => cambiar({ [k]: e.target.value })}
                    aria-invalid={!!errorDe(k)} aria-describedby={errorDe(k) ? `margen-${k}-error` : undefined} />
                </td>
              ))}
            </tr>
            <tr><td colSpan={3} className="escenarios__nota">kilos por ha{RINDES.map((k) => errorDe(k) && <span key={k} id={`margen-${k}-error`} className="campo__error" role="alert">{errorDe(k)}</span>)}</td></tr>
          </tbody>
          <tbody className="escenarios__por-ha">
            <tr><th scope="rowgroup" colSpan={3}>Te deja, en US$ por ha</th></tr>
            <tr>{importes((r) => cuenta!.porHa(r))}</tr>
          </tbody>
          <tbody>
            <tr><th scope="rowgroup" colSpan={3}>En las {formatearSinCeros(c.ha)} ha, en US$</th></tr>
            <tr>{importes((r) => cuenta!.delLote(r, c.ha))}</tr>
          </tbody>
        </table>
        <dl className="datos"><dt>Para no perder</dt><dd>{minimo === null ? "—" : `${formatearSinCeros(minimo)} kg/ha`}</dd></dl>
        {faltan.length > 0 ? <p className="suave escenarios__pie">Para ver la cuenta, poné {enumerar(faltan)}.</p>
          : minimo === null && <p className="suave escenarios__pie">Con estos números no hay rinde que alcance.</p>}
      </section>

      <section className="hoja" aria-label="Tus números">
        <h2 className="hoja__titulo">Tus números</h2>
        <div className="par margen__precio">
          {numero("precio", "Precio de venta", "en US$ por tonelada", "US$/t", "margen-precio-nota")}
          {numero("flete", "Flete y comisión", "en US$ por tonelada", "US$/t", "margen-precio-nota")}
        </div>
        <p id="margen-precio-nota" className="campo__ayuda margen__nota">Lo que cambies acá vale solo para esta cuenta.</p>

        <fieldset className="campo">
          <legend>Gasto del lote</legend>
          <div className="opciones">
            <Opcion elegida={!f.aMano} elegir={() => cambiar({ aMano: false })}>De lo cargado</Opcion>
            <Opcion elegida={f.aMano} elegir={() => cambiar({ aMano: true })}>Lo pongo a mano</Opcion>
          </div>
        </fieldset>
        {f.aMano ? numero("gastos_a_mano", "Gasto de toda la campaña", "en US$ por ha", "US$/ha") : (
          <>
            <dl className="datos margen__gastado"><dt>Ya gastado</dt><dd>{formatearImporte(c.gastado_ha, "USD")} por ha</dd></dl>
            <AvisoIncompletas cantidad={c.incompletas} />
            {numero("falta_gastar", "Falta gastar", "en US$ por ha", "US$/ha")}
            {c.cargado_despues && <Aviso tipo="atencion">Desde que lo pusiste se cargaron {formatearImporte(c.cargado_despues, "USD")} por ha. Revisalo.</Aviso>}
          </>
        )}
        {numero("cosecha", "Cosecha", "en US$ por ha", "US$/ha")}
        <fieldset className="campo">
          <legend>El campo es</legend>
          <div className="opciones">
            {CAMPOS.map((x) => (
              <Opcion key={x.valor} elegida={f.campo === x.valor} elegir={() => cambiar({ campo: x.valor, alquiler: x.valor === guardado.campo ? guardado.alquiler : "" })}>{x.texto}</Opcion>
            ))}
          </div>
          {alGuardar("campo") && <span className="campo__error" role="alert">{alGuardar("campo")}</span>}
        </fieldset>
        {alquilado && (f.campo === "alquilado_kg" ? numero("alquiler", "Alquiler", "en kilos por ha", "kg/ha") : numero("alquiler", "Alquiler", "en porcentaje", "%"))}

        <p className="suave" style={{ marginTop: 0 }}>Es una estimación: no cambia los costos ni el stock.</p>
        {listo && <Aviso tipo="ok">Listo: quedó guardado.</Aviso>}
        {alGuardar("general") && <Aviso tipo="error">{alGuardar("general")}</Aviso>}
        {esDueno
          ? <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar"}</button>
          : <p className="suave" style={{ margin: 0 }}>Podés probar con otros números. La guarda solo el dueño.</p>}
      </section>
    </form>
  );
}

function Importe({ importe }: { importe: string | null }) {
  return <td className={importe?.startsWith("-") ? "negativo" : undefined}>{importe === null ? "—" : conSigno(importe)}</td>;
}
