import { useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useCampos } from "../../api/campos";
import { usePersonas } from "../../api/historial";
import type { FiltrosHistorial, TipoCargaHistorial } from "../../api/tipos";
import { puedeVerCostos, useYo } from "../../sesion";
import { Dialogo, useIrAlError } from "../../ui/comunes";
import { Icono } from "../../ui/iconos";
import { fechaCorta } from "../../util/fechas";

// Filtros del Historial (RF-38, HU-19; decisión del 18/12/2026): un botón "Filtrar" que abre el diálogo con todo, y lo
// elegido a la vista en pastillas que se sacan de a una. Viven en la dirección: siguen al entrar a una carga y volver.

const TIPOS: { tipo: TipoCargaHistorial; texto: string }[] = [
  { tipo: "labor", texto: "Labor" },
  { tipo: "lluvia", texto: "Lluvia" },
  { tipo: "gasoil", texto: "Gasoil" },
  { tipo: "compra", texto: "Compra" },
  { tipo: "grano", texto: "Cosecha y granos" },
  { tipo: "silobolsa", texto: "Silobolsa" },
  { tipo: "uso", texto: "Uso de insumo" },
];
const CLAVES = ["tipo", "lote", "persona", "desde", "hasta", "anuladas", "ver"] as const;

/** Una fecha AAAA-MM-DD que existe; cualquier otra cosa en la dirección se ignora. */
function fechaValida(texto: string | null): string | undefined {
  if (!texto || !/^\d{4}-\d{2}-\d{2}$/.test(texto)) return undefined;
  const f = new Date(`${texto}T00:00:00Z`);
  return !Number.isNaN(f.getTime()) && f.toISOString().slice(0, 10) === texto ? texto : undefined;
}

/**
 * Los filtros de la dirección que valen para esta persona. Lo que no puede usar se ignora acá y además lo rechaza el
 * backend: por persona y anuladas, solo el dueño (RF-38); costo incompleto, solo quien ve costos (RB-18).
 */
export function useFiltrosHistorial() {
  const yo = useYo();
  const [p] = useSearchParams();
  const { pathname, state } = useLocation();
  const navegar = useNavigate();
  const dueno = yo.data?.rol === "dueno";

  const filtros: FiltrosHistorial = {};
  const tipo = TIPOS.find((t) => t.tipo === p.get("tipo"))?.tipo;
  const anuladas = p.get("anuladas");
  const desde = fechaValida(p.get("desde"));
  const hasta = fechaValida(p.get("hasta"));
  if (tipo) filtros.tipo = tipo;
  if (p.get("lote")) filtros.lote = p.get("lote")!;
  if (dueno && p.get("persona")) filtros.persona = p.get("persona")!;
  // "Hasta" solo, sin "desde", no dice qué período es: se ignora.
  if (desde && (!hasta || desde <= hasta)) Object.assign(filtros, hasta ? { desde, hasta } : { desde });
  if (dueno && (anuladas === "con" || anuladas === "solo")) filtros.anuladas = anuladas;
  if (p.get("ver") === "costo-incompleto" && yo.data && puedeVerCostos(yo.data)) filtros.ver = "costo-incompleto";

  /** Reemplaza la dirección: "Atrás" sale del Historial en vez de recorrer filtro por filtro. Conserva el "Volver". */
  const aplicar = (nuevos: FiltrosHistorial) => {
    const q = new URLSearchParams();
    for (const k of CLAVES) if (nuevos[k]) q.set(k, nuevos[k]!);
    const search = q.toString();
    navegar({ pathname, search: search && `?${search}` }, { replace: true, state });
  };
  return { filtros, aplicar, dueno };
}

const esEsteAnio = (f: FiltrosHistorial, hoyAr: string) => f.desde === `${hoyAr.slice(0, 4)}-01-01` && !f.hasta;

/** El período elegido, en palabras. */
export function textoPeriodo(f: FiltrosHistorial, hoyAr: string): string {
  if (!f.desde) return "";
  if (esEsteAnio(f, hoyAr)) return "Este año";
  if (!f.hasta) return `Desde el ${fechaCorta(f.desde, hoyAr)}`;
  return f.desde === f.hasta ? `El ${fechaCorta(f.desde, hoyAr)}` : `Del ${fechaCorta(f.desde, hoyAr)} al ${fechaCorta(f.hasta, hoyAr)}`;
}

/** Todos los lotes, también los de campos archivados: lo que se hizo ahí sigue en el historial. */
function useLotes() {
  const campos = useCampos(true);
  return (campos.data?.campos ?? []).filter((c) => c.lotes.length > 0);
}

interface Props {
  filtros: FiltrosHistorial;
  aplicar: (f: FiltrosHistorial) => void;
  dueno: boolean;
  hoyAr: string;
}

export function BarraFiltros({ filtros, aplicar, dueno, hoyAr }: Props) {
  const [abierto, setAbierto] = useState(false);
  const boton = useRef<HTMLButtonElement>(null);
  const lotes = useLotes().flatMap((c) => c.lotes.map((l) => ({ id: l.id, texto: `${c.nombre} · ${l.nombre}` })));
  const personas = usePersonas(dueno).data?.personas ?? [];

  const pastillas: { texto: string; sin: (keyof FiltrosHistorial)[] }[] = [];
  if (filtros.tipo) pastillas.push({ texto: TIPOS.find((t) => t.tipo === filtros.tipo)!.texto, sin: ["tipo"] });
  if (filtros.lote) pastillas.push({ texto: lotes.find((l) => l.id === filtros.lote)?.texto ?? "Un lote", sin: ["lote"] });
  if (filtros.persona) pastillas.push({ texto: personas.find((p) => p.id === filtros.persona)?.nombre ?? "Una persona", sin: ["persona"] });
  if (filtros.desde) pastillas.push({ texto: textoPeriodo(filtros, hoyAr), sin: ["desde", "hasta"] });
  if (filtros.anuladas) pastillas.push({ texto: filtros.anuladas === "solo" ? "Solo anuladas" : "Con anuladas", sin: ["anuladas"] });

  // La pastilla o "Limpiar" desaparecen al tocarlas: el foco queda en "Filtrar", no se pierde.
  const cambiar = (f: FiltrosHistorial) => {
    aplicar(f);
    boton.current?.focus();
  };

  return (
    <div className="filtros" role="group" aria-label="Filtros">
      <div className="filtros__acciones">
        <button type="button" ref={boton} className="boton" aria-haspopup="dialog" onClick={() => setAbierto(true)}>
          <Icono nombre="filtrar" tamano={20} />
          {pastillas.length ? `Filtrar (${pastillas.length})` : "Filtrar"}
        </button>
        {pastillas.length > 0 && <button type="button" className="filtros__limpiar" onClick={() => cambiar({})}>Limpiar</button>}
      </div>
      {pastillas.length > 0 && (
        <ul className="filtros__pastillas" aria-label="Filtros elegidos">
          {pastillas.map((p) => (
            <li key={p.sin[0]}>
              <button type="button" className="filtros__pastilla" aria-label={`Sacar el filtro ${p.texto}`}
                onClick={() => cambiar(Object.fromEntries(Object.entries(filtros).filter(([k]) => !p.sin.includes(k as keyof FiltrosHistorial))))}>
                <span>{p.texto}</span><Icono nombre="cerrar" tamano={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {abierto && (
        <DialogoFiltros filtros={filtros} dueno={dueno} hoyAr={hoyAr} alCerrar={() => setAbierto(false)}
          aplicar={(f) => { aplicar(f); setAbierto(false); }} />
      )}
    </div>
  );
}

type Periodo = "meses" | "anio" | "elegir";

/** Todo se elige junto y se aplica con "Ver cargas": en el campo, con poca señal, no se pide la lista en cada toque. */
function DialogoFiltros({ filtros, aplicar, dueno, hoyAr, alCerrar }: Props & { alCerrar: () => void }) {
  const campos = useLotes();
  const personas = usePersonas(dueno).data?.personas ?? [];
  const [tipo, setTipo] = useState(filtros.tipo);
  const [lote, setLote] = useState(filtros.lote ?? "");
  const [persona, setPersona] = useState(filtros.persona ?? "");
  const [anuladas, setAnuladas] = useState(filtros.anuladas);
  const [periodo, setPeriodo] = useState<Periodo>(!filtros.desde ? "meses" : esEsteAnio(filtros, hoyAr) ? "anio" : "elegir");
  const [desde, setDesde] = useState(filtros.desde ?? "");
  const [hasta, setHasta] = useState(filtros.hasta ?? "");
  const [errores, setErrores] = useState<{ desde?: string }>({});
  useIrAlError(errores);

  function ver() {
    const f: FiltrosHistorial = {};
    if (tipo) f.tipo = tipo;
    if (lote) f.lote = lote;
    if (persona) f.persona = persona;
    if (anuladas) f.anuladas = anuladas;
    if (periodo === "anio") f.desde = `${hoyAr.slice(0, 4)}-01-01`;
    if (periodo === "elegir") {
      if (!desde) return setErrores({ desde: "Elegí desde qué día." });
      if (desde > (hasta || hoyAr)) return setErrores({ desde: hasta ? "Tiene que ser antes de la fecha hasta." : "La fecha no puede ser futura." });
      f.desde = desde;
      if (hasta) f.hasta = hasta;
    }
    // Costo incompleto es de las labores: con otro tipo no diría nada.
    if (filtros.ver && (!tipo || tipo === "labor")) f.ver = filtros.ver;
    aplicar(f);
  }

  const opcion = (elegida: boolean, texto: string, elegir: () => void) => (
    <button key={texto} type="button" className={`boton boton--chico${elegida ? " boton--elegido" : ""}`} aria-pressed={elegida} onClick={elegir}>{texto}</button>
  );
  const conocido = !lote || campos.some((c) => c.lotes.some((l) => l.id === lote));

  return (
    <Dialogo titulo="Filtrar" alCerrar={alCerrar}>
      <div className="campo" role="group" aria-labelledby="filtro-tipo">
        <span id="filtro-tipo" className="filtros__rotulo">Tipo</span>
        <div className="opciones">
          {opcion(!tipo, "Todo", () => setTipo(undefined))}
          {TIPOS.map((t) => opcion(tipo === t.tipo, t.texto, () => setTipo(t.tipo)))}
        </div>
      </div>
      <div className="campo">
        <label htmlFor="filtro-lote">Lote</label>
        <select id="filtro-lote" value={lote} onChange={(e) => setLote(e.target.value)}>
          <option value="">Todos</option>
          {!conocido && <option value={lote}>Un lote</option>}
          {campos.map((c) => (
            <optgroup key={c.id} label={c.archivado ? `${c.nombre} (archivado)` : c.nombre}>
              {c.lotes.map((l) => <option key={l.id} value={l.id}>{l.nombre}</option>)}
            </optgroup>
          ))}
        </select>
      </div>
      {dueno && (
        <div className="campo">
          <label htmlFor="filtro-persona">Quién cargó</label>
          <select id="filtro-persona" value={persona} onChange={(e) => setPersona(e.target.value)}>
            <option value="">Todos</option>
            {persona && !personas.some((p) => p.id === persona) && <option value={persona}>Una persona</option>}
            {personas.map((p) => <option key={p.id} value={p.id}>{p.nombre ?? "Sin nombre"}{p.activa ? "" : " (sin acceso)"}</option>)}
          </select>
        </div>
      )}
      <div className="campo" role="group" aria-labelledby="filtro-fechas">
        <span id="filtro-fechas" className="filtros__rotulo">Fechas</span>
        <div className="opciones">
          {opcion(periodo === "meses", "6 meses", () => setPeriodo("meses"))}
          {opcion(periodo === "anio", "Este año", () => setPeriodo("anio"))}
          {opcion(periodo === "elegir", "Elegir", () => setPeriodo("elegir"))}
        </div>
      </div>
      {periodo === "elegir" && (
        <div className="filtros__fechas">
          <div className="campo">
            <label htmlFor="filtro-desde">Desde</label>
            <input id="filtro-desde" type="date" value={desde} max={hoyAr} onChange={(e) => { setDesde(e.target.value); setErrores({}); }}
              aria-invalid={!!errores.desde} aria-describedby={errores.desde ? "filtro-desde-error" : undefined} />
          </div>
          <div className="campo">
            <label htmlFor="filtro-hasta">Hasta (vacío: hoy)</label>
            <input id="filtro-hasta" type="date" value={hasta} max={hoyAr} onChange={(e) => { setHasta(e.target.value); setErrores({}); }} />
          </div>
          {errores.desde && <span id="filtro-desde-error" className="campo__error" role="alert">{errores.desde}</span>}
        </div>
      )}
      {dueno && (
        <div className="campo" role="group" aria-labelledby="filtro-anuladas">
          <span id="filtro-anuladas" className="filtros__rotulo">Anuladas</span>
          <div className="opciones">
            {opcion(!anuladas, "Sin anuladas", () => setAnuladas(undefined))}
            {opcion(anuladas === "con", "Incluirlas", () => setAnuladas("con"))}
            {opcion(anuladas === "solo", "Solo anuladas", () => setAnuladas("solo"))}
          </div>
        </div>
      )}
      <div className="botones dialogo__botones">
        <button type="button" className="boton" onClick={() => aplicar({})}>Limpiar</button>
        <button type="button" className="boton boton--principal" onClick={ver}>Ver cargas</button>
      </div>
    </Dialogo>
  );
}
