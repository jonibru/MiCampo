import { Link } from "react-router-dom";
import { falloSinDatos } from "../../api/consultas";
import { useCalculadoras } from "../../api/proyecciones";
import type { Calculadora, ListaCalculadoras } from "../../api/tipos";
import { puedeVerTodo, useYo } from "../../sesion";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import { Icono } from "../../ui/iconos";
import { conSigno, SIN_PERMISO_MARGEN } from "../../ui/margen";
import { surcoDelCultivo } from "../../ui/surco";
import { useOrigen, useVolver } from "../../ui/volver";
import { formatearImporte, formatearSinCeros } from "../../util/numeros";

// ¿Cuánto me deja? (mejoras de diciembre, punto 2): los lotes sembrados, juntos por grano, con lo que deja cada uno por ha con
// rinde normal. Se entra a uno para poner los números. Es un margen: solo para quien ve todo (RB-18).

export function Calculadoras() {
  const yo = useYo();
  const volver = useVolver({ a: "/mas", texto: "Más" });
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
            <section key={nombre} className="campo-lotes" aria-label={nombre}>
              <header className="campo-lotes__cabeza">
                <h2 className="campo-lotes__nombre">{nombre}</h2>
                {cs[0].precio !== null && <span className="campo-lotes__resumen">{formatearImporte(cs[0].precio, "USD")} por tonelada</span>}
              </header>
              <ul className="lista" aria-label={`Lotes de ${nombre}`}>{cs.map((c) => <Fila key={c.lote.id} calculadora={c} />)}</ul>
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
      <Link className="lote-fila" to={`/cuanto-me-deja/${encodeURIComponent(c.lote.id)}`} state={origen()}
        aria-label={`${c.lote.nombre}, ${c.lote.campo}, ${formatearSinCeros(c.ha)} ha. ${leido}`}>
        <span className={`surco surco--${surcoDelCultivo(c.cultivo.nombre)}`} aria-hidden="true" />
        <span className="lote-fila__textos">
          <strong>{c.lote.nombre}</strong>
          <span className="lista__secundario">{c.lote.campo} · {formatearSinCeros(c.ha)}{"\u00a0"}ha</span>
        </span>
        {porHa === null ? <span className="gasto__importe gasto__importe--falta">Sin calcular</span> : (
          <span className="gasto__importe">
            <strong className={pierde ? "negativo" : undefined}>{conSigno(porHa, "US$ ")}</strong>
            <span className="lista__secundario">por ha</span>
          </span>
        )}
        <span className="flecha"><Icono nombre="seguir" tamano={22} /></span>
      </Link>
    </li>
  );
}
