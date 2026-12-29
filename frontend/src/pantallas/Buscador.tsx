import { useEffect, useRef, useState, type ReactNode } from "react";
import { useCampos } from "../api/campos";
import { useProductos } from "../api/productos";
import { useYo } from "../sesion";
import { CARGAS } from "../ui/cargas";
import { Dialogo } from "../ui/comunes";
import { Dato, type Consulta } from "../ui/Dato";
import { Fila } from "../ui/Fila";
import { cultivoDelLote, lotesDe } from "../ui/lotes";
import { surcoDe } from "../ui/surco";
import { formatearSinCeros } from "../util/numeros";
import { coincide } from "../util/texto";
import { nombreConModelo } from "./labores/Insumos";
import { ANALISIS, CONFIGURACION, EXISTENCIAS, type Opcion } from "./Mas";

// El buscador (29/12/2026): se abre con la lupa de la franja del logo o con Ctrl+K y encuentra lotes, productos, pantallas y lo que se carga.
// Busca en lo que el panel ya tiene bajado, así que anda sin señal. Las pantallas llevan las mismas reglas que Más: quien no ve los
// costos o los márgenes tampoco las encuentra (RB-18).

const PANTALLAS: Opcion[] = [
  { a: "/inicio", titulo: "Inicio", detalle: "El campo de un vistazo", icono: "inicio" },
  { a: "/lotes", titulo: "Lotes", detalle: "Todos, por campo", icono: "lotes" },
  { a: "/historial", titulo: "Historial", detalle: "Todo lo cargado", icono: "historial" },
  ...ANALISIS, ...EXISTENCIAS, ...CONFIGURACION,
];
/** De cada cosa se ven estos; si hay más, se dice. */
const MAXIMO = 5;

export function Buscador({ alCerrar }: { alCerrar: () => void }) {
  const [texto, setTexto] = useState("");
  const campo = useRef<HTMLInputElement>(null);
  const resultados = useRef<HTMLDivElement>(null);
  // El diálogo toma el foco al abrirse; enseguida pasa al casillero, para escribir sin tocar nada más.
  useEffect(() => campo.current?.focus(), []);
  return (
    <Dialogo titulo="Buscar" alCerrar={alCerrar}>
      {/* Con Enter se abre lo primero que se encontró. */}
      <form role="search" onSubmit={(e) => { e.preventDefault(); resultados.current?.querySelector("a")?.click(); }}>
        <div className="campo">
          <label htmlFor="buscador">Lote, producto o pantalla</label>
          <input id="buscador" ref={campo} type="search" autoComplete="off" enterKeyHint="go" value={texto} onChange={(e) => setTexto(e.target.value)} />
        </div>
      </form>
      {/* Al elegir se cierra, también si lleva a la pantalla en la que ya se está. */}
      <div ref={resultados} className="buscador" data-buscador onClick={(e) => (e.target as Element).closest("a") && alCerrar()}>
        {texto.trim() ? <Resultados texto={texto} /> : <p className="suave">Por ejemplo, el nombre de un lote, “glifosato” o “lluvias”.</p>}
      </div>
      <button type="button" className="boton boton--ancho" onClick={alCerrar}>Cerrar</button>
    </Dialogo>
  );
}

function Resultados({ texto }: { texto: string }) {
  const yo = useYo().data;
  const campos = useCampos(false);
  const productos = useProductos();
  const lotes = lotesDe(campos.data?.campos ?? []).filter((l) => coincide(`${l.nombre} ${l.campo}`, texto));
  const insumos = (productos.data?.productos ?? []).filter((p) => coincide(nombreConModelo(p), texto));
  const pantallas = PANTALLAS.filter((o) => (!o.para || (!!yo && o.para(yo))) && coincide(o.titulo, texto));
  const cargas = CARGAS.filter((c) => coincide(`cargar ${c.titulo}`, texto));
  const listo = !!campos.data && !!productos.data;
  return (
    <>
      <Grupo titulo="Lotes" consulta={campos}>
        {lotes.map((l) => (
          <Fila key={l.id} a={`/lotes/${encodeURIComponent(l.id)}`} surco={surcoDe(l)} titulo={l.nombre} detalle={`${l.campo} · ${cultivoDelLote(l)}`} dato={`${formatearSinCeros(l.ha_limpias)} ha`} />
        ))}
      </Grupo>
      <Grupo titulo="Productos" consulta={productos}>
        {insumos.map((p) => <Fila key={p.producto_id} a={`/productos?producto=${encodeURIComponent(nombreConModelo(p))}`} icono="producto" titulo={nombreConModelo(p)} detalle="En el stock" />)}
      </Grupo>
      <Grupo titulo="Pantallas">{pantallas.map((o) => <Fila key={o.a} a={o.a} icono={o.icono} titulo={o.titulo} detalle={o.detalle} />)}</Grupo>
      <Grupo titulo="Cargar">{cargas.map((c) => <Fila key={c.a} a={c.a} icono={c.icono} titulo={c.titulo} detalle={c.detalle} />)}</Grupo>
      {listo && lotes.length + insumos.length + pantallas.length + cargas.length === 0 && <p className="vacio" role="status">No hay nada con ese nombre.</p>}
    </>
  );
}

function Grupo({ titulo, consulta, children }: { titulo: string; consulta?: Consulta; children: ReactNode[] }) {
  const esperando = !!consulta && consulta.data === undefined;
  if (children.length === 0 && !esperando) return null;
  const faltan = children.length - MAXIMO;
  return (
    <section aria-label={titulo}>
      <h3>{titulo}</h3>
      {esperando ? <Dato consulta={consulta} alto={1}>{null}</Dato> : <ul className="filas">{children.slice(0, MAXIMO)}</ul>}
      {faltan > 0 && <p className="suave">Hay {faltan} más: escribí algo más para achicar la lista.</p>}
    </section>
  );
}
