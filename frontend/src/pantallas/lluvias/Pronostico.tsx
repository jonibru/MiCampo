import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { quienesLaUsan } from "../../api/lluvias";
import { useEsperarUbicacion, usePronostico, type Lugar } from "../../api/pronostico";
import { useYo } from "../../sesion";
import { Cargando } from "../../ui/comunes";
import { FuentePronostico } from "../../ui/FuentePronostico";
import { Icono } from "../../ui/iconos";
import { hoy, momento } from "../../util/fechas";
import { AgregarLugar, CargarUbicacion, SeleccionarZona, useLugares } from "./DialogosPronostico";
import { DiaAbierto, DiasPronostico } from "./DiasPronostico";

const UN_DIA = 24 * 60 * 60_000;

/** El de una zona de lluvia o el de un campo con ubicación propia (pedidos del 30/12/2026). Mirar una zona no cambia nada. */
export function Pronostico({ hoyAr }: { hoyAr: string }) {
  const { espera, lista, zonas, campos, consultas } = useLugares();
  const esDueno = useYo().data?.rol === "dueno";
  const [elegido, elegir] = useState<Lugar | null>(null);
  const [fechaAbierta, abrirDia] = useState<string | null>(null);
  const [abierto, abrir] = useState<{ que: "zonas" | "lugares" } | { que: "ubicacion"; lugar: Lugar } | null>(null);
  // Al entrar, o si lo elegido se archivó, el primero que tenga ubicación.
  const lugar = lista.find((l) => l.tipo === elegido?.tipo && l.id === elegido.id) ?? lista.find((l) => l.conUbicacion);
  const usan = lugar?.tipo === "zona" ? quienesLaUsan(campos, lugar.id) : undefined;
  const consulta = usePronostico(lugar && { tipo: lugar.tipo, id: lugar.id });
  const dato = consulta.data;
  const listo = dato?.estado === "listo" ? dato : undefined;
  useEsperarUbicacion(!espera && !lugar, consultas);

  // Con la pantalla abierta y sin conexión, lo que está en memoria también vence, y las franjas y los días que pasan se van.
  const [marca, marcar] = useState(0);
  const ahora = Math.max(Date.now(), marca);
  const hoyMismo = [hoyAr, hoy(new Date(ahora))].sort()[1];
  const vence = listo ? Date.parse(listo.actualizado_en) + UN_DIA : 0;
  const vigente = vence > ahora;
  const dias = listo && vigente ? listo.dias.filter((dia) => dia.fecha >= hoyMismo) : [];
  const franjas = listo && vigente ? (listo.franjas ?? []).filter((f) => Date.parse(f.hasta) > ahora) : [];
  const corte = franjas.length ? Math.min(vence, Date.parse(franjas[0].hasta)) : vence;
  useEffect(() => {
    const espera = corte - Date.now();
    if (!(espera > 0)) return;
    const reloj = setTimeout(() => marcar(corte), espera);
    const alVolver = () => marcar(Date.now());             // con el celular dormido, el reloj de arriba se atrasa
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      clearTimeout(reloj);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [corte]);

  // El foco: al abrir un día va a su título; al volver, o si el día se fue solo, a su columna (o a la primera).
  const dia = dias.find((d) => d.fecha === fechaAbierta);
  const cuerpo = useRef<HTMLDivElement>(null);
  const anterior = useRef<string | undefined>(undefined);
  const tocado = useRef(false);
  useLayoutEffect(() => {
    const previo = anterior.current;
    anterior.current = dia?.fecha;
    if (dia && !previo && tocado.current) cuerpo.current?.querySelector<HTMLElement>("h3")?.focus();
    if (!dia && previo && document.activeElement === document.body) {
      const columnas = [...cuerpo.current?.querySelectorAll<HTMLElement>("[data-dia]") ?? []];
      (columnas.find((c) => c.dataset.dia === previo) ?? columnas[0])?.focus();
    }
    tocado.current = false;
  }, [dia]);

  let contenido;
  if (espera) {
    contenido = espera;
  } else if (!lugar) {
    contenido = (
      <p className="suave">
        Todavía no hay ninguna zona ni campo con ubicación.{" "}
        {!esDueno ? "Pedile al dueño que la cargue." : zonas.length > 0 ? "Tocá Seleccionar zona y cargásela a una para ver el pronóstico."
          : "Cargásela a un campo en Más, Campos y lotes, para ver el pronóstico."}
      </p>
    );
  } else if (consulta.isPending && !consulta.isPaused) {
    contenido = <Cargando />;
  } else if (dato?.estado === "sin_ubicacion") {
    contenido = <p className="suave">Falta la ubicación {lugar.tipo === "zona" ? "de la zona" : "del campo"}.{!esDueno && " Pedile al dueño que la cargue."}</p>;
  } else if (listo && dias.length > 0) {
    contenido = (
      <>
        {dia ? (
          <DiaAbierto dia={dia} dias={dias} franjas={franjas.filter((f) => f.desde.startsWith(dia.fecha))} limites={listo.delta_t_limites} ahora={ahora}
            abrir={abrirDia} volver={() => abrirDia(null)} />
        ) : <DiasPronostico dias={dias} hoyAr={hoyMismo} abrir={(fecha) => { tocado.current = true; abrirDia(fecha); }} />}
        <div className="pronostico__estado">
          <span>Actualizado <time dateTime={listo.actualizado_en}>{momento(listo.actualizado_en, hoyMismo).toLowerCase()}</time></span>
          {(listo.desactualizado || consulta.isError || consulta.isPaused)
            && <span className="etiqueta etiqueta--atencion">Desactualizado</span>}
        </div>
      </>
    );
  } else {
    contenido = <p className="suave">Pronóstico no disponible. Probá de nuevo en un rato.</p>;
  }

  return (
    <>
      <section className="hoja ancho pronostico firme" aria-labelledby="titulo-pronostico">
        <div className="pronostico__cabecera">
          <div>
            <h2 id="titulo-pronostico" className="hoja__titulo"><Icono nombre="lluvia" /> Pronóstico</h2>
            {lugar && <p>{lugar.tipo === "zona" ? "Zona" : "Campo"} {lugar.nombre}</p>}
            {usan !== undefined && <p>{usan ? `La usan: ${usan}` : "Sin campos ni lotes"}</p>}
          </div>
          <button type="button" className="boton boton--principal boton--texto" onClick={() => abrir({ que: "zonas" })}>Seleccionar zona</button>
        </div>
        <div ref={cuerpo}>{contenido}</div>
        <FuentePronostico fuente={listo?.fuente} aviso={listo?.aviso} />
      </section>
      {abierto?.que === "zonas" && (
        <SeleccionarZona elegido={lugar} esDueno={esDueno} alCerrar={() => abrir(null)}
          elegir={(l) => { elegir(l); abrir(null); }}
          ubicar={(l) => abrir({ que: "ubicacion", lugar: l })}
          agregar={() => abrir({ que: "lugares" })} />
      )}
      {abierto?.que === "lugares" && <AgregarLugar elegir={(l) => abrir({ que: "ubicacion", lugar: l })} alCerrar={() => abrir(null)} />}
      {abierto?.que === "ubicacion" && (
        <CargarUbicacion lugar={abierto.lugar} alCerrar={() => abrir(null)} alGuardar={(l) => { elegir(l); abrir(null); }} />
      )}
    </>
  );
}
