import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { Labor } from "../../api/tipos";
import { Aviso, Encabezado } from "../../ui/comunes";
import { formatearSinCeros, sumarTextos } from "../../util/numeros";
import { useVolver } from "../../ui/volver";
import { FormLabor } from "./FormLabor";

/**
 * Cargar una labor (RF-44): el formulario en una sola pantalla y, al guardar, "Listo" con la opción de cargar otra.
 * Con `?lote=` (el "Agregar laboreo" de un lote) arranca con ese lote elegido.
 */
export function CargarLabor() {
  const [hechas, setHechas] = useState<Labor[] | null>(null);
  const lote = useSearchParams()[0].get("lote") ?? undefined;
  // Cambia con "Cargar otra labor": el formulario arranca de cero.
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/historial", texto: "Historial" });

  return (
    <>
      <Encabezado titulo="Cargar labor" volver={volver} />
      {hechas ? (
        <section className="hoja" aria-label="Listo">
          <Aviso tipo="ok">{resumen(hechas)}</Aviso>
          {hechas.length > 1 && <p className="suave">Quedó una carga por lote: si algo está mal, se anula cada una.</p>}
          <button type="button" className="boton boton--principal" onClick={() => { setHechas(null); setVuelta(vuelta + 1); }}>Cargar otra labor</button>
        </section>
      ) : (
        <FormLabor key={`${vuelta}-${lote ?? ""}`} loteInicial={lote} alGuardar={setHechas} />
      )}
    </>
  );
}

function resumen(labores: Labor[]): string {
  const [primera] = labores;
  const que = primera.tipo.nombre.toLowerCase();
  if (labores.length === 1) return `Listo: ${que} en ${primera.lote.nombre}, ${formatearSinCeros(primera.ha)} ha.`;
  const total = formatearSinCeros(sumarTextos(labores.map((l) => l.ha)));
  return `Listo: ${que} en ${labores.length} lotes, ${total} ha: ${labores.map((l) => l.lote.nombre).join(", ")}.`;
}
