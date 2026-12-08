import { useState, type FormEvent } from "react";
import { ErrorLogin } from "../auth/autenticacion";
import { useSesion } from "../sesion";
import { Aviso } from "../ui/comunes";

export function Entrar() {
  const { auth } = useSesion();
  const [email, setEmail] = useState("");
  const [clave, setClave] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (!email.trim() || !clave) {
      setError("Completá el email y la contraseña.");
      return;
    }
    setEnviando(true);
    setError(null);
    try {
      await auth.entrar(email, clave);
    } catch (err) {
      setError(err instanceof ErrorLogin ? err.message : "No se pudo entrar. Revisá la señal y probá de nuevo.");
      setEnviando(false);
    }
  }

  return (
    <main className="centrado">
      <div className="marca">Mi <span>Campo</span></div>
      <form className="hoja" onSubmit={enviar} noValidate>
        {error && <Aviso tipo="error">{error}</Aviso>}
        <div className="campo">
          <label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="campo">
          <label htmlFor="clave">Contraseña</label>
          <input id="clave" type="password" autoComplete="current-password" value={clave} onChange={(e) => setClave(e.target.value)} />
        </div>
        <button className="boton boton--principal" type="submit" disabled={enviando}>
          {enviando ? "Entrando…" : "Entrar"}
        </button>
      </form>
    </main>
  );
}
