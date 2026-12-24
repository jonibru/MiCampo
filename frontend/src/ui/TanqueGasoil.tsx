import { formatearSinCeros, multiplicarTextos } from "../util/numeros";

const CUARTOS = ["0", "0.25", "0.5", "0.75", "1"];

/**
 * El gasoil a favor como una barra con forma de tanque (pedido del 24/12/2026; antes iba acá el camión, que quedó en Inicio):
 * va llena hasta donde quedan litros a favor y se vacía con cada entrega. `nivel`, de 0 a 100, lo calcula el backend contra
 * lo que había a favor en la última compra. Abajo, la escala en litros: de 0 a `tope`, lo que
 * había a favor en esa compra, de a un cuarto.
 */
export function TanqueGasoil({ nivel, tope }: { nivel: number; tope: string }) {
  const lleno = Math.min(100, Math.max(0, nivel));
  // Con un resto mínimo se dibuja un 4 %: menos que eso lo tapa la punta redonda del tanque y se vería vacío.
  const parte = (lleno === 0 ? 0 : Math.max(4, lleno)) / 100;
  return (
    <div className="tanque-medido">
      <div className="tanque" role="img" aria-label={lleno === 0 ? "Tanque vacío" : `Tanque lleno al ${lleno} %`}>
        <span className="tanque__cuerpo"><span className="tanque__gasoil" style={{ transform: `scaleX(${parte})` }} /></span>
      </div>
      {Number(tope) > 0 && (
        <div className="tanque__escala numero" aria-hidden="true">
          {CUARTOS.map((c) => <span key={c}>{formatearSinCeros(multiplicarTextos([tope, c], 0) ?? "0")}</span>)}
        </div>
      )}
    </div>
  );
}
