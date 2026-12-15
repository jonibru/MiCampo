import { Link } from "react-router-dom";
import { useYo } from "../sesion";
import { Encabezado } from "../ui/comunes";
import { Icono } from "../ui/iconos";
import { useOrigen } from "../ui/volver";

/**
 * PROVISORIO hasta la tarea 5 del rediseño: Inicio (RF-43) todavía no tiene su API. Mientras tanto lleva a las listas
 * que ya existen, para no perder ninguna función.
 */
function Accesos() {
  const origen = useOrigen();
  return (
    <ul className="menu">
      <li>
        <Link className="menu__opcion" to="/labores" state={origen()}>
          <span className="menu__circulo menu__circulo--claro"><Icono nombre="labor" tamano={24} /></span>
          <span className="menu__textos">
            <span className="menu__titulo">Labores</span>
            <span className="menu__detalle">Las de los últimos 30 días</span>
          </span>
          <Icono nombre="seguir" tamano={22} />
        </Link>
      </li>
      <li>
        <Link className="menu__opcion" to="/lluvias" state={origen()}>
          <span className="menu__circulo menu__circulo--claro"><Icono nombre="lluvia" tamano={24} /></span>
          <span className="menu__textos">
            <span className="menu__titulo">Lluvias</span>
            <span className="menu__detalle">Calendario del mes</span>
          </span>
          <Icono nombre="seguir" tamano={22} />
        </Link>
      </li>
    </ul>
  );
}

export function Inicio() {
  const yo = useYo();
  return (
    <>
      <Encabezado titulo={`${yo.data?.establecimiento.nombre ?? ""} hoy`} />
      <Accesos />
    </>
  );
}
