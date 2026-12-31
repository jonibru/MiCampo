import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ErrorLogin } from "../auth/autenticacion";
import { useSesion } from "../sesion";
import { Aviso } from "../ui/comunes";
import { Paisaje } from "../ui/dibujos";
import logo from "../ui/logo-mi-campo.webp";

export function Bienvenida() {
  return (
    <main className="centrado bienvenida">
      <Paisaje />
      <h1 className="marca"><img src={logo} alt="Mi Campo" width={840} height={299} /></h1>
      <p>Lluvias, labores y stock de tu campo</p>
      <nav className="acciones" aria-label="Acceso">
        <Link className="boton" to="/crear-cuenta">Registrarme</Link>
        <Link className="boton bienvenida__entrar" to="/entrar">Iniciar sesión</Link>
      </nav>
    </main>
  );
}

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
      <div className="marca"><Link to="/" aria-label="Volver a la bienvenida"><img src={logo} alt="Mi Campo" width={840} height={299} /></Link></div>
      <form className="hoja" onSubmit={enviar} noValidate>
        <h1 className="hoja__titulo">Iniciar sesión</h1>
        {error && <Aviso tipo="error">{error}</Aviso>}
        <div className="campo">
          <label htmlFor="email">Email</label>
          <input id="email" type="email" autoComplete="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="campo">
          <label htmlFor="clave">Contraseña</label>
          <div className="con-ver">
            <input id="clave" type={verClave ? "text" : "password"} autoComplete="current-password" autoCapitalize="none" spellCheck={false}
              value={clave} onChange={(e) => setClave(e.target.value)} />
            <button type="button" className="con-ver__boton" aria-pressed={verClave} aria-label="Ver la contraseña" onClick={() => setVerClave(!verClave)}>
              {verClave ? "Ocultar" : "Ver"}
            </button>
          </div>
        </div>
        <button className="boton boton--principal" type="submit" disabled={enviando}>
          {enviando ? "Entrando…" : "Entrar"}
        </button>
      </form>
      <p className="centrado__enlace">¿Tenés un código de invitación? <Link to="/crear-cuenta">Crear cuenta</Link></p>
    </main>
  );
}
