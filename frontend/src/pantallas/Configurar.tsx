import { Link } from "react-router-dom";
import { useSesion, useYo } from "../sesion";
import { Encabezado } from "../ui/comunes";
import { Icono, type NombreIcono } from "../ui/iconos";

/**
 * Configurar (RF-43): agrupa las pantallas de configuración que ya existen y la cuenta.
 * Equipos, establecimiento y personas se suman cuando exista su pantalla.
 */
const OPCIONES: { a: string; titulo: string; detalle: string; icono: NombreIcono }[] = [
  { a: "/campos", titulo: "Campos y lotes", detalle: "Agregar o editar", icono: "campo" },
  { a: "/productos", titulo: "Productos", detalle: "Stock y precio de referencia", icono: "producto" },
  { a: "/valores", titulo: "Valores de referencia", detalle: "Precios de los servicios y pago de temporales", icono: "precio" },
];

export function Configurar() {
  const yo = useYo();
  const { salir } = useSesion();
  return (
    <>
      <Encabezado titulo="Configurar" />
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
          {yo.data?.rol === "dueno" ? "Dueño" : "Encargado"} de {yo.data?.establecimiento.nombre}
        </div>
        <button type="button" className="boton" style={{ width: "100%" }} onClick={() => void salir()}>Salir</button>
      </section>
    </>
  );
}
