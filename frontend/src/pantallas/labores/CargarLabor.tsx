import { useState } from "react";
import type { Labor } from "../../api/tipos";
import { Aviso, Encabezado } from "../../ui/comunes";
import { formatearSinCeros } from "../../util/numeros";
import { useVolver } from "../../ui/volver";
import { FormLabor } from "./FormLabor";

/** Cargar una labor (RF-44): el formulario en una sola pantalla y, al guardar, "Listo" con la opción de cargar otra. */
export function CargarLabor() {
  const [hecha, setHecha] = useState<Labor | null>(null);
  // Cambia con "Cargar otra labor": el formulario arranca de cero.
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/historial", texto: "Historial" });

  return (
    <>
      <Encabezado titulo="Cargar labor" volver={volver} />
      {hecha ? (
        <section className="hoja" aria-label="Listo">
          <Aviso tipo="ok">Listo: {hecha.tipo.nombre.toLowerCase()} en {hecha.lote.nombre}, {formatearSinCeros(hecha.ha)} ha.</Aviso>
          <button type="button" className="boton boton--principal" onClick={() => { setHecha(null); setVuelta(vuelta + 1); }}>Cargar otra labor</button>
        </section>
      ) : (
        <FormLabor key={vuelta} alGuardar={setHecha} />
      )}
    </>
  );
}
