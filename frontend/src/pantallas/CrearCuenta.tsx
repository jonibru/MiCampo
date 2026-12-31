import { useEffect, useId, useState, type FormEvent, type InputHTMLAttributes, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ErrorApi } from "../api/cliente";
import { CAMPOS, VACIO, validarCampo, type Campo, type Errores } from "../auth/alta";
import { useSesion } from "../sesion";
import { TERMINOS, TERMINOS_VERSION } from "../terminos";
import { Aviso, useIrAlError, useUnaVez } from "../ui/comunes";
import { Paisaje } from "../ui/dibujos";
import { Icono } from "../ui/iconos";
import logo from "../ui/logo-mi-campo.webp";

// Crear la cuenta y el establecimiento con un código de invitación (RF-23, RNF-19), todo en una hoja. Al terminar se
// entra directo a Inicio, que muestra cómo activar el WhatsApp.
// Si se cortó, la cuenta puede haber quedado creada y el código usado: la salida es probar entrar (RNF-01).
const INCIERTO = "Se cortó la conexión y no sabemos si la cuenta se creó. Probá entrar con tu email y contraseña; si no podés, volvé a intentar acá.";

export function CrearCuenta() {
  const { api, auth } = useSesion();
  const [datos, setDatos] = useState(VACIO);
  const [intento, setIntento] = useState<{ datos: typeof VACIO; errores: Errores }>({ datos: VACIO, errores: {} });
  const { errores } = intento;
  const [verClave, setVerClave] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [creada, setCreada] = useState(false);
  const unaVez = useUnaVez();
  useIrAlError(errores);

  async function crear() {
    const problemas: Errores = {};
    for (const c of CAMPOS) {
      const error = validarCampo(c, datos[c]);
      if (error) problemas[c] = error;
    }
    setIntento({ datos, errores: problemas });
    if (Object.keys(problemas).length) return;

    setEnviando(true);
    try {
      await api.pedir("POST", "/api/cuenta", { ...datos, terminos_version: TERMINOS_VERSION });
    } catch (err) {
      setIntento({ datos, errores: erroresDe(err) });
      setEnviando(false);
      return;
    }
    try {
      await auth.entrar(datos.email, datos.clave); // con sesión, App pasa solo a Inicio
    } catch {
      setCreada(true);
    }
  }

  function enviar(e: FormEvent) {
    e.preventDefault();
    void unaVez(crear);
  }

  const campo = (nombre: Campo) => ({
    id: `cuenta-${nombre}`,
    value: datos[nombre],
    onChange: (valor: string) => setDatos((d) => ({ ...d, [nombre]: valor })),
    required: true,
    disabled: enviando,
    // Revalidar lo corregido sin volver a mover el foco ni ocultar otros errores del servidor.
    error: errores[nombre] && datos[nombre] !== intento.datos[nombre] ? validarCampo(nombre, datos[nombre]) : errores[nombre],
  });

  return (
    <main className="centrado registro">
      <Paisaje />
      <div className="marca"><Link to="/" aria-label="Volver a la bienvenida"><img src={logo} alt="Mi Campo" width={840} height={299} /></Link></div>
      {creada ? (
        <section className="hoja">
          <h1 className="hoja__titulo">Cuenta creada</h1>
          <Aviso tipo="ok">Tu cuenta ya está lista. Entrá con tu email y contraseña.</Aviso>
          <Link className="boton boton--principal" to="/entrar">Entrar</Link>
        </section>
      ) : (
        <form className="hoja" onSubmit={enviar} noValidate aria-label="Crear cuenta">
          <h1 className="hoja__titulo">Crear cuenta</h1>
          {errores.general && <Aviso tipo="error">{errores.general}</Aviso>}
          <div className="registro__campos">
            <CampoTexto {...campo("codigo")} etiqueta="Código de invitación" placeholder="XXXX-XXXX-XXXX"
              autoComplete="off" autoCapitalize="characters" spellCheck={false} />
            <CampoTexto {...campo("establecimiento")} etiqueta="Establecimiento" placeholder="Ej. La Esperanza"
              autoComplete="organization" autoCapitalize="words" />
            <CampoTexto {...campo("nombre")} etiqueta="Nombre y apellido" placeholder="Ej. Ana Pérez" autoComplete="name" autoCapitalize="words" />
            <CampoTexto {...campo("telefono")} etiqueta="Celular (WhatsApp)" placeholder="Ej. 3735 401122" type="tel" autoComplete="tel" />
            <CampoTexto {...campo("email")} etiqueta="Correo electrónico" placeholder="nombre@ejemplo.com" type="email" inputMode="email" autoComplete="email"
              autoCapitalize="none" spellCheck={false} />
            <CampoTexto {...campo("clave")} etiqueta="Contraseña" placeholder="8 caracteres o más" type={verClave ? "text" : "password"}
              autoComplete="new-password" autoCapitalize="none" spellCheck={false}>
              <button type="button" className="con-ver__boton" aria-pressed={verClave} aria-label="Ver la contraseña" onClick={() => setVerClave(!verClave)}>
                {verClave ? "Ocultar" : "Ver"}
              </button>
            </CampoTexto>
          </div>
          <Terminos />
          <button className="boton boton--principal" type="submit" disabled={enviando}>{enviando ? "Creando la cuenta…" : "Crear cuenta"}</button>
          {enviando && <Demora />}
        </form>
      )}
      {!creada && <p className="centrado__enlace">¿Ya tenés cuenta? <Link to="/entrar">Entrar</Link></p>}
    </main>
  );
}

function erroresDe(err: unknown): Errores {
  if (!(err instanceof ErrorApi)) return { general: INCIERTO };
  if (err.codigo === "sin_conexion" || err.codigo === "servidor") return { general: INCIERTO };
  if (err.campo && (CAMPOS as string[]).includes(err.campo)) return { [err.campo]: err.message };
  return { general: err.message };
}

interface PropsCampo extends Omit<InputHTMLAttributes<HTMLInputElement>, "onChange"> {
  id: string;
  etiqueta: string;
  error?: string;
  onChange: (valor: string) => void;
  /** Un botón dentro del campo. */
  children?: ReactNode;
}

function CampoTexto({ id, etiqueta, error, onChange, children, ...resto }: PropsCampo) {
  const descripcion = error ? `${id}-error` : undefined;
  const entrada = <input id={id} onChange={(e) => onChange(e.target.value)} aria-invalid={!!error} aria-describedby={descripcion} {...resto} />;
  return (
    <div className="campo">
      <label htmlFor={id}>{etiqueta}</label>
      {children ? <div className="con-ver">{entrada}{children}</div> : entrada}
      {error && <span id={`${id}-error`} className="campo__error">{error}</span>}
    </div>
  );
}

/** Los términos, plegados al lado del botón: sin casilla (decisión del 18/12/2026, RNF-04). */
function Terminos() {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  return (
    <div className="terminos">
      <div className="terminos__linea">
        <p>Al crear la cuenta aceptás los términos y que guardemos tus audios.</p>
        <button type="button" className="terminos__leer" aria-expanded={abierto} aria-controls={id} aria-label="Leer los términos" onClick={() => setAbierto(!abierto)}>
          Leer<span className="plegable__flecha"><Icono nombre="seguir" tamano={20} /></span>
        </button>
      </div>
      <div id={id} className="plegable" data-abierto={abierto}>
        <div className="plegable__adentro">
          {abierto && (
            <div className="terminos__texto">
              {TERMINOS.map((t) => <section key={t.titulo}><h2>{t.titulo}</h2><p>{t.texto}</p></section>)}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Si estuvo sin uso, el servidor tarda en despertarse: se dice, como al abrir el panel (App, CargandoCuenta). */
function Demora() {
  const [demora, setDemora] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setDemora(true), 5000);
    return () => clearTimeout(t);
  }, []);
  return <p className="campo__ayuda" role="status">{demora && "Puede tardar hasta un minuto. No cierres esta pantalla."}</p>;
}
