import { falloSinDatos } from "../../api/consultas";
import { useCalculadoras } from "../../api/proyecciones";
import type { Calculadora, ListaCalculadoras } from "../../api/tipos";
import { puedeVerTodo, useYo } from "../../sesion";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import { AvisoReintentar } from "../../ui/Dato";
import { Fila } from "../../ui/Fila";
import { SIN_PERMISO_MARGEN } from "../../ui/margen";
import { faltantesDe, ListaDeFaltantes } from "./DatosLote";
import { PartesDeCuentas } from "./partes";
import { surcoDeCultivo } from "../../ui/surco";
import { useVolverAMas } from "../../ui/volver";
import { fechaCorta, hoy } from "../../util/fechas";
import { formatearImporte, formatearSinCeros, porHa } from "../../util/numeros";
import { sinTildes } from "../../util/texto";

// Lotes sembrados, la otra parte de Cuentas de rendimiento (mejoras de diciembre, punto 2): los lotes sembrados, juntos por grano, con lo que deja cada uno por ha con
// rinde normal. Sale de los datos del lote o, si les falta algo, de la cuenta
// hecha a mano (26/12/2026). Al cerrar un lote su cuenta queda abajo, en "Cerrados". Es un margen: solo para quien ve todo (RB-18).

export function Calculadoras() {
  const yo = useYo();
  const volver = useVolverAMas();
  const veTodo = !!yo.data && puedeVerTodo(yo.data);
  const consulta = useCalculadoras(veTodo);
  return (
    <>
      <Encabezado titulo="Lotes sembrados" detalle="Lo que deja cada lote por ha, con rinde normal" volver={volver} />
      {veTodo && <PartesDeCuentas en="sembrados" />}
      {!veTodo ? (
        <Aviso tipo="atencion">{SIN_PERMISO_MARGEN}</Aviso>
      ) : consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <AvisoReintentar consulta={consulta} />
      ) : <Lista {...consulta.data} esDueno={yo.data!.rol === "dueno"} />}
    </>
  );
}

function Lista({ lotes, sin_cultivo, cerrados = [], esDueno }: ListaCalculadoras & { esDueno: boolean }) {
  // Vienen ordenados por grano y campaña: cada nombre de ciclo es un grupo.
  const grupos = new Map<string, Calculadora[]>();
  for (const c of lotes) grupos.set(c.ciclo.nombre, [...(grupos.get(c.ciclo.nombre) ?? []), c]);
  // El campo hace falta solo si hay otro lote con el mismo nombre.
  const repetido = (nombre: string) => [...sin_cultivo.map((l) => l.nombre), ...lotes.map((c) => c.lote.nombre)].filter((n) => sinTildes(n) === sinTildes(nombre)).length > 1;
  return (
    <>
      <LoQueLesFalta lotes={lotes} esDueno={esDueno} />
      {lotes.length === 0 ? (
        <section className="hoja">
          <p className="vacio" style={{ paddingBottom: 0 }}>Todavía no hay lotes con cultivo.</p>
          <p className="suave" style={{ textAlign: "center", marginBottom: 0 }}>El cultivo se le pone a un lote al cargar la siembra.</p>
        </section>
      ) : (
        <div className="tablero">
          {[...grupos].map(([nombre, cs]) => (
            <section key={nombre} className="hoja" aria-label={nombre}>
              <h2 className="hoja__titulo">{nombre}</h2>
              {cs[0].precio !== null && <p className="suave" style={{ margin: 0 }}>{formatearImporte(cs[0].precio, "USD")} por tonelada{cs[0].datos.precio_desde && `, cargado el ${fechaCorta(cs[0].datos.precio_desde, hoy())}`}</p>}
              <ul className="filas" aria-label={`Lotes de ${nombre}`}>{cs.map((c) => <FilaLote key={c.lote.id} calculadora={c} />)}</ul>
            </section>
          ))}
        </div>
      )}
      {lotes.length > 0 && sin_cultivo.length > 0 && (
        <p className="suave">Todavía sin cultivo: {sin_cultivo.map((l) => (repetido(l.nombre) ? `${l.nombre} (${l.campo})` : l.nombre)).join(", ")}. Se les pone al cargar la siembra.</p>
      )}
      {cerrados.length > 0 && (
        <section className="hoja" aria-label="Cerrados">
          <h2 className="hoja__titulo">Cerrados</h2>
          <p className="suave" style={{ margin: 0 }}>Con los valores del día del cierre.</p>
          <ul className="filas" aria-label="Cuentas de lotes cerrados">{cerrados.map((c) => <FilaLote key={c.ciclo.id} calculadora={c} />)}</ul>
        </section>
      )}
    </>
  );
}

/** Qué les falta a los lotes sin cuenta, una sola vez y con el botón para cargarlo (29/12/2026): antes cada uno decía "Faltan datos" sin decir cuál. */
function LoQueLesFalta({ lotes, esDueno }: { lotes: Calculadora[]; esDueno: boolean }) {
  const sinCuenta = lotes.filter((c) => dejaPorHa(c) === null);
  const todos = sinCuenta.flatMap(faltantesDe);
  const cuantos = (clave: string) => todos.filter((f) => f.clave === clave).length;
  const faltan = [...new Map(todos.map((f) => [f.clave, f])).values()].sort((a, b) => cuantos(b.clave) - cuantos(a.clave));
  if (faltan.length === 0) return null;
  // Lo que destraba más lotes va primero; con muchos campos sin definir, la pantalla no arranca con una lista larga de botones.
  const primeros = faltan.slice(0, 3), resto = faltan.length - primeros.length;
  return (
    <section className="hoja" aria-label="Lo que falta">
      <h2 className="hoja__titulo">{sinCuenta.length === 1 ? "A 1 lote le faltan datos" : `A ${sinCuenta.length} lotes les faltan datos`}</h2>
      <ListaDeFaltantes faltan={primeros} esDueno={esDueno} />
      {resto > 0 && <p className="suave" style={{ marginBottom: 0 }}>{resto === 1 ? "Queda 1 dato más" : `Quedan ${resto} datos más`}: aparece al completar estos.</p>}
    </section>
  );
}

/** Lo que deja por ha con rinde normal, con los datos del lote o, si no alcanzan, con la cuenta hecha a mano. */
const dejaPorHa = (c: Calculadora) => (c.datos.resultado ?? c.resultado)?.escenarios[1].por_ha ?? null;

function FilaLote({ calculadora: c }: { calculadora: Calculadora }) {
  const aMano = !c.datos.resultado;
  const deja = dejaPorHa(c);
  const pierde = !!deja?.startsWith("-");
  const importe = deja && porHa(deja.replace("-", ""));
  const detalle = c.cerrado ? `${c.ciclo.nombre} · cerrado el ${fechaCorta(c.cerrado, hoy())}` : `${c.lote.campo} · ${formatearSinCeros(c.ha)}\u00a0ha`;
  const leido = importe === null ? "Faltan datos" : `${pierde ? "Perdés" : "Deja"} ${importe} con rinde normal${aMano ? ", hecho a mano" : ""}`;
  return (
    <Fila a={c.cerrado ? `/cuanto-me-deja/cerrado/${encodeURIComponent(c.ciclo.id)}` : `/cuanto-me-deja/${encodeURIComponent(c.lote.id)}`}
      etiqueta={`${c.lote.nombre}, ${c.cerrado ? detalle : `${c.lote.campo}, ${formatearSinCeros(c.ha)} ha`}. ${leido}`}
      surco={surcoDeCultivo(c.cultivo.nombre)} titulo={c.lote.nombre} detalle={detalle}
      dato={importe === null ? <span className="falta">Faltan datos</span> : (
        <><span className={pierde ? "negativo" : undefined}>{pierde && "−"}{importe}</span>{aMano && <small>hecho a mano</small>}</>
      )} />
  );
}
