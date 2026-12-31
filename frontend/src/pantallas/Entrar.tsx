import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorLogin } from "../auth/autenticacion";
import { useSesion } from "../sesion";
import { Aviso } from "../ui/comunes";
import { Paisaje } from "../ui/dibujos";
import logo from "../ui/logo-mi-campo.webp";

/** La primera pantalla sin sesión (RF-23): se entra directo, y quien tiene una invitación pasa a crear la cuenta. */
export function Entrar() {
  const { auth } = useSesion();
  const [email, setEmail] = useState("");
  const [clave, setClave] = useState("");
  const [verClave, setVerClave] = useState(false);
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
      <Paisaje />
      <div className="marca"><img src={logo} alt="Mi Campo" width={840} height={299} /></div>
      <form className="hoja" onSubmit={enviar} noValidate>
        <h1 className="hoja__titulo">Ingresar</h1>
        {error && <Aviso tipo="error">{error}</Aviso>}
        <div className="campo">
          <label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="email" inputMode="email" autoCapitalize="none" spellCheck={false} placeholder="Ingresá tu email"
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="campo">
          <label htmlFor="clave">Contraseña</label>
          <div className="con-ver">
            <input id="clave" type={verClave ? "text" : "password"} autoComplete="current-password" placeholder="Ingresá tu contraseña" autoCapitalize="none" spellCheck={false}
              value={clave} onChange={(e) => setClave(e.target.value)} />
            <button type="button" className="con-ver__boton" aria-pressed={verClave} aria-label="Ver la contraseña" onClick={() => setVerClave(!verClave)}>
              {verClave ? "Ocultar" : "Ver"}
            </button>
          </div>
        </div>
        <button className="boton boton--principal" type="submit" disabled={enviando}>
          {enviando ? "Entrando…" : "Entrar"}
        </button>
        <p className="centrado__enlace">¿Tenés una invitación? <Link to="/crear-cuenta">Crear cuenta</Link></p>
      </form>
    </main>
  );
}
