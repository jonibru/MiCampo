import { falloSinDatos } from "../api/consultas";
import { useState, type FormEvent } from "react";
import {
  useArchivarCampo, useBorrarCampo, useBorrarLote, useCampos, useCrearCampo, useCrearLote, useEditarLote, useEditarCampo,
} from "../api/campos";
import { ErrorApi } from "../api/cliente";
import { useCerrarLote } from "../api/labores";
import { nombreZonas, usePuntosLluvia } from "../api/lluvias";
import type { Alquileres, Campo, DatosLote, Lote, Ubicacion, ZonaLluvia } from "../api/tipos";
import { useAlquileres } from "../api/referencias";
import { puedeVerTodo, useYo } from "../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, useUnaVez } from "../ui/comunes";
import { AvisoReintentar } from "../ui/Dato";
import { surcoDe } from "../ui/surco";
import { fechaCorta, hoy, sumarDias } from "../util/fechas";
import { esAmbiguo, formatearSinCeros, normalizarNumero } from "../util/numeros";
import { useVolver } from "../ui/volver";
import { RenglonAlquiler } from "./campos/AlquilerCampo";

// Campos y lotes (RF-01): ver todo, y el dueño crea, edita, archiva y borra (lo que no está en uso, RN-07).

type Abierto =
  | { tipo: "campo-nuevo" }
  | { tipo: "campo"; campo: Campo }
  | { tipo: "lote"; campo: Campo; lote: Lote | null }
  | { tipo: "cerrar"; lote: Lote };

export function Campos() {
  const yo = useYo();
  const esDueno = yo.data?.rol === "dueno";
  const [archivados, setArchivados] = useState(false);
  const consulta = useCampos(archivados);
  const alquileres = useAlquileres(!!yo.data && puedeVerTodo(yo.data));
  const [abierto, setAbierto] = useState<Abierto | null>(null);
  const cerrar = () => setAbierto(null);

  const volver = useVolver({ a: "/mas", texto: "Más" });
  return (
    <>
      <Encabezado titulo="Campos y lotes" volver={volver} />
      {esDueno && (
        <div className="acciones-pantalla">
          <button type="button" className="boton boton--principal" onClick={() => setAbierto({ tipo: "campo-nuevo" })}>
            Nuevo campo
          </button>
          <button type="button" className="boton boton--chico" aria-pressed={archivados} onClick={() => setArchivados(!archivados)}>
            {archivados ? "Ocultar archivados" : "Ver archivados"}
          </button>
        </div>
      )}

      {consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <AvisoReintentar consulta={consulta} />
      ) : consulta.data.campos.length === 0 ? (
        <p className="vacio">{esDueno ? "Todavía no hay campos. Empezá creando uno." : "Todavía no hay campos cargados."}</p>
      ) : (
        <div className="tablero">{consulta.data.campos.map((c) => <TarjetaCampo key={c.id} campo={c} esDueno={esDueno} alquileres={alquileres.data} abrir={setAbierto} />)}</div>
      )}

      {abierto?.tipo === "campo-nuevo" && <DialogoCampo campo={null} alCerrar={cerrar} />}
      {abierto?.tipo === "campo" && <DialogoCampo campo={abierto.campo} alCerrar={cerrar} />}
      {abierto?.tipo === "lote" && <DialogoLote campo={abierto.campo} lote={abierto.lote} alCerrar={cerrar} />}
      {abierto?.tipo === "cerrar" && <DialogoCerrarLote lote={abierto.lote} alCerrar={cerrar} />}
    </>
  );
}

function TarjetaCampo({ campo, esDueno, alquileres, abrir }: { campo: Campo; esDueno: boolean; alquileres?: Alquileres; abrir: (a: Abierto) => void }) {
  const desarchivar = useArchivarCampo();
  return (
    <section className={`hoja${campo.archivado ? " hoja--apagada" : ""}`} aria-label={`Campo ${campo.nombre}`}>
      <div className="hoja__cabeza">
        <h2 className="hoja__titulo">
          {campo.nombre} {campo.archivado && <span className="etiqueta">Archivado</span>}
        </h2>
        {esDueno && (
          <button type="button" className="boton boton--chico" onClick={() => abrir({ tipo: "campo", campo })} aria-label={`Editar campo ${campo.nombre}`}>
            Editar
          </button>
        )}
      </div>

      {alquileres && !campo.archivado && <RenglonAlquiler campo={campo} datos={alquileres} esDueno={esDueno} />}

      {campo.lotes.length === 0 ? (
        <p className="suave">Este campo todavía no tiene lotes.</p>
      ) : (
        <ul className="lista" aria-label={`Lotes de ${campo.nombre}`}>
          {campo.lotes.map((l) => (
            <li key={l.id} className="lista__item lote">
              <div className="lote__cuerpo">
                <div className="lista__principal">{l.nombre}</div>
                <div className="lista__secundario">
                  {formatearSinCeros(l.ha_limpias)} ha limpias
                  {l.ha_monte !== "0.00" && ` · ${formatearSinCeros(l.ha_monte)} ha de monte`}
                </div>
                <div className="lista__secundario"><span className={`punto surco--${surcoDe(l)}`} aria-hidden="true" /> {l.ciclo?.estado === "abierto" ? l.ciclo.nombre : "En preparación"}</div>
                {!campo.archivado && (l.ciclo || esDueno) && (
                  <div className="opciones lote__acciones">
                    {l.ciclo && (
                      // Dueño o encargado avisan que terminó la cosecha (RF-34); solo el dueño reabre.
                      <button type="button" className="boton boton--chico" onClick={() => abrir({ tipo: "cerrar", lote: l })} aria-label={`Cerrar lote ${l.nombre}`}>
                        Cerrar lote
                      </button>
                    )}
                    {esDueno && (
                      <button type="button" className="boton boton--chico" onClick={() => abrir({ tipo: "lote", campo, lote: l })} aria-label={`Editar lote ${l.nombre}`}>
                        Editar
                      </button>
                    )}
                  </div>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      {esDueno && !campo.archivado && (
        <button type="button" className="boton boton--ancho boton--texto" style={{ marginTop: "0.5rem" }} onClick={() => abrir({ tipo: "lote", campo, lote: null })}>
          Agregar lote a {campo.nombre}
        </button>
      )}
      {esDueno && campo.archivado && (
        <>
          {desarchivar.isError && <Aviso tipo="error">{desarchivar.error.message}</Aviso>}
          <button type="button" className="boton boton--texto" style={{ width: "100%" }} disabled={desarchivar.isPending}
            onClick={() => desarchivar.mutate({ id: campo.id, archivar: false })}>
            Desarchivar {campo.nombre}
          </button>
        </>
      )}
    </section>
  );
}

function DialogoCampo({ campo, alCerrar }: { campo: Campo | null; alCerrar: () => void }) {
  const [nombre, setNombre] = useState(campo?.nombre ?? "");
  const antes = campo?.ubicacion ? `${campo.ubicacion.latitud}, ${campo.ubicacion.longitud}` : "";
  const [punto, setPunto] = useState(antes);
  const [error, setError] = useState<{ campo?: string; ubicacion?: string; general?: string }>({});
  const [confirmaBorrar, setConfirmaBorrar] = useState(false);
  const unaVez = useUnaVez();
  const crear = useCrearCampo();
  const editar = useEditarCampo();
  const archivar = useArchivarCampo();
  const borrar = useBorrarCampo();
  const ocupado = crear.isPending || editar.isPending || archivar.isPending || borrar.isPending;

  function mostrar(err: unknown) {
    if (err instanceof ErrorApi && err.campo === "nombre") setError({ campo: err.message });
    else if (err instanceof ErrorApi && err.campo === "ubicacion") setError({ ubicacion: err.message });
    else setError({ general: err instanceof Error ? err.message : "No se pudo guardar." });
  }

  function guardar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setError({});
      const n = nombre.trim();
      if (!n) return setError({ campo: "Escribí el nombre del campo." });
      try {
        if (campo === null) await crear.mutateAsync(n);
        else {
          const ubicacion = leerPunto(punto);
          if (ubicacion === undefined) return setError({ ubicacion: "Van la latitud y la longitud, por ejemplo -33.12345, -61.54321." });
          const datos = { ...(n !== campo.nombre && { nombre: n }), ...(punto.trim() !== antes && { ubicacion }) };
          if (Object.keys(datos).length) await editar.mutateAsync({ id: campo.id, datos });
        }
        alCerrar();
      } catch (err) {
        mostrar(err);
      }
    });
  }

  async function accion(hacer: () => Promise<unknown>) {
    await unaVez(async () => {
      setError({});
      try {
        await hacer();
        alCerrar();
      } catch (err) {
        setConfirmaBorrar(false);
        mostrar(err);
      }
    });
  }

  if (campo && confirmaBorrar) {
    return (
      <Dialogo titulo={`¿Borrar el campo ${campo.nombre}?`} alCerrar={alCerrar} bloqueado={ocupado}>
        <p className="suave">Solo se puede borrar un campo sin lotes ni alquiler cargado. No se puede deshacer.</p>
        <div className="botones">
          <button type="button" className="boton" onClick={() => setConfirmaBorrar(false)} disabled={ocupado}>Volver</button>
          <button type="button" className="boton boton--principal boton--peligro" disabled={ocupado} onClick={() => void accion(() => borrar.mutateAsync(campo.id))}>
            {borrar.isPending ? "Borrando…" : "Borrar"}
          </button>
        </div>
      </Dialogo>
    );
  }

  return (
    <Dialogo titulo={campo ? "Editar campo" : "Nuevo campo"} alCerrar={alCerrar} bloqueado={ocupado}>
      <form onSubmit={guardar} noValidate>
        {error.general && <Aviso tipo="error">{error.general}</Aviso>}
        <div className="campo">
          <label htmlFor="campo-nombre">Nombre del campo</label>
          <input id="campo-nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} autoComplete="off"
            aria-invalid={!!error.campo} aria-describedby={error.campo ? "campo-nombre-error" : undefined} />
          {error.campo && <span id="campo-nombre-error" className="campo__error">{error.campo}</span>}
        </div>
        {campo && <CampoUbicacion valor={punto} cambiar={setPunto} error={error.ubicacion} />}
        <div className="botones">
          <button type="button" className="boton" onClick={alCerrar} disabled={ocupado}>Cancelar</button>
          <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
      {campo && (
        <div className="botones" style={{ marginTop: "var(--espacio)" }}>
          <button type="button" className="boton" disabled={ocupado} onClick={() => void accion(() => archivar.mutateAsync({ id: campo.id, archivar: !campo.archivado }))}>
            {campo.archivado ? "Desarchivar" : "Archivar"}
          </button>
          {campo.lotes.length === 0 && (
            <button type="button" className="boton boton--peligro" disabled={ocupado} onClick={() => setConfirmaBorrar(true)}>Borrar</button>
          )}
        </div>
      )}
    </Dialogo>
  );
}

/** "-33.12345, -61.54321", como lo copia Google Maps. Null si está vacío; undefined si no son dos números. */
function leerPunto(texto: string): Ubicacion | null | undefined {
  if (!texto.trim()) return null;
  const m = /^\(?\s*(-?\d+(?:[.,]\d+)?)(?:\s*[,;]\s*|\s+)(-?\d+(?:[.,]\d+)?)\s*\)?$/.exec(texto.trim().replace(/[−–]/g, "-"));
  return m ? { latitud: m[1].replace(",", "."), longitud: m[2].replace(",", ".") } : undefined;
}

/** Dónde queda el campo, para el pronóstico de la ventana para pulverizar (RF-46). Opcional. */
function CampoUbicacion({ valor, cambiar, error }: { valor: string; cambiar: (v: string) => void; error?: string }) {
  const [buscando, setBuscando] = useState(false);
  const [fallo, setFallo] = useState(false);
  function usarLaMia() {
    setBuscando(true);
    setFallo(false);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => { cambiar(`${coords.latitude.toFixed(5)}, ${coords.longitude.toFixed(5)}`); setBuscando(false); },
      () => { setFallo(true); setBuscando(false); },
      { enableHighAccuracy: true, timeout: 20_000, maximumAge: 60_000 },
    );
  }
  return (
    <div className="campo">
      <label htmlFor="campo-ubicacion">Ubicación (opcional)</label>
      <input id="campo-ubicacion" value={valor} onChange={(e) => cambiar(e.target.value)} autoComplete="off" placeholder="-33.12345, -61.54321"
        aria-invalid={!!error} aria-describedby={error ? "campo-ubicacion-error" : "campo-ubicacion-ayuda"} />
      {error && <span id="campo-ubicacion-error" className="campo__error">{error}</span>}
      {"geolocation" in navigator && (
        <button type="button" className="boton boton--chico" onClick={usarLaMia} disabled={buscando}>{buscando ? "Buscando…" : "Usar mi ubicación"}</button>
      )}
      {fallo && <span className="campo__error" role="alert">No se pudo obtener tu ubicación. Fijate que el celular la tenga prendida y permitida.</span>}
      <span id="campo-ubicacion-ayuda" className="campo__ayuda">
        Para decirte cuándo conviene pulverizar. Si no estás en el campo, copiá los números de Google Maps o mandale la ubicación al bot por WhatsApp.
      </span>
    </div>
  );
}

type ErroresLote = { nombre?: string; ha_limpias?: string; ha_monte?: string; zonas_lluvia?: string; general?: string };

function DialogoLote({ campo, lote, alCerrar }: { campo: Campo; lote: Lote | null; alCerrar: () => void }) {
  const [nombre, setNombre] = useState(lote?.nombre ?? "");
  const [limpias, setLimpias] = useState(lote ? formatearSinCeros(lote.ha_limpias) : "");
  const [monte, setMonte] = useState(lote && lote.ha_monte !== "0.00" ? formatearSinCeros(lote.ha_monte) : "");
  const [errores, setErrores] = useState<ErroresLote>({});
  const [confirmaBorrar, setConfirmaBorrar] = useState(false);
  const propias = lote?.zonas_lluvia?.propias ? lote.zonas_lluvia.zonas : [];
  const [zonas, setZonas] = useState(propias.map((z) => z.id));
  const unaVez = useUnaVez();
  const crear = useCrearLote();
  const editar = useEditarLote();
  const borrar = useBorrarLote();
  const ocupado = crear.isPending || editar.isPending || borrar.isPending;

  function mostrar(err: unknown) {
    const campos = ["nombre", "ha_limpias", "ha_monte", "zonas_lluvia"];
    if (err instanceof ErrorApi && err.campo && campos.includes(err.campo)) setErrores({ [err.campo]: err.message });
    else setErrores({ general: err instanceof Error ? err.message : "No se pudo guardar." });
  }

  /** El número escrito listo para mandar, o el texto del error para mostrar. */
  function ha(texto: string, nombreCampo: string): { ok: string } | { error: string } {
    if (esAmbiguo(texto)) return { error: `¿${texto.trim()} son miles? Escribilo sin punto, por ejemplo 1000, o con coma: 1,5.` };
    const n = normalizarNumero(texto);
    return n === null ? { error: `Escribí ${nombreCampo}, por ejemplo 120 o 12,5.` } : { ok: n };
  }

  function guardar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      setErrores({});
      const nuevos: ErroresLote = {};
      const n = nombre.trim();
      if (!n) nuevos.nombre = "Escribí el nombre del lote.";
      const datos: DatosLote = {};
      if (lote === null || n !== lote.nombre) datos.nombre = n;
      if (limpias.trim() || lote === null) {
        const r = ha(limpias, "las ha limpias");
        if ("error" in r) nuevos.ha_limpias = r.error;
        else if (lote === null || r.ok !== normalizarNumero(formatearSinCeros(lote.ha_limpias))) datos.ha_limpias = r.ok;
      }
      if (monte.trim()) {
        const r = ha(monte, "las ha de monte");
        if ("error" in r) nuevos.ha_monte = r.error;
        else if (lote === null || r.ok !== normalizarNumero(formatearSinCeros(lote.ha_monte))) datos.ha_monte = r.ok;
      }
      if (lote && zonas.join() !== propias.map((z) => z.id).join()) datos.zonas_lluvia = zonas;
      if (Object.keys(nuevos).length) return setErrores(nuevos);
      try {
        if (lote === null) await crear.mutateAsync({ campo_id: campo.id, ...datos });
        else if (Object.keys(datos).length) await editar.mutateAsync({ id: lote.id, datos });
        alCerrar();
      } catch (err) {
        mostrar(err);
      }
    });
  }

  if (lote && confirmaBorrar) {
    return (
      <Dialogo titulo={`¿Borrar el lote ${lote.nombre}?`} alCerrar={alCerrar} bloqueado={ocupado}>
        <p className="suave">Solo se puede borrar un lote sin cargas. No se puede deshacer.</p>
        {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
        <div className="botones">
          <button type="button" className="boton" onClick={() => setConfirmaBorrar(false)} disabled={ocupado}>Volver</button>
          <button type="button" className="boton boton--principal boton--peligro" disabled={ocupado}
            onClick={() => void unaVez(async () => {
              try {
                await borrar.mutateAsync(lote.id);
                alCerrar();
              } catch (err) {
                setConfirmaBorrar(false);
                mostrar(err);
              }
            })}>
            {borrar.isPending ? "Borrando…" : "Borrar"}
          </button>
        </div>
      </Dialogo>
    );
  }

  const campoNumero = (id: string, etiqueta: string, valor: string, poner: (t: string) => void, error?: string, ayuda?: string) => (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      <input id={id} className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={valor} onChange={(e) => poner(e.target.value)}
        aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined} />
      {ayuda && !error && <span className="suave">{ayuda}</span>}
      {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
    </div>
  );

  return (
    <Dialogo titulo={lote ? `Editar lote ${lote.nombre}` : `Nuevo lote en ${campo.nombre}`} alCerrar={alCerrar} bloqueado={ocupado}>
      <form onSubmit={guardar} noValidate>
        {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
        <div className="campo">
          <label htmlFor="lote-nombre">Nombre del lote</label>
          <input id="lote-nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} autoComplete="off"
            aria-invalid={!!errores.nombre} aria-describedby={errores.nombre ? "lote-nombre-error" : undefined} />
          {errores.nombre && <span id="lote-nombre-error" className="campo__error">{errores.nombre}</span>}
        </div>
        {campoNumero("lote-limpias", "Hectáreas limpias", limpias, setLimpias, errores.ha_limpias, lote?.ciclo ? "El cambio vale para el ciclo en curso." : undefined)}
        {campoNumero("lote-monte", "Hectáreas de monte (opcional)", monte, setMonte, errores.ha_monte)}
        {lote && <ZonaDelLote campo={campo} propias={propias} zonas={zonas} poner={setZonas} error={errores.zonas_lluvia} />}
        <div className="botones">
          <button type="button" className="boton" onClick={alCerrar} disabled={ocupado}>Cancelar</button>
          <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
      {lote && !lote.ciclo && (
        <button type="button" className="boton boton--peligro" style={{ width: "100%", marginTop: "var(--espacio)" }} disabled={ocupado} onClick={() => setConfirmaBorrar(true)}>
          Borrar lote
        </button>
      )}
    </Dialogo>
  );
}

/** La excepción del lote (RF-35, pedido del 29/12/2026): si está cerca de otra zona, cuenta esa y no la del campo. */
function ZonaDelLote({ campo, propias, zonas, poner, error }: { campo: Campo; propias: ZonaLluvia[]; zonas: string[]; poner: (z: string[]) => void; error?: string }) {
  const puntos = usePuntosLluvia().data?.puntos ?? [];
  const opciones = [...puntos, ...propias.filter((z) => !puntos.some((p) => p.id === z.id))]; // una archivada que ya tenía
  if (opciones.length === 0) return null;
  const delCampo = nombreZonas({ zonas_lluvia: { propias: false, zonas: campo.zonas_lluvia ?? [] } }) || "promedio de todas";
  return (
    <>
      <div className="campo">
        <label htmlFor="lote-zona">Zona de lluvia</label>
        <select id="lote-zona" value={zonas[0] ?? ""} onChange={(e) => poner(e.target.value ? [e.target.value, ...zonas.slice(1).filter((z) => z !== e.target.value)] : [])}
          aria-invalid={!!error} aria-describedby={error ? "lote-zona-error" : undefined}>
          <option value="">La del campo ({delCampo})</option>
          {opciones.map((z) => <option key={z.id} value={z.id}>{z.nombre}</option>)}
        </select>
        {error && <span id="lote-zona-error" className="campo__error">{error}</span>}
      </div>
      {zonas.length > 0 && opciones.length > 1 && (
        <div className="campo">
          <label htmlFor="lote-zona-2">¿Está entre dos zonas?</label>
          <select id="lote-zona-2" value={zonas[1] ?? ""} onChange={(e) => poner(e.target.value ? [zonas[0], e.target.value] : [zonas[0]])}>
            <option value="">No</option>
            {opciones.filter((z) => z.id !== zonas[0]).map((z) => <option key={z.id} value={z.id}>Sí, también {z.nombre}</option>)}
          </select>
          {zonas.length > 1 && <span className="suave">Vale el promedio de las dos.</span>}
        </div>
      )}
    </>
  );
}

/** Cerrar el lote (RF-34, RN-02): "terminé de cosechar". Después ya no se cargan labores en ese ciclo. */
function DialogoCerrarLote({ lote, alCerrar }: { lote: Lote; alCerrar: () => void }) {
  const hoyAr = hoy();
  const ayer = sumarDias(hoyAr, -1);
  const [fechaElegida, setFechaElegida] = useState<string | null>(null); // null = "hoy", que se calcula al guardar
  const fecha = fechaElegida ?? hoyAr;
  const [error, setError] = useState<{ fecha?: string; general?: string }>({});
  const cerrar = useCerrarLote();
  const unaVez = useUnaVez();

  const confirmar = () =>
    unaVez(async () => {
      setError({});
      try {
        await cerrar.mutateAsync({ id: lote.id, fecha: fechaElegida ?? hoy() });
        alCerrar();
      } catch (err) {
        if (err instanceof ErrorApi && err.campo === "fecha") setError({ fecha: err.message });
        else setError({ general: err instanceof Error ? err.message : "No se pudo cerrar el lote." });
      }
    });

  return (
    <Dialogo titulo={`¿Cerrar el lote ${lote.nombre}?`} alCerrar={alCerrar} bloqueado={cerrar.isPending}>
      <p className="suave">
        Avisás que terminó la cosecha{lote.ciclo && lote.ciclo.estado === "abierto" ? ` de ${lote.ciclo.nombre}` : ""}. En un ciclo cerrado no se cargan ni se anulan labores, y solo el dueño lo puede reabrir.
      </p>
      {error.general && <Aviso tipo="error">{error.general}</Aviso>}
      <div className="campo">
        <fieldset>
          <legend>Fecha de cierre</legend>
          <div className="opciones" style={{ marginBottom: "0.5rem" }}>
            <button type="button" className={`boton boton--chico${fecha === hoyAr ? " boton--elegido" : ""}`} aria-pressed={fecha === hoyAr} onClick={() => setFechaElegida(null)}>Hoy</button>
            <button type="button" className={`boton boton--chico${fecha === ayer ? " boton--elegido" : ""}`} aria-pressed={fecha === ayer} onClick={() => setFechaElegida(ayer)}>Ayer</button>
          </div>
          <label htmlFor="cierre-fecha" className="solo-lector">Fecha de cierre</label>
          <input id="cierre-fecha" type="date" value={fecha} max={hoyAr} onChange={(e) => setFechaElegida(e.target.value)} aria-invalid={!!error.fecha} />
        </fieldset>
        {error.fecha && <span className="campo__error" role="alert">{error.fecha}</span>}
        <span className="suave">{fechaCorta(fecha)}</span>
      </div>
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar} disabled={cerrar.isPending}>Volver</button>
        <button type="button" className="boton boton--principal" onClick={() => void confirmar()} disabled={cerrar.isPending}>
          {cerrar.isPending ? "Cerrando…" : "Cerrar lote"}
        </button>
      </div>
    </Dialogo>
  );
}
