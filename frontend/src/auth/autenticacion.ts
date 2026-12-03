import { createClient, type SupabaseClient } from "@supabase/supabase-js";

/**
 * El login va detrás de esta interfaz: en producción, Supabase Auth (contraseñas, confirmación de email,
 * recuperación y vencimiento de sesión, RNF-19); para desarrollar y testear, una simulada.
 * Supabase solo se usa para entrar: los datos siempre van por la API del backend.
 */
export interface Autenticacion {
  token(): Promise<string | null>;
  entrar(email: string, clave: string): Promise<void>;
  salir(): Promise<void>;
  /** Avisa cada vez que se entra o se sale. Devuelve la función para dejar de escuchar. */
  escuchar(alCambiar: (haySesion: boolean) => void): () => void;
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
    async entrar(email, clave) {
      const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password: clave });
      if (error) throw new ErrorLogin(mensajeLogin(error));
    },
    async salir() {
      await supabase.auth.signOut();
    },
    escuchar(alCambiar) {
      const { data } = supabase.auth.onAuthStateChange((_evento, sesion) => alCambiar(sesion !== null));
      return () => data.subscription.unsubscribe();
    },
  };
}

/**
 * Login simulado: acepta los emails de las cuentas de prueba de la API simulada con cualquier contraseña de
 * 8 caracteres o más. El token dice quién es, y la API simulada lo usa para saber el rol.
 */
export function autenticacionSimulada(cuentas: Record<string, string>, inicial: string | null = null): Autenticacion {
  let token: string | null = inicial;
  const oyentes = new Set<(haySesion: boolean) => void>();
  const avisar = () => oyentes.forEach((o) => o(token !== null));
  return {
    async token() {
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
