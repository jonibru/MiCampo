import { Encabezado } from "../ui/comunes";
import { useVolver, type Origen } from "../ui/volver";

/**
 * Pantallas que ya tienen su lugar en la navegación (decisión del 15/12/2026) pero todavía no su contenido. Cada una
 * se reemplaza en su propia tarea (docs/tareas-piloto.md, sección Panel).
 */
function Provisoria({ titulo, detalle, volver }: { titulo: string; detalle: string; volver?: Origen }) {
  return (
    <>
      <Encabezado titulo={titulo} volver={volver} />
      <section className="hoja">
        <p style={{ margin: 0 }}>Esta pantalla está en preparación. {detalle}</p>
      </section>
    </>
  );
}

export function Lotes() {
  return <Provisoria titulo="Lotes" detalle="Va a mostrar los lotes de cada campo y lo que se hizo en cada uno." />;
}

export function Equipos() {
  const volver = useVolver({ a: "/mas", texto: "Más" });
  return <Provisoria titulo="Equipos" detalle="Va a mostrar los equipos propios de pulverización." volver={volver} />;
}

export function CargarGasoil() {
  const volver = useVolver({ a: "/inicio", texto: "Inicio" });
  return <Provisoria titulo="Cargar gasoil" detalle="Mientras tanto, se puede cargar por el bot." volver={volver} />;
}

export function CargarDesmonte() {
  const volver = useVolver({ a: "/inicio", texto: "Inicio" });
  return <Provisoria titulo="Cargar desmonte" detalle="Mientras tanto, se puede cargar por el bot." volver={volver} />;
}
