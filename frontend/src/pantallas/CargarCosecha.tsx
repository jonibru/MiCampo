import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { ErrorApi } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { useCargarCosecha, useOpcionesCosecha } from "../api/granos";
import type { CargaGrano, DatosCosecha, DestinoCosecha, OpcionesCosecha, ParteCosecha, ResultadoLote } from "../api/tipos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, Cargando, Encabezado, Opcion, useIrAlError, useUnaVez } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { toneladas } from "../ui/silobolsas";
import { useOrigen, useVolver } from "../ui/volver";
import { hoy } from "../util/fechas";
import { formatearSinCeros, leerNumero, normalizarNumero, partirTexto, sumarTextos } from "../util/numeros";
import { ACOPIO_NUEVO, CampoAcopio, CampoFecha, CampoNumero, CamposVenta, ErrorDe, VENTA_VACIA, atar, leerVenta, useClaveDe, type Errores, type Venta } from "./granos/comunes";

// Cargar una cosecha (RF-14; pedido del 28/12/2026): cuánto salió de un lote en el día y a dónde fue. Puede ir a varios
// lugares: cada uno es una parte, y se guardan todas juntas. Con eso salen el rinde, el grano que hay y el margen del lote.

const NUEVA_CASA = "casa";
const NUEVA_LOTE = "lote";
const NO_DESCONTAR = "no";

interface Parte { id: number; destino: DestinoCosecha | null; cantidad: string; bolsa: string; nombre: string | null; vacia: string | null; acopio: string; acopioNuevo: string; venta: Venta; repetida: "otra" | "misma" | null }
const parteNueva = (id: number): Parte => ({ id, destino: null, cantidad: "", bolsa: "", nombre: null, vacia: null, acopio: "", acopioNuevo: "", venta: VENTA_VACIA, repetida: null });

/** Los datos del formulario que marca el backend: `partes.<n>.<campo>` va al control de esa parte. */
const CAMPO_DE_PARTE: Record<string, string> = { toneladas: "cantidad", silobolsa: "bolsa", lote_silobolsa_id: "bolsa", acopio: "acopio_id", vacia_id: "vacia" };

/** "Casa-02" si otra parte ya usa "Casa-01": el número que sigue. */
function elQueSigue(nombre: string, usados: string[]): string {
  const m = /^(.*-)(\d+)$/.exec(nombre);
  let n = nombre;
  for (let k = m ? Number(m[2]) : 0; m && usados.includes(n); ) n = `${m[1]}${String(++k).padStart(m[2].length, "0")}`;
  return n;
}

/** Esos kilos parecen ya cargados: qué se puede contestar. */
interface Repetida { parte: number; mensaje: string; sePuedeUnir: boolean }

const esNueva = (p: Parte) => p.bolsa === NUEVA_CASA || p.bolsa === NUEVA_LOTE;

/** El nombre de cada silobolsa nueva: el escrito o el que sigue, sin repetir entre las partes. */
function nombresDe(partes: Parte[], o: OpcionesCosecha): string[] {
  const usados: string[] = [];
  return partes.map((p) => {
    if (p.destino !== "bolson" || !esNueva(p)) return "";
    const nombre = p.nombre ?? elQueSigue(p.bolsa === NUEVA_CASA ? o.nombre_en_casa : o.nombre_en_lote, usados);
    usados.push(nombre);
    return nombre;
  });
}

export function CargarCosecha() {
  const [hecha, setHecha] = useState<{ cargas: CargaGrano[]; resultado: ResultadoLote } | null>(null);
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/granos", texto: "Granos" });
  const origen = useOrigen();
  return (
    <>
      <Encabezado titulo="Cargar cosecha" detalle="Lo que salió de un lote y a dónde fue" volver={volver} />
      <section className="hoja">
        {hecha ? (
          <div aria-label="Listo">
            <Aviso tipo="ok" titulo="Listo">{hecha.cargas.map((c) => <div key={c.id}>{c.que_fue}.</div>)}</Aviso>
            <p>
              {hecha.cargas[0].lote?.nombre} lleva {toneladas(hecha.resultado.cosechado)}
              {hecha.resultado.rinde && <>: <strong>{formatearSinCeros(hecha.resultado.rinde)} kg por ha</strong></>}.
            </p>
            <div className="botones">
              <Link className="boton" to="/granos" state={origen()}>Ver los granos</Link>
              <button type="button" className="boton boton--principal" onClick={() => { setHecha(null); setVuelta(vuelta + 1); }}>Cargar otra</button>
            </div>
          </div>
        ) : <FormCosecha key={vuelta} alGuardar={setHecha} />}
      </section>
    </>
  );
}

function FormCosecha({ alGuardar }: { alGuardar: (r: { cargas: CargaGrano[]; resultado: ResultadoLote }) => void }) {
  const [buscado] = useSearchParams();
  const campos = useCampos();
  // Los sembrados primero: son los que se cosechan.
  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => ({ id: l.id, texto: `${l.nombre} · ${c.nombre}${l.ciclo?.cultivo ? ` (${l.ciclo.cultivo.nombre.toLowerCase()})` : ""}`, sembrado: !!l.ciclo?.cultivo })))
    .sort((a, b) => Number(b.sembrado) - Number(a.sembrado));
  const [loteId, setLote] = useState(buscado.get("lote") ?? "");
  // null = "hoy", que se calcula al guardar: si la pantalla queda abierta y pasa la medianoche, sigue siendo hoy (RB-25).
  const [fechaElegida, setFecha] = useState<string | null>(null);
  const [humedad, setHumedad] = useState("");
  const [partes, setPartes] = useState<Parte[]>([parteNueva(1)]);
  const [errores, setErrores] = useState<Errores>({});
  const opciones = useOpcionesCosecha(loteId, fechaElegida ?? hoy());
  const o = opciones.data;
  const cargar = useCargarCosecha();
  const unaVez = useUnaVez();
  const claveDe = useClaveDe();
  useIrAlError(errores);
  useMarcarCarga("cosecha", humedad.trim() !== "" || partes.some((p) => p.cantidad.trim() !== "" || p.destino !== null));
  // Las silobolsas y los nombres son de cada grano y campo: con otro lote se eligen de nuevo.
  useEffect(() => setPartes((ps) => ps.map((p) => ({ ...p, bolsa: "", nombre: null, repetida: null }))), [loteId]);
  const [repetida, setRepetida] = useState<Repetida | null>(null);

  // Lo contestado («es otra») valía para esos datos.
  const cambiar = (id: number, c: Partial<Parte>) => { setRepetida(null); setPartes((ps) => ps.map((p) => (p.id === id ? { ...p, repetida: null, ...c } : p))); };
  const nombres = o ? nombresDe(partes, o) : [];
  const total = sumarTextos(partes.map((p) => normalizarNumero(p.cantidad) ?? "0"));

  function enviar(e: FormEvent) {
    e.preventDefault();
    guardar(partes);
  }

  function contestar(p: Parte, respuesta: "otra" | "misma") {
    const nuevas = partes.map((x) => (x.id === p.id ? { ...x, repetida: respuesta } : x));
    setPartes(nuevas);
    guardar(nuevas);
  }

  function guardar(partes: Parte[]) {
    setRepetida(null);
    void unaVez(async () => {
      const mal: Errores = {};
      if (!loteId) mal.lote_id = "Elegí el lote.";
      const h = humedad.trim() === "" ? { ok: null } : leerNumero(humedad, "Escribí la humedad, por ejemplo 10,5.");
      if ("error" in h) mal.humedad = h.error;
      const leerParte = (p: Parte, n: number): ParteCosecha | null => {
        const t = leerNumero(p.cantidad, "Escribí las toneladas, por ejemplo 60.");
        if ("error" in t) mal[`${n}.cantidad`] = t.error;
        const toneladas = "ok" in t ? t.ok : "";
        if (p.destino === "bolson") {
          if (!p.bolsa) mal[`${n}.bolsa`] = "Elegí en qué silobolsa.";
          if (!esNueva(p)) return { destino: p.destino, toneladas, silobolsa_id: p.bolsa };
          if (!nombres[n]?.trim()) mal[`${n}.bolsa`] = "Escribí el nombre de la silobolsa.";
          const vacia = vaciaDe(p, o);
          if (o && o.vacias.length > 0 && !vacia) mal[`${n}.vacia`] = "Elegí qué silobolsa vacía se usó.";
          return { destino: p.destino, toneladas, silobolsa: nombres[n]?.trim(), lote_silobolsa_id: p.bolsa === NUEVA_LOTE ? loteId : null, vacia_id: vacia && vacia !== NO_DESCONTAR ? vacia : null };
        }
        if (p.destino === "acopio") {
          const deLaLista = p.acopio && p.acopio !== ACOPIO_NUEVO;
          if (!deLaLista && !p.acopioNuevo.trim()) mal[`${n}.acopio_id`] = "Decí a qué acopio fue.";
          return { destino: p.destino, toneladas, ...(deLaLista ? { acopio_id: p.acopio } : { acopio: p.acopioNuevo.trim() }) };
        }
        if (p.destino === "directa") {
          const v = leerVenta(p.venta);
          if ("error" in v) { mal[`${n}.${v.campo}`] = v.error; return null; }
          return { destino: p.destino, toneladas, ...v };
        }
        mal[`${n}.destino`] = "Elegí a dónde fue.";
        return null;
      };
      const listas = partes.map((p, n) => {
        const leida = leerParte(p, n);
        return leida && p.repetida ? { ...leida, repetida: p.repetida } : leida;
      });
      setErrores(mal);
      if (Object.keys(mal).length > 0 || "error" in h || !o) return;
      const datos: DatosCosecha = { fecha: fechaElegida ?? hoy(), lote_id: loteId, ciclo_id: o.ciclo.id, humedad: h.ok, partes: listas as ParteCosecha[] };
      try {
        alGuardar(await cargar.mutateAsync({ datos, clave: claveDe(datos) }));
      } catch (err) {
        const [, n, campo] = /^partes\.(\d+)\.(.+)$/.exec((err instanceof ErrorApi && err.campo) || "") ?? [];
        if (n && campo === "repetida" && err instanceof ErrorApi) {
          setRepetida({ parte: Number(n), mensaje: err.message, sePuedeUnir: err.caso === "silobolsa_ya_cargada" });
          return;
        }
        if (err instanceof ErrorApi && err.caso === "ciclo_cambio") void opciones.refetch();
        const suelto = err instanceof ErrorApi && ["lote_id", "fecha", "humedad"].includes(err.campo ?? "") ? err.campo! : "general";
        setErrores({ [n ? `${n}.${CAMPO_DE_PARTE[campo] ?? campo}` : suelto]: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  const sinSiembra = opciones.error instanceof ErrorApi && opciones.error.caso === "ciclo_sin_siembra";
  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar cosecha">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      {falloSinDatos(campos) && <AvisoReintentar consulta={campos} />}
      <div className="campo">
        <label htmlFor="cos-lote">Lote</label>
        <select {...atar("cos-lote", errores.lote_id)} value={loteId} onChange={(e) => setLote(e.target.value)}>
          <option value="">Elegí…</option>
          {lotes.map((l) => <option key={l.id} value={l.id}>{l.texto}</option>)}
        </select>
        <ErrorDe id="cos-lote" error={errores.lote_id} />
      </div>
      <CampoFecha id="cos-fecha" etiqueta="Fecha de la cosecha" fecha={fechaElegida ?? hoy()} elegir={setFecha} error={errores.fecha} />

      {!loteId ? <p className="suave">Elegí el lote para seguir.</p> : opciones.isPending ? <Cargando /> : sinSiembra ? (
        <Aviso tipo="atencion">
          {opciones.error!.message} <Link to={`/labores/nueva?lote=${encodeURIComponent(loteId)}`}>Cargar la siembra</Link>
        </Aviso>
      ) : !o ? <AvisoReintentar consulta={opciones} /> : (
        <>
          <p className="suave">
            {o.ciclo.nombre}, {formatearSinCeros(o.ciclo.ha)} ha.{" "}
            {o.rinde ? `Ya lleva ${toneladas(o.cosechado)} cosechadas (${formatearSinCeros(o.rinde)} kg por ha).` : "Todavía sin cosecha cargada."}
          </p>
          {partes.map((p, n) => (
            <fieldset key={p.id} className="parte" aria-label={partes.length > 1 ? `Parte ${n + 1}` : "Cuánto y a dónde"}>
              {partes.length > 1 && (
                <div className="hoja__cabeza">
                  <h2 className="hoja__titulo">Parte {n + 1}</h2>
                  <button type="button" className="boton boton--chico" onClick={() => { setPartes(partes.filter((x) => x.id !== p.id)); setErrores({}); setRepetida(null); }}>Sacar</button>
                </div>
              )}
              <CampoNumero id={`cos-${p.id}-cantidad`} etiqueta="Cuánto salió" unidad="toneladas" valor={p.cantidad} cambiar={(cantidad) => cambiar(p.id, { cantidad })} error={errores[`${n}.cantidad`]} />
              <div className="campo" role="group" aria-label="A dónde fue">
                <span className="campo__rotulo">A dónde fue</span>
                <div className="opciones">
                  <Opcion elegida={p.destino === "bolson"} elegir={() => cambiar(p.id, { destino: "bolson" })}>Silobolsa</Opcion>
                  <Opcion elegida={p.destino === "acopio"} elegir={() => cambiar(p.id, { destino: "acopio" })}>Acopio</Opcion>
                  <Opcion elegida={p.destino === "directa"} elegir={() => cambiar(p.id, { destino: "directa" })}>Ya vendido</Opcion>
                </div>
                <ErrorDe id={`cos-${p.id}-destino`} error={errores[`${n}.destino`]} />
              </div>
              {p.destino === "bolson" && <CamposBolsa parte={p} o={o} nombre={nombres[n]} cambiar={(c) => cambiar(p.id, c)} errorBolsa={errores[`${n}.bolsa`]} errorVacia={errores[`${n}.vacia`]} />}
              {p.destino === "acopio" && (
                <CampoAcopio id={`cos-${p.id}-acopio`} etiqueta="A qué acopio" acopios={o.acopios} elegido={p.acopio} elegir={(acopio) => cambiar(p.id, { acopio })}
                  nombre={p.acopioNuevo} escribir={(acopioNuevo) => cambiar(p.id, { acopioNuevo })} error={errores[`${n}.acopio_id`]} />
              )}
              {p.destino === "directa" && (
                <CamposVenta id={`cos-${p.id}`} venta={p.venta} cambiar={(venta) => cambiar(p.id, { venta })} errores={{ precio: errores[`${n}.precio`], tipo_cambio: errores[`${n}.tipo_cambio`], comprador: errores[`${n}.comprador`] }} />
              )}
              {repetida?.parte === n && (
                <Aviso tipo="atencion">
                  <div role="group" aria-label="Kilos ya cargados">
                    <p style={{ marginTop: 0 }}>{repetida.mensaje}{!repetida.sePuedeUnir && " Si es la misma, no la guardes."}</p>
                    <div className="botones">
                      {repetida.sePuedeUnir && <button type="button" className="boton boton--chico" onClick={() => contestar(p, "misma")}>Es la misma</button>}
                      <button type="button" className="boton boton--chico" onClick={() => contestar(p, "otra")}>Es otra, cargarla</button>
                    </div>
                  </div>
                </Aviso>
              )}
            </fieldset>
          ))}
          <p><button type="button" className="boton" onClick={() => setPartes([...partes, parteNueva(Math.max(0, ...partes.map((p) => p.id)) + 1)])}>Otra parte fue a otro lado</button></p>
          <CampoNumero id="cos-humedad" etiqueta="Humedad (opcional)" unidad="%" valor={humedad} cambiar={setHumedad} error={errores.humedad} />
          {Number(total) > 0 && Number(o.ciclo.ha) > 0 && (
            <p role="status">
              Con esto el lote lleva {toneladas(sumarTextos([o.cosechado, total]))}: <strong>{formatearSinCeros(partirTexto(enKilos(sumarTextos([o.cosechado, total])), o.ciclo.ha, 0))} kg por ha</strong>.
            </p>
          )}
          <button type="submit" className="boton boton--principal" disabled={cargar.isPending}>{cargar.isPending ? "Guardando…" : "Guardar cosecha"}</button>
        </>
      )}
    </form>
  );
}

/** "60.5" toneladas, "60500" kilos. */
const enKilos = (t: string) => partirTexto(t, "0.001", 2);

/** La vacía que sale del stock: la elegida o, si hay una sola clase, esa (RF-19). */
const vaciaDe = (p: Parte, o: OpcionesCosecha | undefined) => p.vacia ?? (o?.vacias.length === 1 ? o.vacias[0].id : "");

function CamposBolsa({ parte: p, o, nombre, cambiar, errorBolsa, errorVacia }: {
  parte: Parte; o: OpcionesCosecha; nombre: string; cambiar: (c: Partial<Parte>) => void; errorBolsa?: string; errorVacia?: string;
}) {
  const id = `cos-${p.id}-bolsa`;
  const vacia = `cos-${p.id}-vacia`;
  return (
    <>
      <div className="campo">
        <label htmlFor={id}>En qué silobolsa</label>
        <select {...atar(id, esNueva(p) ? undefined : errorBolsa)} value={p.bolsa} onChange={(e) => cambiar({ bolsa: e.target.value, nombre: null })}>
          <option value="">Elegí…</option>
          {o.silobolsas.map((s) => <option key={s.id} value={s.id}>{s.nombre} · tiene {toneladas(s.toneladas)}</option>)}
          <option value={NUEVA_CASA}>Una nueva, en la casa</option>
          <option value={NUEVA_LOTE}>Una nueva, en el lote</option>
        </select>
        {!esNueva(p) && <ErrorDe id={id} error={errorBolsa} />}
      </div>
      {esNueva(p) && (
        <div className="campo">
          <label htmlFor={`${id}-nombre`}>Nombre de la silobolsa</label>
          <input {...atar(`${id}-nombre`, errorBolsa, true)} autoComplete="off" maxLength={60} value={nombre} onChange={(e) => cambiar({ nombre: e.target.value })} />
          <span id={`${id}-nombre-ayuda`} className="campo__ayuda">Es el que sigue. Anotalo en la bolsa para reconocerla.</span>
          <ErrorDe id={`${id}-nombre`} error={errorBolsa} />
        </div>
      )}
      {esNueva(p) && o.vacias.length > 0 && (
        <div className="campo">
          <label htmlFor={vacia}>Silobolsa vacía que se usó</label>
          <select {...atar(vacia, errorVacia)} value={vaciaDe(p, o)} onChange={(e) => cambiar({ vacia: e.target.value })}>
            {o.vacias.length > 1 && <option value="">Elegí…</option>}
            {o.vacias.map((v) => <option key={v.id} value={v.id}>{v.nombre} · {formatearSinCeros(v.stock)} en stock</option>)}
            <option value={NO_DESCONTAR}>No descontar del stock</option>
          </select>
          <span className="campo__ayuda">Si la bolsa es ajena o ya cargaste el uso, elegí «No descontar del stock».</span>
          <ErrorDe id={vacia} error={errorVacia} />
        </div>
      )}
    </>
  );
}
