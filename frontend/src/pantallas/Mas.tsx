import { Link } from "react-router-dom";
import { useSesion, useYo } from "../sesion";
import { Encabezado } from "../ui/comunes";
import { Icono, type NombreIcono } from "../ui/iconos";

/**
 * Más (RF-43, decisión del 15/12/2026): el stock, la configuración del establecimiento y la cuenta. Lo de todos los
 * días (Inicio, Lotes, Historial) tiene su pestaña; acá queda lo que se consulta o se cambia de vez en cuando.
 */
const OPCIONES: { a: string; titulo: string; detalle: string; icono: NombreIcono }[] = [
  { a: "/productos", titulo: "Productos y stock", detalle: "Cuánto queda y precio de referencia", icono: "producto" },
  { a: "/compras", titulo: "Compras de insumos", detalle: "Lo que compraste y cargar una compra", icono: "producto" },
  { a: "/valores", titulo: "Valores de referencia", detalle: "Precios de los servicios y pago de temporales", icono: "precio" },
  { a: "/campos", titulo: "Campos y lotes", detalle: "Agregar o editar", icono: "campo" },
  { a: "/equipos", titulo: "Equipos", detalle: "Equipos propios de pulverización", icono: "equipo" },
];

export function Mas() {
  const yo = useYo();
  const { salir } = useSesion();
  return (
    <>
      <Encabezado titulo="Más" />
      <ul className="menu">
        {OPCIONES.map((o) => (
          <li key={o.a}>
            <Link className="menu__opcion" to={o.a}>
              <span className="menu__circulo menu__circulo--claro"><Icono nombre={o.icono} tamano={24} /></span>
              <span className="menu__textos">
                <span className="menu__titulo">{o.titulo}</span>
                <span className="menu__detalle">{o.detalle}</span>
              </span>
              <Icono nombre="seguir" tamano={22} />
            </Link>
          </li>
        ))}
      </ul>
      <h2 className="titulo-seccion">Mi cuenta</h2>
      <section className="hoja" aria-label="Mi cuenta">
        <div className="lista__principal">{yo.data?.usuario.nombre}</div>
        <div className="suave" style={{ marginBottom: "var(--espacio)" }}>
          {yo.data?.establecimiento.nombre}
        </div>
        <button type="button" className="boton" style={{ width: "100%" }} onClick={() => void salir()}>Salir</button>
      </section>
    </>
  );
}
