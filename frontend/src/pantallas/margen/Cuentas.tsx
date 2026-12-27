import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useCampos } from "../../api/campos";
import { falloSinDatos } from "../../api/consultas";
import { useCalculadoras } from "../../api/proyecciones";
import { useAlquileres, useReferencias } from "../../api/referencias";
import type { Alquileres, Calculadora, Campo, ReferenciaCultivo } from "../../api/tipos";
import { puedeVerTodo, useYo } from "../../sesion";
import { Aviso, Cargando, Encabezado, Opcion } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { AvisoIncompletas } from "../../ui/gasto";
import { enumerar, NOMBRE_RINDE, SIN_PERMISO_MARGEN } from "../../ui/margen";
import { lotesDe } from "../../ui/lotes";
import { CampoNumero, paraEscribir, primeraMayuscula } from "../../ui/ordenes";
import { haDelLote, SelectorLote } from "../../ui/SelectorLote";
import { useVolverAMas } from "../../ui/volver";
import { cuentaDe, type UnidadAlquiler } from "../../util/cuentas";
import { fechaCorta, hoy } from "../../util/fechas";
import { formatearImporte, formatearSinCeros, leerNumero, multiplicarTextos } from "../../util/numeros";
import { PartesDeCuentas, TablaDeRindes } from "./partes";

// Cuentas de rendimiento (pedidos de Maxi, 26/12/2026): qué deja un cultivo por ha, para decidir si conviene. El lote es opcional y no hace
// falta que esté sembrado; sin lote, en 100 ha. El cultivo trae su precio de venta, sus rindes, la cosecha y el flete de referencia. Las labores y
// los insumos cambian de un cultivo a otro y nunca se suponen: son los del lote, si ya tiene ese cultivo, o se ponen a mano. No guarda nada. Es un margen: solo para
// quien ve todo (RB-18).

const SIN_LOTE_HA = "100";
const RINDES = ["malo", "normal", "bueno"] as const;
type Rinde = (typeof RINDES)[number];
type Dato = Rinde | "precio" | "gastos" | "falta" | "cosecha" | "flete";
const MAL_ESCRITO = "Escribí un número, por ejemplo 120 o 12,5.";

export function Cuentas() {
  const yo = useYo();
  const volver = useVolverAMas();
  const veTodo = !!yo.data && puedeVerTodo(yo.data);
  const referencias = useReferencias(veTodo), alquileres = useAlquileres(veTodo), sembrados = useCalculadoras(veTodo), campos = useCampos();
  const fallo = [referencias, alquileres, sembrados, campos].find(falloSinDatos);
  return (
    <>
      <Encabezado titulo="Cuentas de rendimiento" detalle="Cuánto deja un cultivo" volver={volver} />
      {!veTodo ? <Aviso tipo="atencion">{SIN_PERMISO_MARGEN}</Aviso> : (
        <>
          <PartesDeCuentas en="cuentas" />
          {fallo ? <AvisoReintentar consulta={fallo} />
            : !referencias.data || !alquileres.data || !sembrados.data || !campos.data ? <Cargando />
            : <Cuenta referencias={referencias.data.cultivos} alquileres={alquileres.data} sembrados={sembrados.data.lotes} campos={campos.data.campos} />}
        </>
      )}
    </>
  );
}

/** Un número escrito, redondeado como lo guarda la base; null si está vacío o no es un número de cero o más. */
function valorDe(texto: string): string | null {
  const n = leerNumero(texto, "");
  return "ok" in n && !n.ok.startsWith("-") ? multiplicarTextos([n.ok], 4) : null;
}

/** El alquiler cargado del campo de ese lote, en la última campaña que tenga; vacío si es propio o no está cargado. */
function alquilerCargado(campoId: string | undefined, { alquileres }: Alquileres): { unidad: UnidadAlquiler; texto: string; grano: string | null; definido: boolean } {
  const a = alquileres.filter((x) => x.campo_id === campoId).sort((x, y) => y.campana - x.campana)[0];
  return { unidad: a?.modo === "alquilado_kg" ? "kg" : a?.modo === "alquilado_pct" ? "pct" : "usd", texto: a?.alquiler ? paraEscribir(a.alquiler) : "", grano: a?.cultivo?.id ?? null, definido: !!a };
}

function Cuenta({ referencias, alquileres, sembrados, campos }: { referencias: ReferenciaCultivo[]; alquileres: Alquileres; sembrados: Calculadora[]; campos: Campo[] }) {
  const [parametros, setParametros] = useSearchParams();
  const lotes = lotesDe(campos);
  const lote = lotes.find((l) => l.id === parametros.get("lote"));
  const sembrado = sembrados.find((c) => c.lote.id === lote?.id);
  const ha = lote ? haDelLote(lote) : SIN_LOTE_HA;
  const r = referencias.find((x) => x.cultivo.id === (parametros.get("cultivo") ?? sembrado?.cultivo.id)) ?? referencias[0];

  // Lo escrito, por cultivo: los números de uno no pasan a otro. El alquiler es del campo: vale para todos.
  const [escrito, setEscrito] = useState<Record<string, Partial<Record<Dato, string>>>>({});
  const [aMano, setAMano] = useState(false);
  const [alquilerPuesto, setAlquilerPuesto] = useState<{ unidad: UnidadAlquiler; texto: string } | null>(null);
  if (!r) return <section className="hoja"><p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay cultivos.</p></section>;

  const cultivo = r.cultivo.nombre.toLowerCase();
  const mio = escrito[r.cultivo.id] ?? {};
  const deEntrada: Partial<Record<Dato, string | null>> = { malo: r.malo, normal: r.normal, bueno: r.bueno, precio: r.precio, cosecha: r.cosecha, flete: r.flete };
  const texto = (k: Dato) => mio[k] ?? (deEntrada[k] ? paraEscribir(deEntrada[k]) : "");
  const poner = (k: Dato, t: string) => setEscrito({ ...escrito, [r.cultivo.id]: { ...mio, [k]: t } });
  const valor = (k: Dato) => valorDe(texto(k));
  const errorDe = (t: string) => (t.trim() && valorDe(t) === null ? MAL_ESCRITO : undefined);

  // Los gastos del lote sirven solo para el cultivo que tiene.
  const delLote = sembrado && sembrado.cultivo.id === r.cultivo.id ? sembrado : undefined;
  const usaDelLote = !!delLote && !aMano;
  const gastos = usaDelLote ? [delLote.gastado_ha, valor("falta") ?? "0"] : valor("gastos") !== null ? [valor("gastos")!] : [];

  const campo = campos.find((c) => c.lotes.some((l) => l.id === lote?.id));
  const cargado = alquilerCargado(campo?.id, alquileres);
  const alquiler = alquilerPuesto ?? cargado;
  const cuanto = valorDe(alquiler.texto);
  const pasado = alquiler.unidad === "pct" && cuanto !== null && Number(cuanto) > 100;
  const grano = referencias.find((x) => (cargado.grano ? x.cultivo.id === cargado.grano : x.cultivo.nombre === "Soja"));
  const mismoGrano = grano?.cultivo.id === r.cultivo.id;
  const hayAlquiler = cuanto !== null && !pasado && Number(cuanto) > 0;
  const faltaGrano = hayAlquiler && alquiler.unidad === "kg" && !mismoGrano && !grano?.precio;

  const cuenta = cuentaDe({
    precio: valor("precio"), gastos, flete: valor("flete"), cosecha: valor("cosecha"),
    alquiler: hayAlquiler ? { unidad: alquiler.unidad, cuanto, mismoGrano, precioGrano: grano?.precio ?? null } : null,
  });
  const falta = [
    ...(valor("precio") === null ? ["el precio de venta"] : []), ...(gastos.length === 0 ? ["los gastos"] : []),
    ...(faltaGrano ? [`el precio de ${grano?.cultivo.nombre.toLowerCase() ?? "soja"}, con que se paga el alquiler`] : []),
  ];
  const sinPoner = [
    ...(usaDelLote && valor("falta") === null ? ["lo que falta gastar"] : []), ...(valor("cosecha") === null ? ["la cosecha"] : []),
    ...(valor("flete") === null ? ["el flete"] : []), ...(!hayAlquiler && !(cargado.definido && !alquilerPuesto) ? ["el alquiler"] : []),
  ];
  const minimo = cuenta?.paraNoPerder() ?? null;

  const elegir = (clave: "lote" | "cultivo", v: string) => setParametros((p) => {
    if (v) p.set(clave, v); else p.delete(clave);
    // Al cambiar de lote se arranca con el cultivo que tiene.
    if (clave === "lote" && sembrados.some((c) => c.lote.id === v)) p.delete("cultivo");
    return p;
  }, { replace: true, preventScrollReset: true });

  const numero = (k: Dato, etiqueta: string, aclaracion: string, unidad: string, ayuda?: string) => (
    <CampoNumero id={`cuentas-${k}`} etiqueta={etiqueta} aclaracion={aclaracion} unidad={unidad} valor={texto(k)} poner={(t) => poner(k, t)} error={errorDe(texto(k))} ayuda={ayuda} />
  );
  return (
    <div className="dos-columnas margen">
      <div>
        <section className="hoja" aria-label="Qué y dónde">
          <SelectorLote id="cuentas-lote" lotes={lotes} valor={lote?.id ?? ""} sinLote="Sin elegir (100 ha)"
            poner={(id) => { elegir("lote", id); setAlquilerPuesto(null); setAMano(false); }} />
          <div className="campo">
            <label htmlFor="cuentas-cultivo">Cultivo</label>
            <select id="cuentas-cultivo" value={r.cultivo.id} onChange={(e) => elegir("cultivo", e.target.value)}>
              {referencias.map((x) => <option key={x.cultivo.id} value={x.cultivo.id}>{x.cultivo.nombre}</option>)}
            </select>
          </div>
          <CampoNumero id="cuentas-precio" etiqueta="Precio de venta" aclaracion="en US$ por tonelada" unidad="US$/t" valor={texto("precio")} poner={(t) => poner("precio", t)} error={errorDe(texto("precio"))}
            ayuda={r.precio === null ? `Todavía no hay un precio de ${cultivo} cargado.` : mio.precio === undefined && r.precio_desde ? `Cargado el ${fechaCorta(r.precio_desde, hoy())}` : undefined} ultimo />
        </section>

        <section className="hoja" aria-label="Gastos">
          <h2 className="hoja__titulo">Gastos por ha</h2>
          {delLote && (
            <div className="opciones margen__gastado" role="group" aria-label="De dónde salen los gastos">
              <Opcion elegida={!aMano} elegir={() => setAMano(false)}>Los del lote</Opcion>
              <Opcion elegida={aMano} elegir={() => setAMano(true)}>A mano</Opcion>
            </div>
          )}
          {usaDelLote ? (
            <>
              <dl className="datos margen__gastado"><dt>Ya gastado</dt><dd>{formatearImporte(delLote.gastado_ha, "USD")}</dd></dl>
              <AvisoIncompletas cantidad={delLote.incompletas} />
              {numero("falta", "Falta gastar", "en US$ por ha", "US$/ha")}
            </>
          ) : numero("gastos", "Labores e insumos", "en US$ por ha", "US$/ha")}
          <div className="par margen__precio">
            {numero("cosecha", "Cosecha", "en US$ por ha", "US$/ha")}
            {numero("flete", "Flete y comisión", "en US$ por tonelada", "US$/t")}
          </div>
          <div className="cuentas__alquiler">
            <CampoNumero id="cuentas-alquiler" etiqueta="Alquiler" unidad="" valor={alquiler.texto} ultimo poner={(t) => setAlquilerPuesto({ unidad: alquiler.unidad, texto: t })}
              error={pasado ? "No puede pasar del 100 %." : errorDe(alquiler.texto)} />
            <select aria-label="En qué se paga el alquiler" value={alquiler.unidad} onChange={(e) => setAlquilerPuesto({ unidad: e.target.value as UnidadAlquiler, texto: "" })}>
              <option value="usd">US$ por ha</option>
              <option value="kg">Kilos de {grano?.cultivo.nombre.toLowerCase() ?? "soja"}</option>
              <option value="pct">% de lo cosechado</option>
            </select>
          </div>
        </section>
      </div>

      <section className="hoja margen__resultado" aria-label="Resultado">
        <h2 className="hoja__titulo" id="cuentas-tabla">Lo que deja {cultivo}</h2>
        <TablaDeRindes titulo="cuentas-tabla" ha={ha} filas={RINDES.map((k) => {
          const rinde = valor(k), hay = cuenta && rinde !== null;
          return {
            nombre: primeraMayuscula(NOMBRE_RINDE[k]), porHa: hay ? cuenta.porHa(rinde) : null, pct: hay ? cuenta.enPct(rinde) : null, total: hay ? cuenta.delLote(rinde, ha) : null,
            rinde: <input className="campo__numero" inputMode="decimal" autoComplete="off" aria-label={`Rinde ${NOMBRE_RINDE[k]}, en kilos por ha`} value={texto(k)} aria-invalid={!!errorDe(texto(k))} onChange={(e) => poner(k, e.target.value)} />,
          };
        })} />
        <dl className="datos"><dt>Para no perder</dt><dd>{minimo === null ? "—" : `${formatearSinCeros(minimo)} kg/ha`}</dd></dl>
        {falta.length > 0 ? <p className="suave escenarios__pie">Para ver la cuenta, poné {enumerar(falta)}.</p> : (
          <>
            {minimo === null && <p className="suave escenarios__pie">Con estos números no hay rinde que alcance.</p>}
            {sinPoner.length > 0 && <Aviso tipo="atencion">La cuenta no incluye {enumerar(sinPoner)}.</Aviso>}
            <p className="suave escenarios__pie">El % es lo que deja sobre lo que ponés.</p>
          </>
        )}
      </section>
    </div>
  );
}
