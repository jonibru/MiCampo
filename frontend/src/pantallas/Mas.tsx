import { Link } from "react-router-dom";
import { useCombustible } from "../api/combustible";
import { useOrdenes } from "../api/ordenes";
import { useSilobolsas } from "../api/silobolsas";
import type { Yo } from "../api/tipos";
import { puedeVerCostos, puedeVerTodo, useSesion, useYo } from "../sesion";
import { Encabezado } from "../ui/comunes";
import { Icono, type NombreIcono } from "../ui/iconos";
import { useOrigen } from "../ui/volver";
import { litros } from "./gasoil/comunes";

/**
 * Más (RF-43, rediseño del 24/12/2026): lo que no tiene su lugar en la barra, ordenado por para qué es. Lo que se tiene
 * lleva cuánto hay a la derecha, para no tener que entrar.
 */
interface Opcion { a: string; titulo: string; detalle: string; icono: NombreIcono; para?: (yo: Yo) => boolean; dato?: string }

const ANALISIS: Opcion[] = [
  { a: "/analisis", titulo: "Comparar lotes", detalle: "Los del mismo cultivo, uno al lado del otro", icono: "analisis" },
  { a: "/cobertura", titulo: "¿Para cuántas ha alcanza?", detalle: "Semillas y productos que tenés", icono: "cobertura" },
  { a: "/gastos", titulo: "Gastos", detalle: "Lo gastado por año, grano y período", icono: "dolar", para: puedeVerCostos },
  { a: "/cuanto-me-deja", titulo: "¿Cuánto me deja?", detalle: "El margen de cada lote, según el rinde", icono: "calculadora", para: puedeVerTodo },
  { a: "/lluvias", titulo: "Lluvias", detalle: "Por mes, desde la siembra y por zona", icono: "lluvia" },
];
const CONFIGURACION: Opcion[] = [
  { a: "/campos", titulo: "Campos y lotes", detalle: "Agregar o editar", icono: "campo" },
  { a: "/valores", titulo: "Valores de referencia", detalle: "Precios por ha, tanque y caldo", icono: "precio" },
  { a: "/puntos-lluvia", titulo: "Zonas de lluvia", detalle: "Los lugares donde medís", icono: "lluvia" },
];

const cuantas = (n: number | undefined, una: string, varias: string) => (n ? `${n} ${n === 1 ? una : varias}` : undefined);

export function Mas() {
  const yo = useYo();
  const { salir } = useSesion();
  const pendientes = useOrdenes().data?.ordenes.filter((o) => o.estado === "pendiente").length;
  const bolsas = useSilobolsas().data?.silobolsas.length;
  // Un backend anterior al 23/12 no manda el saldo: el menú se ve igual, sin ese dato.
  const aFavor = useCombustible().data?.saldo?.a_favor;
  const existencias: Opcion[] = [
    { a: "/ordenes", titulo: "Órdenes", detalle: "Las del plaguero: pendientes y hechas", icono: "pulverizacion", dato: cuantas(pendientes, "pendiente", "pendientes") },
    { a: "/productos", titulo: "Productos y stock", detalle: "Cuánto queda y precio de referencia", icono: "producto" },
    { a: "/silobolsas", titulo: "Silobolsas", detalle: "Qué grano hay en cada una y dónde está", icono: "silobolsa", dato: cuantas(bolsas, "bolsa", "bolsas") },
    { a: "/gasoil", titulo: "Gasoil", detalle: "Cuánto tenés a favor y el historial", icono: "gasoil", dato: aFavor && Number(aFavor) > 0 ? litros(aFavor) : undefined },
    { a: "/compras", titulo: "Compras", detalle: "Insumos y gasoil que compraste", icono: "compra" },
  ];
  return (
    <>
      <Encabezado titulo="Más" detalle="Lo que hay, los números y la configuración" />
      <div className="tablero">
        <div>
          <Grupo titulo="Trabajo y existencias" opciones={existencias} />
        </div>
        <div>
          {/* Los costos y los márgenes, solo para quien los tiene habilitados (RB-18). */}
          <Grupo titulo="Análisis" opciones={ANALISIS.filter((o) => !o.para || (!!yo.data && o.para(yo.data)))} />
          <Grupo titulo="Configuración" opciones={CONFIGURACION} />
          <section className="hoja" aria-label="Mi cuenta">
            <h2 className="hoja__titulo">Mi cuenta</h2>
            <div className="lista__principal">{yo.data?.usuario.nombre}</div>
            <div className="suave" style={{ marginBottom: "var(--espacio)" }}>{yo.data?.establecimiento.nombre}</div>
            <button type="button" className="boton boton--ancho" onClick={() => void salir()}>Salir</button>
          </section>
        </div>
      </div>
    </>
  );
}

function Grupo({ titulo, opciones }: { titulo: string; opciones: Opcion[] }) {
  const origen = useOrigen();
  return (
    <section className="hoja" aria-label={titulo}>
      <h2 className="hoja__titulo">{titulo}</h2>
      <ul className="menu">
        {opciones.map((o) => (
          <li key={o.a}>
            <Link className="menu__opcion" to={o.a} state={origen()}>
              <span className="menu__circulo"><Icono nombre={o.icono} tamano={22} /></span>
              <span className="menu__textos">
                <span className="menu__titulo">{o.titulo}</span>
                <span className="menu__detalle">{o.detalle}</span>
              </span>
              {o.dato && <span className="menu__dato numero">{o.dato}</span>}
              <span className="flecha"><Icono nombre="seguir" /></span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
