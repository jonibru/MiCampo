import { Link } from "react-router-dom";
import { falloSinDatos } from "../../api/consultas";
import { useCalculadoras } from "../../api/proyecciones";
import type { Calculadora, ListaCalculadoras } from "../../api/tipos";
import { puedeVerTodo, useYo } from "../../sesion";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import { Icono } from "../../ui/iconos";
import { conSigno, SIN_PERMISO_MARGEN } from "../../ui/margen";
import { PartesDeCuentas } from "./partes";
import { surcoDeCultivo } from "../../ui/surco";
import { useOrigen, useVolverAMas } from "../../ui/volver";
import { fechaCorta, hoy } from "../../util/fechas";
import { formatearImporte, formatearSinCeros } from "../../util/numeros";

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
        <Aviso tipo="error">
          {consulta.error.message}{" "}
          <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
        </Aviso>
      ) : <Lista {...consulta.data} />}
    </>
  );
}

function Lista({ lotes, sin_cultivo, cerrados = [] }: ListaCalculadoras) {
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
              {cs[0].precio !== null && <p className="suave" style={{ margin: 0 }}>{formatearImporte(cs[0].precio, "USD")} por tonelada{cs[0].datos.precio_desde && `, cargado el ${fechaCorta(cs[0].datos.precio_desde, hoy())}`}</p>}
              <ul className="filas" aria-label={`Lotes de ${nombre}`}>{cs.map((c) => <Fila key={c.lote.id} calculadora={c} />)}</ul>
            </section>
          ))}
        </div>
      )}
      {lotes.length > 0 && sin_cultivo.length > 0 && (
        <p className="suave">Todavía sin cultivo: {sin_cultivo.map((l) => l.nombre).join(", ")}. Se les pone al cargar la siembra.</p>
      )}
      {cerrados.length > 0 && (
        <section className="hoja" aria-label="Cerrados">
          <h2 className="hoja__titulo">Cerrados</h2>
          <p className="suave" style={{ margin: 0 }}>Con los valores del día del cierre.</p>
          <ul className="filas" aria-label="Cuentas de lotes cerrados">{cerrados.map((c) => <Fila key={c.ciclo.id} calculadora={c} />)}</ul>
        </section>
      )}
    </>
  );
}

function Fila({ calculadora: c }: { calculadora: Calculadora }) {
  const origen = useOrigen();
  const aMano = !c.datos.resultado;
  const porHa = (c.datos.resultado ?? c.resultado)?.escenarios[1].por_ha ?? null;
  const pierde = !!porHa?.startsWith("-");
  const detalle = c.cerrado ? `${c.ciclo.nombre} · cerrado el ${fechaCorta(c.cerrado, hoy())}` : `${c.lote.campo} · ${formatearSinCeros(c.ha)}\u00a0ha`;
  const leido = porHa === null ? "Faltan datos" : `${pierde ? "Perdés" : "Deja"} ${formatearImporte(porHa.replace("-", ""), "USD")} por ha con rinde normal${aMano ? ", hecho a mano" : ""}`;
  return (
    <li>
      <Link className="fila" to={c.cerrado ? `/cuanto-me-deja/cerrado/${encodeURIComponent(c.ciclo.id)}` : `/cuanto-me-deja/${encodeURIComponent(c.lote.id)}`} state={origen()}
        aria-label={`${c.lote.nombre}, ${c.cerrado ? detalle : `${c.lote.campo}, ${formatearSinCeros(c.ha)} ha`}. ${leido}`}>
        <span className={`punto surco--${surcoDeCultivo(c.cultivo.nombre)}`} aria-hidden="true" />
        <span className="fila__textos">
          <b>{c.lote.nombre}</b>
          <small>{detalle}</small>
        </span>
        {porHa === null ? <span className="gasto__importe gasto__importe--falta">Faltan datos</span> : (
          <span className="fila__dato numero">
            <span className={pierde ? "negativo" : undefined}>{conSigno(porHa, "US$ ")}</span>
            <small>{aMano ? "por ha, a mano" : "por ha"}</small>
          </span>
        )}
        <span className="flecha"><Icono nombre="seguir" tamano={22} /></span>
      </Link>
    </li>
  );
}
