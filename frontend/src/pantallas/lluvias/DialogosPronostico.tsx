import { useState, type FormEvent, type ReactNode } from "react";
import { useCampos, useEditarCampo } from "../../api/campos";
import { ErrorApi } from "../../api/cliente";
import { falloSinDatos } from "../../api/consultas";
import { useEditarPunto, usePuntosLluvia } from "../../api/lluvias";
import { lugaresDelPronostico, type Lugar, type LugarConNombre } from "../../api/pronostico";
import { Aviso, Cargando, Dialogo, useUnaVez } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { CampoUbicacion, FORMATO_UBICACION, leerPunto, origenUbicacion, textoUbicacion } from "../../ui/Ubicacion";

// Los pop ups del pronóstico (pedidos del 30/12/2026): elegir de qué zona de lluvia o campo se ve y, desde ahí, cargarle la
// ubicación a una zona o a un campo, sin salir de Lluvias.

const VALE_PARA_TODOS = "La ubicación de una zona vale para todos sus campos, salvo el que tenga una propia. Al que tiene dos zonas le vale el punto medio.";

/** Las zonas y los campos de los que hay pronóstico, en una sola lista. */
export function useLugares() {
  const zonas = usePuntosLluvia();
  const campos = useCampos();
  const fallo = [zonas, campos].find(falloSinDatos);
  const espera: ReactNode = fallo ? <AvisoReintentar consulta={fallo} /> : zonas.isPending || campos.isPending ? <Cargando /> : null;
  const datos = { zonas: zonas.data?.puntos ?? [], campos: campos.data?.campos ?? [] };
  return { ...datos, espera, consultas: [zonas, campos], lista: lugaresDelPronostico(datos.zonas, datos.campos) };
}

const VACIA = "Todavía no hay zonas de lluvia ni campos con ubicación.";
const CLASE = { zona: "Zona", campo: "Campo" };

function ListaLugares({ lista, elegido, detalles, tocar }: {
  lista: LugarConNombre[]; elegido?: Lugar | null; detalles: (l: LugarConNombre) => string[]; tocar: (l: LugarConNombre) => void;
}) {
  return (
    <ul className="zonas" aria-label="Zonas y campos">
      {lista.map((l) => {
        const esta = elegido?.tipo === l.tipo && elegido.id === l.id;
        return (
          <li key={`${l.tipo}:${l.id}`}>
            <button type="button" className="lote-opcion" aria-pressed={elegido === undefined ? undefined : esta} onClick={() => tocar(l)}>
              <span className="lote-opcion__textos">
                <span className="lista__principal">{CLASE[l.tipo]} · {l.nombre}</span>
                {detalles(l).map((d) => <span key={d} className="lista__secundario">{d}</span>)}
              </span>
              {esta && <span className="etiqueta">{l.tipo === "zona" ? "Elegida" : "Elegido"}</span>}
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/** Es solo para mirar: no cambia qué campos cuentan la lluvia de la zona. A una zona sin ubicación, el dueño se la carga ahí mismo. */
export function SeleccionarZona({ elegido, esDueno, elegir, ubicar, agregar, alCerrar }: {
  elegido?: Lugar; esDueno: boolean; elegir: (l: Lugar) => void; ubicar: (l: Lugar) => void; agregar: () => void; alCerrar: () => void;
}) {
  const { espera, lista, campos } = useLugares();
  const detalles = (l: LugarConNombre) => (l.tipo === "campo" ? [origenUbicacion(campos.find((c) => c.id === l.id)!) ?? ""] : [
    l.campos.join(", ") || "Ningún campo usa su ubicación",
    l.conUbicacion ? "Con ubicación" : esDueno ? "Sin ubicación. Tocá para cargarla." : "Sin ubicación. Pedile al dueño que la cargue.",
  ]);
  return (
    <Dialogo titulo="Seleccionar zona" clase="firme" alCerrar={alCerrar}>
      {espera ?? (lista.length === 0 ? <p className="vacio">{VACIA}</p> : (
        <>
          <p className="suave">{VALE_PARA_TODOS}</p>
          <ListaLugares lista={lista} elegido={elegido ?? null} detalles={detalles}
            tocar={({ tipo, id, conUbicacion }) => (esDueno && !conUbicacion ? ubicar : elegir)({ tipo, id })} />
        </>
      ))}
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar}>Cerrar</button>
        {esDueno && <button type="button" className="boton boton--principal" onClick={agregar}>Agregar zona o campo</button>}
      </div>
    </Dialogo>
  );
}

/** Solo el dueño: a cuál se le carga o se le cambia la ubicación. A un campo que no la tiene se la cargan en Campos y lotes. No se
 *  crea una zona: cambiaría el promedio de lluvia. */
export function AgregarLugar({ elegir, alCerrar }: { elegir: (l: Lugar) => void; alCerrar: () => void }) {
  const { espera, lista: todos, campos } = useLugares();
  // El campo que hereda no va: cargarle una acá lo separaría de sus zonas sin decirlo. Se hace en Campos y lotes.
  const lista = todos.filter((l) => l.tipo === "zona" || campos.some((c) => c.id === l.id && c.ubicacion));
  return (
    <Dialogo titulo="Agregar zona o campo" clase="firme" alCerrar={alCerrar}>
      {espera ?? (lista.length === 0 ? <p className="vacio">{VACIA}</p> : (
        <>
          <p className="suave">Elegí a cuál le cargás la ubicación. {VALE_PARA_TODOS}</p>
          <ListaLugares lista={lista} tocar={({ tipo, id }) => elegir({ tipo, id })}
            detalles={(l) => [l.tipo === "campo" ? "Ubicación propia" : l.conUbicacion ? "Con ubicación" : "Sin ubicación. Tocá para cargarla."]} />
        </>
      ))}
      <div className="botones"><button type="button" className="boton" onClick={alCerrar}>Cerrar</button></div>
    </Dialogo>
  );
}

/** Solo el dueño: la ubicación de la zona o del campo elegido. */
export function CargarUbicacion({ lugar, alGuardar, alCerrar }: { lugar: Lugar; alGuardar: (l: Lugar) => void; alCerrar: () => void }) {
  const { espera, zonas, campos } = useLugares();
  const zona = lugar.tipo === "zona" ? zonas.find((z) => z.id === lugar.id) : undefined;
  const campo = lugar.tipo === "campo" ? campos.find((c) => c.id === lugar.id) : undefined;
  const actual = (zona ?? campo)?.ubicacion;

  const [coordenadas, ponerCoordenadas] = useState("");
  const [error, setError] = useState<{ ubicacion?: string; general?: string }>({});
  const unaVez = useUnaVez();
  const editarZona = useEditarPunto();
  const editarCampo = useEditarCampo();
  const ocupado = editarZona.isPending || editarCampo.isPending;

  function guardar(e: FormEvent) {
    e.preventDefault();
    const ubicacion = leerPunto(coordenadas);
    if (ubicacion === null) return setError({ ubicacion: "Falta la ubicación." });
    if (ubicacion === undefined) return setError({ ubicacion: FORMATO_UBICACION });
    void unaVez(async () => {
      setError({});
      try {
        await (lugar.tipo === "zona" ? editarZona : editarCampo).mutateAsync({ id: lugar.id, datos: { ubicacion } });
        alGuardar(lugar);
      } catch (err) {
        const mensaje = err instanceof Error ? err.message : "No se pudo guardar.";
        setError(err instanceof ErrorApi && err.campo === "ubicacion" ? { ubicacion: mensaje } : { general: mensaje });
      }
    });
  }

  const titulo = zona ? `Ubicación de la zona ${zona.nombre}` : campo ? `Ubicación del campo ${campo.nombre}` : "Ubicación";
  return (
    <Dialogo titulo={titulo} clase="firme" alCerrar={alCerrar} bloqueado={ocupado}>
      {espera || !(zona ?? campo) ? (
        <>
          {espera ?? <p className="vacio">Ya no está en la lista.</p>}
          <div className="botones"><button type="button" className="boton" onClick={alCerrar}>Cerrar</button></div>
        </>
      ) : (
        <form onSubmit={guardar} noValidate>
          {error.general && <Aviso tipo="error">{error.general}</Aviso>}
          {zona && <p className="nota">{VALE_PARA_TODOS}</p>}
          {actual && <Aviso tipo="atencion">Ya tiene una: {textoUbicacion(actual)}. Si guardás otra, la reemplaza.</Aviso>}
          <CampoUbicacion rotulo="Ubicación" valor={coordenadas} cambiar={ponerCoordenadas} error={error.ubicacion}>
            Podés copiar los números de Google Maps.
          </CampoUbicacion>
          <div className="botones">
            <button type="button" className="boton" onClick={alCerrar} disabled={ocupado}>Cancelar</button>
            <button type="submit" className="boton boton--principal" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar"}</button>
          </div>
        </form>
      )}
    </Dialogo>
  );
}
