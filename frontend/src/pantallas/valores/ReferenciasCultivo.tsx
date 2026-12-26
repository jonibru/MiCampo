import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { ErrorApi } from "../../api/cliente";
import { falloSinDatos } from "../../api/consultas";
import { useGuardarReferencia, useReferencias } from "../../api/referencias";
import type { DatosReferencia, ReferenciaCultivo } from "../../api/tipos";
import { Aviso, Cargando, Dialogo, useUnaVez } from "../../ui/comunes";
import { CampoNumero, paraEscribir } from "../../ui/ordenes";
import { fechaCorta } from "../../util/fechas";
import { formatearImporte, formatearSinCeros, leerNumero } from "../../util/numeros";

// Lo que se espera de cada cultivo (26/12/2026; RF-37, RF-47, RN-29): los tres rindes, la cosecha y el gasto total por ha, y el precio y el
// flete por tonelada. Los usa
// «¿Cuánto me deja?» y los cambia solo el dueño.

type Dato = keyof DatosReferencia;
const RINDES = [["malo", "Rinde malo", "Malo"], ["normal", "Rinde normal", "Normal"], ["bueno", "Rinde bueno", "Bueno"]] as const;
const IMPORTES = [["precio", "Precio de venta", "tonelada"], ["flete", "Flete y comisión", "tonelada"], ["cosecha", "Cosecha", "ha"], ["gasto_total", "Gasto total", "ha"]] as const;

export function ReferenciasCultivo({ esDueno }: { esDueno: boolean }) {
  const consulta = useReferencias(true);
  // Desde ¿Cuánto me deja? se llega con el cultivo elegido, para cargar lo que falta.
  const [parametros] = useSearchParams();
  const [abierto, setAbierto] = useState(parametros.get("cultivo"));

  if (consulta.isPending) return <Cargando />;
  if (falloSinDatos(consulta)) {
    return (
      <Aviso tipo="error">
        {consulta.error.message}{" "}
        <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
      </Aviso>
    );
  }
  const elegido = esDueno && consulta.data.cultivos.find((r) => r.cultivo.id === abierto);
  return (
    <section className="hoja" aria-label="Por cultivo">
      <p className="suave" style={{ marginTop: 0 }}>Lo que esperás de cada cultivo. Con esto se estima cuánto te deja un lote.</p>
      <ul className="lista">
        {consulta.data.cultivos.map((r) => (
          <li key={r.cultivo.id} className="referencia" aria-label={r.cultivo.nombre}>
            <div className="hoja__cabeza">
              <h2 className="hoja__titulo">{r.cultivo.nombre}</h2>
              {esDueno && <button type="button" className="boton boton--chico" onClick={() => setAbierto(r.cultivo.id)} aria-label={`Editar ${r.cultivo.nombre}`}>Editar</button>}
            </div>
            <div className="lista__secundario">Rindes{r.malo === null ? ": sin cargar" : ", en kg por ha"}</div>
            {r.malo !== null && (
              <dl className="referencia__rindes">
                {RINDES.map(([k, , corto]) => <div key={k}><dt>{corto}</dt><dd>{formatearSinCeros(r[k]!)}</dd></div>)}
              </dl>
            )}
            {IMPORTES.map(([k, nombre, por]) => (
              <div key={k} className="lista__secundario">{nombre}: {r[k] === null ? "sin cargar" : <b>{formatearImporte(r[k], "USD")} por {por}</b>}{k === "precio" && r.precio_desde && `, desde el ${fechaCorta(r.precio_desde)}`}</div>
            ))}
          </li>
        ))}
      </ul>
      {!esDueno && <p className="suave" style={{ marginBottom: 0 }}>Los cambia el dueño.</p>}
      {elegido && <DialogoReferencia de={elegido} alCerrar={() => setAbierto(null)} />}
    </section>
  );
}

function DialogoReferencia({ de, alCerrar }: { de: ReferenciaCultivo; alCerrar: () => void }) {
  const [textos, setTextos] = useState<Record<Dato, string>>(() => {
    const t = (k: Dato) => (de[k] === null ? "" : paraEscribir(de[k]));
    return { malo: t("malo"), normal: t("normal"), bueno: t("bueno"), cosecha: t("cosecha"), precio: t("precio"), flete: t("flete"), gasto_total: t("gasto_total") };
  });
  const [errores, setErrores] = useState<Partial<Record<Dato | "general", string>>>({});
  const guardar = useGuardarReferencia();
  const unaVez = useUnaVez();

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      const nuevos: typeof errores = {};
      const datos: DatosReferencia = { malo: null, normal: null, bueno: null, cosecha: null, precio: null, flete: null, gasto_total: null };
      for (const k of Object.keys(datos) as Dato[]) {
        if (!textos[k].trim()) continue;
        const n = leerNumero(textos[k], "Escribí un número, por ejemplo 1800 o 45,5.");
        if ("error" in n) nuevos[k] = n.error;
        else datos[k] = n.ok;
      }
      setErrores(nuevos);
      if (Object.keys(nuevos).length) return;
      try {
        await guardar.mutateAsync({ cultivoId: de.cultivo.id, datos });
        alCerrar();
      } catch (err) {
        const campo = err instanceof ErrorApi && err.campo && err.campo in datos ? (err.campo as Dato) : "general";
        setErrores({ [campo]: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  const numero = (k: Dato, etiqueta: string, unidad: string, ayuda?: string) => (
    <CampoNumero key={k} id={`referencia-${k}`} etiqueta={etiqueta} unidad={unidad} valor={textos[k]} poner={(t) => setTextos({ ...textos, [k]: t })} error={errores[k]} ayuda={ayuda} />
  );
  return (
    <Dialogo titulo={`Referencias de ${de.cultivo.nombre.toLowerCase()}`} alCerrar={alCerrar} bloqueado={guardar.isPending}>
      <form onSubmit={enviar} noValidate>
        {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
        {numero("precio", "Precio de venta", "US$/t")}
        {numero("flete", "Flete y comisión", "US$/t")}
        {RINDES.map(([k, etiqueta]) => numero(k, etiqueta, "kg/ha"))}
        {numero("cosecha", "Cosecha", "US$/ha")}
        {numero("gasto_total", "Gasto total", "US$/ha", "De toda la campaña, sin contar la cosecha ni el alquiler.")}
        <div className="botones">
          <button type="button" className="boton" onClick={alCerrar} disabled={guardar.isPending}>Cancelar</button>
          <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
    </Dialogo>
  );
}
