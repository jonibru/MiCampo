import { createClient, isAuthRetryableFetchError, type Session, type SupabaseClient } from "@supabase/supabase-js";

/** De quién es una sesión y de qué ingreso: renovar el token no cambia ninguno; salir y volver a entrar, sí. */
export interface Sesion {
  usuario: string;
  ingreso: string;
}

/** Un token con la sesión de la que salió, leídos del mismo resultado. */
export interface Credencial extends Sesion {
  token: string;
}

/**
 * El login va detrás de esta interfaz: en producción, Supabase Auth (contraseñas, confirmación de email,
 * recuperación y vencimiento de sesión, RNF-19); para desarrollar y testear, una simulada.
 * Supabase solo se usa para entrar: los datos siempre van por la API del backend.
 */
export interface Autenticacion {
  token(): Promise<Credencial | null>;
  /** Id de quien tiene la sesión (el de Supabase Auth), o null sin sesión. */
  usuario(): Promise<string | null>;
  /**
   * La sesión guardada en el aparato en este momento, leída sin red ni espera; null si no hay. Ya refleja lo que hizo
   * otra pestaña aunque su aviso todavía no haya llegado.
   */
  sesionAhora(): Sesion | null;
  /**
   * Pide un token nuevo a Supabase (cuando el backend rechazó el que había). null si la sesión ya no se puede
   * renovar (venció o la cerraron); sin señal, lanza un error: eso no es perder la sesión.
   */
  renovar(): Promise<Credencial | null>;
  entrar(email: string, clave: string): Promise<void>;
  /** Cierra la sesión de este aparato. Las de otros celulares o computadoras siguen abiertas (decisión del 3/12). */
  salir(): Promise<void>;
  /**
   * Avisa cada vez que cambia quién tiene la sesión: al entrar, al salir y cuando otra pestaña del mismo navegador
   * entra con otra cuenta. Devuelve la función para dejar de escuchar.
   */
  escuchar(alCambiar: (usuario: string | null) => void): () => void;
}

export class ErrorLogin extends Error {}

function mensajeLogin(error: { message?: string; code?: string }): string {
  const codigo = error.code ?? "";
  if (codigo === "invalid_credentials" || /invalid login/i.test(error.message ?? "")) return "El email o la contraseña no coinciden.";
  if (codigo === "email_not_confirmed") return "Todavía no confirmaste el email. Buscá el correo que te mandamos.";
  if (codigo === "over_request_rate_limit" || codigo === "over_email_send_rate_limit") return "Demasiados intentos. Esperá unos minutos.";
  return "No se pudo entrar. Revisá la señal y probá de nuevo.";
}

/** El `session_id` del token de Supabase: uno por ingreso, el mismo al renovar. Vacío si el token no lo trae. */
function ingresoDe(token: unknown): string {
  try {
    const datos = String(token).split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const id = (JSON.parse(atob(datos)) as { session_id?: unknown }).session_id;
    return typeof id === "string" ? id : "";
  } catch {
    return "";
  }
}

const credencialDe = (s: Session): Credencial => ({ token: s.access_token, usuario: s.user.id, ingreso: ingresoDe(s.access_token) });

/**
 * La sesión guardada en este aparato, aunque su token haya vencido. Se lee directo: supabase-js, si no puede renovar
 * el token, dice "sin sesión" aunque la sesión siga guardada.
 */
function sesionGuardada(clave: string): Sesion | null {
  try {
    const guardada = JSON.parse(localStorage.getItem(clave) ?? "null") as
      | { access_token?: unknown; refresh_token?: unknown; user?: { id?: unknown } }
      | null;
    if (!guardada || typeof guardada.refresh_token !== "string" || typeof guardada.user?.id !== "string") return null;
    return { usuario: guardada.user.id, ingreso: ingresoDe(guardada.access_token) };
  } catch {
    return null;
  }
}

export function autenticacionSupabase(url: string, clavePublica: string): Autenticacion {
  // La misma clave que supabase-js usa por defecto (las sesiones ya abiertas siguen valiendo), dicha acá para poder
  // leer la sesión guardada.
  const claveGuardada = `sb-${new URL(url).hostname.split(".")[0]}-auth-token`;
  const supabase: SupabaseClient = createClient(url, clavePublica, {
    auth: { persistSession: true, autoRefreshToken: true, storageKey: claveGuardada },
  });
  return {
    async token() {
      const { data } = await supabase.auth.getSession();
      return data.session ? credencialDe(data.session) : null;
    },
    async usuario() {
      const { data, error } = await supabase.auth.getSession();
      if (data.session) return data.session.user.id;
      // Al abrir el panel con el token vencido (el celular estuvo dormido más de una hora) y sin señal, la renovación
      // falla por red pero la sesión sigue guardada: es de la persona. No se la manda a Entrar (decisión del 3/12);
      // el primer pedido avisa la falta de conexión y, con señal, se renueva solo.
      if (isAuthRetryableFetchError(error)) return sesionGuardada(claveGuardada)?.usuario ?? null;
      return null;
    },
    sesionAhora: () => sesionGuardada(claveGuardada),
    async renovar() {
      const { data, error } = await supabase.auth.refreshSession();
      if (data.session) return credencialDe(data.session);
      if (isAuthRetryableFetchError(error)) throw new Error("No se pudo renovar la sesión: sin conexión con Supabase.");
      return null;
    },
    async entrar(email, clave) {
      const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password: clave });
      if (error) throw new ErrorLogin(mensajeLogin(error));
    },
    async salir() {
      // "local": revoca en Supabase solo la sesión de este aparato. La opción por defecto ("global") cerraba la
      // sesión de la persona en todos sus aparatos: salir en la computadora la sacaba del celular.
      await supabase.auth.signOut({ scope: "local" });
    },
    escuchar(alCambiar) {
      const { data } = supabase.auth.onAuthStateChange((evento, sesion) => {
        // El aviso inicial repite lo que ya dice usuario(), pero sin señal trae "sin sesión" aunque haya una guardada.
        if (evento === "INITIAL_SESSION") return;
        alCambiar(sesion?.user.id ?? null);
      });
      return () => data.subscription.unsubscribe();
    },
  };
}

async function cuentaCreada(email: string): Promise<string | null> {
  const token = `sim:${email}`;
  const r = await fetch(new URL("/api/yo", window.location.origin), { headers: { Authorization: `Bearer ${token}` } });
  return r.ok ? token : null;
}

/**
 * Login simulado: acepta los emails de las cuentas de prueba de la API simulada con cualquier contraseña de
 * 8 caracteres o más. El token dice quién es, y la API simulada lo usa para saber el rol. Una cuenta creada en la API
 * simulada tiene el token "sim:<email>": se reconoce preguntándole a ella.
 */
export function autenticacionSimulada(cuentas: Record<string, string>, inicial: string | null = null): Autenticacion {
  // En la simulada el token identifica a la persona: sirve de id de usuario.
  let token: string | null = inicial;
  let ingreso = 1;
  const sesion = (): Sesion | null => (token === null ? null : { usuario: token, ingreso: String(ingreso) });
  const credencial = (): Credencial | null => (token === null ? null : { token, usuario: token, ingreso: String(ingreso) });
  const oyentes = new Set<(usuario: string | null) => void>();
  const avisar = () => oyentes.forEach((o) => o(token));
  return {
    async token() {
      return credencial();
    },
    async usuario() {
      return token;
    },
    sesionAhora: sesion,
    async renovar() {
      return credencial();
    },
    async entrar(email, clave) {
      const limpio = email.trim().toLowerCase();
      const t = cuentas[limpio] ?? (await cuentaCreada(limpio));
      if (!t || clave.length < 8) throw new ErrorLogin("El email o la contraseña no coinciden.");
      token = t;
      ingreso++;
      avisar();
    },
    async salir() {
      token = null;
      avisar();
    },
    escuchar(alCambiar) {
      oyentes.add(alCambiar);
      return () => oyentes.delete(alCambiar);
    },
  };
}
