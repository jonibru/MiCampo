import { useState } from "react";
import { Link } from "react-router-dom";
import { useCombustible } from "../api/combustible";
import { falloSinDatos } from "../api/consultas";
import type { Combustible, SaldoCombustible } from "../api/tipos";
import { puedeVerCostos, useYo } from "../sesion";
import { AvisoAnulada } from "../ui/AnularCarga";
import { Aviso, Cargando, Encabezado } from "../ui/comunes";
import { Ampliable } from "../ui/FilaCarga";
import { SolapasCompras } from "../ui/SolapasCompras";
import { TanqueGasoil } from "../ui/TanqueGasoil";
import { useOrigen, useVolver } from "../ui/volver";
import { fechaRelativa, hoy, sumarDias } from "../util/fechas";
import { formatearSinCeros } from "../util/numeros";
import { DetalleGasoil, DialogoAnularGasoil, litros, sinSigno, tituloAnular } from "./gasoil/comunes";

// Gasoil (RF-45, decisión del 23/12/2026): cuánto queda a favor, con un tanque que se vacía a medida que lo traen, y
// debajo lo que se compró y lo que trajeron, como un resumen de cuenta: lo que sumó o restó cada carga y lo que quedaba.
// No es lo que hay en el tanque ni suma a los costos: el precio, si se anotó, es una nota para quien ve costos (RB-18).

const DIAS = 364;

const TITULO = { compra: "Compraste", entrega: "Te trajeron", compra_entregada: "Compraste y te trajeron" };

export function Gasoil() {
  const consulta = useCombustible(sumarDias(hoy(), -DIAS), hoy());
  const volver = useVolver({ a: "/mas", texto: "Más" });
  const origen = useOrigen();
  const yo = useYo();
  // El diálogo va acá y no en la fila: si otra persona ya la anuló, la fila desaparece y el aviso tiene que quedar.
  const [aAnular, setAAnular] = useState<Combustible | null>(null);
  // Lo último que se anuló: la fila desaparece de la lista y sin este aviso no se sabe si se anuló.
  const [anulada, setAnulada] = useState<Combustible | null>(null);
  // El backend no manda importes a quien no los ve (RB-18); además se ocultan acá por si llegaran.
  const verCostos = !!yo.data && puedeVerCostos(yo.data);

  return (
    <>
      <Encabezado titulo="Gasoil" detalle="Lo que falta que te traigan" volver={volver} />
      <SolapasCompras />
      {consulta.isPending ? (
        <section className="hoja"><Cargando /></section>
      ) : falloSinDatos(consulta) ? (
        <section className="hoja">
          <Aviso tipo="error">
            {consulta.error.message}{" "}
            <button type="button" className="boton boton--chico" onClick={() => consulta.refetch()}>Reintentar</button>
          </Aviso>
        </section>
      ) : (
        <>
          <section className="hoja" aria-label="Gasoil a favor">
            <Saldo saldo={consulta.data.saldo} />
            <Link className="boton boton--principal" to="/gasoil/nuevo" state={origen()}>Me trajeron gasoil</Link>
            <Link className="boton boton--ancho" style={{ marginTop: "0.5rem" }} to="/compras/nueva?que=gasoil" state={origen()}>Cargar una compra</Link>
          </section>
          <section className="hoja">
            <h2 className="hoja__titulo">Historial</h2>
            {anulada && <AvisoAnulada texto={`Listo: anulaste ${tituloAnular(anulada)}.`} />}
            {consulta.data.cargas.length === 0 ? (
              <p className="vacio">No hay gasoil cargado en los últimos 12 meses.</p>
            ) : (
              <>
                <p className="historial__total">
                  Últimos 12 meses
                  {verCostos && Number(consulta.data.total_usd) > 0 && <> · US$ {formatearSinCeros(consulta.data.iva?.total_usd ?? consulta.data.total_usd!)}{consulta.data.iva && " con IVA"} anotados, no suman a los costos</>}
                </p>
                <ul className="lista" aria-label="Gasoil comprado y traído">
                  {consulta.data.cargas.map((c) => <Movimiento key={c.id} carga={sinImportes(c, verCostos)} alAnular={() => setAAnular(c)} />)}
                </ul>
              </>
            )}
          </section>
        </>
      )}
      {aAnular && <DialogoAnularGasoil gasoil={aAnular} alCerrar={() => setAAnular(null)} alAnular={() => setAnulada(aAnular)} />}
    </>
  );
}

const sinImportes = (c: Combustible, verCostos: boolean): Combustible =>
  verCostos ? c : { ...c, moneda: undefined, precio_litro: undefined, importe_total: undefined, total_usd: undefined, iva: undefined };

function Saldo({ saldo: s }: { saldo: SaldoCombustible }) {
  const deMas = Number(s.a_favor) < 0;
  const nunca = Number(s.comprado) === 0 && Number(s.traido) === 0;
  return (
    <>
      <div className="saldo-gasoil">
        <p className="saldo-gasoil__rotulo">{deMas ? "Trajeron de más" : "Tenés a favor"}</p>
        <p className="saldo-gasoil__litros">{litros(sinSigno(s.a_favor))}</p>
        <TanqueGasoil nivel={s.nivel} tope={s.tope} />
        <p className="suave">
          {nunca ? "Cargá una compra y acá ves cuánto falta que te traigan."
            : <>Compraste {litros(s.comprado)} y te trajeron {litros(s.traido)}.</>}
        </p>
      </div>
      {deMas ? <Aviso tipo="atencion">Te trajeron más de lo que figura comprado. Fijate si falta cargar una compra.</Aviso>
        : !nunca && <p className="suave saldo-gasoil__nota">Es lo que falta que te traigan, no lo que hay en el tanque del campo.</p>}
    </>
  );
}

function Movimiento({ carga: c, alAnular }: { carga: Combustible; alAnular: () => void }) {
  const cambio = c.tipo === "compra" ? `+${litros(c.litros)}` : c.tipo === "entrega" ? `−${litros(c.litros)}` : "sin cambio";
  const saldo = Number(c.saldo ?? 0);
  const queda = saldo > 0 ? `quedan ${litros(c.saldo!)}` : saldo === 0 ? "no queda nada" : `${litros(sinSigno(c.saldo!))} de más`;
  return (
    <Ampliable titulo={`${TITULO[c.tipo]} ${litros(c.litros)}`} etiqueta={`${TITULO[c.tipo]} ${litros(c.litros)} ${fechaRelativa(c.fecha)}, ${queda}`}
      resumen={<>{fechaRelativa(c.fecha)}{c.proveedor && ` · ${c.proveedor}`}</>}
      derecha={<><span className={`carga__cambio carga__cambio--${c.tipo}`}>{cambio}</span><span className="carga__queda">{queda}</span></>}>
      <DetalleGasoil gasoil={c} alAnular={alAnular} />
    </Ampliable>
  );
}
