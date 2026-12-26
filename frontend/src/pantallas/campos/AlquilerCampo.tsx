import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useConfiguracion } from "../../api/campos";
import { ErrorApi } from "../../api/cliente";
import { useGuardarAlquiler } from "../../api/referencias";
import type { AlquilerCampo, Alquileres, Campo, TipoCampo } from "../../api/tipos";
import { Aviso, Dialogo, Opcion, useUnaVez } from "../../ui/comunes";
import { CampoNumero, paraEscribir } from "../../ui/ordenes";
import { nombreCampana } from "../../util/fechas";
import { formatearSinCeros, leerNumero } from "../../util/numeros";

// Campo propio o alquilado, por campaña (26/12/2026; RF-01, RF-47). Es parte del margen: lo ve quien ve todo y lo cambia el
// dueño (RB-18). Sin cargar queda "sin definir": no se toma como propio.

const MODOS: [TipoCampo, string][] = [["propio", "Propio"], ["alquilado_kg", "Alquilado en kilos"], ["alquilado_pct", "Alquilado en %"]];

function enPalabras(a: AlquilerCampo | undefined): string {
  if (!a) return "Sin definir";
  if (a.modo === "propio") return "Propio";
  return a.modo === "alquilado_kg"
    ? `Alquilado, ${formatearSinCeros(a.alquiler!)} kg de ${a.cultivo!.nombre.toLowerCase()} por ha`
    : `Alquilado, ${formatearSinCeros(a.alquiler!)} % de lo cosechado`;
}

const deCampana = (datos: Alquileres, campo: Campo, campana: number) => datos.alquileres.find((a) => a.campo_id === campo.id && a.campana === campana);

/** El renglón de la tarjeta del campo: cómo se trabaja en la campaña de hoy. */
export function RenglonAlquiler({ campo, datos, esDueno }: { campo: Campo; datos: Alquileres; esDueno: boolean }) {
  // Desde ¿Cuánto me deja? se llega con el campo y la campaña del lote, para definirlo.
  const [parametros] = useSearchParams();
  const pedido = esDueno && parametros.get("alquiler") === campo.id;
  const [abierto, setAbierto] = useState(pedido);
  const actual = deCampana(datos, campo, datos.campana);
  return (
    <div className="alquiler">
      <div>
        <div className="lista__secundario">Campaña {nombreCampana(datos.campana)}</div>
        <div className="alquiler__como">{enPalabras(actual)}</div>
      </div>
      {esDueno && (
        <button type="button" className="boton boton--chico" onClick={() => setAbierto(true)} aria-label={`${actual ? "Cambiar" : "Definir"} si ${campo.nombre} es propio o alquilado`}>
          {actual ? "Cambiar" : "Definir"}
        </button>
      )}
      {abierto && <DialogoAlquiler campo={campo} datos={datos} campana={(pedido && Number(parametros.get("campana"))) || datos.campana} alCerrar={() => setAbierto(false)} />}
    </div>
  );
}

type Errores = { modo?: string; alquiler?: string; cultivo_id?: string; general?: string };

function DialogoAlquiler({ campo, datos, campana, alCerrar }: { campo: Campo; datos: Alquileres; campana: number; alCerrar: () => void }) {
  const cargado = (campana: number) => {
    const a = deCampana(datos, campo, campana);
    return { campana, modo: a?.modo ?? null, alquiler: a?.alquiler ? paraEscribir(a.alquiler) : "", cultivo: a?.cultivo?.id ?? "" };
  };
  const [f, setF] = useState(() => cargado(campana));
  const [errores, setErrores] = useState<Errores>({});
  const cultivos = useConfiguracion().data?.cultivos ?? [];
  const guardar = useGuardarAlquiler();
  const unaVez = useUnaVez();
  const cambiar = (c: Partial<typeof f>) => { setF({ ...f, ...c }); setErrores({}); };

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(async () => {
      if (!f.modo) return setErrores({ modo: "Elegí si el campo es propio o alquilado." });
      const nuevos: Errores = {};
      let alquiler: string | null = null;
      if (f.modo !== "propio") {
        const n = leerNumero(f.alquiler, f.modo === "alquilado_kg" ? "Escribí los kilos, por ejemplo 400." : "Escribí el porcentaje, por ejemplo 20.");
        if ("error" in n) nuevos.alquiler = n.error;
        else alquiler = n.ok;
        if (f.modo === "alquilado_kg" && !f.cultivo) nuevos.cultivo_id = "Elegí en qué grano se paga.";
      }
      setErrores(nuevos);
      if (Object.keys(nuevos).length) return;
      try {
        await guardar.mutateAsync({ campoId: campo.id, datos: { campana: f.campana, modo: f.modo, alquiler, cultivo_id: f.modo === "alquilado_kg" ? f.cultivo : null } });
        alCerrar();
      } catch (err) {
        const suyo = err instanceof ErrorApi && ["modo", "alquiler", "cultivo_id"].includes(err.campo ?? "") ? err.campo! : "general";
        setErrores({ [suyo]: err instanceof Error ? err.message : "No se pudo guardar." });
      }
    });
  }

  return (
    <Dialogo titulo={`¿${campo.nombre} es propio o alquilado?`} alCerrar={alCerrar} bloqueado={guardar.isPending}>
      <form onSubmit={enviar} noValidate>
        {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
        <fieldset className="campo">
          <legend>Campaña</legend>
          <div className="opciones">
            {[...new Set([datos.campana - 1, datos.campana, datos.campana + 1, campana])].sort().map((c) => (
              <Opcion key={c} elegida={f.campana === c} elegir={() => cambiar(cargado(c))}>{nombreCampana(c)}</Opcion>
            ))}
          </div>
        </fieldset>
        <fieldset className="campo">
          <legend>El campo es</legend>
          <div className="opciones">
            {MODOS.map(([modo, texto]) => <Opcion key={modo} elegida={f.modo === modo} elegir={() => cambiar({ modo, alquiler: modo === f.modo ? f.alquiler : "" })}>{texto}</Opcion>)}
          </div>
          {errores.modo && <span className="campo__error" role="alert">{errores.modo}</span>}
        </fieldset>
        {f.modo === "alquilado_pct" && <CampoNumero id="alquiler-pago" etiqueta="Parte de lo cosechado" unidad="%" valor={f.alquiler} poner={(alquiler) => cambiar({ alquiler })} error={errores.alquiler} />}
        {f.modo === "alquilado_kg" && (
          <>
            <CampoNumero id="alquiler-pago" etiqueta="Kilos por ha" unidad="kg/ha" valor={f.alquiler} poner={(alquiler) => cambiar({ alquiler })} error={errores.alquiler} />
            <div className="campo">
              <label htmlFor="alquiler-grano">Se paga en</label>
              <select id="alquiler-grano" value={f.cultivo} onChange={(e) => cambiar({ cultivo: e.target.value })} aria-invalid={!!errores.cultivo_id} aria-describedby={errores.cultivo_id ? "alquiler-grano-error" : undefined}>
                <option value="">Elegí el grano</option>
                {cultivos.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
              </select>
              {errores.cultivo_id && <span id="alquiler-grano-error" className="campo__error" role="alert">{errores.cultivo_id}</span>}
            </div>
          </>
        )}
        <div className="botones">
          <button type="button" className="boton" onClick={alCerrar} disabled={guardar.isPending}>Cancelar</button>
          <button type="submit" className="boton boton--principal" disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar"}</button>
        </div>
      </form>
    </Dialogo>
  );
}
