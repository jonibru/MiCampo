import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { autenticacionSimulada, autenticacionSupabase, type Autenticacion } from "./auth/autenticacion";
import { crearClienteConsultas } from "./api/consultas";
import { ProveedorSesion } from "./sesion";
import "./estilos.css";

// La API simulada deja entrar con cualquier contraseña: solo existe al desarrollar, nunca en un build de producción.
const simulada = import.meta.env.DEV && import.meta.env.VITE_API_SIMULADA === "1";

async function arrancar() {
  let auth: Autenticacion;
  if (simulada) {
    // Solo para desarrollar: el login simulado acá y la API simulada en el servidor de desarrollo (vite.config.ts,
    // docs/api-panel.md). Nunca en producción.
    const { CUENTAS_PRUEBA } = await import("./api/simulada/estado");
    auth = autenticacionSimulada(CUENTAS_PRUEBA);
  } else {
    const url = import.meta.env.VITE_SUPABASE_URL;
    const clave = import.meta.env.VITE_SUPABASE_ANON_KEY;
    if (!url || !clave) throw new Error("Faltan VITE_SUPABASE_URL y VITE_SUPABASE_ANON_KEY en el .env");
    auth = autenticacionSupabase(url, clave);
  }

  createRoot(document.getElementById("raiz")!).render(
    <StrictMode>
      <ProveedorSesion auth={auth} consultas={crearClienteConsultas()} baseUrl={import.meta.env.VITE_API_URL || undefined}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </ProveedorSesion>
    </StrictMode>,
  );
}

// Si el arranque falla (por ejemplo, falta el .env), se dice en pantalla en vez de dejarla en blanco.
arrancar().catch((e: unknown) => {
  const raiz = document.getElementById("raiz");
  if (raiz) raiz.textContent = `No se pudo abrir el panel: ${e instanceof Error ? e.message : String(e)}`;
});
