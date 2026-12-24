import { Link } from "react-router-dom";
import { falloSinDatos } from "../../api/consultas";
import { useCalculadoras } from "../../api/proyecciones";
import type { Calculadora, ListaCalculadoras } from "../../api/tipos";
import { puedeVerTodo, useYo } from "../../sesion";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import { Icono } from "../../ui/iconos";
import { conSigno, SIN_PERMISO_MARGEN } from "../../ui/margen";
import { surcoDeCultivo } from "../../ui/surco";
import { useCompu } from "../../ui/pantalla";
import { useOrigen, useVolver } from "../../ui/volver";
import { formatearImporte, formatearSinCeros } from "../../util/numeros";

// ¿Cuánto me deja? (mejoras de diciembre, punto 2): los lotes sembrados, juntos por grano, con lo que deja cada uno por ha con
// rinde normal. Se entra a uno para poner los números. Es un margen: solo para quien ve todo (RB-18).

export function Calculadoras() {
  const yo = useYo();
  // En la compu está adentro de Análisis, en la barra de arriba; en el celular, en Más.
  const volver = useVolver(useCompu() ? { a: "/analisis", texto: "Análisis" } : { a: "/mas", texto: "Más" });
  const veTodo = !!yo.data && puedeVerTodo(yo.data);
  const consulta = useCalculadoras(veTodo);
  return (
    <>
      <Encabezado titulo="¿Cuánto me deja?" detalle="Lo que deja cada lote por ha, con rinde normal" volver={volver} />
      {!veTodo ? (
        <Aviso tipo="atencion">{SIN_PERMISO_MARGEN}</Aviso>
      ) : consulta.isPending ? (
        <Cargando />
      ) : falloSinDatos(consulta) ? (
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : <Lista {...consulta.data} />}
    </>
  );
}

function Lista({ lotes, sin_cultivo }: ListaCalculadoras) {
  // Vienen ordenados por grano y campaña: cada nombre de ciclo es un grupo.
  const grupos = new Map<string, Calculadora[]>();
  for (const c of lotes) grupos.set(c.ciclo.nombre, [...(grupos.get(c.ciclo.nombre) ?? []), c]);
  return (
    <>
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
              {cs[0].precio !== null && <p className="suave" style={{ margin: 0 }}>{formatearImporte(cs[0].precio, "USD")} por tonelada</p>}
              <ul className="filas" aria-label={`Lotes de ${nombre}`}>{cs.map((c) => <Fila key={c.lote.id} calculadora={c} />)}</ul>
            </section>
          ))}
        </div>
      )}
      {lotes.length > 0 && sin_cultivo.length > 0 && (
        <p className="suave">Todavía sin cultivo: {sin_cultivo.map((l) => l.nombre).join(", ")}. Se les pone al cargar la siembra.</p>
      )}
    </>
  );
}

function Fila({ calculadora: c }: { calculadora: Calculadora }) {
  const origen = useOrigen();
  const porHa = c.resultado?.escenarios[1].por_ha ?? null;
  const pierde = !!porHa?.startsWith("-");
  const leido = porHa === null ? "Sin calcular" : `${pierde ? "Perdés" : "Deja"} ${formatearImporte(porHa.replace("-", ""), "USD")} por ha con rinde normal`;
  return (
    <li>
      <Link className="fila" to={`/cuanto-me-deja/${encodeURIComponent(c.lote.id)}`} state={origen()}
        aria-label={`${c.lote.nombre}, ${c.lote.campo}, ${formatearSinCeros(c.ha)} ha. ${leido}`}>
        <span className={`punto surco--${surcoDeCultivo(c.cultivo.nombre)}`} aria-hidden="true" />
        <span className="fila__textos">
          <b>{c.lote.nombre}</b>
          <small>{c.lote.campo} · {formatearSinCeros(c.ha)}{"\u00a0"}ha</small>
        </span>
        {porHa === null ? <span className="gasto__importe gasto__importe--falta">Sin calcular</span> : (
          <span className="fila__dato numero">
            <span className={pierde ? "negativo" : undefined}>{conSigno(porHa, "US$ ")}</span>
            <small>por ha</small>
          </span>
        )}
        <span className="flecha"><Icono nombre="seguir" tamano={22} /></span>
      </Link>
    </li>
  );
}
