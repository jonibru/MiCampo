import { useState, type FormEvent } from "react";
import { ErrorApi } from "../api/cliente";
import { falloSinDatos } from "../api/consultas";
import { useArchivarPunto, useCrearPunto, usePuntosLluvia, useRenombrarPunto } from "../api/lluvias";
import type { PuntoLluvia } from "../api/tipos";
import { useYo } from "../sesion";
import { Aviso, Cargando, Dialogo, Encabezado, useUnaVez } from "../ui/comunes";
import { useVolver } from "../ui/volver";

// Puntos de lluvia (RF-35), en pantalla "zonas" (pedido del 23/12/2026): los lugares donde se mide. Los agregan todos; los renombra y archiva el dueño. No se borran.

export function PuntosLluvia() {
  const esDueno = useYo().data?.rol === "dueno";
  const [archivados, setArchivados] = useState(false);
  const consulta = usePuntosLluvia(archivados);
  const [abierto, setAbierto] = useState<PuntoLluvia | "nuevo" | null>(null);
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const puntos = consulta.data?.puntos ?? [];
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
        <p className="suave">Los mm de cada día son el promedio de todas las zonas. La que no cargues cuenta como 0.</p>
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
                <div className="lista__principal">{p.nombre} {p.archivado && <span className="etiqueta">Archivada</span>}</div>
                {esDueno && <button type="button" className="boton boton--chico" onClick={() => setAbierto(p)} aria-label={`Editar ${p.nombre}`}>Editar</button>}
              </li>
            ))}
          </ul>
        )}
      </section>
      {abierto && <DialogoPunto punto={abierto === "nuevo" ? null : abierto} alCerrar={() => setAbierto(null)} />}
    </>
  );
}

function DialogoPunto({ punto, alCerrar }: { punto: PuntoLluvia | null; alCerrar: () => void }) {
  const [nombre, setNombre] = useState(punto?.nombre ?? "");
  const [error, setError] = useState<{ campo?: string; general?: string }>({});
  const unaVez = useUnaVez();
  const crear = useCrearPunto();
  const renombrar = useRenombrarPunto();
  const archivar = useArchivarPunto();
  const ocupado = crear.isPending || renombrar.isPending || archivar.isPending;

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
      if (punto === null) await crear.mutateAsync(n);
      else if (n !== punto.nombre) await renombrar.mutateAsync({ id: punto.id, nombre: n });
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
