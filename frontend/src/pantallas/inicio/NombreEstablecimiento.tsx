import { useState } from "react";
import { createPortal } from "react-dom";
import { ErrorApi } from "../../api/cliente";
import { useCambiarEstablecimiento, useSesion, useYo } from "../../sesion";
import { Aviso, Dialogo } from "../../ui/comunes";
import { Icono } from "../../ui/iconos";

/**
 * El nombre del establecimiento. A quien tiene más de uno (RF-28), tocarlo le abre la lista para pasar a otro: el
 * panel y también los audios del bot quedan en el elegido.
 */
export function NombreEstablecimiento() {
  const yo = useYo();
  const { verificando } = useSesion();
  const cambiar = useCambiarEstablecimiento();
  const [abierto, setAbierto] = useState(false);
  const nombre = yo.data?.establecimiento.nombre ?? "";
  const lista = yo.data?.establecimientos ?? [];
  if (lista.length < 2) return <span className="inicio__establecimiento">{nombre}</span>;
  const corte = nombre.lastIndexOf(" ");
  const [antes, ultima] = corte < 0 ? ["", nombre] : [nombre.slice(0, corte), nombre.slice(corte + 1)];
  const cerrar = () => {
    if (cambiar.isPending) return;
    cambiar.reset();
    setAbierto(false);
  };
  return (
    <>
      {/* El nombre queda como el texto solo (pedido del 17/12); la flecha, pegada a la última palabra, es el botón.
          Tocar el nombre también abre la lista. */}
      <span className="inicio__establecimiento" onClick={() => setAbierto(true)}>
        {antes && `${antes} `}<span className="inicio__elegir-fin">{ultima}<button type="button" className="inicio__elegir"
          aria-haspopup="dialog" aria-label="Cambiar de establecimiento" onClick={(e) => { e.stopPropagation(); setAbierto(true); }}>
          <Icono nombre="abajo" tamano={22} />
        </button></span>
      </span>
      {/* Va en el body y no adentro del h1: ahí heredaba la letra ancha y gruesa del título. */}
      {abierto && !verificando && createPortal(
        <Dialogo titulo="Establecimiento" alCerrar={cerrar} bloqueado={cambiar.isPending}>
          <p className="inicio__elegir-nota">Lo que cargues por el panel o por audio va al que elijas.</p>
          {cambiar.isError && <Aviso tipo="error">{cambiar.error instanceof ErrorApi ? cambiar.error.message : "No se pudo cambiar. Probá de nuevo."}</Aviso>}
          <ul className="inicio__revisar inicio__establecimientos">
            {lista.map((e) => {
              const actual = e.id === yo.data?.establecimiento.id;
              return (
                <li key={e.id}>
                  <button type="button" aria-current={actual || undefined} disabled={cambiar.isPending}
                          onClick={() => actual ? cerrar() : cambiar.mutate(e.id, { onSuccess: () => setAbierto(false) })}>
                    <span>{e.nombre}<small>{e.rol === "dueno" ? "Dueño" : "Encargado"}{actual && " · el actual"}</small></span>
                    {actual ? <Icono nombre="listo" tamano={22} /> : <Icono nombre="seguir" tamano={22} />}
                  </button>
                </li>
              );
            })}
          </ul>
          <button type="button" className="boton" onClick={cerrar} disabled={cambiar.isPending}>Volver</button>
        </Dialogo>,
        document.body,
      )}
    </>
  );
}
