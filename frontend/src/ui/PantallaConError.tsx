import { useQueryClient } from "@tanstack/react-query";
import { Component, type ReactNode } from "react";
import { Aviso } from "./comunes";

/**
 * Si una pantalla falla al dibujarse, solo esa parte muestra el aviso: la barra queda a la vista para ir a otra sección
 * (pedido del 23/12/2026). Sin esto, React saca la app entera y queda en blanco.
 */
export function PantallaConError({ children }: { children: ReactNode }) {
  const consultas = useQueryClient();
  /**
   * Los datos que la hicieron fallar siguen en la caché: sin descartarlos, volvería a fallar antes de pedir los nuevos.
   * Solo si el backend contesta: sin señal no hay nuevos, y se perdería lo guardado de las otras pantallas
   * (api/guardado.ts). Se le pregunta porque el celular no siempre sabe que se quedó sin Internet.
   */
  const alReintentar = async () => {
    const respuestas = () => consultas.getQueryState(["yo"])?.dataUpdateCount ?? 0;
    const antes = respuestas();
    await consultas.refetchQueries({ queryKey: ["yo"] });
    if (respuestas() > antes) void consultas.resetQueries({ predicate: (q) => q.queryKey[0] !== "yo" });
  };
  return <Limite alReintentar={alReintentar}>{children}</Limite>;
}

/** React solo deja atrapar errores de dibujo con una clase. El error queda en la consola del navegador. */
class Limite extends Component<{ alReintentar: () => Promise<void>; children: ReactNode }, { fallo: boolean; reintentando: boolean }> {
  state = { fallo: false, reintentando: false };

  static getDerivedStateFromError() {
    return { fallo: true, reintentando: false };
  }

  reintentar = async () => {
    this.setState({ reintentando: true });
    await this.props.alReintentar();
    this.setState({ fallo: false, reintentando: false });
  };

  render() {
    if (!this.state.fallo) return this.props.children;
    return (
      <section className="hoja">
        <Aviso tipo="error">
          No se pudo mostrar esta pantalla. Probá de nuevo en un rato.{" "}
          <button type="button" className="boton boton--chico" disabled={this.state.reintentando} onClick={() => void this.reintentar()}>Reintentar</button>
        </Aviso>
      </section>
    );
  }
}
