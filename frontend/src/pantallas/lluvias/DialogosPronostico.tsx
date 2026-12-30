import { useState, type FormEvent } from "react";
import { useCampos, useEditarCampo } from "../../api/campos";
import { ErrorApi } from "../../api/cliente";
import { falloSinDatos } from "../../api/consultas";
import { quienesLaUsan, useEditarPunto, usePuntosLluvia } from "../../api/lluvias";
import type { Lugar } from "../../api/pronostico";
import type { PuntoLluvia } from "../../api/tipos";
import { Aviso, Cargando, Dialogo, useUnaVez } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { CampoUbicacion, FORMATO_UBICACION, leerPunto, origenUbicacion, textoUbicacion } from "../../ui/Ubicacion";

// Los dos pop ups del pronóstico (pedido del 30/12/2026): elegir una zona de lluvia para ver el suyo y cargar una ubicación, sin
// salir de Lluvias.

/** Es solo para mirar: no cambia qué campos cuentan la lluvia de la zona. */
export function SeleccionarZona({ elegida, esDueno, elegir, ubicar, alCerrar }: {
  elegida?: string; esDueno: boolean; elegir: (zona: PuntoLluvia) => void; ubicar: (zona: PuntoLluvia) => void; alCerrar: () => void;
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
        <p className="vacio">Todavía no hay zonas de lluvia. Se agregan en Más, en Zonas de lluvia.</p>
      ) : (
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
      )}
      <div className="botones">
        <button type="button" className="boton" onClick={alCerrar}>Cerrar</button>
      </div>
    </Dialogo>
  );
}

const valorDe = (l: Lugar) => `${l.tipo}:${l.id}`;

/** Solo el dueño. La ubicación va a una zona o a un campo que ya existen: una zona nueva cambiaría el promedio de lluvia. */
export function NuevaUbicacion({ inicial, alGuardar, alCerrar }: { inicial?: Lugar; alGuardar: (l: Lugar) => void; alCerrar: () => void }) {
  const consultaZonas = usePuntosLluvia();
  const consultaCampos = useCampos();
  const zonas = consultaZonas.data?.puntos ?? [];
  const campos = consultaCampos.data?.campos ?? [];
  const lugares: Lugar[] = [...zonas.map((z) => ({ tipo: "zona" as const, id: z.id })), ...campos.map((c) => ({ tipo: "campo" as const, id: c.id }))];
  const [elegido, elegir] = useState(inicial && valorDe(inicial));
  const lugar = lugares.find((l) => valorDe(l) === elegido) ?? lugares[0];
  const zona = lugar?.tipo === "zona" ? zonas.find((z) => z.id === lugar.id) : undefined;
  const campo = lugar?.tipo === "campo" ? campos.find((c) => c.id === lugar.id) : undefined;
  const actual = (zona ?? campo)?.ubicacion;
  const heredada = campo && !actual ? origenUbicacion(campo) : null;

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

  let contenido;
  if (consultaZonas.isPending || consultaCampos.isPending) {
    contenido = <Cargando />;
  } else if (falloSinDatos(consultaZonas) || falloSinDatos(consultaCampos)) {
    contenido = <AvisoReintentar consulta={falloSinDatos(consultaZonas) ? consultaZonas : consultaCampos} />;
  } else if (!lugar) {
    contenido = <p className="vacio">Todavía no hay campos ni zonas de lluvia.</p>;
  }
  return (
    <Dialogo titulo="Nueva ubicación de pronóstico" clase="firme" alCerrar={alCerrar} bloqueado={ocupado}>
      {contenido ? (
        <>
          {contenido}
          <div className="botones"><button type="button" className="boton" onClick={alCerrar}>Cerrar</button></div>
        </>
      ) : (
        <form onSubmit={guardar} noValidate>
          {error.general && <Aviso tipo="error">{error.general}</Aviso>}
          <div className="campo">
            <label htmlFor="ubicacion-lugar">¿Para qué zona o campo es?</label>
            <select id="ubicacion-lugar" value={valorDe(lugar)} disabled={ocupado} onChange={(e) => elegir(e.target.value)}>
              {zonas.map((z) => <option key={z.id} value={`zona:${z.id}`}>Zona {z.nombre}</option>)}
              {campos.map((c) => <option key={c.id} value={`campo:${c.id}`}>Campo {c.nombre}</option>)}
            </select>
          </div>
          {actual && <Aviso tipo="atencion">Ya tiene una: {textoUbicacion(actual)}. Si guardás otra, la reemplaza.</Aviso>}
          {heredada && <Aviso tipo="atencion">{heredada}. Si le cargás una propia, usa esa.</Aviso>}
          <CampoUbicacion rotulo="Ubicación" valor={coordenadas} cambiar={ponerCoordenadas} error={error.ubicacion}>
            {zona && "Vale para los campos de esta zona que no tengan ubicación propia. "}Podés copiar los números de Google Maps.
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
