import { useState, type CSSProperties } from "react";
import { Link, useLocation } from "react-router-dom";
import { falloSinDatos } from "../api/consultas";
import { useGranos, usePonerPrecio } from "../api/granos";
import type { Granos as Lista, SilobolsaConGrano } from "../api/tipos";
import { puedeVerTodo, useYo } from "../sesion";
import { AvisoReintentar } from "../ui/Dato";
import { Cargando, Dialogo, Encabezado, useUnaVez } from "../ui/comunes";
import { Icono } from "../ui/iconos";
import { toneladas } from "../ui/silobolsas";
import { surcoDeCultivo } from "../ui/surco";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta } from "../util/fechas";
import { sumarTextos } from "../util/numeros";
import { CampoPrecio, PRECIO_VACIO, leerPrecio } from "./granos/comunes";

// Granos (RF-16, RF-30, RN-20): cuánto hay de cada uno, en qué silobolsa o acopio está, de qué lotes es y qué se vendió
// sin precio todavía. Sin importes, salvo para poner el precio: eso, solo quien ve todo (RB-18).

export function Granos() {
  const consulta = useGranos();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const origen = useOrigen();
  const g = consulta.data;
  const nada = g && g.silobolsas.length === 0 && g.acopios.length === 0;
  return (
    <>
      <Encabezado titulo="Granos" detalle="Lo que hay en silobolsas y acopios" volver={volver} />
      <div className="acciones-pantalla">
        <Link className="boton boton--principal" to="/cosecha/nueva" state={origen()}>Cargar cosecha</Link>
        {!nada && <Link className="boton" to="/granos/sacar" state={origen()}>Sacar grano</Link>}
      </div>
      {consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? <AvisoReintentar consulta={consulta} /> : (
        <>
          <SinPrecio ventas={consulta.data.sin_precio} />
          {nada ? <section className="hoja"><p className="vacio">No hay grano guardado. Aparece acá cuando cargues una cosecha.</p></section> : <Existencias g={consulta.data} />}
        </>
      )}
    </>
  );
}

/** Cuánto hay de cada grano, sumando silobolsas y acopios. */
function porGrano(g: Lista) {
  const suma = new Map<string, { nombre: string; bolsas: string[]; acopios: string[] }>();
  const de = (c: { id: string; nombre: string }) => suma.get(c.id) ?? suma.set(c.id, { nombre: c.nombre, bolsas: [], acopios: [] }).get(c.id)!;
  g.silobolsas.forEach((s) => de(s.cultivo).bolsas.push(s.toneladas));
  g.acopios.forEach((a) => de(a.cultivo).acopios.push(a.toneladas));
  return [...suma.values()].map((x) => ({ nombre: x.nombre, bolsas: sumarTextos(x.bolsas), acopios: sumarTextos(x.acopios), total: sumarTextos([...x.bolsas, ...x.acopios]) }))
    .sort((a, b) => Number(b.total) - Number(a.total));
}

function Existencias({ g }: { g: Lista }) {
  return (
    <>
      <div className="tarjetas" role="group" aria-label="Cuánto hay de cada grano">
        {porGrano(g).map((x) => (
          <div key={x.nombre} className="dato">
            <span className="dato__rotulo"><span className={`punto surco--${surcoDeCultivo(x.nombre)}`} aria-hidden="true" />{x.nombre}</span>
            <span className="dato__valor numero">{toneladas(x.total)}</span>
            <span className="dato__nota">{[Number(x.bolsas) !== 0 && `${toneladas(x.bolsas)} en silobolsas`, Number(x.acopios) !== 0 && `${toneladas(x.acopios)} en acopios`].filter(Boolean).join(" · ")}</span>
          </div>
        ))}
      </div>
      <div className="dos-columnas">
        {g.silobolsas.length > 0 && (
          <section className="hoja" aria-label="Silobolsas">
            <h2 className="hoja__titulo">Silobolsas</h2>
            <ul className="filas">{g.silobolsas.map((s) => <Bolsa key={s.id} s={s} />)}</ul>
          </section>
        )}
        {g.acopios.length > 0 && (
          <section className="hoja" aria-label="Acopios">
            <h2 className="hoja__titulo">Acopios</h2>
            <ul className="filas">
              {g.acopios.map((a) => (
                <li key={`${a.acopio.id}-${a.cultivo.id}`}>
                  <div className="fila">
                    <span className="fila__textos"><b>{a.acopio.nombre}</b><small>{a.cultivo.nombre}, sin vender</small><Faltante t={a.faltante} /></span>
                    <span className="fila__dato numero">{toneladas(a.toneladas)}</span>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}

const deQueLote = (l: SilobolsaConGrano["lotes"][number]) => (l.nombre ? `${l.nombre} (${l.campo})` : "Sin anotar de qué lote");

/** Salió más de lo que había (RN-32). */
const Faltante = ({ t }: { t: string }) => (Number(t) > 0 ? <small className="campo__error">Salieron {toneladas(t)} más de las cargadas. Revisalo.</small> : null);

function Bolsa({ s }: { s: SilobolsaConGrano }) {
  const { state } = useLocation();
  const varios = s.lotes.length > 1;
  return (
    <li>
      <Link className="fila" to={`/silobolsas/${s.id}`} state={{ de: { a: "/granos", texto: "Granos", estado: state } }}>
        <span className="fila__textos">
          <b>{s.nombre}</b>
          <small>{s.cultivo.nombre} · {s.donde ? `${s.donde.nombre} (${s.donde.campo})` : "en la casa"}</small>
          {varios ? (
            <>
              {/* Lo que puso cada lote: la barra acompaña, el número va escrito. */}
              <span className={`reparto surco--${surcoDeCultivo(s.cultivo.nombre)}`} aria-hidden="true" style={{ margin: "0.375rem 0" }}>
                {s.lotes.map((l, n) => <span key={l.id ?? n} style={{ "--parte": Math.max(0, Number(l.toneladas)), opacity: 1 - 0.25 * Math.min(n, 3) } as CSSProperties} />)}
              </span>
              {s.lotes.map((l, n) => <small key={l.id ?? n}>{deQueLote(l)}: {toneladas(l.toneladas)}</small>)}
            </>
          ) : s.lotes[0] && <small>{s.lotes[0].nombre ? `Del ${deQueLote(s.lotes[0])}` : deQueLote(s.lotes[0])}</small>}
          <Faltante t={s.faltante} />
        </span>
        <span className="fila__dato numero">{toneladas(s.toneladas)}</span>
        <span className="flecha"><Icono nombre="seguir" /></span>
      </Link>
    </li>
  );
}

function SinPrecio({ ventas }: { ventas: Lista["sin_precio"] }) {
  const yo = useYo();
  const [elegida, setElegida] = useState<Lista["sin_precio"][number] | null>(null);
  if (ventas.length === 0) return null;
  const pone = !!yo.data && puedeVerTodo(yo.data);
  return (
    <section className="hoja" aria-label="Vendido sin precio">
      <h2 className="hoja__titulo">Vendido, falta el precio</h2>
      <ul className="filas">
        {ventas.map((v) => (
          <li key={v.id}>
            <div className="fila">
              <span className="fila__textos">
                <b>{toneladas(v.toneladas)} de {v.cultivo.toLowerCase()}</b>
                <small>{fechaCorta(v.fecha)} · de {v.de}{v.comprador ? ` · a ${v.comprador}` : ""}</small>
              </span>
              {pone && <button type="button" className="boton boton--chico" onClick={() => setElegida(v)} aria-label={`Poner precio a ${toneladas(v.toneladas)} de ${v.cultivo.toLowerCase()}`}>Poner precio</button>}
            </div>
          </li>
        ))}
      </ul>
      {elegida && <DialogoPrecio venta={elegida} alCerrar={() => setElegida(null)} />}
    </section>
  );
}

function DialogoPrecio({ venta, alCerrar }: { venta: Lista["sin_precio"][number]; alCerrar: () => void }) {
  const [precio, setPrecio] = useState(PRECIO_VACIO);
  const [error, setError] = useState<{ precio?: string; tipo_cambio?: string }>({});
  const poner = usePonerPrecio();
  const unaVez = useUnaVez();
  const guardar = () => unaVez(async () => {
    const p = leerPrecio(precio);
    if ("error" in p) { setError({ [p.campo]: p.error }); return; }
    const { precio_t, ...resto } = p;
    if (precio_t === null) { setError({ precio: "Escribí el precio, por ejemplo 350." }); return; }
    try {
      await poner.mutateAsync({ id: venta.id, precio_t, ...resto });
      alCerrar();
    } catch (e) {
      setError({ precio: e instanceof Error ? e.message : "No se pudo guardar." });
    }
  });
  return (
    <Dialogo titulo="¿A cuánto se vendió?" alCerrar={alCerrar} bloqueado={poner.isPending}>
      <p className="suave">{toneladas(venta.toneladas)} de {venta.cultivo.toLowerCase()} de {venta.de}, {fechaCorta(venta.fecha)}.</p>
      <CampoPrecio id="precio-venta" etiqueta="Precio" precio={precio} cambiar={setPrecio} error={error.precio} errorDolar={error.tipo_cambio} />
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar} disabled={poner.isPending}>Volver</button>
        <button type="button" className="boton boton--principal" onClick={() => void guardar()} disabled={poner.isPending}>{poner.isPending ? "Guardando…" : "Guardar precio"}</button>
      </div>
    </Dialogo>
  );
}
