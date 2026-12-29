import { useState, type CSSProperties } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { falloSinDatos } from "../api/consultas";
import { useGastoCampana } from "../api/gastos";
import { useLaboresDelAnio } from "../api/labores";
import { hayCargasDesde, mmDesde, useLluviasDelAnio } from "../api/lluvias";
import type { GastoCampana, GastoCiclo, Labor } from "../api/tipos";
import { puedeVerCostos, puedeVerTodo, useYo } from "../sesion";
import { BarraDato } from "../ui/BarraDato";
import { Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar, Dato } from "../ui/Dato";
import { AvisoIncompletas, sinCostoTodavia } from "../ui/gasto";
import { Icono } from "../ui/iconos";
import { comparables, lotesDe, type GrupoComparable, siembrasDe } from "../ui/lotes";
import { surcoDeCultivo } from "../ui/surco";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta, hoy } from "../util/fechas";
import { enTotal, formatearMm, formatearSinCeros, porHa, sumarTextos, valorHa } from "../util/numeros";

// Análisis (pedido del 24/12/2026): los lotes del mismo cultivo y la misma campaña, uno al lado del otro. Cuánto llevan
// gastado por ha y de dónde sale la diferencia, solo para quien ve costos (RB-18); qué se hizo en cada uno, para todos.
// El margen no va acá: está en Cuentas de rendimiento, con su enlace al pie.

export function Analisis() {
  const consulta = useCampos();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const [parametros, setParametros] = useSearchParams();
  const grupos = comparables(lotesDe(consulta.data?.campos ?? [])).filter((g) => g.lotes.length > 1);
  // Un cultivo puede tener lotes abiertos de dos campañas (la de primera sin cosechar y la nueva ya sembrada).
  const delCultivo = grupos.filter((g) => g.cultivo.id === parametros.get("cultivo"));
  const grupo = delCultivo.find((g) => String(g.campana) === parametros.get("campana")) ?? delCultivo[0] ?? grupos[0];

  return (
    <>
      <Encabezado titulo="Comparar lotes" volver={volver}
        detalle={grupo ? `${grupo.nombre} · ${grupo.lotes.length} lotes · ${formatearSinCeros(sumarTextos(grupo.lotes.map((l) => l.ciclo!.ha_limpias)))} ha` : undefined} />
      {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? <AvisoReintentar consulta={consulta} /> : !grupo ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay dos lotes con el mismo cultivo en la misma campaña.</p>
          <p className="suave" style={{ textAlign: "center" }}>Cuando siembres otro, acá los ves uno al lado del otro.</p>
        </section>
      ) : (
        <>
          {grupos.length > 1 && (
            <div className="solapas" role="group" aria-label="Qué cultivo comparar">
              {grupos.map((g) => (
                <button key={g.nombre} type="button" className={`boton${g === grupo ? " boton--elegido" : ""}`} aria-pressed={g === grupo}
                  onClick={() => setParametros({ cultivo: g.cultivo.id, campana: String(g.campana) }, { replace: true })}>{g.nombre}</button>
              ))}
            </div>
          )}
          {/* La clave: al cambiar de cultivo, los lotes elegidos para comparar no se arrastran. */}
          <Comparacion key={grupo.nombre} grupo={grupo} elegido={parametros.get("lote")} />
        </>
      )}
      <Gastos />
    </>
  );
}

/** El resto de los números de la campaña, que ya tienen su pantalla. */
function Gastos() {
  const yo = useYo();
  const origen = useOrigen();
  if (!yo.data || !puedeVerCostos(yo.data)) return null;
  return (
    <div className="botones ancho" style={{ marginBottom: "var(--espacio)" }}>
      {puedeVerTodo(yo.data) && <Link className="boton" to="/cuanto-me-deja" state={origen()}>Cuentas de rendimiento<Icono nombre="seguir" tamano={18} /></Link>}
      <Link className="boton" to="/gastos" state={origen()}>Gastos del año<Icono nombre="seguir" tamano={18} /></Link>
      <Link className="boton" to="/gastos/periodo" state={origen()}>Por período<Icono nombre="seguir" tamano={18} /></Link>
    </div>
  );
}

function Comparacion({ grupo, elegido }: { grupo: GrupoComparable; elegido: string | null }) {
  const yo = useYo();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const gasto = useGastoCampana(grupo.cultivo.id, grupo.campana, verCostos);
  const actuales = new Set(grupo.lotes.map((l) => l.ciclo!.id));
  const ciclos = (gasto.data?.ciclos ?? []).filter((c) => c.lote && actuales.has(c.id)).sort((a, b) => Number(b.total_ha_usd ?? 0) - Number(a.total_ha_usd ?? 0));
  return (
    <div className={verCostos ? "dos-columnas" : undefined}>
      {verCostos && (
        <div>
          <section className="hoja" aria-label="Gasto por ha">
            <h2 className="hoja__titulo">Gasto por ha</h2>
            <Dato consulta={gasto} alto={4}>{gasto.data && <GastoPorHa g={gasto.data} ciclos={ciclos} />}</Dato>
          </section>
        </div>
      )}
      <div>
        {verCostos && ciclos.length > 1 && !sinCostoTodavia(gasto.data!.total_usd, gasto.data!.incompletas) && <Diferencia ciclos={ciclos} elegido={elegido} />}
        <Trabajos grupo={grupo} />
      </div>
    </div>
  );
}

function GastoPorHa({ g, ciclos }: { g: GastoCampana; ciclos: GastoCiclo[] }) {
  const origen = useOrigen();
  const mayor = Math.max(...ciclos.map((c) => Number(c.total_ha_usd ?? 0)), 0);
  return (
    <>
      {sinCostoTodavia(g.total_usd, g.incompletas) ? <p className="suave" style={{ marginTop: 0 }}>Todavía no hay ningún costo cargado.</p>
        : g.total_ha_usd && <p className="suave" style={{ marginTop: 0 }}>El promedio de {g.nombre} es {porHa(g.total_ha_usd)}.</p>}
      <ul className="filas" aria-label="Gasto por ha de cada lote">
        {ciclos.map((c) => (
          <li key={c.id}>
            <Link className="fila" to={`/lotes/${encodeURIComponent(c.lote!.id)}`} state={origen()}>
              <span className="fila__textos">
                <BarraDato titulo={c.lote!.nombre} valor={Number(c.total_ha_usd ?? 0)} mayor={mayor} clase={`surco--${surcoDeCultivo(g.cultivo.nombre)}`}
                  dato={sinCostoTodavia(c.total_usd, c.incompletas) ? "Sin costo todavía" : porHa(c.total_ha_usd ?? "0")}
                  nota={`${c.lote!.campo} · ${formatearSinCeros(c.ha_limpias)} ha · ${enTotal(c.total_usd)} en total${c.incompletas > 0 ? " · costo incompleto" : ""}`} />
              </span>
              <span className="flecha"><Icono nombre="seguir" /></span>
            </Link>
          </li>
        ))}
      </ul>
      <AvisoIncompletas cantidad={g.incompletas} />
    </>
  );
}

const resta = (a: string, b: string) => sumarTextos([a, b.startsWith("-") ? b.slice(1) : `-${b}`]);
const dosDecimales = (t: string) => valorHa(t).replace("US$ ", "");
const sinSigno = (t: string) => t.replace(/^-/, "");

/** Dos lotes, concepto por concepto, y en qué se separan. */
function Diferencia({ ciclos, elegido }: { ciclos: GastoCiclo[]; elegido: string | null }) {
  // De entrada, el que más gastó contra el que menos; si se vino de un lote, ese contra el otro extremo.
  const [a, setA] = useState(ciclos.find((c) => c.lote!.id === elegido)?.id ?? ciclos[0].id);
  const [b, setB] = useState(() => (a === ciclos.at(-1)!.id ? ciclos[0].id : ciclos.at(-1)!.id));
  const ca = ciclos.find((c) => c.id === a) ?? ciclos[0];
  const cb = ciclos.find((c) => c.id === b) ?? ciclos.at(-1)!;
  const nombres = new Map([...ca.por_labor, ...cb.por_labor].map((t) => [t.tipo_labor, t.nombre]));
  const de = (c: GastoCiclo, tipo: string) => c.por_labor.find((t) => t.tipo_labor === tipo);
  const filas = [...nombres].map(([tipo, nombre]) => {
    const va = de(ca, tipo)?.total_ha_usd ?? "0", vb = de(cb, tipo)?.total_ha_usd ?? "0";
    return { tipo, nombre, va, vb, dif: resta(va, vb) };
  }).sort((x, y) => Math.abs(Number(y.dif)) - Math.abs(Number(x.dif)));
  const total = resta(ca.total_ha_usd ?? "0", cb.total_ha_usd ?? "0");
  const [mas, menos] = Number(total) >= 0 ? [ca, cb] : [cb, ca];
  // Lo que más empuja la diferencia, para el lado del que gastó más.
  const causa = filas.find((f) => Math.sign(Number(f.dif)) === Math.sign(Number(total)));
  const labores = (c: GastoCiclo, tipo: string) => de(c, tipo)?.labores ?? 0;
  const incompletas = [ca, cb].filter((c) => c.incompletas > 0).map((c) => c.lote!.nombre);

  return (
    <section className="hoja" aria-label="De dónde sale la diferencia">
      <h2 className="hoja__titulo">De dónde sale la diferencia</h2>
      {ciclos.length > 2 && (
        <div className="filtros__fechas">
          <Elegir id="comparar-a" etiqueta="Un lote" valor={ca.id} otro={cb.id} ciclos={ciclos} alElegir={setA} />
          <Elegir id="comparar-b" etiqueta="El otro" valor={cb.id} otro={ca.id} ciclos={ciclos} alElegir={setB} />
        </div>
      )}
      {/* Primero la conclusión, después los números. */}
      <div className="nota" role="status">
        {Number(total) === 0 ? <strong>Llevan gastado lo mismo por ha.</strong> : (
          <>
            <strong>{mas.lote!.nombre} lleva {valorHa(sinSigno(total))} más por ha.</strong>
            {causa && <p>Donde más se separan es en {causa.nombre.toLowerCase()}: {cuantas(labores(mas, causa.tipo))} en {mas.lote!.nombre} y {cuantas(labores(menos, causa.tipo))} en {menos.lote!.nombre}.</p>}
          </>
        )}
        {incompletas.length > 0 && <p>{incompletas.join(" y ")} {incompletas.length === 1 ? "tiene" : "tienen"} labores con costo incompleto: puede cambiar.</p>}
      </div>
      <BarrasDeDiferencia filas={filas} a={ca.lote!.nombre} b={cb.lote!.nombre} />
      <table className="comparar" aria-label="Gasto por ha de cada labor, en US$">
        <thead><tr><th scope="col">US$ por ha</th><th scope="col">{ca.lote!.nombre}</th><th scope="col">{cb.lote!.nombre}</th></tr></thead>
        <tbody>
          {filas.map((f) => <tr key={f.tipo}><th scope="row">{f.nombre}</th><td>{dosDecimales(f.va)}</td><td>{dosDecimales(f.vb)}</td></tr>)}
          <tr className="comparar__total"><th scope="row">Total</th><td>{dosDecimales(ca.total_ha_usd ?? "0")}</td><td>{dosDecimales(cb.total_ha_usd ?? "0")}</td></tr>
        </tbody>
      </table>
    </section>
  );
}

/** Labor por labor, cuál de los dos gastó más y cuánto: la barra sale para el lado de ese lote y el número va escrito (29/12/2026). */
function BarrasDeDiferencia({ filas, a, b }: { filas: { tipo: string; nombre: string; dif: string }[]; a: string; b: string }) {
  const distintas = filas.filter((f) => Number(f.dif) !== 0);
  if (distintas.length === 0) return null;
  const mayor = Math.abs(Number(distintas[0].dif));
  return (
    <ul className="diferencias" aria-label="Diferencia por ha de cada labor">
      {distintas.map((f) => {
        const deA = Number(f.dif) > 0;
        return (
          <li key={f.tipo}>
            <b>{f.nombre}</b>
            <span className="diferencias__dato">{valorHa(sinSigno(f.dif))} más por ha en {deA ? a : b}</span>
            <span className={`diferencias__barra diferencias__barra--${deA ? "a" : "b"}`} aria-hidden="true">
              <span style={{ "--parte": `${(Math.abs(Number(f.dif)) / mayor) * 50}%` } as CSSProperties} />
            </span>
          </li>
        );
      })}
      <li className="diferencias__lados" aria-hidden="true"><span>← {a}</span><span>{b} →</span></li>
    </ul>
  );
}

const cuantas = (n: number) => (n === 0 ? "ninguna" : n === 1 ? "1 labor" : `${n} labores`);

function Elegir({ id, etiqueta, valor, otro, ciclos, alElegir }: { id: string; etiqueta: string; valor: string; otro: string; ciclos: GastoCiclo[]; alElegir: (id: string) => void }) {
  // El campo solo hace falta si hay dos lotes con el mismo nombre: en el celular los dos casilleros van juntos.
  const repetido = (c: GastoCiclo) => ciclos.some((o) => o.id !== c.id && o.lote!.nombre === c.lote!.nombre);
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      <select id={id} value={valor} onChange={(e) => alElegir(e.target.value)}>
        {ciclos.filter((c) => c.id !== otro).map((c) => <option key={c.id} value={c.id}>{c.lote!.nombre}{repetido(c) && ` (${c.lote!.campo})`}</option>)}
      </select>
    </div>
  );
}

/** Qué se hizo en cada uno: cuándo se sembró, cuántas pulverizaciones lleva y cuánto llovió desde la siembra. */
function Trabajos({ grupo }: { grupo: GrupoComparable }) {
  const hoyAr = hoy();
  const labores = useLaboresDelAnio(hoyAr);
  const lluvias = useLluviasDelAnio(hoyAr);
  const de = (ciclo: string) => (labores.data?.labores ?? []).filter((l) => l.ciclo.id === ciclo);
  return (
    <section className="hoja" aria-label="Qué se hizo en cada uno">
      <h2 className="hoja__titulo">Qué se hizo en cada uno</h2>
      <Dato consulta={labores} alto={4}>
        <table className="comparar" aria-label="Trabajos y lluvia de cada lote">
          <thead><tr><th scope="col">Lote</th><th scope="col">Siembra</th><th scope="col">Pulveriz.</th><th scope="col">Lluvia</th></tr></thead>
          <tbody>
            {grupo.lotes.map((l) => {
              const suyas = de(l.ciclo!.id);
              const siembra = primeraSiembra(suyas);
              return (
                <tr key={l.id}>
                  <th scope="row">{l.nombre}</th>
                  <td>{siembra ? fechaCorta(siembra.fecha, hoyAr) : "sin cargar"}</td>
                  <td>{suyas.filter((x) => x.tipo.codigo.startsWith("pulverizacion")).length}</td>
                  <td>{siembra && lluvias.data ? !hayCargasDesde(lluvias.data, siembra.fecha, l) ? "sin cargar" : `${formatearMm(mmDesde(lluvias.data, siembra.fecha, l))} mm` : "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="suave" style={{ marginBottom: 0 }}>La lluvia es la que cargaste desde la primera siembra de cada uno, en su zona si tiene una.</p>
      </Dato>
    </section>
  );
}

/** La primera siembra: de ahí se cuenta la lluvia del cultivo, también si después se resembró. */
export const primeraSiembra = (labores: Labor[]): Labor | undefined => siembrasDe(labores)[0];
