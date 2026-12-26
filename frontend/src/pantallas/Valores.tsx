import { falloSinDatos } from "../api/consultas";
import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ErrorApi } from "../api/cliente";
import type { CambioEquipo, CambioValor, EquipoOrden, ValorReferencia } from "../api/tipos";
import { useGastoEstablecimiento } from "../api/gastos";
import { useGuardarValores, useValores } from "../api/valores";
import { puedeVerCostos, puedeVerTodo, useYo } from "../sesion";
import { Aviso, Cargando, Encabezado, useUnaVez } from "../ui/comunes";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { fechaCorta } from "../util/fechas";
import { esAmbiguo, formatearSinCeros, leerNumero, normalizarNumero } from "../util/numeros";
import { CampoNumero, EJEMPLO } from "../ui/ordenes";
import { useVolver } from "../ui/volver";
import { ReferenciasCultivo } from "./valores/ReferenciasCultivo";

// Valores de referencia (RF-37, RN-29): lo que se usa solo al costear; los servicios van en US$ por ha, la carpida manual
// incluida (sin pago por día de temporales, decisión del 17/12/2026). Los ve cualquiera; los cambia el dueño, y un
// cambio crea un valor nuevo que rige desde hoy (no se pisa el anterior). También van el tanque y el caldo de cada equipo,
// que se proponen en las órdenes del plaguero (mejoras de diciembre, punto B).

type Medida = "tanque" | "caldo";
const MEDIDAS: { medida: Medida; etiqueta: string; unidad: string }[] = [{ medida: "tanque", etiqueta: "Tanque", unidad: "litros" }, { medida: "caldo", etiqueta: "Caldo", unidad: "l/ha" }];
const claveEquipo = (equipo: EquipoOrden, medida: Medida) => `equipo:${equipo}:${medida}`;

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

/**
 * Dos solapas para quien ve márgenes (26/12/2026): lo de cada labor y lo de cada cultivo. La de labores no se desmonta al pasar
 * a la otra, para no perder lo escrito.
 */
export function Valores() {
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const yo = useYo();
  const verCultivos = !!yo.data && puedeVerTodo(yo.data);
  const [parametros] = useSearchParams();
  const [elegida, setElegida] = useState(parametros.get("ver") === "cultivos");
  const cultivos = verCultivos && elegida;
  return (
    <>
      <Encabezado titulo="Valores de referencia" volver={volver} />
      {verCultivos && (
        <div className="solapas" role="group" aria-label="Qué valores ver">
          <button type="button" className={`boton${cultivos ? "" : " boton--elegido"}`} aria-pressed={!cultivos} onClick={() => setElegida(false)}>Por labor</button>
          <button type="button" className={`boton${cultivos ? " boton--elegido" : ""}`} aria-pressed={cultivos} onClick={() => setElegida(true)}>Por cultivo</button>
        </div>
      )}
      <PorLabor oculto={cultivos} />
      {cultivos && <ReferenciasCultivo esDueno={yo.data?.rol === "dueno"} />}
    </>
  );
}

function PorLabor({ oculto }: { oculto: boolean }) {
  const yo = useYo();
  const esDueno = yo.data?.rol === "dueno";
  const consulta = useValores();
  const gasto = useGastoEstablecimiento(null, !!yo.data && puedeVerCostos(yo.data));
  const guardar = useGuardarValores();
  const unaVez = useUnaVez();
  // Solo lo que la persona tocó: clave → texto escrito.
  const [escritos, setEscritos] = useState<Record<string, string>>({});
  const [errores, setErrores] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [listo, setListo] = useState(false);
  // Cambios escritos sin guardar: no se pierden sin preguntar al salir (critique del 14/12/2026, F1).
  useMarcarCarga("valores", Object.keys(escritos).length > 0);

  if (consulta.isPending) return oculto ? null : <Cargando />;
  if (falloSinDatos(consulta)) {
    return oculto ? null : (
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
  const equipos = v.equipos ?? [];
  const vigente = (f: Fila) => f.actual.valor;
  /** Las labores de esta campaña que esperan ese valor para tener su costo; solo lo sabe quien ve costos (RB-18). */
  const esperan = (f: Fila) => (gasto.data?.pendientes ?? []).filter((p) => p.falta.includes(`el valor de referencia de ${f.etiqueta}`)).length;
  // Lo que falta va primero, y arriba lo que más labores deja sin costo (pedido del 24/12/2026).
  const faltan = filas.filter((f) => vigente(f) === null).sort((a, b) => esperan(b) - esperan(a));
  const cargados = filas.filter((f) => vigente(f) !== null);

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
      // El tanque y el caldo de un equipo van juntos: si se toca uno, el otro va como estaba y, si nunca se cargó, se pide.
      const deEquipos: CambioEquipo[] = [];
      for (const e of equipos) {
        const escrito = (m: Medida) => escritos[claveEquipo(e.equipo, m)]?.trim() ?? "";
        if (!escrito("tanque") && !escrito("caldo")) continue;
        const cambio: CambioEquipo = { equipo: e.equipo, tanque: e.tanque ?? "", caldo: e.caldo ?? "" };
        for (const { medida } of MEDIDAS) {
          if (!escrito(medida) && e[medida] !== null) continue;
          const r = leerNumero(escrito(medida), `Escribí el ${medida}, por ejemplo ${EJEMPLO[e.equipo][medida]}.`);
          if ("error" in r) nuevos[claveEquipo(e.equipo, medida)] = r.error;
          else cambio[medida] = r.ok;
        }
        if (canonico(cambio.tanque) !== canonico(e.tanque) || canonico(cambio.caldo) !== canonico(e.caldo)) deEquipos.push(cambio);
      }
      setErrores(nuevos);
      if (Object.keys(nuevos).length) return;
      if (cambios.length + deEquipos.length === 0) return setGeneral("No cambiaste ningún valor.");
      try {
        await guardar.mutateAsync({ valores: cambios.map((c) => c.fila.cambio(c.valor)), equipos: deEquipos });
        setEscritos({});
        setListo(true);
      } catch (err) {
        // El backend marca el campo como "valores.<n>.valor": se lo lleva a la fila que se mandó en ese lugar.
        const m = err instanceof ErrorApi ? /^valores\.(\d+)\./.exec(err.campo ?? "") : null;
        const fila = m ? cambios[Number(m[1])]?.fila : undefined;
        const q = err instanceof ErrorApi ? /^equipos\.(\d+)\.(tanque|caldo)$/.exec(err.campo ?? "") : null;
        const deEquipo = q ? deEquipos[Number(q[1])] : undefined;
        if (fila && err instanceof Error) setErrores({ [fila.clave]: err.message });
        else if (deEquipo && err instanceof Error) setErrores({ [claveEquipo(deEquipo.equipo, q![2] as Medida)]: err.message });
        else setGeneral(err instanceof Error ? err.message : "No se pudo guardar.");
      }
    });
  }

  const campo = (f: Fila) => {
    const id = `valor-${f.clave.replace(/\W+/g, "-")}`;
    const error = errores[f.clave];
    const espera = vigente(f) === null ? esperan(f) : 0;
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
        {espera > 0 && <span className="suave" style={{ display: "block" }}>{espera === 1 ? "1 labor de esta campaña sin costo por esto" : `${espera} labores de esta campaña sin costo por esto`}</span>}
        {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
      </div>
    );
  };

  return (
    <form hidden={oculto} onSubmit={enviar} noValidate aria-label="Valores de referencia">
      <section className="hoja valores" aria-label="Servicios">
          <p className="suave" style={{ marginTop: 0 }}>Se usan solos para costear cada labor. Un cambio rige desde hoy y no modifica los costos ya cargados.</p>
          {faltan.length > 0 && (
            <div role="group" className="valores__grupo" aria-labelledby="valores-faltan">
              <h2 className="historial__fecha" id="valores-faltan">Sin cargar ({faltan.length})</h2>
              {faltan.map(campo)}
            </div>
          )}
          {cargados.length > 0 && (
            <div role="group" className="valores__grupo" aria-labelledby="valores-cargados">
              {faltan.length > 0 && <h2 className="historial__fecha" id="valores-cargados">Ya cargados</h2>}
              {cargados.map(campo)}
            </div>
          )}
      </section>
      {equipos.length > 0 && (
        <section className="hoja" aria-label="Tanque y caldo">
          <h2 className="hoja__titulo">Tanque y caldo</h2>
          <p className="suave" style={{ marginTop: 0 }}>Se proponen en cada orden para el plaguero, y ahí se pueden cambiar.</p>
          {equipos.map((e) => (
            <fieldset key={e.equipo} className="campo">
              <legend style={{ fontWeight: 700 }}>{e.nombre}</legend>
              <div className="par">
                {MEDIDAS.map(({ medida, etiqueta, unidad }) => {
                  const clave = claveEquipo(e.equipo, medida);
                  const id = `valor-${e.equipo}-${medida}`;
                  const actual = e[medida];
                  return esDueno ? (
                    <CampoNumero key={medida} id={id} etiqueta={etiqueta} aclaracion={`del ${e.nombre.toLowerCase()}`} unidad={unidad} ejemplo={EJEMPLO[e.equipo][medida]} ultimo
                      valor={escritos[clave] ?? (actual === null ? "" : paraEditar(actual))} poner={(t) => escribir(clave, t)} error={errores[clave] || undefined} />
                  ) : (
                    <div key={medida} className="campo" style={{ marginBottom: 0 }}>
                      <span className="suave">{etiqueta}{actual !== null && `, ${unidad}`}</span>
                      <div className="campo__numero">{actual === null ? "Sin cargar" : formatearSinCeros(actual)}</div>
                    </div>
                  );
                })}
              </div>
            </fieldset>
          ))}
        </section>
      )}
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
  );
}
