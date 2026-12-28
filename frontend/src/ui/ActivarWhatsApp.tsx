import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { esTransitorio } from "../api/consultas";
import type { CodigoTelefono } from "../api/tipos";
import { useApi, useYo } from "../sesion";
import { Aviso } from "./comunes";

// La tarjeta de Inicio para activar el WhatsApp de una cuenta nueva (RF-23): el código que hay que mandarle al bot desde
// ese teléfono. Hasta activarlo el bot no le toma cargas; el panel se usa igual. Desaparece sola cuando el bot lo recibe.

const CADA = 5000;

export function ActivarWhatsApp() {
  const telefono = useYo().data?.telefono_por_verificar;
  const pendiente = useRef(false);
  if (telefono) pendiente.current = true;
  if (telefono) return <Pendiente telefono={telefono} />;
  if (pendiente.current) return <Aviso tipo="ok">Listo, tu WhatsApp quedó activado. Ya podés mandarle audios al bot.</Aviso>;
  return null;
}

function Pendiente({ telefono }: { telefono: string }) {
  const api = useApi();
  useYo(CADA); // mientras está a la vista, mira si el bot ya recibió el código
  const ahora = useAhora();
  const consulta = useQuery({
    queryKey: ["codigo-telefono"],
    // Pedir uno reemplaza al anterior: mientras sirva, se muestra el mismo, también al volver de WhatsApp.
    queryFn: () => api.pedir<CodigoTelefono>("POST", "/api/cuenta/codigo-telefono"),
    // Crea un código, no es una lectura: si se pidió de más no se repite solo, queda el botón Reintentar.
    retry: (intentos, error) => intentos < 2 && esTransitorio(error),
    staleTime: (q) => (q.state.data ? Math.max(0, Date.parse(q.state.data.vence_en) - q.state.dataUpdatedAt) : 0),
  });
  const c = consulta.data;
  const minutos = c ? Math.ceil((Date.parse(c.vence_en) - ahora) / 60_000) : 0;
  const vigente = !!c && minutos > 0;
  const pedirOtro = () => void consulta.refetch();

  return (
    <section className="hoja activar" aria-labelledby="activar-titulo">
      <h2 id="activar-titulo" className="hoja__titulo">Falta activar tu WhatsApp</h2>
      {consulta.isError && !vigente ? (
        <Aviso tipo="error">No pudimos traer el código. Revisá la señal y probá de nuevo.</Aviso>
      ) : !c ? (
        <p role="status">Buscando tu código…</p>
      ) : vigente ? (
        <>
          <p>Mandale este código al bot{c.bot_telefono && <> (<Telefono numero={c.bot_telefono} />)</>} desde el <Telefono numero={telefono} />.</p>
          <p className="activar__codigo numero" aria-label={`Código ${c.codigo.split("").join(" ")}`}>{c.codigo.slice(0, 3)} {c.codigo.slice(3)}</p>
          <p className="activar__vence">Vence en {minutos} {minutos === 1 ? "minuto" : "minutos"}.</p>
        </>
      ) : (
        <p role="status">El código venció. Pedí uno nuevo y mandáselo al bot desde el <Telefono numero={telefono} />.</p>
      )}
      <div className="activar__botones">
        {vigente && c.bot_telefono && (
          <a className="boton boton--principal" href={`https://wa.me/${c.bot_telefono.replace(/\D/g, "")}?text=${c.codigo}`} target="_blank" rel="noreferrer">Abrir WhatsApp</a>
        )}
        {(c || consulta.isError) && (
          <button type="button" className={`boton boton--ancho${vigente ? "" : " boton--principal"}`} disabled={consulta.isFetching} onClick={pedirOtro}>
            {consulta.isFetching ? "Pidiendo…" : c ? "Código nuevo" : "Reintentar"}
          </button>
        )}
      </div>
      <p className="activar__nota">¿No es tu número? Avisale a quien te dio el código de invitación.</p>
    </section>
  );
}

/** +5493735401122 → +54 9 3735401122, en una sola línea. */
function Telefono({ numero }: { numero: string }) {
  return <strong className="activar__telefono">{numero.replace(/^\+549(\d{10})$/, "+54 9 $1")}</strong>;
}

function useAhora(): number {
  const [ahora, setAhora] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 10_000);
    return () => clearInterval(t);
  }, []);
  // Un código recién pedido es posterior al último tic.
  return Math.max(ahora, Date.now());
}
