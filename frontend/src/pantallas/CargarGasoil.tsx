import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import type { Combustible } from "../api/tipos";
import { useMarcarCarga } from "../ui/cargaEnCurso";
import { Aviso, Encabezado } from "../ui/comunes";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaCorta } from "../util/fechas";
import { litros } from "./gasoil/comunes";
import { CampoFecha, CampoLitros, leerNumero, useComoQueda, useFechaCarga, useGuardarGasoil } from "./gasoil/formulario";

// Gasoil que trajeron (RF-45, decisión del 23/12/2026): llegó, lo descargaron o se fue a buscar. Solo la fecha y los litros,
// que se descuentan de lo que hay a favor; el precio va con la compra (CargarCompra). Si trajeron más de lo comprado se
// avisa y se guarda igual (RN-32).

export function CargarGasoil() {
  const [hecha, setHecha] = useState<Combustible | null>(null);
  // Cambia con "Cargar otro": el formulario arranca de cero.
  const [vuelta, setVuelta] = useState(0);
  const volver = useVolver({ a: "/gasoil", texto: "Gasoil" });
  const origen = useOrigen();

  return (
    <>
      <Encabezado titulo="Gasoil que trajeron" volver={volver} />
      <section className="hoja">
        {hecha ? (
          <div aria-label="Listo">
            <Aviso tipo="ok">Listo: trajeron {litros(hecha.litros)} el {fechaCorta(hecha.fecha)}.</Aviso>
            <div className="botones">
              <Link className="boton" to="/gasoil" state={origen()}>Ver el gasoil</Link>
              <button type="button" className="boton boton--principal" onClick={() => { setHecha(null); setVuelta(vuelta + 1); }}>Cargar otro</button>
            </div>
          </div>
        ) : (
          <FormEntrega key={vuelta} alGuardar={setHecha} />
        )}
      </section>
    </>
  );
}

function FormEntrega({ alGuardar }: { alGuardar: (c: Combustible) => void }) {
  const fecha = useFechaCarga();
  const [litrosTexto, setLitros] = useState("");
  useMarcarCarga("gasoil", litrosTexto.trim() !== "");
  const { errores, guardar, ocupado } = useGuardarGasoil(alGuardar);
  const queda = useComoQueda("entrega", litrosTexto);

  function enviar(e: FormEvent) {
    e.preventDefault();
    guardar(() => {
      const l = leerNumero(litrosTexto, "Escribí los litros", "2000");
      if ("error" in l) return { errores: { litros: l.error } };
      return { datos: { tipo: "entrega", fecha: fecha.alGuardar(), litros: l.valor, moneda: "ARS", precio_litro: null, importe_total: null, proveedor: null } };
    });
  }

  return (
    <form onSubmit={enviar} noValidate aria-label="Gasoil que trajeron">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      <CampoFecha id="gasoil-fecha" rotulo="Qué día lo trajeron" elegida={fecha.elegida} setElegida={fecha.setElegida} error={errores.fecha} />
      <CampoLitros id="gasoil-litros" valor={litrosTexto} setValor={setLitros} error={errores.litros} />
      {queda.aviso}
      <button type="submit" className="boton boton--principal" disabled={ocupado}>
        {ocupado ? "Guardando…" : queda.deMas ? "Guardar igual" : "Guardar"}
      </button>
    </form>
  );
}
