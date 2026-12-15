import { createClient, isAuthRetryableFetchError, type SupabaseClient } from "@supabase/supabase-js";

/**
 * El login va detrás de esta interfaz: en producción, Supabase Auth (contraseñas, confirmación de email,
 * recuperación y vencimiento de sesión, RNF-19); para desarrollar y testear, una simulada.
 * Supabase solo se usa para entrar: los datos siempre van por la API del backend.
 */
export interface Autenticacion {
  token(): Promise<string | null>;
  /** Id de quien tiene la sesión (el de Supabase Auth), o null sin sesión. */
  usuario(): Promise<string | null>;
  /**
   * Pide un token nuevo a Supabase (cuando el backend rechazó el que había). null si la sesión ya no se puede
   * renovar (venció o la cerraron); sin señal, lanza un error: eso no es perder la sesión.
   */
  renovar(): Promise<string | null>;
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

export function autenticacionSupabase(url: string, clavePublica: string): Autenticacion {
  const supabase: SupabaseClient = createClient(url, clavePublica, {
    auth: { persistSession: true, autoRefreshToken: true },
  });
  return {
    async token() {
      const { data } = await supabase.auth.getSession();
      return data.session?.access_token ?? null;
    },
    async usuario() {
      const { data } = await supabase.auth.getSession();
      return data.session?.user.id ?? null;
    },
    async renovar() {
      const { data, error } = await supabase.auth.refreshSession();
      if (data.session) return data.session.access_token;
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
      const { data } = supabase.auth.onAuthStateChange((_evento, sesion) => alCambiar(sesion?.user.id ?? null));
      return () => data.subscription.unsubscribe();
    },
  };
}

/**
 * Login simulado: acepta los emails de las cuentas de prueba de la API simulada con cualquier contraseña de
 * 8 caracteres o más. El token dice quién es, y la API simulada lo usa para saber el rol.
 */
export function autenticacionSimulada(cuentas: Record<string, string>, inicial: string | null = null): Autenticacion {
  // En la simulada el token identifica a la persona: sirve de id de usuario.
  let token: string | null = inicial;
  const oyentes = new Set<(usuario: string | null) => void>();
  const avisar = () => oyentes.forEach((o) => o(token));
  return {
    async token() {
      return token;
    },
    async usuario() {
      return token;
    },
    async renovar() {
      return token;
    },
    async entrar(email, clave) {
      const t = cuentas[email.trim().toLowerCase()];
      if (!t || clave.length < 8) throw new ErrorLogin("El email o la contraseña no coinciden.");
      token = t;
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
