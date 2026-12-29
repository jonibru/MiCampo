import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { NOMBRE_CARGA, useAlCambiarCargas, useCargaSinGuardar, usePonerSalida, type TipoCarga } from "./cargaEnCurso";
import { Dialogo } from "./comunes";

/**
 * Antes de salir de una pantalla con algo escrito sin guardar, pregunta (critique del 14/12/2026, F1). Cubre los
 * enlaces (la barra de abajo, "volver"), el botón atrás del celular y cerrar o recargar la pestaña.
 *
 * El panel usa `BrowserRouter`, que no frena la navegación, así que:
 * - Los enlaces internos se atajan antes de que React Router los procese (captura en el documento).
 * - Para el botón atrás se deja una entrada "centinela" con la misma dirección encima del historial mientras haya algo
 *   sin guardar: atrás la saca sin cambiar de pantalla, y ahí se pregunta. Al guardar o descartar, se quita.
 */
export function GuardiaSalida() {
  const sinGuardar = useCargaSinGuardar();
  const navegar = useNavigate();
  const { pathname } = useLocation();
  const [pendiente, setPendiente] = useState<{ perdida: TipoCarga; a: string | null } | null>(null);
  const centinela = useRef(false);
  const ignorarPop = useRef(false);

  function ponerCentinela() {
    window.history.pushState({ ...(window.history.state ?? {}), miCampoCentinela: true }, "", window.location.href);
    centinela.current = true;
  }

  function sacarCentinela() {
    if (!centinela.current) return;
    centinela.current = false;
    if (window.history.state?.miCampoCentinela) {
      ignorarPop.current = true;
      window.history.back();
    }
  }

  // Aparece algo sin guardar: centinela; se guarda o se vacía: se quita.
  useAlCambiarCargas(() => {
    if (sinGuardar()) {
      if (!centinela.current) ponerCentinela();
    } else {
      sacarCentinela();
    }
  });

  // Un formulario guardó y pasa a otra pantalla: primero se saca la centinela, y se navega cuando ese "atrás" ya llegó.
  usePonerSalida((ir) => {
    sacarCentinela();
    if (ignorarPop.current) window.addEventListener("popstate", ir, { once: true });
    else ir();
  });

  // Si la pantalla cambió igual (por ejemplo, atrás dos veces seguidas), la pregunta ya no corresponde.
  useEffect(() => {
    setPendiente(null);
  }, [pathname]);

  const oyentes = {
    // Enlaces internos: si hay algo sin guardar y el enlace lleva a otra pantalla, se pregunta primero.
    click(e: MouseEvent) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const enlace = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      // Los de un diálogo son de esa misma carga; los del buscador, no: llevan a otra pantalla.
      if (!enlace || enlace.target || (enlace.closest("[role=dialog]") && !enlace.closest("[data-buscador]"))) return;
      const url = new URL(enlace.href, window.location.href);
      if (url.origin !== window.location.origin) return;
      const destino = url.pathname + url.search;
      if (url.pathname.replace(/\/+$/, "") === pathname.replace(/\/+$/, "")) return;
      const perdida = sinGuardar();
      if (!perdida) return;
      e.preventDefault();
      e.stopPropagation();
      setPendiente({ perdida, a: destino });
    },
    // Botón atrás: sacó la centinela (misma dirección); si sigue habiendo algo sin guardar, se pregunta.
    popstate() {
      if (ignorarPop.current) {
        ignorarPop.current = false;
        return;
      }
      if (!centinela.current) return;
      centinela.current = false;
      const perdida = sinGuardar();
      if (perdida) setPendiente({ perdida, a: null });
    },
    // Recargar o cerrar la pestaña: el aviso del navegador.
    beforeunload(e: BeforeUnloadEvent) {
      if (sinGuardar()) e.preventDefault();
    },
  };
  // Se conectan una sola vez. El "atrás" le llega primero al router, que vuelve a dibujar esta pieza antes de que el
  // navegador llame al oyente que sigue: si ahí se los diera de baja y de alta, ese "atrás" se perdería (23/12/2026).
  const ultimos = useRef(oyentes);
  ultimos.current = oyentes;
  useEffect(() => {
    const alTocar = (e: MouseEvent) => ultimos.current.click(e);
    const alVolver = () => ultimos.current.popstate();
    const alIrse = (e: BeforeUnloadEvent) => ultimos.current.beforeunload(e);
    document.addEventListener("click", alTocar, true);
    window.addEventListener("popstate", alVolver);
    window.addEventListener("beforeunload", alIrse);
    return () => {
      document.removeEventListener("click", alTocar, true);
      window.removeEventListener("popstate", alVolver);
      window.removeEventListener("beforeunload", alIrse);
    };
  }, []);

  if (!pendiente) return null;
  const nombre = NOMBRE_CARGA[pendiente.perdida];

  function seguir() {
    // Volvió atrás y eligió seguir: la centinela se repone para el próximo atrás.
    if (pendiente!.a === null && sinGuardar()) ponerCentinela();
    setPendiente(null);
  }

  function descartar() {
    const a = pendiente!.a;
    setPendiente(null);
    if (a === null) {
      window.history.back();
    } else if (centinela.current) {
      // La centinela no queda en el medio: la pantalla nueva la reemplaza.
      centinela.current = false;
      navegar(a, { replace: true });
    } else {
      navegar(a);
    }
  }

  return (
    <Dialogo titulo={`¿Descartar ${nombre} sin guardar?`} alCerrar={seguir}>
      <p style={{ marginTop: 0 }}>Tenés {nombre} a medio cargar. Si salís, se pierde lo escrito.</p>
      <div className="menu">
        <button type="button" className="boton boton--principal" onClick={seguir}>Seguir con {nombre}</button>
        <button type="button" className="boton boton--peligro boton--ancho" onClick={descartar}>Descartar y salir</button>
      </div>
    </Dialogo>
  );
}
