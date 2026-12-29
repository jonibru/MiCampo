import { useRef, useState, type FormEvent } from "react";
import { useCampos } from "../api/campos";
import { ErrorApi } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { useArchivarPunto, useCrearPunto, useFijarCampos, usePuntosLluvia, useRenombrarPunto } from "../api/lluvias";
import type { Campo, PuntoLluvia } from "../api/tipos";
import { useYo } from "../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, Opcion, useUnaVez } from "../ui/comunes";
import { useVolver } from "../ui/volver";

// Puntos de lluvia (RF-35), en pantalla "zonas" (pedido del 23/12/2026): los lugares donde se mide. Los agregan todos; los renombra y archiva el dueño. No se borran.
// El dueño elige qué campos cuentan la lluvia de cada una (29/12/2026); un campo en dos zonas vale el promedio de las dos. La
// excepción de un lote se elige al editarlo (Campos y lotes).

const tiene = (c: Campo, zona: string) => !!c.zonas_lluvia?.some((z) => z.id === zona);

/** Los campos de la zona y los lotes de otros campos que la eligieron aparte. */
function quienesLaUsan(campos: Campo[], zona: string): string {
  const lotes = campos.flatMap((c) => c.lotes.filter((l) => l.zonas_lluvia?.propias && l.zonas_lluvia.zonas.some((z) => z.id === zona)).map((l) => `${l.nombre} (${c.nombre})`));
  return [...campos.filter((c) => tiene(c, zona)).map((c) => c.nombre), ...lotes].join(", ");
}

export function PuntosLluvia() {
  const esDueno = useYo().data?.rol === "dueno";
  const [archivados, setArchivados] = useState(false);
  const consulta = usePuntosLluvia(archivados);
  const [abierto, setAbierto] = useState<PuntoLluvia | "nuevo" | null>(null);
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const puntos = consulta.data?.puntos ?? [];
  const campos = useCampos().data?.campos;
  return (
    <>
      <Encabezado titulo="Zonas de lluvia" volver={volver} />
      <div className="acciones-pantalla">
        <button type="button" className="boton boton--principal" onClick={() => setAbierto("nuevo")}>Nueva zona</button>
        {esDueno && (
          <button type="button" className="boton boton--chico" aria-pressed={archivados} onClick={() => setArchivados(!archivados)}>
            {archivados ? "Ocultar archivadas" : "Ver archivadas"}
          </button>
        )}
      </div>
      <section className="hoja">
        <p className="suave">Los mm de cada día son el promedio de todas las zonas. La que no cargues cuenta como 0. Un campo con su zona cuenta solo la lluvia de esa.</p>
        {consulta.isPending ? (
          <Cargando />
        ) : falloSinDatos(consulta) ? (
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        ) : puntos.length === 0 ? (
          <p className="vacio">Todavía no hay zonas. Por ejemplo: Casa, Estancia.</p>
        ) : (
          <ul className="lista" aria-label="Zonas de lluvia">
            {puntos.map((p) => (
              <li key={p.id} className="lista__item">
                <div>
                  <div className="lista__principal">{p.nombre} {p.archivado && <span className="etiqueta">Archivada</span>}</div>
                  {campos && <div className="lista__secundario">{quienesLaUsan(campos, p.id) || "Sin campos elegidos"}</div>}
                </div>
                {esDueno && <button type="button" className="boton boton--chico" onClick={() => setAbierto(p)} aria-label={`Editar ${p.nombre}`}>Editar</button>}
              </li>
            ))}
          </ul>
        )}
      </section>
      {abierto && <DialogoPunto punto={abierto === "nuevo" ? null : abierto} campos={esDueno ? campos ?? [] : []} alCerrar={() => setAbierto(null)} />}
    </>
  );
}

function DialogoPunto({ punto, campos, alCerrar }: { punto: PuntoLluvia | null; campos: Campo[]; alCerrar: () => void }) {
  const [nombre, setNombre] = useState(punto?.nombre ?? "");
  const [error, setError] = useState<{ campo?: string; general?: string }>({});
  const antes = campos.filter((c) => punto && tiene(c, punto.id)).map((c) => c.id);
  const [elegidos, setElegidos] = useState(antes);
  const creada = useRef<string | null>(null); // si falla elegir los campos, reintentar no la crea dos veces
  const unaVez = useUnaVez();
  const crear = useCrearPunto();
  const renombrar = useRenombrarPunto();
  const archivar = useArchivarPunto();
  const fijar = useFijarCampos();
  const ocupado = crear.isPending || renombrar.isPending || archivar.isPending || fijar.isPending;
  const entreDos = campos.flatMap((c) => {
    const otra = c.zonas_lluvia?.find((z) => z.id !== punto?.id);
    return elegidos.includes(c.id) && otra ? [`${c.nombre} también tiene ${otra.nombre}: vale el promedio de las dos.`] : [];
  });

  const hacer = (accion: () => Promise<unknown>) => void unaVez(async () => {
    setError({});
    try {
      await accion();
      alCerrar();
    } catch (err) {
      const mensaje = err instanceof Error ? err.message : "No se pudo guardar.";
      setError(err instanceof ErrorApi && err.campo === "nombre" ? { campo: mensaje } : { general: mensaje });
    }
  });

  function guardar(e: FormEvent) {
    e.preventDefault();
    const n = nombre.trim();
    if (!n) return setError({ campo: "Escribí el nombre de la zona." });
    hacer(async () => {
      const id = punto?.id ?? creada.current ?? (creada.current = (await crear.mutateAsync(n)).id);
      if (punto && n !== punto.nombre) await renombrar.mutateAsync({ id, nombre: n });
      if ([...elegidos].sort().join() !== [...antes].sort().join()) await fijar.mutateAsync({ id, campos: elegidos });
    });
  }

  return (
    <Dialogo titulo={punto ? "Editar zona" : "Nueva zona"} alCerrar={alCerrar} bloqueado={ocupado}>
      <form onSubmit={guardar} noValidate>
        {error.general && <Aviso tipo="error">{error.general}</Aviso>}
        <div className="campo">
          <label htmlFor="punto-nombre">Nombre de la zona</label>
          <input id="punto-nombre" value={nombre} maxLength={60} onChange={(e) => setNombre(e.target.value)} autoComplete="off"
            aria-invalid={!!error.campo} aria-describedby={error.campo ? "punto-nombre-error" : undefined} />
          {error.campo && <span id="punto-nombre-error" className="campo__error">{error.campo}</span>}
        </div>
        {campos.length > 0 && (
          <fieldset className="campo">
            <legend>¿Qué campos cuentan esta lluvia?</legend>
            <div className="opciones">
              {campos.map((c) => (
                <Opcion key={c.id} elegida={elegidos.includes(c.id)} elegir={() => setElegidos(elegidos.includes(c.id) ? elegidos.filter((x) => x !== c.id) : [...elegidos, c.id])}>{c.nombre}</Opcion>
              ))}
            </div>
            {entreDos.map((t) => <p key={t} className="suave">{t}</p>)}
            <p className="suave" style={{ marginBottom: 0 }}>Si un lote está cerca de otra zona, se la elegís al editar el lote.</p>
          </fieldset>
        )}
        <div className="botones">
          <button type="button" className="boton" onClick={alCerrar} disabled={ocupado}>Cancelar</button>
          <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
      {punto && (
        <div className="botones" style={{ marginTop: "var(--espacio)" }}>
          <button type="button" className="boton" disabled={ocupado} onClick={() => hacer(() => archivar.mutateAsync({ id: punto.id, archivar: !punto.archivado }))}>
            {punto.archivado ? "Desarchivar" : "Archivar"}
          </button>
        </div>
      )}
    </Dialogo>
  );
}
