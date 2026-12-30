import { useState, type FormEvent, type ReactNode } from "react";
import { useCampos, useEditarCampo } from "../../api/campos";
import { ErrorApi } from "../../api/cliente";
import { falloSinDatos } from "../../api/consultas";
import { quienesLaUsan, useEditarPunto, usePuntosLluvia } from "../../api/lluvias";
import type { Lugar } from "../../api/pronostico";
import type { PuntoLluvia } from "../../api/tipos";
import { Aviso, Cargando, Dialogo, useUnaVez } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { CampoUbicacion, FORMATO_UBICACION, leerPunto, textoUbicacion } from "../../ui/Ubicacion";

// Los pop ups del pronóstico (pedidos del 30/12/2026): elegir una zona de lluvia para ver el suyo y, desde ahí, cargarle la
// ubicación a una zona o a un campo, sin salir de Lluvias.

const VALE_PARA_TODOS = "La ubicación de una zona vale para todos sus campos, salvo el que tenga una propia.";

/** Es solo para mirar: no cambia qué campos cuentan la lluvia de la zona. */
export function SeleccionarZona({ elegida, esDueno, elegir, ubicar, agregar, alCerrar }: {
  elegida?: string; esDueno: boolean; elegir: (zona: PuntoLluvia) => void; ubicar: (zona: PuntoLluvia) => void; agregar: () => void; alCerrar: () => void;
}) {
  const zonas = usePuntosLluvia();
  const campos = useCampos().data?.campos;
  const lista = zonas.data?.puntos ?? [];
  const sinUbicacion = esDueno ? "Sin ubicación. Tocá para cargarla." : "Sin ubicación. Pedile al dueño que la cargue.";
  return (
    <Dialogo titulo="Seleccionar zona" clase="firme" alCerrar={alCerrar}>
      {zonas.isPending ? (
        <Cargando />
      ) : falloSinDatos(zonas) ? (
        <AvisoReintentar consulta={zonas} />
      ) : lista.length === 0 ? (
        <p className="vacio">Todavía no hay zonas de lluvia.</p>
      ) : (
        <>
        <p className="suave">{VALE_PARA_TODOS}</p>
        <ul className="zonas" aria-label="Zonas de lluvia">
          {lista.map((z) => (
            <li key={z.id}>
              <button type="button" className="lote-opcion" aria-pressed={z.id === elegida} onClick={() => (esDueno && !z.ubicacion ? ubicar(z) : elegir(z))}>
                <span className="lote-opcion__textos">
                  <span className="lista__principal">{z.nombre}</span>
                  {campos && <span className="lista__secundario">{quienesLaUsan(campos, z.id) || "Sin campos ni lotes"}</span>}
                  <span className="lista__secundario">{z.ubicacion ? "Con ubicación" : sinUbicacion}</span>
                </span>
                {z.id === elegida && <span className="etiqueta">Elegida</span>}
              </button>
            </li>
          ))}
        </ul>
        </>
      )}
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar}>Cerrar</button>
        {esDueno && <button type="button" className="boton boton--principal" onClick={agregar}>Agregar zona o campo</button>}
      </div>
    </Dialogo>
  );
}

const porNombre = (a: { nombre: string }, b: { nombre: string }) => a.nombre.localeCompare(b.nombre, "es", { numeric: true });

function useLugares() {
  const consultaZonas = usePuntosLluvia();
  const consultaCampos = useCampos();
  let espera: ReactNode = null;
  if (consultaZonas.isPending || consultaCampos.isPending) {
    espera = <Cargando />;
  } else if (falloSinDatos(consultaZonas) || falloSinDatos(consultaCampos)) {
    espera = <AvisoReintentar consulta={falloSinDatos(consultaZonas) ? consultaZonas : consultaCampos} />;
  }
  return { espera, zonas: consultaZonas.data?.puntos ?? [], campos: consultaCampos.data?.campos ?? [] };
}

/** Solo el dueño. En una sola lista, primero las zonas y después los campos. Van todas las zonas, para que
 *  se les cargue la ubicación, y solo los campos que tienen una propia: a los demás se la cargan en Campos y lotes (pedido del
 *  30/12/2026). No se crea una zona: cambiaría el promedio de lluvia. */
export function AgregarLugar({ elegir, alCerrar }: { elegir: (l: Lugar) => void; alCerrar: () => void }) {
  const { espera, zonas, campos } = useLugares();
  const lista = [
    ...[...zonas].sort(porNombre).map((z) => ({ tipo: "zona" as const, clase: "Zona", id: z.id, nombre: z.nombre, detalle: z.ubicacion ? "Con ubicación" : "Sin ubicación. Tocá para cargarla." })),
    ...campos.filter((c) => c.ubicacion).sort(porNombre).map((c) => ({ tipo: "campo" as const, clase: "Campo", id: c.id, nombre: c.nombre, detalle: "Ubicación propia" })),
  ];
  return (
    <Dialogo titulo="Agregar zona o campo" clase="firme" alCerrar={alCerrar}>
      {espera ?? (lista.length === 0 ? <p className="vacio">Todavía no hay zonas de lluvia ni campos con ubicación.</p> : (
        <>
          <p className="suave">Elegí a cuál le cargás la ubicación. {VALE_PARA_TODOS}</p>
          <ul className="zonas" aria-label="Zonas y campos">
            {lista.map((l) => (
              <li key={`${l.tipo}:${l.id}`}>
                <button type="button" className="lote-opcion" onClick={() => elegir({ tipo: l.tipo, id: l.id })}>
                  <span className="lote-opcion__textos">
                    <span className="lista__principal">{l.clase} · {l.nombre}</span>
                    <span className="lista__secundario">{l.detalle}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      ))}
      <p className="suave">¿Falta un campo? Cargale la ubicación en Más, Campos y lotes, con Editar.</p>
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
