import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { ErrorApi } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { useCargarSalida, useGranos } from "../api/granos";
import type { CargaGrano, DatosSalida, Granos } from "../api/tipos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { AvisoReintentar } from "../ui/Dato";
import { Aviso, Cargando, Encabezado, Opcion, useIrAlError, useUnaVez } from "../ui/comunes";
import { toneladas } from "../ui/silobolsas";
import { useOrigen, useVolver } from "../ui/volver";
import { hoy } from "../util/fechas";
import { leerNumero } from "../util/numeros";
import { ACOPIO_NUEVO, CampoAcopio, CampoFecha, CampoNumero, CamposVenta, ErrorDe, VENTA_VACIA, atar, leerVenta, useClaveDe, type Errores } from "./granos/comunes";

// Sacar grano (RF-16, RF-30): venderlo, llevarlo a un acopio, pagar un alquiler o avisar que la silobolsa quedó vacía.

type Tipo = DatosSalida["tipo"];
interface Hecha { carga: CargaGrano; queda: string; avisos: string[] }
const TIPOS: { tipo: Tipo; texto: string }[] = [
  { tipo: "venta", texto: "Se vendió" }, { tipo: "envio", texto: "Fue a un acopio" }, { tipo: "alquiler", texto: "Pagó un alquiler" }, { tipo: "ajuste", texto: "Consumo o pérdida" }, { tipo: "vaciado", texto: "Quedó vacía" },
];
const CAMPO_DE_ERROR: Record<string, string> = { desde: "desde", toneladas: "cantidad", acopio_destino_id: "acopio", acopio_destino: "acopio", campo_id: "campo", precio: "precio", tipo_cambio: "tipo_cambio", humedad: "humedad", patente: "patente", carta_porte: "carta_porte", kg_brutos: "kg_brutos", tara_kg: "tara_kg", motivo: "motivo", comprador: "comprador", fecha: "fecha", tipo: "tipo" };

/** De dónde puede salir: cada silobolsa y cada acopio, por grano. */
const lugares = (g: Granos) => [
  ...g.silobolsas.map((s) => ({ clave: `s:${s.id}`, texto: `${s.nombre} · ${toneladas(s.toneladas)} de ${s.cultivo.nombre.toLowerCase()}`, bolsa: true, datos: { silobolsa_id: s.id } })),
  ...g.acopios.map((a) => ({ clave: `a:${a.acopio.id}:${a.cultivo.id}`, texto: `${a.acopio.nombre} · ${toneladas(a.toneladas)} de ${a.cultivo.nombre.toLowerCase()}`, bolsa: false, datos: { acopio_id: a.acopio.id, cultivo_id: a.cultivo.id } })),
];

/** Los datos que casi nunca hacen falta: van cerrados. `numero`: el ejemplo de los que son números. */
const MAS = {
  humedad: { etiqueta: "Humedad", unidad: "%", numero: "10,5" }, carta_porte: { etiqueta: "Carta de porte" }, patente: { etiqueta: "Patente" },
  kg_brutos: { etiqueta: "Kilos brutos", unidad: "kg", numero: "45000" }, tara_kg: { etiqueta: "Tara", unidad: "kg", numero: "15000" },
};
const MAS_VACIO = { humedad: "", carta_porte: "", patente: "", kg_brutos: "", tara_kg: "" };

function MasDatos({ venta, camion, mas, cambiar, errores }: { venta: boolean; camion: boolean; mas: typeof MAS_VACIO; cambiar: (c: Partial<typeof MAS_VACIO>) => void; errores: Errores }) {
  const claves = (Object.keys(MAS) as (keyof typeof MAS)[]).filter((c) => (c === "humedad" ? venta : camion));
  const [abierto, setAbierto] = useState(false);
  const conError = claves.some((c) => errores[c]);
  if (claves.length === 0) return null;
  if (!abierto && !conError) return <p><button type="button" className="boton boton--chico" aria-expanded={false} onClick={() => setAbierto(true)}>{camion ? "Agregar datos del camión" : "Agregar la humedad"}</button></p>;
  return (
    <div role="group" aria-label="Más datos">
      {claves.map((c) => {
        const d: { etiqueta: string; unidad?: string } = MAS[c];
        return d.unidad ? (
          <CampoNumero key={c} id={`sal-${c}`} etiqueta={`${d.etiqueta} (opcional)`} unidad={d.unidad} valor={mas[c]} cambiar={(v) => cambiar({ [c]: v })} error={errores[c]} />
        ) : (
          <div key={c} className="campo">
            <label htmlFor={`sal-${c}`}>{d.etiqueta} (opcional)</label>
            <input {...atar(`sal-${c}`, errores[c])} autoComplete="off" maxLength={c === "patente" ? 20 : 40} value={mas[c]} onChange={(e) => cambiar({ [c]: e.target.value })} />
            <ErrorDe id={`sal-${c}`} error={errores[c]} />
          </div>
        );
      })}
    </div>
  );
}

export function SacarGrano() {
  const [hecha, setHecha] = useState<Hecha | null>(null);
  const [vuelta, setVuelta] = useState(0);
  const consulta = useGranos();
  const volver = useVolver({ a: "/granos", texto: "Granos" });
  const origen = useOrigen();
  return (
    <>
      <Encabezado titulo="Sacar grano" detalle="De una silobolsa o de un acopio" volver={volver} />
      <section className="hoja">
        {hecha ? (
          <div aria-label="Listo">
            <Aviso tipo="ok">Listo: {hecha.carga.que_fue}.{hecha.carga.tipo !== "vaciado" && Number(hecha.queda) >= 0 ? ` Quedan ${toneladas(hecha.queda)}.` : ""}</Aviso>
            {/* Se permite y se avisa (RN-32). */}
            {Number(hecha.queda) < 0 && <Aviso tipo="atencion">Salieron {toneladas(hecha.queda.slice(1))} más de las que había cargadas. Fijate si falta cargar una cosecha.</Aviso>}
            {hecha.avisos.map((a) => <Aviso key={a} tipo="atencion">{a}</Aviso>)}
            <div className="botones">
              <Link className="boton" to="/granos" state={origen()}>Ver los granos</Link>
              <button type="button" className="boton boton--principal" onClick={() => { setHecha(null); setVuelta(vuelta + 1); }}>Cargar otra salida</button>
            </div>
          </div>
        ) : consulta.isPending ? <Cargando /> : falloSinDatos(consulta) ? <AvisoReintentar consulta={consulta} /> : (
          <FormSalida key={vuelta} g={consulta.data} alGuardar={setHecha} />
        )}
      </section>
    </>
  );
}

function FormSalida({ g, alGuardar }: { g: Granos; alGuardar: (r: Hecha) => void }) {
  const [buscado] = useSearchParams();
  const campos = useCampos();
  const opciones = lugares(g);
  const [desde, setDesde] = useState(() => (buscado.get("silobolsa") ? `s:${buscado.get("silobolsa")}` : ""));
  const [tipo, setTipo] = useState<Tipo | null>(null);
  const [fechaElegida, setFecha] = useState<string | null>(null);
  const [cantidad, setCantidad] = useState("");
  const [acopio, setAcopio] = useState("");
  const [acopioNuevo, setAcopioNuevo] = useState("");
  const [campoId, setCampo] = useState("");
  const [venta, setVenta] = useState(VENTA_VACIA);
  const [motivo, setMotivo] = useState("");
  const [mas, setMas] = useState(MAS_VACIO);
  const [errores, setErrores] = useState<Errores>({});
  const cargar = useCargarSalida();
  const unaVez = useUnaVez();
  const claveDe = useClaveDe();
  useIrAlError(errores);
  useMarcarCarga("grano", cantidad.trim() !== "" || tipo !== null);
  const lugar = opciones.find((o) => o.clave === desde);
  // De un acopio solo se vende o se paga: ni se lleva a otro ni queda vacío.
  const tipos = TIPOS.filter((t) => !lugar || lugar.bolsa || ["venta", "alquiler", "ajuste"].includes(t.tipo));
  const elegido = tipos.some((t) => t.tipo === tipo) ? tipo : null;

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      const mal: Errores = {};
      if (!lugar) mal.desde = "Elegí de dónde salió.";
      if (!elegido) mal.tipo = "Elegí qué se hizo.";
      const t = elegido === "vaciado" ? null : leerNumero(cantidad, "Escribí las toneladas, por ejemplo 30.");
      if (t && "error" in t) mal.cantidad = t.error;
      const deLaLista = acopio && acopio !== ACOPIO_NUEVO;
      if (elegido === "envio" && !deLaLista && !acopioNuevo.trim()) mal.acopio = "Decí a qué acopio fue.";
      if (elegido === "alquiler" && !campoId) mal.campo = "Elegí el campo que se paga.";
      const v = elegido === "venta" ? leerVenta(venta) : null;
      if (v && "error" in v) mal[v.campo] = v.error;
      const conCamion = lugar?.bolsa && (elegido === "envio" || elegido === "venta");
      const extras: Partial<Record<keyof typeof MAS_VACIO, string>> = {};
      for (const [clave, { numero }] of Object.entries(MAS) as [keyof typeof MAS_VACIO, { numero?: string }][]) {
        const escrito = mas[clave].trim();
        if (!escrito || (clave === "humedad" ? elegido !== "venta" : !conCamion)) continue;
        const leido = numero ? leerNumero(escrito, `Escribí un número, por ejemplo ${numero}.`) : { ok: escrito };
        if ("error" in leido) mal[clave] = leido.error; else extras[clave] = leido.ok;
      }
      setErrores(mal);
      if (Object.keys(mal).length > 0 || !lugar || !elegido || (v && "error" in v)) return;
      const datos: DatosSalida = {
        tipo: elegido, fecha: fechaElegida ?? hoy(), ...lugar.datos, ...(t && "ok" in t ? { toneladas: t.ok } : {}), ...v,
        ...(elegido === "envio" ? (deLaLista ? { acopio_destino_id: acopio } : { acopio_destino: acopioNuevo.trim() }) : {}),
        ...(elegido === "alquiler" ? { campo_id: campoId } : {}), ...(elegido === "ajuste" ? { motivo: motivo.trim() || null } : {}), ...extras,
      };
      try {
        alGuardar(await cargar.mutateAsync({ datos, clave: claveDe(datos) }));
      } catch (err) {
        const campo = err instanceof ErrorApi && err.campo ? CAMPO_DE_ERROR[err.campo] : undefined;
        setErrores({ [campo ?? "general"]: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  if (opciones.length === 0) return <p className="vacio">No hay grano guardado para sacar.</p>;
  return (
    <form onSubmit={enviar} noValidate aria-label="Sacar grano">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      <div className="campo">
        <label htmlFor="sal-desde">De dónde salió</label>
        <select {...atar("sal-desde", errores.desde)} value={lugar ? desde : ""} onChange={(e) => setDesde(e.target.value)}>
          <option value="">Elegí…</option>
          {opciones.map((o) => <option key={o.clave} value={o.clave}>{o.texto}</option>)}
        </select>
        <ErrorDe id="sal-desde" error={errores.desde} />
      </div>
      <div className="campo" role="group" aria-label="Qué se hizo">
        <span className="campo__rotulo">Qué se hizo</span>
        <div className="opciones">{tipos.map((t) => <Opcion key={t.tipo} elegida={elegido === t.tipo} elegir={() => setTipo(t.tipo)}>{t.texto}</Opcion>)}</div>
        <ErrorDe id="sal-tipo" error={errores.tipo} />
      </div>
      <CampoFecha id="sal-fecha" etiqueta="Fecha de la salida" fecha={fechaElegida ?? hoy()} elegir={setFecha} error={errores.fecha} />
      {elegido === "vaciado" ? <p className="suave">Lo que quede en los papeles sale del stock. El rinde del lote no cambia.</p> : (
        <CampoNumero id="sal-cantidad" etiqueta="Cuánto salió" unidad="toneladas" valor={cantidad} cambiar={setCantidad} error={errores.cantidad} />
      )}
      {elegido === "envio" && (
        <CampoAcopio id="sal-acopio" etiqueta="A qué acopio" acopios={g.lista_acopios} elegido={acopio} elegir={setAcopio} nombre={acopioNuevo} escribir={setAcopioNuevo} error={errores.acopio} />
      )}
      {elegido === "venta" && <CamposVenta id="sal" venta={venta} cambiar={setVenta} errores={errores} />}
      {elegido === "ajuste" && (
        <div className="campo">
          <label htmlFor="sal-motivo">Qué pasó (opcional)</label>
          <input {...atar("sal-motivo", errores.motivo, true)} autoComplete="off" maxLength={200} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
          <span id="sal-motivo-ayuda" className="campo__ayuda">Por ejemplo: para los animales, se mojó. El rinde del lote no cambia.</span>
          <ErrorDe id="sal-motivo" error={errores.motivo} />
        </div>
      )}
      {(elegido === "venta" || (elegido === "envio" && lugar?.bolsa)) && (
        <MasDatos venta={elegido === "venta"} camion={!!lugar?.bolsa} mas={mas} cambiar={(c) => setMas({ ...mas, ...c })} errores={errores} />
      )}
      {elegido === "alquiler" && (
        <div className="campo">
          <label htmlFor="sal-campo">Qué campo se paga</label>
          <select {...atar("sal-campo", errores.campo, true)} value={campoId} onChange={(e) => setCampo(e.target.value)}>
            <option value="">Elegí…</option>
            {(campos.data?.campos ?? []).map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
          </select>
          <span id="sal-campo-ayuda" className="campo__ayuda">Es el grano que se le entrega al dueño del campo. No cuenta como venta.</span>
          <ErrorDe id="sal-campo" error={errores.campo} />
        </div>
      )}
      <button type="submit" className="boton boton--principal" disabled={cargar.isPending}>{cargar.isPending ? "Guardando…" : "Guardar"}</button>
    </form>
  );
}
