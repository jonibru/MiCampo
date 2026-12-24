import { useEffect, useState, type FormEvent } from "react";
import type { ResultadoProducto } from "../../api/tipos";
import { Aviso, Dialogo } from "../../ui/comunes";
import { CampoNumero } from "../../ui/ordenes";
import { leerNumero, multiplicarTextos } from "../../util/numeros";
import { BuscadorProducto, ETIQUETA_UNIDAD } from "../labores/Insumos";

// Un insumo de la orden, en su propia pestaña (pedido del 23/12/2026): se elige de la lista o por el nombre, se pone la
// dosis y recién entra en la orden con "Confirmar insumo".

export interface InsumoElegido { producto: ResultadoProducto; dosis: string }

const enLitrosOKilos = (p: ResultadoProducto) => p.unidad === "l" || p.unidad === "kg";
const NO_VA = (p: ResultadoProducto) => `${p.nombre} se cuenta en ${ETIQUETA_UNIDAD[p.unidad]}: en una orden van productos en litros o en kilos.`;
/** La dosis se guarda con 4 decimales: una más chica quedaría en cero. */
const esPositiva = (dosis: string) => /^[^-]*[1-9]/.test(multiplicarTextos([dosis], 4) ?? "");

export function DialogoInsumo({ inicial, admite, alConfirmar, alCerrar, alEmpezar }: {
  /** El que se está cambiando; sin esto, es uno nuevo. */
  inicial?: InsumoElegido;
  /** Esconde los que ya están en la orden. */
  admite: (p: ResultadoProducto) => boolean;
  alConfirmar: (i: InsumoElegido) => void;
  alCerrar: () => void;
  /** Dice si hay algo que se perdería al salir: un insumo elegido o uno que se está dando de alta. */
  alEmpezar: (empezado: boolean) => void;
}) {
  const [producto, setProducto] = useState<ResultadoProducto | null>(inicial?.producto ?? null);
  const [dosis, setDosis] = useState(inicial?.dosis ?? "");
  const [error, setError] = useState<string | null>(null);
  const [noVa, setNoVa] = useState<string | null>(null);
  // Mientras se da de alta un producto, los botones son los de esa alta.
  const [creando, setCreando] = useState(false);
  // Cambia para empezar la búsqueda de nuevo.
  const [busqueda, setBusqueda] = useState(0);

  const empezado = !!producto || creando;
  useEffect(() => alEmpezar(empezado), [empezado, alEmpezar]);

  function elegir(p: ResultadoProducto) {
    setCreando(false);
    setError(null);
    if (!enLitrosOKilos(p)) {
      setNoVa(NO_VA(p));
      setBusqueda(busqueda + 1);
      return;
    }
    setNoVa(null);
    setProducto(p);
  }

  function confirmar(e: FormEvent) {
    e.preventDefault();
    if (!producto) return setError("Tocá un insumo de la lista. Si no está, escribí su nombre y agregalo.");
    const leida = leerNumero(dosis, "Escribí la dosis, por ejemplo 2,5.");
    if ("error" in leida) return setError(leida.error);
    if (!esPositiva(leida.ok)) return setError("La dosis por ha tiene que ser más que cero.");
    alConfirmar({ producto, dosis });
  }

  return (
    <Dialogo titulo={inicial ? "Cambiar insumo" : "Cargar insumo"} alCerrar={alCerrar}>
      <form onSubmit={confirmar} noValidate>
        {producto ? (
          <>
            <div className="insumo insumo--elegido">
              <strong>{producto.nombre}</strong>
              {/* La dosis era de ese producto: con otro se escribe de nuevo. */}
              <button type="button" className="boton boton--chico" onClick={() => { setProducto(null); setDosis(""); setError(null); }}>Elegir otro</button>
            </div>
            <CampoNumero id="insumo-dosis" etiqueta="Dosis por ha" aclaracion={producto.unidad === "l" ? "en litros" : "en kilos"} unidad={`${producto.unidad}/ha`}
              valor={dosis} poner={(d) => { setDosis(d); setError(null); }} error={error ?? undefined} ejemplo="2,5" enfocar />
          </>
        ) : (
          <>
            {noVa && <Aviso tipo="atencion">{noVa}</Aviso>}
            <BuscadorProducto key={busqueda} admite={(p) => enLitrosOKilos(p) && admite(p)} alElegir={elegir} alCrearNuevo={setCreando}
              porQueNo={(p) => (enLitrosOKilos(p) ? `${p.nombre} ya está en la orden.` : NO_VA(p))} />
            {error && !creando && <p className="campo__error" role="alert">{error}</p>}
          </>
        )}
        {!creando && (
          <div className="botones dialogo__botones">
            <button type="button" className="boton" onClick={alCerrar}>Cancelar</button>
            <button type="submit" className="boton boton--principal">Confirmar insumo</button>
          </div>
        )}
      </form>
    </Dialogo>
  );
}
