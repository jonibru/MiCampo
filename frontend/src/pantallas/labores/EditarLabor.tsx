import { useRef } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useCampos, useConfiguracion } from "../../api/campos";
import { useLabor } from "../../api/historial";
import { useProductos } from "../../api/productos";
import type { Labor, ResultadoProducto } from "../../api/tipos";
import { useSalirAlGuardar } from "../../ui/cargaEnCurso";
import { Aviso, Cargando, Encabezado } from "../../ui/comunes";
import type { Origen } from "../../ui/volver";
import { FormLabor } from "./FormLabor";

/** Editar una labor ya cargada (pedido del 28/12/2026): el formulario de cargar con todo puesto. Al guardar, su detalle. */
export function EditarLabor() {
  const { id = "" } = useParams();
  const consulta = useLabor(id);
  const campos = useCampos();
  const productos = useProductos();
  // Sin los tipos de labor, el formulario arrancaría sin mostrar cuál es.
  const config = useConfiguracion();
  const navegar = useNavigate();
  const salir = useSalirAlGuardar();
  const de = (useLocation().state as { de?: Origen } | null)?.de;
  const estado = de ? { de } : undefined;

  // Lo que se edita queda fijo desde que se abre: al guardar, la labor anterior se anula y volver a pedirla no la trae.
  const fijo = useRef<{ labor: Labor; productos: ResultadoProducto[]; cultivoId: string } | null>(null);
  const { labor, anulacion } = consulta.data ?? {};
  if (!fijo.current && labor?.puede_anular && !anulacion && campos.data && productos.data && config.data) {
    // Solo se edita en un ciclo sin cerrar, y una siembra tiene el cultivo de su ciclo.
    const ciclo = campos.data.campos.flatMap((c) => c.lotes).find((l) => l.id === labor.lote.id)?.ciclo;
    fijo.current = { labor, productos: productos.data.productos, cultivoId: labor.tipo.codigo === "siembra" ? ciclo?.cultivo?.id ?? "" : "" };
  }
  const error = [consulta, campos, productos, config].find((c) => c.isError && !c.data)?.error;
  return (
    <>
      <Encabezado titulo="Editar labor" detalle={fijo.current?.labor.tipo.nombre} volver={{ a: `/labores/${encodeURIComponent(id)}`, texto: "Labor", estado }} />
      {fijo.current ? (
        <FormLabor editar={fijo.current} alGuardar={([nueva], avisos) =>
          salir(() => navegar(`/labores/${encodeURIComponent(nueva.id)}`, { replace: true, state: { ...estado, editada: avisos } }))} />
      ) : error ? <Aviso tipo="error">{error.message}</Aviso> : labor && (anulacion || !labor.puede_anular) ? (
        <section className="hoja">
          <p style={{ marginTop: 0 }}>Esta labor no se puede editar: está anulada, su ciclo está cerrado o la cargó otra persona.</p>
          <Link className="boton" to={`/labores/${encodeURIComponent(id)}`} state={estado}>Ver la labor</Link>
        </section>
      ) : <Cargando />}
    </>
  );
}
