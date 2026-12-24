import { useId, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useCampos } from "../api/campos";
import { falloSinDatos } from "../api/consultas";
import { useLaboresDelAnio } from "../api/labores";
import { useOrdenes } from "../api/ordenes";
import { useProductos } from "../api/productos";
import type { CategoriaListada, Labor, ProductoConStock, UnidadInsumo } from "../api/tipos";
import { BarraDato } from "../ui/BarraDato";
import { Cargando, Encabezado } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { Icono } from "../ui/iconos";
import { lotesDe } from "../ui/lotes";
import { CampoNumero, paraEscribir } from "../ui/ordenes";
import { useVolver } from "../ui/volver";
import { cobertura, porHa, type Cobertura as Cuenta } from "../util/cobertura";
import { fechaCorta, hoy } from "../util/fechas";
import { formatearSinCeros, leerNumero, multiplicarTextos, sumarTextos } from "../util/numeros";
import { ETIQUETA_UNIDAD } from "./labores/Insumos";

// ¿Para cuántas ha alcanza? (pedido del 24/12/2026): con lo que hay en stock y la dosis, cuántas ha se pueden hacer, qué
// se termina primero y cuánto falta. Es una cuenta: no carga nada ni descuenta stock. Sin costos: la ven todos (RB-18).

interface Renglon { id: number; producto: ProductoConStock; tenes: string; dosis: string; por: UnidadInsumo }

const CATEGORIAS: [CategoriaListada, string][] = [
  ["semilla", "Semillas"], ["herbicida", "Herbicidas"], ["insecticida", "Insecticidas"], ["fungicida", "Fungicidas"],
  ["coadyuvante", "Coadyuvantes"], ["fertilizante", "Fertilizantes"], ["otro", "Otros"],
];
const OTRA = "otra";

export function Cobertura() {
  const productos = useProductos();
  const campos = useCampos();
  const labores = useLaboresDelAnio(hoy());
  const ordenes = useOrdenes();
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const pendiente = [productos, campos, labores, ordenes].find((c) => c.isPending);
  // Sin las labores ni las órdenes se puede hacer igual la cuenta; sin los productos o los lotes, no.
  const fallo = [productos, campos].find(falloSinDatos);
  return (
    <>
      <Encabezado titulo="¿Para cuántas ha alcanza?" detalle="Semillas y productos que tenés" volver={volver} />
      {fallo ? <AvisoReintentar consulta={fallo} /> : pendiente ? <Cargando /> : (
        <Calculadora productos={(productos.data?.productos ?? []).filter((p) => p.categoria !== "repuesto" && p.producto_id)}
          lotes={lotesDe(campos.data?.campos ?? [])} labores={labores.data?.labores ?? []} reservado={reservadoDe(ordenes.data?.ordenes ?? [])} />
      )}
    </>
  );
}

/** Lo que se van a llevar las órdenes del plaguero que faltan hacer, por producto. */
function reservadoDe(ordenes: { estado: string; ha: string; insumos: { producto: { id: string }; dosis_ha: string }[] }[]): Map<string, string> {
  const total = new Map<string, string>();
  for (const o of ordenes.filter((x) => x.estado === "pendiente")) {
    for (const i of o.insumos) total.set(i.producto.id, sumarTextos([total.get(i.producto.id) ?? "0", multiplicarTextos([i.dosis_ha, o.ha], 2) ?? "0"]));
  }
  return total;
}

/** Mientras se escribe "1,5" se pasa por "1,": eso todavía no es un error. */
const leer = (t: string) => leerNumero(t.trim().replace(/[.,]$/, ""), "Escribí un número, por ejemplo 1,5.");
const numero = (t: string) => { const n = leer(t); return "ok" in n ? n.ok : null; };
const errorDe = (t: string) => { const n = leer(t); return t.trim() && "error" in n ? n.error : undefined; };
const conUnidad = (n: string, unidad: string) => `${formatearSinCeros(n)}\u00a0${n === "1" && unidad === "bolsa" ? "bolsa" : n === "1" && unidad === "unidad" ? "unidad" : ETIQUETA_UNIDAD[unidad]}`;

function Calculadora({ productos, lotes, labores, reservado }: { productos: ProductoConStock[]; lotes: ReturnType<typeof lotesDe>; labores: Labor[]; reservado: Map<string, string> }) {
  const pedido = useSearchParams()[0].get("lote");
  const inicial = lotes.find((l) => l.id === pedido);
  const [loteId, setLoteId] = useState(inicial?.id ?? OTRA);
  const [ha, setHa] = useState(inicial ? paraEscribir(sinCeros(inicial.ha_limpias)) : "");
  const [renglones, setRenglones] = useState<Renglon[]>([]);
  const proximo = useRef(1);
  const recientes = [...labores].sort((a, b) => b.fecha.localeCompare(a.fecha) || b.creado_en.localeCompare(a.creado_en));

  /** Un renglón con lo que ya se sabe: lo que queda después de las órdenes pendientes y la dosis de la última vez. */
  function renglonDe(p: ProductoConStock, labor?: Labor): Renglon {
    const libre = sumarTextos([p.stock, `-${reservado.get(p.producto_id!) ?? "0"}`]);
    const uso = (labor ? [labor] : recientes).flatMap((l) => l.insumos.filter((i) => i.producto.id === p.producto_id).map((i) => ({ i, ha: l.ha })))[0];
    // La dosis de una semilla se guarda como se dijo (bolsas, kilos o semillas): se propone en bolsas, que es el stock.
    const dosis = uso ? (p.unidad !== "bolsa" && uso.i.dosis_ha) || porHa(uso.i.cantidad_producto, uso.ha) : null;
    return { id: proximo.current++, producto: p, tenes: paraEscribir(sinCeros(Number(libre) > 0 ? libre : "0")), dosis: dosis ? paraEscribir(sinCeros(dosis)) : "", por: p.unidad };
  }
  const cambiar = (id: number, c: Partial<Renglon>) => setRenglones((r) => r.map((x) => (x.id === id ? { ...x, ...c } : x)));
  const agregar = (id: string) => {
    const p = productos.find((x) => x.producto_id === id);
    if (p) setRenglones((r) => [...r, renglonDe(p)]);
  };

  // La última pulverización del lote elegido o, si no tiene, la última de todas: para no volver a escribir la mezcla.
  const pulverizaciones = recientes.filter((l) => l.tipo.codigo.startsWith("pulverizacion") && l.insumos.some((i) => productos.some((p) => p.producto_id === i.producto.id)));
  const ultima = pulverizaciones.find((l) => l.lote.id === loteId) ?? pulverizaciones[0];
  const usarUltima = () => setRenglones(productos.filter((p) => ultima.insumos.some((i) => i.producto.id === p.producto_id)).map((p) => renglonDe(p, ultima)));

  const sup = numero(ha);
  const cuentas = renglones.map((r) => ({ r, cuenta: cuentaDe(r, sup) }));
  const sinAgregar = productos.filter((p) => !renglones.some((r) => r.producto.producto_id === p.producto_id));

  return (
    <div className="dos-columnas">
      <div>
        <section className="hoja" aria-label="Qué vas a hacer">
          <h2 className="hoja__titulo">Qué vas a hacer</h2>
          <div className="campo">
            <label htmlFor="cobertura-lote">Lote</label>
            <select id="cobertura-lote" value={loteId} onChange={(e) => {
              setLoteId(e.target.value);
              const l = lotes.find((x) => x.id === e.target.value);
              if (l) setHa(paraEscribir(sinCeros(l.ha_limpias)));
            }}>
              <option value={OTRA}>Otra superficie</option>
              {lotes.map((l) => <option key={l.id} value={l.id}>{l.nombre} ({l.campo}) · {formatearSinCeros(l.ha_limpias)} ha</option>)}
            </select>
          </div>
          {/* Cambiar las ha a mano deja de ser "el lote entero", pero sigue siendo ese lote. */}
          <CampoNumero id="cobertura-ha" etiqueta="Hectáreas" unidad="ha" ejemplo="50" valor={ha} poner={setHa} error={errorDe(ha)} ultimo />
        </section>

        <section className="hoja" aria-label="Con qué">
          <h2 className="hoja__titulo">Con qué</h2>
          {cuentas.map(({ r, cuenta }) => (
            <Insumo key={r.id} renglon={r} cuenta={cuenta} reservado={reservado.get(r.producto.producto_id!)} sup={sup}
              cambiar={(c) => cambiar(r.id, c)} sacar={() => setRenglones((x) => x.filter((y) => y.id !== r.id))} />
          ))}
          {productos.length === 0 ? <p className="vacio">Todavía no hay productos cargados. Cargá una compra y aparecen acá.</p> : (
            <>
              {renglones.length === 0 && ultima && (
                <button type="button" className="boton boton--ancho boton--texto" style={{ marginBottom: "0.875rem" }} onClick={usarUltima}>
                  Usar la mezcla de la última pulverización ({ultima.lote.nombre}, {fechaCorta(ultima.fecha)})
                </button>
              )}
              {sinAgregar.length > 0 && (
                <div className="campo" style={{ marginBottom: 0, ...(renglones.length > 0 && { borderTop: "1px solid var(--borde)", paddingTop: "0.875rem" }) }}>
                  <label htmlFor="cobertura-agregar">{renglones.length === 0 ? "Elegí una semilla o un producto" : "Agregar otro"}</label>
                  <select id="cobertura-agregar" value="" onChange={(e) => agregar(e.target.value)}>
                    <option value="">Elegir…</option>
                    {CATEGORIAS.map(([c, titulo]) => {
                      const suyos = sinAgregar.filter((p) => p.categoria === c);
                      return suyos.length > 0 && (
                        <optgroup key={c} label={titulo}>
                          {suyos.map((p) => <option key={p.producto_id} value={p.producto_id!}>{p.nombre} · {conUnidad(p.stock, p.unidad)}</option>)}
                        </optgroup>
                      );
                    })}
                  </select>
                </div>
              )}
            </>
          )}
        </section>
      </div>
      <Resultado cuentas={cuentas} sup={sup} />
    </div>
  );
}

const sinCeros = (t: string) => (t.includes(".") ? t.replace(/\.?0+$/, "") : t);

const contenidoDe = (p: ProductoConStock, por: UnidadInsumo) =>
  por === "kg" ? p.kg_por_bolsa : por === "semilla" && p.semillas_por_bolsa ? String(p.semillas_por_bolsa) : null;

function cuentaDe(r: Renglon, sup: string | null): Cuenta | null {
  const tenes = numero(r.tenes), dosis = numero(r.dosis);
  if (!sup || !tenes || !dosis) return null;
  return cobertura({ tenes, unidad: r.producto.unidad, dosis, por: r.por, contenido: contenidoDe(r.producto, r.por) }, sup);
}

function Insumo({ renglon: r, cuenta, reservado, sup, cambiar, sacar }: {
  renglon: Renglon; cuenta: Cuenta | null; reservado?: string; sup: string | null; cambiar: (c: Partial<Renglon>) => void; sacar: () => void;
}) {
  const id = useId();
  const p = r.producto;
  // Una bolsa de semilla se puede sembrar "a 60 kg/ha" o "a 300.000 semillas/ha": se ofrece lo que se sabe de la bolsa.
  const maneras = ([p.unidad, "kg", "semilla"] as UnidadInsumo[]).filter((u, n, t) => t.indexOf(u) === n && (u === p.unidad || (p.unidad === "bolsa" && contenidoDe(p, u))));
  const negativo = Number(p.stock) < 0;
  return (
    <div className="mezcla" role="group" aria-label={p.nombre}>
      <div className="mezcla__cabeza">
        <b>{p.nombre}</b>
        <button type="button" className="mezcla__sacar" aria-label={`Sacar ${p.nombre}`} onClick={sacar}><Icono nombre="cerrar" tamano={20} /></button>
      </div>
      <div className="par">
        <CampoNumero id={`${id}-tenes`} etiqueta="Tenés" aclaracion={`de ${p.nombre}`} unidad={ETIQUETA_UNIDAD[p.unidad]} valor={r.tenes} poner={(tenes) => cambiar({ tenes })} error={errorDe(r.tenes)} />
        <CampoNumero id={`${id}-dosis`} etiqueta="Dosis" aclaracion={`por ha de ${p.nombre}`} unidad={r.por === "semilla" ? "sem./ha" : `${r.por === "bolsa" ? "bol." : ETIQUETA_UNIDAD[r.por]}/ha`} valor={r.dosis} poner={(dosis) => cambiar({ dosis })} error={errorDe(r.dosis)} />
      </div>
      {maneras.length > 1 && (
        <div className="opciones" role="group" aria-label={`Cómo decís la dosis de ${p.nombre}`}>
          {maneras.map((u) => (
            <button key={u} type="button" className={`boton boton--chico${r.por === u ? " boton--elegido" : ""}`} aria-pressed={r.por === u} onClick={() => r.por !== u && cambiar({ por: u, dosis: "" })}>
              {u === "kg" ? "kg/ha" : u === "semilla" ? "semillas/ha" : "bolsas/ha"}
            </button>
          ))}
        </div>
      )}
      {negativo ? <small className="corto">El stock figura en {conUnidad(p.stock, p.unidad)}: revisalo antes de confiar en la cuenta.</small>
        : reservado && <small className="suave">Hay {conUnidad(p.stock, p.unidad)}; las órdenes pendientes se llevan {conUnidad(sinCeros(reservado), p.unidad)}.</small>}
      {cuenta && sup && (
        <div className="mezcla__alcanza">
          <strong className={Number(cuenta.falta) > 0 ? "corto" : "alcanza"}>Alcanza para {formatearSinCeros(cuenta.alcanza)} ha</strong>
          <span>{Number(cuenta.falta) > 0 ? `Faltan ${conUnidad(sinCeros(cuenta.falta), p.unidad)}` : `Usás ${conUnidad(sinCeros(cuenta.necesita), p.unidad)}`}</span>
        </div>
      )}
    </div>
  );
}

/** Lo primero que se termina marca hasta dónde se llega. */
function Resultado({ cuentas, sup }: { cuentas: { r: Renglon; cuenta: Cuenta | null }[]; sup: string | null }) {
  const listas = cuentas.filter((c): c is { r: Renglon; cuenta: Cuenta } => !!c.cuenta).sort((a, b) => Number(a.cuenta.alcanza) - Number(b.cuenta.alcanza));
  const sinDatos = cuentas.length - listas.length;
  const [primero] = listas;
  const faltan = listas.filter((c) => Number(c.cuenta.falta) > 0);
  return (
    <section aria-label="Resultado">
      <div className="resultado" role="status">
        {!primero || !sup ? (
          <>
            <p><strong>Para cuántas ha alcanza</strong></p>
            <p className="resultado__nota">{!sup ? "Elegí el lote o escribí las ha." : cuentas.length === 0 ? "Elegí con qué lo vas a hacer." : "Falta la dosis."}</p>
          </>
        ) : (
          <>
            <p>{faltan.length > 0 ? "Alcanza para" : "Alcanza para todo"}</p>
            <p className="resultado__valor">{faltan.length > 0 ? `${formatearSinCeros(primero.cuenta.alcanza)} de ${formatearSinCeros(sup)} ha` : `${formatearSinCeros(sup)} ha`}</p>
            <p className="resultado__nota">
              {faltan.length === 0 ? `Con lo que hay llegás hasta ${formatearSinCeros(primero.cuenta.alcanza)} ha.` : `Lo primero que se termina es ${primero.r.producto.nombre}.`}
              {sinDatos > 0 && ` Falta la dosis de ${sinDatos === 1 ? "un producto" : `${sinDatos} productos`}: puede cambiar.`}
            </p>
          </>
        )}
      </div>
      {primero && sup && (
        <div className="hoja">
          <h2 className="hoja__titulo">{faltan.length > 0 ? "Lo que falta" : "Lo que se usa"}</h2>
          <ul className="filas" aria-label="Para cuánto alcanza cada uno">
            {listas.map(({ r, cuenta }) => {
              const falta = Number(cuenta.falta) > 0;
              return (
                <li key={r.id}>
                  <BarraDato titulo={r.producto.nombre} valor={Number(cuenta.alcanza)} mayor={Number(sup)} clase={falta ? "medidor--corto" : ""}
                    dato={falta ? `Faltan ${conUnidad(sinCeros(cuenta.falta), r.producto.unidad)}` : "Alcanza"}
                    nota={`Lleva ${conUnidad(sinCeros(cuenta.necesita), r.producto.unidad)} y tenés ${conUnidad(sinCeros(numero(r.tenes)!), r.producto.unidad)}`} />
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <p className="nota-fondo">Es una cuenta para decidir: no carga nada ni descuenta stock. Las bolsas van enteras.</p>
    </section>
  );
}
