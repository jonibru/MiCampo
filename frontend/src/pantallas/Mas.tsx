import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useCombustible } from "../api/combustible";
import { useOrdenes } from "../api/ordenes";
import { useSilobolsas } from "../api/silobolsas";
import type { Yo } from "../api/tipos";
import { puedeVerCostos, puedeVerTodo, useMostrarIva, useSesion, useYo } from "../sesion";
import { Aviso, Encabezado } from "../ui/comunes";
import { Icono, type NombreIcono } from "../ui/iconos";
import { primeraMayuscula } from "../ui/ordenes";
import { useCompu } from "../ui/pantalla";
import { useOrigen } from "../ui/volver";
import { litros } from "./gasoil/comunes";

/**
 * Más (RF-43, pedido del 26/12/2026): lo que no tiene su lugar en la barra, ordenado por para qué es, con los números
 * primero. Compras y gasoil son una sola entrada, y adentro se pasa de una a la otra. Lo que se tiene
 * lleva cuánto hay a la derecha, para no tener que entrar.
 */
export interface Opcion { a: string; titulo: string; detalle: string; icono: NombreIcono; para?: (yo: Yo) => boolean; dato?: string }

/** Con su permiso: también las usa el buscador. */
export const ANALISIS: Opcion[] = [
  { a: "/cuanto-me-deja", titulo: "Cuentas de rendimiento", detalle: "Cuánto deja un cultivo, en un lote o sin elegirlo", icono: "calculadora", para: puedeVerTodo },
  { a: "/aplicacion", titulo: "Calcular aplicación", detalle: "Cuánto lleva de cada producto", icono: "pulverizacion" },
  { a: "/analisis", titulo: "Comparar lotes", detalle: "Los del mismo cultivo, uno al lado del otro", icono: "analisis" },
  { a: "/gastos", titulo: "Gastos", detalle: "Lo gastado por año, grano y período", icono: "dolar", para: puedeVerCostos },
  { a: "/lluvias", titulo: "Lluvias", detalle: "Por mes, desde la siembra y por zona", icono: "lluvia" },
];
export const CONFIGURACION: Opcion[] = [
  { a: "/campos", titulo: "Campos y lotes", detalle: "Agregar o editar", icono: "campo" },
  { a: "/valores", titulo: "Valores de referencia", detalle: "Precios por ha, tanque y caldo", icono: "precio" },
  { a: "/puntos-lluvia", titulo: "Zonas de lluvia", detalle: "Los lugares donde medís", icono: "lluvia" },
];

export const EXISTENCIAS: Opcion[] = [
  { a: "/ordenes", titulo: "Órdenes", detalle: "Las del plaguero", icono: "pulverizacion" },
  { a: "/productos", titulo: "Stock de insumos", detalle: "Cuánto queda y para cuántas ha da", icono: "producto" },
  { a: "/granos", titulo: "Granos", detalle: "Cuánto hay en silobolsas y acopios, y lo vendido", icono: "silobolsa" },
  { a: "/compras", titulo: "Compras y gasoil", detalle: "Lo que compraste y el gasoil a favor", icono: "compra" },
];
/** En la compu ya están en la barra de arriba: Más no las repite (29/12/2026). */
const EN_LA_BARRA = ["/cuanto-me-deja", "/lluvias"];

const cuantas = (n: number | undefined, una: string, varias: string) => (n ? `${n} ${n === 1 ? una : varias}` : undefined);

export function Mas() {
  const yo = useYo();
  const { salir } = useSesion();
  const pendientes = useOrdenes().data?.ordenes.filter((o) => o.estado === "pendiente").length;
  const bolsas = useSilobolsas().data?.silobolsas.length;
  // Un backend anterior al 23/12 no manda el saldo: el menú se ve igual, sin ese dato.
  const aFavor = useCombustible().data?.saldo?.a_favor;
  const compu = useCompu();
  const deAhora: Record<string, Partial<Opcion>> = {
    "/ordenes": { dato: cuantas(pendientes, "pendiente", "pendientes") },
    "/granos": { dato: cuantas(bolsas, "bolsa", "bolsas") },
    "/compras": aFavor && Number(aFavor) > 0 ? { detalle: `${primeraMayuscula(litros(aFavor))} de gasoil a favor` } : {},
  };
  return (
    <>
      <Encabezado titulo="Más" detalle="Los números, lo que hay y la configuración" />
      <div className="tablero">
        {/* Los costos y los márgenes, solo para quien los tiene habilitados (RB-18). */}
        <Grupo titulo="Análisis" opciones={ANALISIS.filter((o) => !(compu && EN_LA_BARRA.includes(o.a))).filter((o) => !o.para || (!!yo.data && o.para(yo.data)))} />
        <Grupo titulo="Trabajo y existencias" opciones={EXISTENCIAS.map((o) => ({ ...o, ...deAhora[o.a] }))} />
        <Grupo titulo="Configuración" opciones={CONFIGURACION}>
          {/* Un backend anterior no manda muestra_iva: sin él no hay nada que prender. */}
          {yo.data?.rol === "dueno" && yo.data.muestra_iva !== undefined && <InterruptorIva prendido={yo.data.muestra_iva} />}
        </Grupo>
        <section className="hoja" aria-label="Mi cuenta">
          <h2 className="hoja__titulo">Mi cuenta</h2>
          <div className="lista__principal">{yo.data?.usuario.nombre}</div>
          <div className="suave" style={{ marginBottom: "var(--espacio)" }}>{yo.data?.establecimiento.nombre}</div>
          <button type="button" className="boton boton--ancho" onClick={() => void salir()}>Salir</button>
        </section>
      </div>
    </>
  );
}

/** Un interruptor cambia en el momento, sin otra pantalla. Mientras se guarda se ve lo elegido; si falla, vuelve y lo dice. */
function InterruptorIva({ prendido }: { prendido: boolean }) {
  const mostrar = useMostrarIva();
  const visto = mostrar.isPending ? mostrar.variables : prendido;
  return (
    <li>
      <button type="button" role="switch" aria-checked={visto} className="menu__opcion" disabled={mostrar.isPending} onClick={() => mostrar.mutate(!prendido)}>
        <span className="menu__circulo"><Icono nombre="dolar" tamano={22} /></span>
        <span className="menu__textos">
          <span className="menu__titulo">Mostrar IVA</span>
          <span className="menu__detalle">El de insumos y gasoil, en el panel y en WhatsApp</span>
        </span>
        <span className="interruptor" aria-hidden="true" />
      </button>
      {mostrar.isError && <Aviso tipo="error">{mostrar.error.message}</Aviso>}
    </li>
  );
}

function Grupo({ titulo, opciones, children }: { titulo: string; opciones: Opcion[]; children?: ReactNode }) {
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
        {children}
      </ul>
    </section>
  );
}
