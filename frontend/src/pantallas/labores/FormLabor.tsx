import { Fragment, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useCampos, useConfiguracion } from "../../api/campos";
import { ErrorApi, nuevaClave } from "../../api/cliente";
import { useCargarLabor, useCargarVarias, useCerrarLote, useEditarLabor, useRevisarEdicion, useRevisarLabor, useRevisarVarias } from "../../api/labores";
import type {
  CostoRealCarga, DatosEdicion, DatosLabor, DatosVariasLabores, InsumoCarga, InsumoRevisado, Labor, Lote, Moneda, ResultadoProducto, RevisionLabor,
  RevisionEdicion, RevisionVarias, UnidadInsumo,
} from "../../api/tipos";
import { useValores } from "../../api/valores";
import { puedeVerCostos, useYo } from "../../sesion";
import { surcoDe } from "../../ui/surco";
import { Aviso, useIrAlError, useUnaVez } from "../../ui/comunes";
import { useMarcarCarga } from "../../ui/cargaEnCurso";
import { fechaCorta, hoy, sumarDias } from "../../util/fechas";
import { formatearSinCeros, leerNumero, multiplicarTextos, normalizarNumero, porHa, sumarTextos } from "../../util/numeros";
import { BuscadorProducto, ETIQUETA_UNIDAD } from "./Insumos";

// Formulario de una labor en una sola pantalla (RF-08 a RF-10, RF-27, RF-44): lote,
// cuándo, qué se hizo (desplegable), hectáreas, insumos y costo. Con `editar`, el mismo formulario arranca con los datos de
// una labor ya cargada (pedido del 28/12/2026) y se revisa qué cambia; por dentro se anula y se carga corregida (RN-35). Toda carga se revisa antes de guardar, con los mismos avisos que el bot: siempre se ve el resumen, con
// "Guardar labor" (o "Guardar igual" si hay avisos) y "Corregir". Nunca se pide tipo de cambio.
// Con "Cargar en varios lotes" la misma labor queda como una carga por lote (RF-08), todas o ninguna: cada una con sus
// ha, y lo que se diga como total se reparte según ellas (el reparto se ve al revisar).

type Errores = Record<string, string>;

interface InsumoForm {
  id: number;
  producto: ResultadoProducto;
  modo: "dosis" | "cantidad";
  valor: string;
  unidad: UnidadInsumo;
}

// Campos del backend que el formulario muestra junto a su dato (los de insumos van en cada insumo).
const CAMPOS_CON_LUGAR = new Set(["lote_id", "lotes", "fecha", "tipo", "cultivo_id", "distancia_surcos_cm", "notas", "descripcion", "ha", "costo_real.importe"]);

/** Cómo se pulverizó: el final del código del tipo de labor. La selectiva va con mosquito, con su propio precio. */
type Pulverizacion = "mosquito" | "selectiva" | "dron" | "avion";
const EQUIPOS: { valor: Pulverizacion; texto: string }[] = [
  { valor: "mosquito", texto: "Mosquito" }, { valor: "selectiva", texto: "Selectiva" }, { valor: "dron", texto: "Dron" }, { valor: "avion", texto: "Avión" },
];

/** Distancias entre surcos más comunes, en cm (pedido del 17/12/2026). Cualquier otra se escribe. */
const DISTANCIAS = ["17.5", "38", "52", "70"];

/** Una labor ya cargada para editar, y los productos del establecimiento (la labor no dice la categoría de sus insumos). */
interface Editar {
  labor: Labor;
  productos: ResultadoProducto[];
  cultivoId: string;
}

interface Props {
  editar?: Editar;
  /** El lote con el que arranca (si no está en la lista, no queda nada elegido). */
  loteInicial?: string;
  /** `avisos`: los que manda el guardado, que pueden no ser los de la revisión (otra carga en el medio). */
  alGuardar: (labores: Labor[], avisos: string[]) => void;
}

/** Un número de la API para un campo que se edita: sin ceros de más, sin punto de miles y con coma. */
const paraEscribir = (n: string) => (n.includes(".") ? n.replace(/\.?0+$/, "") : n).replace(".", ",");

/** Con qué arranca el formulario: vacío o, si se edita, como está la labor. */
function inicial(editar: Editar | undefined, loteInicial: string | undefined) {
  const l = editar?.labor;
  if (!l) {
    return { loteIds: loteInicial ? [loteInicial] : [], fecha: null, grupo: "", equipo: "mosquito" as Pulverizacion, ha: {}, cultivo: "", distancia: "",
      distanciaEscrita: "", notas: "", descripcion: "", contratado: null, importe: "", por: "ha" as const, moneda: "USD" as const, insumos: [] };
  }
  const pulveriza = l.tipo.codigo.startsWith("pulverizacion_");
  const surcos = l.distancia_surcos_cm?.replace(/\.?0+$/, "") ?? "";
  const deLista = DISTANCIAS.includes(surcos);
  return {
    loteIds: [l.lote.id], fecha: l.fecha, grupo: pulveriza ? "pulverizacion" : l.resiembra ? "resiembra" : l.tipo.codigo,
    equipo: (pulveriza ? l.tipo.codigo.slice("pulverizacion_".length) : "mosquito") as Pulverizacion,
    ha: { [l.lote.id]: paraEscribir(l.ha) }, cultivo: editar.cultivoId, distancia: deLista || !surcos ? surcos : "otra", distanciaEscrita: deLista ? "" : paraEscribir(surcos),
    notas: l.notas ?? "", descripcion: l.descripcion ?? "", contratado: l.contratado,
    importe: l.costo_real ? paraEscribir(l.costo_real.importe) : "", por: l.costo_real?.por ?? "ha", moneda: l.costo_real?.moneda ?? "USD",
    insumos: l.insumos.map((i, n): InsumoForm => ({
      id: -1 - n,
      producto: editar.productos.find((p) => p.producto_id === i.producto.id) ?? {
        producto_id: i.producto.id, catalogo_id: null, origen: "propio", nombre: i.producto.nombre, unidad: i.producto.unidad, categoria: "otro",
        cultivo: null, kg_por_bolsa: null, semillas_por_bolsa: null,
      },
      ...(i.dosis_ha ? { modo: "dosis", valor: paraEscribir(i.dosis_ha), unidad: i.unidad_dosis } : { modo: "cantidad", valor: paraEscribir(i.cantidad_producto), unidad: i.producto.unidad }),
    })),
  };
}

export function FormLabor({ editar, loteInicial, alGuardar }: Props) {
  const [arranque] = useState(() => inicial(editar, loteInicial));
  const revisarEdicion = useRevisarEdicion();
  const guardarEdicion = useEditarLabor();
  const yo = useYo();
  const verCostos = !!yo.data && puedeVerCostos(yo.data);
  const campos = useCampos();
  const config = useConfiguracion();
  const revisar = useRevisarLabor();
  const cargar = useCargarLabor();
  const revisarVarias = useRevisarVarias();
  const cargarVarias = useCargarVarias();
  const cerrarLote = useCerrarLote();
  const unaVez = useUnaVez();

  const hoyAr = hoy();
  const [loteIds, setLoteIds] = useState<string[]>(arranque.loteIds);
  const [varios, setVarios] = useState(false);
  const [fechaElegida, setFechaElegida] = useState<string | null>(arranque.fecha); // null = "hoy", que se calcula al guardar (RB-25)
  const fecha = fechaElegida ?? hoyAr;
  const ayer = sumarDias(hoyAr, -1);
  const [otroDia, setOtroDia] = useState(!!arranque.fecha && arranque.fecha !== hoyAr && arranque.fecha !== ayer);
  const [grupo, setGrupo] = useState<string>(arranque.grupo); // código del tipo; "pulverizacion" agrupa los equipos y "resiembra" es una siembra marcada
  const [equipo, setEquipo] = useState<Pulverizacion>(arranque.equipo);
  const [haEscritas, setHaEscritas] = useState<Record<string, string>>(arranque.ha); // por lote; "" sin lote elegido todavía
  const [cultivoElegido, setCultivoElegido] = useState(arranque.cultivo);
  const [distancia, setDistancia] = useState<string>(arranque.distancia); // una de DISTANCIAS, "otra" (se escribe) o "" (no se dice)
  const [distanciaEscrita, setDistanciaEscrita] = useState(arranque.distanciaEscrita);
  const [notas, setNotas] = useState(arranque.notas);
  const [descripcion, setDescripcion] = useState(arranque.descripcion);
  // null = no se tocó: servicio propio, salvo el dron y el avión, que casi siempre se contratan (28/12/2026).
  const [conServicio, setConServicio] = useState<boolean | null>(arranque.contratado);
  const contratado = conServicio ?? (grupo === "pulverizacion" && (equipo === "dron" || equipo === "avion"));
  const [importeEscrito, setImporte] = useState<string | null>(null); // null = no se tocó
  const [por, setPor] = useState<"ha" | "total">(arranque.por);
  const [moneda, setMoneda] = useState<"USD" | "ARS">(arranque.moneda);
  const [insumos, setInsumos] = useState<InsumoForm[]>(arranque.insumos);
  const [agregando, setAgregando] = useState(false);
  const siguiente = useRef(1);

  // Un error vale solo mientras el formulario no cambie: apenas la persona corrige algo, deja de mostrarse.
  const [fallo, setFallo] = useState<{ firma: string; errores: Errores; caso: string | null } | null>(null);
  const [revision, setRevision] = useState<{ firma: string; datos: Datos; r: RevisionLabor | RevisionVarias | RevisionEdicion } | null>(null);
  const clave = useRef<{ firma: string; clave: string } | null>(null);
  const firmaInicial = useRef<string | null>(null);
  const vacio = !(loteIds.join() !== (loteInicial ?? "") || fechaElegida || grupo || Object.values(haEscritas).some(Boolean)
    || cultivoElegido || distancia || notas || descripcion || conServicio || importeEscrito || insumos.length > 0);

  const lotes = (campos.data?.campos ?? []).flatMap((c) => c.lotes.map((l) => ({ campo: c.nombre, lote: l })));
  // Los elegidos, en el orden de la lista: es el orden en que se mandan y en que se ven al revisar.
  const elegidos = lotes.filter((x) => loteIds.includes(x.lote.id));
  const enVarios = elegidos.length > 1;
  const lote = enVarios ? undefined : elegidos[0]?.lote;
  const loteId = elegidos[0]?.lote.id ?? "";
  const tipos = config.data?.tipos_labor ?? [];
  const esPulverizacion = grupo === "pulverizacion";
  const esResiembra = grupo === "resiembra";
  const codigo = esPulverizacion ? `pulverizacion_${equipo}` : esResiembra ? "siembra" : grupo;
  const tipo = tipos.find((t) => t.codigo === codigo);
  const esSiembra = codigo === "siembra";
  // Al editar, el costo que tenía sigue mientras no se escriba otro; con otro tipo de labor ya no vale (dueño, 28/12/2026).
  const otroTipo = !!editar && codigo !== editar.labor.tipo.codigo;
  const importe = importeEscrito ?? (otroTipo ? "" : arranque.importe);
  // La carpida manual y "otra" se costean con lo que cuesta, sin "contraté el servicio" (17/12/2026): la carpida, si no
  // se dice, con su precio por ha de referencia; "otra", sin valor de referencia.
  const costoDicho = tipo?.costeo === "costo_dicho";
  const sinContratar = costoDicho || codigo === "carpida";

  // Una resiembra suele ser de una parte del lote: las ha se escriben, no se proponen todas.
  const haDe = (l?: Lote) => haEscritas[l?.id ?? ""] ?? (l && !esResiembra ? formatearSinCeros(limpiasDe(l)) : "");
  const ha = haDe(lote);
  const haDeVarios = elegidos.map((x) => haDe(x.lote));
  const haNormales = (enVarios ? haDeVarios : [ha]).map(normalizarNumero);
  const haEnTotal = haNormales.every((h): h is string => !!h) ? sumarTextos(haNormales as string[]) : null;
  const semilla = insumos.find((i) => i.producto.categoria === "semilla")?.producto;
  const cultivoId = esSiembra ? cultivoElegido || semilla?.cultivo?.id || "" : "";

  // "Pulverización" es una sola opción; el equipo se elige aparte (RN-11).
  const opcionesTipo = tipos.filter((t) => !t.equipo).map((t) => ({ valor: t.codigo, texto: t.nombre }));
  const siembra = opcionesTipo.findIndex((o) => o.valor === "siembra");
  if (siembra >= 0) opcionesTipo.splice(siembra + 1, 0, { valor: "resiembra", texto: "Resiembra" });
  const antesDe = opcionesTipo.findIndex((o) => o.valor === "fertilizacion");
  opcionesTipo.splice(antesDe < 0 ? 1 : antesDe, 0, { valor: "pulverizacion", texto: "Pulverización" });

  const firmaForm = JSON.stringify([elegidos.map((x) => x.lote.id), haDeVarios, fecha, grupo, equipo, ha, cultivoId, distancia, distanciaEscrita, notas, descripcion, contratado, importe, por, moneda, insumos.map((i) => [i.producto.nombre, i.modo, i.valor, i.unidad])]);
  // Al editar, algo sin guardar es haber cambiado algo.
  if (editar && firmaInicial.current === null && elegidos.length > 0) firmaInicial.current = firmaForm;
  useMarcarCarga("labor", editar ? firmaInicial.current !== null && firmaInicial.current !== firmaForm : !vacio);
  const errores: Errores = fallo?.firma === firmaForm ? fallo.errores : {};
  const caso = fallo?.firma === firmaForm ? fallo.caso : null;
  useIrAlError(errores);
  const setErrores = (e: Errores, c: string | null = null) => setFallo({ firma: firmaForm, errores: e, caso: c });

  /** Lo escrito listo para mandar, o los errores para mostrar. */
  function armar(): { datos: Datos } | { errores: Errores } {
    const e: Errores = {};
    if (!loteId) e.lote_id = "Elegí el lote.";
    if (!grupo) e.tipo = "Elegí qué labor fue.";
    const leerHa = (texto: string, campo: string) => {
      const h = leerNumero(texto, "Escribí las ha, por ejemplo 120 o 12,5.");
      if ("ok" in h) return h.ok;
      e[campo] = h.error;
      return "";
    };
    const haN = enVarios ? "" : leerHa(ha, "ha");
    const porLote = enVarios ? elegidos.map((x, n) => ({ lote_id: x.lote.id, ha: leerHa(haDeVarios[n], `lotes.${n}.ha`) })) : [];
    if (esSiembra && !cultivoId) e.cultivo_id = "Elegí el cultivo que se sembró.";
    let surcos: string | null = null;
    if (esSiembra && distancia === "otra" && distanciaEscrita.trim()) {
      const s = leerNumero(distanciaEscrita, "Escribí los cm, por ejemplo 42 o 52,5.");
      if ("error" in s) e.distancia_surcos_cm = s.error;
      else surcos = s.ok;
    } else if (esSiembra && distancia !== "otra") surcos = distancia || null;
    if (codigo === "otra" && !descripcion.trim()) e.descripcion = "Contá qué se hizo.";

    let costoReal: CostoRealCarga | null = null;
    const quiereCosto = importe.trim() !== "" && (sinContratar || contratado || !!editar);
    if (quiereCosto) {
      const i = leerNumero(importe, "Escribí el importe, por ejemplo 12 o 12,5.");
      if ("error" in i) e["costo_real.importe"] = i.error;
      // En pesos, la base usa el tipo de cambio actual: no se pide (RN-01, RN-16).
      else costoReal = { importe: i.ok, por, moneda };
    }

    const lista: InsumoCarga[] = [];
    insumos.forEach((i, n) => {
      const x = leerNumero(i.valor, `Escribí ${i.modo === "dosis" ? "la dosis" : "la cantidad"}, por ejemplo 2,5.`);
      if ("error" in x) {
        e[`insumos.${n}.valor`] = x.error;
        return;
      }
      lista.push({
        producto_id: i.producto.producto_id, catalogo_id: i.producto.producto_id ? null : i.producto.catalogo_id,
        dosis_ha: i.modo === "dosis" ? x.ok : null, cantidad: i.modo === "cantidad" ? x.ok : null, unidad: i.unidad,
      });
    });
    if (Object.keys(e).length) return { errores: e };
    const comun = {
      fecha, tipo: codigo, cultivo_id: esSiembra ? cultivoId : null, distancia_surcos_cm: surcos, resiembra: esResiembra,
      notas: esSiembra ? notas.trim() || null : null,
      descripcion: codigo === "otra" ? descripcion.trim() : null, contratado: !sinContratar && contratado, costo_real: costoReal, insumos: lista,
    };
    if (editar) {
      // Sin un precio nuevo sigue el que tenía, con su dólar (RN-10). A quien no ve costos el campo le llega vacío: si lo
      // deja así, el costo se mantiene (RB-18).
      const mantener = importe.trim() === "" ? !verCostos || arranque.importe === "" || otroTipo
        : !otroTipo && importe === arranque.importe && por === arranque.por && moneda === arranque.moneda;
      return { datos: { ...comun, lote_id: loteId, ha: haN, mantener_costo: mantener, costo_real: mantener ? null : costoReal } };
    }
    return { datos: enVarios ? { ...comun, lotes: porLote } : { ...comun, lote_id: loteId, ha: haN } };
  }

  const armado = armar();
  // Lo que se revisó vale solo mientras el formulario no cambie: lo que se guarda es lo que se ve.
  const firmaActual = "datos" in armado ? JSON.stringify(armado.datos) : null;
  const ocupado = revisar.isPending || cargar.isPending || revisarVarias.isPending || cargarVarias.isPending || revisarEdicion.isPending || guardarEdicion.isPending || cerrarLote.isPending;
  const guardando = cargar.isPending || cargarVarias.isPending || guardarEdicion.isPending;

  // Clave contra duplicados atada a los datos: la misma carga reintentada lleva la misma clave (RNF-01, RB-02).
  function claveDe(firma: string) {
    if (clave.current?.firma !== firma) clave.current = { firma, clave: nuevaClave() };
    return clave.current.clave;
  }

  function mostrarError(err: unknown) {
    setRevision(null);
    if (err instanceof ErrorApi && err.codigo === "validacion") {
      // Un campo sin lugar propio en el formulario (por ejemplo costo_real.moneda) se muestra arriba, nunca se pierde.
      const campo = err.campo && (CAMPOS_CON_LUGAR.has(err.campo) || /^(insumos\.\d+\.|lotes\.\d+\.(ha|lote_id)$)/.test(err.campo)) ? err.campo : "general";
      setErrores({ [campo]: err.message }, err.caso ?? null);
    } else {
      setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
    }
  }

  async function guardar(datos: Datos, firma: string) {
    try {
      let labores: Labor[], avisos: string[];
      if ("lotes" in datos) {
        ({ labores, avisos } = await cargarVarias.mutateAsync({ datos, clave: claveDe(firma) }));
      } else {
        const labor = "mantener_costo" in datos ? await guardarEdicion.mutateAsync({ id: editar!.labor.id, datos, clave: claveDe(firma) })
          : await cargar.mutateAsync({ datos, clave: claveDe(firma) });
        [labores, avisos] = [[labor], labor.avisos ?? []];
      }
      clave.current = null; // guardada: una carga igual después es otra labor
      alGuardar(labores, avisos);
    } catch (err) {
      mostrarError(err);
    }
  }

  function enviar(ev: FormEvent) {
    ev.preventDefault();
    void unaVez(async () => {
      setErrores({});
      setRevision(null);
      if ("errores" in armado) return setErrores(armado.errores);
      const { datos } = armado;
      const firma = JSON.stringify(datos);
      try {
        const r = "lotes" in datos ? await revisarVarias.mutateAsync(datos)
          : "mantener_costo" in datos ? await revisarEdicion.mutateAsync({ id: editar!.labor.id, datos }) : await revisar.mutateAsync(datos);
        // Siempre se revisa antes de guardar (decisión del 4/12/2026), haya avisos o no.
        setRevision({ firma, datos, r });
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  // En varios lotes, el error dice en cuál: es ese el que se cierra.
  const conError = Object.keys(errores).map((k) => /^lotes\.(\d+)\./.exec(k)).find(Boolean);
  const loteACerrar = elegidos[conError ? Number(conError[1]) : 0];
  const erroresDeLotes = Object.entries(errores).filter(([k]) => k === "lote_id" || k === "lotes" || /^lotes\.\d+\.lote_id$/.test(k));

  function tocarLote(id: string) {
    if (!varios) {
      setLoteIds([id]);
      setHaEscritas({});
      return;
    }
    setLoteIds(loteIds.includes(id) ? loteIds.filter((x) => x !== id) : [...loteIds, id]);
    setHaEscritas(({ [id]: _suyas, "": _sinLote, ...resto }) => resto);
  }

  function cambiarVarios(si: boolean) {
    setVarios(si);
    if (!si) setLoteIds(loteIds.filter((id) => elegidos.some((x) => x.lote.id === id)).slice(0, 1)); // queda el primero que se eligió
  }

  /** "Cerrar el lote y seguir" (RN-02): como el bot, cierra el ciclo abierto en la fecha de la siembra; después se vuelve a guardar. */
  function cerrarYSeguir() {
    void unaVez(async () => {
      try {
        await cerrarLote.mutateAsync({ id: loteACerrar.lote.id, fecha });
        setErrores({});
      } catch (err) {
        mostrarError(err);
      }
    });
  }

  function elegirProducto(p: ResultadoProducto) {
    // RN-13: la dosis de siembra de soja y trigo es en kg/ha; en girasol y maíz, en bolsas/ha.
    const enKg = p.categoria === "semilla" && (p.cultivo?.nombre === "Soja" || p.cultivo?.nombre === "Trigo");
    const unidad: UnidadInsumo = enKg ? "kg" : p.unidad;
    setInsumos([...insumos, { id: siguiente.current++, producto: p, modo: "dosis", valor: "", unidad }]);
    setAgregando(false);
  }
  const cambiarInsumo = (id: number, cambio: Partial<InsumoForm>) => setInsumos(insumos.map((i) => (i.id === id ? { ...i, ...cambio } : i)));

  const errorDe = (k: string) => errores[k] && <span className="campo__error" role="alert">{errores[k]}</span>;
  const revisionVigente = revision && revision.firma === firmaActual ? revision : null;

  /** Una semilla solo va en una siembra, y del cultivo elegido (RN-36). */
  const admiteProducto = (p: ResultadoProducto) => p.categoria !== "semilla" || (esSiembra && (!cultivoId || p.cultivo?.id === cultivoId));

  const sigueElCosto = !!editar && !otroTipo && (!verCostos || arranque.importe === "");
  const haLimpias = lote ? formatearSinCeros(limpiasDe(lote)) : null;
  if (revisionVigente) {
    const r = revisionVigente.r;
    const d = revisionVigente.datos;
    const labores = "labores" in r ? r.labores : [r];
    const [primera] = labores;
    const varias = labores.length > 1;
    const haRevisadas = sumarTextos(labores.map((l) => l.ha));
    if ("cambios" in r) {
      return (
        <section className="hoja" aria-label="Revisá los cambios">
          <h2>Revisá los cambios</h2>
          <dl className="datos">
            {r.cambios.map((c) => (
              <Fragment key={c.dato}>
                <dt>{c.dato}</dt>
                <dd className="cambio">{c.antes && <del>{c.antes}</del>}<ins>{c.despues ?? "Se saca"}</ins></dd>
              </Fragment>
            ))}
          </dl>
          <p className="suave">Lo demás queda igual.</p>
          {r.avisos.length > 0 && <Aviso tipo="atencion"><ul>{r.avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
          <div className="botones">
            <button type="button" className="boton" onClick={() => setRevision(null)} disabled={ocupado}>Corregir</button>
            <button type="button" className="boton boton--principal" disabled={ocupado} onClick={() => void unaVez(() => guardar(revisionVigente.datos, revisionVigente.firma))}>
              {guardando ? "Guardando…" : "Guardar cambios"}
            </button>
          </div>
        </section>
      );
    }
    const rotuloCosto = d.contratado ? "Servicio" : "Costo";
    return (
      <section className="hoja" aria-label="Revisá antes de guardar">
        <h2>Revisá antes de guardar</h2>
        <p className="lista__principal" style={{ margin: 0 }}>{primera.tipo.nombre}</p>
        <p style={{ marginTop: 0 }}>{varias ? `${labores.length} lotes` : primera.lote.nombre}, {formatearSinCeros(haRevisadas)} ha{varias && " en total"}{primera.distancia_surcos_cm && ` a ${formatearSinCeros(primera.distancia_surcos_cm)} cm`}, {fechaCorta(primera.fecha)}</p>
        {primera.notas && <p className="suave">Notas: {primera.notas}</p>}
        {varias && (
          <ul className="lista" aria-label="Lotes de la labor">
            {labores.map((l) => (
              <li key={l.lote.id} className="lista__item">
                <div>
                  <strong>{l.lote.nombre} ({l.lote.campo})</strong>, {formatearSinCeros(l.ha)} ha
                  {l.insumos.map((i, n) => <div key={n} className="suave">{lineaInsumo(i)}</div>)}
                  {/* La parte de un total la manda el backend solo a quien ve costos (RB-18). */}
                  {d.costo_real?.por === "total" && l.costo_real && <div className="suave">{rotuloCosto}: {plata(l.costo_real.moneda, l.costo_real.importe)}</div>}
                </div>
              </li>
            ))}
          </ul>
        )}
        {varias && primera.insumos.length > 0 && (
          <p>En total: {primera.insumos.map((i, n) => `${i.producto.nombre} ${formatearSinCeros(sumarTextos(labores.map((l) => l.insumos[n].cantidad_producto)))} ${ETIQUETA_UNIDAD[i.producto.unidad]}`).join(", ")}.</p>
        )}
        {!varias && primera.insumos.length > 0 && (
          <ul className="lista" aria-label="Insumos de la labor">
            {primera.insumos.map((i, n) => <li key={`${n}-${i.producto.id}`} className="lista__item">{lineaInsumo(i)}</li>)}
          </ul>
        )}
        {/* El costo tal como se escribió (el encargado lo carga aunque después no lo vea). */}
        {d.costo_real && (
          <p>{rotuloCosto}: {plata(d.costo_real.moneda, d.costo_real.importe)} {d.costo_real.por === "ha" ? "por ha" : "en total"}{varias && d.costo_real.por === "total" && ", repartido según las ha"}</p>
        )}
        {r.avisos.length > 0 && <Aviso tipo="atencion"><ul>{r.avisos.map((a) => <li key={a}>{a}</li>)}</ul></Aviso>}
        {varias && <p className="suave">Queda una carga por lote: se guardan todas o ninguna.</p>}
        <div className="botones">
          <button type="button" className="boton" onClick={() => setRevision(null)} disabled={ocupado}>Corregir</button>
          <button type="button" className="boton boton--principal" disabled={ocupado} onClick={() => void unaVez(() => guardar(revisionVigente.datos, revisionVigente.firma))}>
            {guardando ? "Guardando…" : r.avisos.length > 0 ? "Guardar igual" : "Guardar labor"}
          </button>
        </div>
      </section>
    );
  }

  return (
    <form onSubmit={enviar} noValidate aria-label={editar ? "Editar labor" : "Cargar labor"} className="pasos">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}

      <div>
      <fieldset className="hoja seccion">
        <legend className="seccion__titulo paso">¿En qué lote?</legend>
        {lotes.length > 1 && !editar && (
          <label className="opciones" style={{ alignItems: "center", fontWeight: "var(--peso-medio)", marginBottom: "0.625rem" }}>
            <input type="checkbox" checked={varios} onChange={(e) => cambiarVarios(e.target.checked)} style={{ width: "1.5rem", height: "1.5rem" }} />
            Cargar en varios lotes
          </label>
        )}
        {editar ? (
          <select aria-label="Lote" value={loteId} onChange={(e) => tocarLote(e.target.value)}>
            {lotes.map((x) => <option key={x.lote.id} value={x.lote.id}>{x.campo} · {x.lote.nombre}</option>)}
          </select>
        ) : <div className="lotes">
          {lotes.length === 0 && campos.isPending && <span className="suave">Cargando lotes…</span>}
          {lotes.map((x) => (
            <button key={x.lote.id} type="button" className="lote-opcion" aria-pressed={loteIds.includes(x.lote.id)} aria-label={`${x.campo} · ${x.lote.nombre}`}
              onClick={() => tocarLote(x.lote.id)}>
              <span className={`punto surco--${surcoDe(x.lote)}`} aria-hidden="true" />
              <span className="lote-opcion__textos">
                <strong>{x.lote.nombre}</strong>
                <span className="suave">{x.campo} · {cicloDe(x.lote)}</span>
              </span>
              <strong className="lote-opcion__ha">{formatearSinCeros(limpiasDe(x.lote))} ha</strong>
            </button>
          ))}
        </div>}
        {erroresDeLotes.map(([k, m]) => <span key={k} className="campo__error" role="alert">{m}</span>)}
        {caso === "otro_ciclo_abierto" && loteACerrar && (
          <button type="button" className="boton boton--chico" onClick={cerrarYSeguir} disabled={ocupado}>{enVarios ? `Cerrar ${loteACerrar.lote.nombre} y seguir` : "Cerrar el lote y seguir"}</button>
        )}
      </fieldset>

      <fieldset className="hoja seccion">
        <legend className="seccion__titulo paso">¿Cuándo?</legend>
        <div className="opciones">
          <button type="button" className={`boton boton--chico${!otroDia && fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={!otroDia && fecha === hoyAr} onClick={() => { setOtroDia(false); setFechaElegida(null); }}>Hoy</button>
          <button type="button" className={`boton boton--chico${!otroDia && fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={!otroDia && fecha === ayer} onClick={() => { setOtroDia(false); setFechaElegida(ayer); }}>Ayer</button>
          <button type="button" className={`boton boton--chico${otroDia ? " boton--elegido" : ""}`} aria-pressed={otroDia} onClick={() => setOtroDia(true)}>Otro día</button>
        </div>
        {otroDia && (
          <div className="campo" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
            <label htmlFor="labor-fecha">Fecha de la labor</label>
            <input id="labor-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)} aria-invalid={!!errores.fecha} />
          </div>
        )}
        {errorDe("fecha")}
      </fieldset>

      </div>
      <div>
      <section className="hoja seccion">
        <div className="campo">
          <label htmlFor="labor-tipo" className="seccion__titulo paso">¿Qué se hizo?</label>
          <select id="labor-tipo" value={grupo} onChange={(e) => setGrupo(e.target.value)} aria-invalid={!!errores.tipo}>
            <option value="">Elegí la labor…</option>
            {opcionesTipo.map((o) => <option key={o.valor} value={o.valor}>{o.texto}</option>)}
          </select>
          {errorDe("tipo")}
        </div>

        {esPulverizacion && (
          <fieldset className="campo">
            <legend>Equipo</legend>
            <div className="opciones">
              {EQUIPOS.map((q) => (
                <button key={q.valor} type="button" className={`boton boton--chico${equipo === q.valor ? " boton--elegido" : ""}`} aria-pressed={equipo === q.valor} onClick={() => setEquipo(q.valor)}>
                  {q.texto}
                </button>
              ))}
            </div>
          </fieldset>
        )}

        {esSiembra && (
          <div className="campo">
            <label htmlFor="labor-cultivo">Cultivo</label>
            <select id="labor-cultivo" value={cultivoId} onChange={(e) => setCultivoElegido(e.target.value)} aria-invalid={!!errores.cultivo_id}>
              <option value="">Elegí el cultivo…</option>
              {config.data?.cultivos.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
            </select>
            {errorDe("cultivo_id")}
          </div>
        )}

        {esSiembra && (
          <fieldset className="campo">
            <legend>Distancia entre surcos, en cm (opcional)</legend>
            <div className="opciones">
              {/* Tocar la elegida la saca: el dato es opcional. */}
              {[...DISTANCIAS, "otra"].map((d) => (
                <button key={d} type="button" className={`boton boton--chico${distancia === d ? " boton--elegido" : ""}`} aria-pressed={distancia === d} onClick={() => setDistancia(distancia === d ? "" : d)}>
                  {d === "otra" ? "Otra" : formatearSinCeros(d)}
                </button>
              ))}
            </div>
            {distancia === "otra" && (
              <div className="campo" style={{ marginTop: "0.75rem", marginBottom: 0 }}>
                <label htmlFor="labor-distancia">Otra distancia, en cm</label>
                <input id="labor-distancia" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={distanciaEscrita}
                  onChange={(e) => setDistanciaEscrita(e.target.value)} aria-invalid={!!errores.distancia_surcos_cm} />
              </div>
            )}
            {errorDe("distancia_surcos_cm")}
          </fieldset>
        )}

        {esSiembra && (
          <div className="campo">
            <label htmlFor="labor-notas">Notas (opcional)</label>
            <input id="labor-notas" value={notas} onChange={(e) => setNotas(e.target.value)} autoComplete="off" maxLength={500}
              placeholder="Por ejemplo, 11 semillas por metro" aria-invalid={!!errores.notas} />
            {errorDe("notas")}
          </div>
        )}

        {codigo === "otra" && (
          <div className="campo">
            <label htmlFor="labor-descripcion">Contá qué se hizo</label>
            <input id="labor-descripcion" value={descripcion} onChange={(e) => setDescripcion(e.target.value)} autoComplete="off" aria-invalid={!!errores.descripcion} />
            {errorDe("descripcion")}
          </div>
        )}

        {enVarios ? (
          <fieldset className="campo" style={{ marginBottom: 0 }}>
            <legend>Hectáreas trabajadas en cada lote</legend>
            {elegidos.map((x, n) => (
              <div key={x.lote.id} className="campo">
                <label htmlFor={`labor-ha-${x.lote.id}`}>Ha en {x.campo} · {x.lote.nombre}</label>
                <input id={`labor-ha-${x.lote.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={haDeVarios[n]}
                  onChange={(e) => setHaEscritas({ ...haEscritas, [x.lote.id]: e.target.value })} aria-invalid={!!errores[`lotes.${n}.ha`]} />
                {errorDe(`lotes.${n}.ha`) || <span className="suave">Tiene {formatearSinCeros(limpiasDe(x.lote))} ha limpias.</span>}
              </div>
            ))}
            {haEnTotal && <span className="suave">En total: {formatearSinCeros(haEnTotal)} ha.</span>}
          </fieldset>
        ) : (
          <div className="campo" style={{ marginBottom: 0 }}>
            <label htmlFor="labor-ha">Hectáreas trabajadas</label>
            <input id="labor-ha" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={ha}
              onChange={(e) => setHaEscritas({ ...haEscritas, [loteId]: e.target.value })}
              aria-invalid={!!errores.ha} aria-describedby={haLimpias ? "labor-ha-ayuda" : undefined} />
            {haLimpias && !errores.ha && <span id="labor-ha-ayuda" className="suave">El lote tiene {haLimpias} ha limpias.</span>}
            {errorDe("ha")}
          </div>
        )}
      </section>

      <section className="hoja seccion" aria-label="Insumos">
        <h2 className="seccion__titulo paso">Insumos</h2>
        {insumos.map((i, n) => {
          const esSemilla = i.producto.categoria === "semilla";
          const etiqueta = i.modo === "dosis" ? `Dosis por ha de ${i.producto.nombre}` : `Cantidad total de ${i.producto.nombre}`;
          const prefijo = `insumos.${n}.`;
          const erroresInsumo = Object.entries(errores).filter(([k]) => k.startsWith(prefijo));
          const unidad = ETIQUETA_UNIDAD[esSemilla ? i.unidad : i.producto.unidad];
          const dosis = normalizarNumero(i.valor);
          const total = i.modo === "dosis" && dosis && haEnTotal ? multiplicarTextos([dosis, haEnTotal], 3) : null;
          return (
            <div key={i.id} className="insumo" role="group" aria-label={`Insumo ${i.producto.nombre}`}>
              <div className="lista__item" style={{ borderBottom: 0, paddingTop: 0 }}>
                <strong>{i.producto.nombre}</strong>
                <button type="button" className="boton boton--chico boton--peligro" onClick={() => setInsumos(insumos.filter((x) => x.id !== i.id))} aria-label={`Quitar ${i.producto.nombre}`}>Quitar</button>
              </div>
              <div className="opciones" style={{ marginBottom: "0.5rem" }}>
                <button type="button" className={`boton boton--chico${i.modo === "dosis" ? " boton--elegido" : ""}`} aria-pressed={i.modo === "dosis"} onClick={() => cambiarInsumo(i.id, { modo: "dosis" })}>Por ha</button>
                <button type="button" className={`boton boton--chico${i.modo === "cantidad" ? " boton--elegido" : ""}`} aria-pressed={i.modo === "cantidad"} onClick={() => cambiarInsumo(i.id, { modo: "cantidad" })}>Total</button>
              </div>
              <div className="campo" style={{ marginBottom: "0.25rem" }}>
                <label htmlFor={`insumo-${i.id}`}>{etiqueta}</label>
                <input id={`insumo-${i.id}`} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={i.valor} onChange={(e) => cambiarInsumo(i.id, { valor: e.target.value })} />
              </div>
              {esSemilla && (
                <div className="campo">
                  <label htmlFor={`unidad-${i.id}`}>Unidad de la semilla</label>
                  <select id={`unidad-${i.id}`} value={i.unidad} onChange={(e) => cambiarInsumo(i.id, { unidad: e.target.value as UnidadInsumo })}>
                    <option value="kg">kg</option>
                    <option value="bolsa">bolsas</option>
                    {i.producto.semillas_por_bolsa ? <option value="semilla">semillas</option> : null}
                  </select>
                </div>
              )}
              <span className="suave">
                {unidad}{i.modo === "dosis" ? " por ha" : " en total"}
                {total && ` · ${formatearSinCeros(total)} ${unidad} en total`}
                {enVarios && i.modo === "cantidad" && " · se reparte según las ha de cada lote"}
              </span>
              {erroresInsumo.map(([k, m]) => <span key={k} className="campo__error" role="alert">{m}</span>)}
            </div>
          );
        })}
        {agregando ? (
          <div className="insumo">
            <BuscadorProducto admite={admiteProducto} alElegir={elegirProducto} />
            <button type="button" className="boton boton--chico" onClick={() => setAgregando(false)}>Cancelar</button>
          </div>
        ) : (
          <button type="button" className="boton" style={{ width: "100%" }} onClick={() => setAgregando(true)}>Agregar insumo</button>
        )}
      </section>

      {tipo && !sinContratar && (
        <section className="hoja seccion" aria-label="Cómo se hizo">
          <h2 className="seccion__titulo paso">¿Cómo se hizo?</h2>
          <div className="opciones opciones--mitades" role="group" aria-label="¿Cómo se hizo?">
            <button type="button" className={`boton${contratado ? "" : " boton--elegido"}`} aria-pressed={!contratado} onClick={() => setConServicio(false)}>Servicio propio</button>
            <button type="button" className={`boton${contratado ? " boton--elegido" : ""}`} aria-pressed={contratado} onClick={() => setConServicio(true)}>Servicio contratado</button>
          </div>
          {!contratado && verCostos && (!editar || (!sigueElCosto && !importe.trim())) && <Referencia codigo={codigo} />}
          {!contratado && !editar && <p className="suave">Si te lo hicieron, tocá Servicio contratado y poné lo que te cobraron.</p>}
          {(contratado || editar) && (
            <CostoDicho
              etiqueta="Cuánto costó (opcional)" importe={importe} setImporte={setImporte} por={por} setPor={setPor} moneda={moneda} setMoneda={setMoneda}
              error={errores["costo_real.importe"]} ayuda={sigueElCosto ? SIGUE_EL_COSTO : "Si lo dejás vacío se usa el valor de referencia."}
            />
          )}
          {contratado && enVarios && por === "total" && <p className="suave">Se reparte entre los lotes según sus hectáreas.</p>}
        </section>
      )}

      {tipo && sinContratar && (
        <section className="hoja seccion" aria-label="Costo">
          <h2 className="seccion__titulo paso">Costo</h2>
          <CostoDicho
            etiqueta="Cuánto costó (opcional)" importe={importe} setImporte={setImporte} por={por} setPor={setPor} moneda={moneda} setMoneda={setMoneda}
            error={errores["costo_real.importe"]}
            ayuda={sigueElCosto ? SIGUE_EL_COSTO : costoDicho ? "Si lo dejás vacío, queda con costo incompleto hasta que se cargue." : "Si lo dejás vacío se usa el precio por ha de referencia de la carpida."}
          />
          {enVarios && por === "total" && <p className="suave">Se reparte entre los lotes según sus hectáreas.</p>}
        </section>
      )}

      <button type="submit" className="boton boton--principal" disabled={ocupado}>{editar ? (ocupado ? "Revisando…" : "Revisar cambios") : ocupado ? "Guardando…" : "Revisar y guardar"}</button>
      </div>
    </form>
  );
}

const SIGUE_EL_COSTO = "Si lo dejás vacío, sigue el costo que tenía.";

type Datos = DatosLabor | DatosVariasLabores | DatosEdicion;

/** Lo que cuesta por ha con servicio propio, según los valores de referencia. Solo para quien ve costos (RB-18). */
function Referencia({ codigo }: { codigo: string }) {
  const valor = useValores().data?.servicios.find((s) => s.tipo_labor.codigo === codigo);
  if (!valor) return null;
  return <p style={{ marginBottom: 0 }}>{valor.valor ? <>Valor de referencia: <strong>{porHa(valor.valor)}</strong></> : "Todavía no tiene valor de referencia."}</p>;
}

/** Las ha limpias que valen para una labor: las del ciclo y, sin ciclo, las del lote (RN-12, RN-34). */
const limpiasDe = (lote: Lote) => lote.ciclo?.ha_limpias ?? lote.ha_limpias;

const plata = (moneda: Moneda, importe: string) => `${moneda === "ARS" ? "$" : "US$"} ${formatearSinCeros(importe)}`;

function lineaInsumo(i: InsumoRevisado): string {
  // La dosis viene en la unidad en que se cargó (kg o semillas en una semilla) y el total en la del producto (RN-13).
  const dosis = i.dosis_ha ? `${formatearSinCeros(i.dosis_ha)} ${ETIQUETA_UNIDAD[i.unidad_dosis]}/ha, ` : "";
  return `${i.producto.nombre}: ${dosis}${formatearSinCeros(i.cantidad_producto)} ${ETIQUETA_UNIDAD[i.producto.unidad]} en total`;
}

function cicloDe(lote: Lote): string {
  if (!lote.ciclo) return "Sin ciclo";
  return lote.ciclo.estado === "abierto" ? lote.ciclo.nombre : "En preparación";
}

function Num({ id, etiqueta, valor, poner, error, ayuda }: { id: string; etiqueta: string; valor: string; poner: (t: string) => void; error?: string; ayuda?: ReactNode }) {
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      <input id={id} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={valor} onChange={(e) => poner(e.target.value)} aria-invalid={!!error} />
      {ayuda && !error && <span className="suave">{ayuda}</span>}
      {error && <span className="campo__error" role="alert">{error}</span>}
    </div>
  );
}

interface PropsCosto {
  etiqueta: string;
  importe: string; setImporte: (t: string) => void;
  por: "ha" | "total"; setPor: (p: "ha" | "total") => void;
  moneda: Moneda; setMoneda: (m: Moneda) => void;
  error?: string; ayuda?: string;
}

/** Costo real dicho: importe, por ha o total, en US$ o en pesos; en pesos, con el tipo de cambio actual (RN-01, RF-10). */
function CostoDicho({ etiqueta, importe, setImporte, por, setPor, moneda, setMoneda, error, ayuda }: PropsCosto) {
  return (
    <>
      <Num id="costo-importe" etiqueta={etiqueta} valor={importe} poner={setImporte} error={error} ayuda={ayuda} />
      <div className="opciones">
        <button type="button" className={`boton boton--chico${por === "ha" ? " boton--elegido" : ""}`} aria-pressed={por === "ha"} onClick={() => setPor("ha")}>Por hectárea</button>
        <button type="button" className={`boton boton--chico${por === "total" ? " boton--elegido" : ""}`} aria-pressed={por === "total"} onClick={() => setPor("total")}>Total</button>
        <button type="button" className={`boton boton--chico${moneda === "USD" ? " boton--elegido" : ""}`} aria-pressed={moneda === "USD"} onClick={() => setMoneda("USD")}>Dólares</button>
        <button type="button" className={`boton boton--chico${moneda === "ARS" ? " boton--elegido" : ""}`} aria-pressed={moneda === "ARS"} onClick={() => setMoneda("ARS")}>Pesos</button>
      </div>
    </>
  );
}
