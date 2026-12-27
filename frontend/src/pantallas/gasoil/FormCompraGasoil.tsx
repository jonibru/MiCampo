import { useState, type FormEvent } from "react";
import type { Combustible, Moneda } from "../../api/tipos";
import { useMarcarCarga } from "../../ui/cargaEnCurso";
import { Aviso } from "../../ui/comunes";
import { IvaFinal, ivaDelGasoil } from "../../ui/iva";
import { multiplicarTextos, normalizarNumero } from "../../util/numeros";
import { CampoFecha, CampoLitros, Eleccion, leerNumero, useComoQueda, useFechaCarga, useGuardarGasoil } from "./formulario";

// La compra de gasoil, adentro de Cargar compra (RF-45, decisión del 23/12/2026): suma a favor hasta que lo traigan. Si lo
// trajeron en el momento se marca acá y no hay que cargarlo dos veces. El precio es opcional, por litro o el total de la
// factura, y es una nota: no suma a los costos, porque el de cada labor ya incluye el gasoil (decisión del 21/12/2026).

type Cobro = "litro" | "total";

export function FormCompraGasoil({ conIva, alGuardar }: { conIva: boolean; alGuardar: (c: Combustible) => void }) {
  const fecha = useFechaCarga();
  const [litrosTexto, setLitros] = useState("");
  const [yaTraido, setYaTraido] = useState(false);
  const [proveedor, setProveedor] = useState("");
  const [cobro, setCobro] = useState<Cobro>("litro");
  const [importe, setImporte] = useState("");
  const [moneda, setMoneda] = useState<Moneda>("ARS");
  const [incluido, setIncluido] = useState(true);
  // Lo que costó según lo que se va escribiendo, para ver el IVA antes de guardar.
  const precio = normalizarNumero(importe), cuantos = normalizarNumero(litrosTexto);
  const total = precio === null || Number(precio) <= 0 ? null : cobro === "total" ? precio
    : cuantos !== null && Number(cuantos) > 0 ? multiplicarTextos([cuantos, precio], 2) : null;
  useMarcarCarga("gasoil", [litrosTexto, proveedor, importe].some((x) => x.trim() !== ""));
  const { errores, guardar, ocupado } = useGuardarGasoil(alGuardar);
  const tipo = yaTraido ? "compra_entregada" : "compra";
  const queda = useComoQueda(tipo, litrosTexto);

  function enviar(e: FormEvent) {
    e.preventDefault();
    guardar(() => {
      const l = leerNumero(litrosTexto, "Escribí los litros", "5000");
      if ("error" in l) return { errores: { litros: l.error } };
      // El precio es opcional; si se escribió algo, tiene que entenderse.
      const p = importe.trim() === "" ? { valor: null }
        : leerNumero(importe, cobro === "litro" ? "Escribí el precio por litro" : "Escribí el total de la factura", cobro === "litro" ? "2050" : "10250000");
      if ("error" in p) return { errores: { precio: p.error } };
      return {
        datos: {
          tipo, fecha: fecha.alGuardar(), litros: l.valor, moneda, proveedor: proveedor.trim() || null,
          precio_litro: cobro === "litro" ? p.valor : null, importe_total: cobro === "total" ? p.valor : null,
          ...(conIva ? { precio_con_iva: incluido } : {}),
        },
      };
    });
  }

  return (
    <form onSubmit={enviar} noValidate aria-label="Cargar compra de gasoil">
      {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
      <CampoFecha id="compra-gasoil-fecha" rotulo="Qué día compraste el gasoil" elegida={fecha.elegida} setElegida={fecha.setElegida} error={errores.fecha} />
      <CampoLitros id="compra-gasoil-litros" valor={litrosTexto} setValor={setLitros} error={errores.litros} />

      <div className="campo">
        <fieldset>
          <legend>¿Ya te lo trajeron?</legend>
          <div className="opciones">
            <Eleccion elegido={!yaTraido} alElegir={() => setYaTraido(false)}>Todavía no</Eleccion>
            <Eleccion elegido={yaTraido} alElegir={() => setYaTraido(true)}>Sí, todo</Eleccion>
          </div>
        </fieldset>
      </div>

      <div className="campo">
        <label htmlFor="compra-gasoil-proveedor">Proveedor (opcional)</label>
        <input id="compra-gasoil-proveedor" value={proveedor} onChange={(e) => setProveedor(e.target.value)} autoComplete="off" placeholder="Por ejemplo: la cooperativa"
          aria-invalid={!!errores.proveedor} />
        {errores.proveedor && <span className="campo__error">{errores.proveedor}</span>}
      </div>

      <div className="campo">
        <fieldset>
          <legend>Precio (opcional)</legend>
          <div className="opciones">
            <Eleccion elegido={cobro === "litro"} alElegir={() => setCobro("litro")}>Por litro</Eleccion>
            <Eleccion elegido={cobro === "total"} alElegir={() => setCobro("total")}>Total de la factura</Eleccion>
          </div>
        </fieldset>
      </div>
      <div className="campo">
        <label htmlFor="compra-gasoil-precio">{cobro === "litro" ? "Precio por litro" : "Total de la factura"}</label>
        <input id="compra-gasoil-precio" className="campo__numero" inputMode="decimal" autoComplete="off" placeholder="0" value={importe} onChange={(e) => setImporte(e.target.value)}
          aria-invalid={!!errores.precio} aria-describedby={errores.precio ? "compra-gasoil-precio-ayuda compra-gasoil-precio-error" : "compra-gasoil-precio-ayuda"} />
        <span id="compra-gasoil-precio-ayuda" className="campo__ayuda">Es solo para tenerlo anotado: no suma a los costos.</span>
        {errores.precio && <span id="compra-gasoil-precio-error" className="campo__error">{errores.precio}</span>}
      </div>
      <div className="campo">
        <fieldset>
          <legend>El precio es en</legend>
          <div className="opciones">
            <Eleccion elegido={moneda === "ARS"} alElegir={() => setMoneda("ARS")}>Pesos</Eleccion>
            <Eleccion elegido={moneda === "USD"} alElegir={() => setMoneda("USD")}>Dólares</Eleccion>
          </div>
        </fieldset>
      </div>

      {conIva && (
        <div className="campo">
          <fieldset>
            <legend>El precio es</legend>
            <div className="opciones">
              <Eleccion elegido={incluido} alElegir={() => setIncluido(true)}>Con IVA incluido</Eleccion>
              <Eleccion elegido={!incluido} alElegir={() => setIncluido(false)}>Sin IVA</Eleccion>
            </div>
          </fieldset>
          {total && <IvaFinal iva={ivaDelGasoil(total, moneda, incluido)} />}
        </div>
      )}

      {queda.aviso}
      <button type="submit" className="boton boton--principal" disabled={ocupado}>
        {ocupado ? "Guardando…" : queda.deMas ? "Guardar igual" : "Guardar compra"}
      </button>
    </form>
  );
}
