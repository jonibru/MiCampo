import { Link } from "react-router-dom";
import { useSilobolsas } from "../api/silobolsas";
import type { Silobolsa } from "../api/tipos";
import { Dato } from "../ui/Dato";
import { Icono } from "../ui/iconos";
import { toneladas } from "../ui/silobolsas";
import { useOrigen } from "../ui/volver";
import { sumarTextos } from "../util/numeros";

// Las silobolsas que están en el lote (RN-33, RF-44; pedido del 30/12/2026): cuántas, de qué grano y lo que le queda a cada una.
// Es la misma lista de /silobolsas, así los números no pueden diferir. Las que se llenaron con grano de este lote pero
// están en otro lado no van acá. Sin importes: la ven el dueño y el encargado (RB-18).

export function SilobolsasDelLote({ id }: { id: string }) {
  const consulta = useSilobolsas();
  const origen = useOrigen();
  const aca = (consulta.data?.silobolsas ?? []).filter((s) => s.lote?.id === id);
  // Sin ninguna no hay nada para mostrar; si falló, se dice, para no dar a entender que no hay.
  if (consulta.isPending || (consulta.data && aca.length === 0)) return null;
  return (
    <section className="hoja" aria-label="Silobolsas en el lote">
      <h2 className="hoja__titulo">Silobolsas</h2>
      <Dato consulta={consulta} alto={1}>
        <p className="suave" style={{ marginTop: 0 }}>{resumen(aca)}</p>
        <ul className="filas">
          {aca.map((s) => (
            <li key={s.id}>
              <Link className="fila" to={`/silobolsas/${encodeURIComponent(s.id)}`} state={origen()}>
                <span className="fila__textos"><b>{s.nombre}</b><small>{s.cultivo.nombre}</small>
                  {/* Puede quedar en negativo: se avisa (RN-32). */}
                  {Number(s.toneladas) < 0 && <small className="campo__error">Salió más de lo cargado. Revisalo.</small>}
                </span>
                <span className="fila__dato numero">{toneladas(s.toneladas)}</span>
                <span className="flecha"><Icono nombre="seguir" /></span>
              </Link>
            </li>
          ))}
        </ul>
      </Dato>
    </section>
  );
}

/** "Hay 1 en este lote." o "Hay 3 en este lote: 209,5 t de girasol y 150 t de sorgo." */
function resumen(bolsas: Silobolsa[]) {
  if (bolsas.length === 1) return "Hay 1 en este lote.";
  const granos = new Map<string, { nombre: string; toneladas: string[] }>();
  for (const s of bolsas) {
    const g = granos.get(s.cultivo.id) ?? { nombre: s.cultivo.nombre, toneladas: [] };
    g.toneladas.push(s.toneladas);
    granos.set(s.cultivo.id, g);
  }
  const partes = [...granos.values()].map((g) => `${toneladas(sumarTextos(g.toneladas))} de ${g.nombre.toLowerCase()}`);
  return `Hay ${bolsas.length} en este lote: ${partes.join(", ").replace(/, ([^,]*)$/, " y $1")}.`;
}
