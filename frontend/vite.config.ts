/// <reference types="vitest/config" />
import { defineConfig, loadEnv, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

/**
 * La API simulada (src/api/simulada) corre en el servidor de desarrollo: responde a /api/* con los mismos handlers que
 * usan los tests. Así funciona desde cualquier navegador, también el del celular por http (un service worker no se
 * registra con un certificado de prueba ni sin https). Solo existe con `vite` (desarrollo), nunca en un build.
 */
function apiSimulada(): Plugin {
  return {
    name: "api-simulada",
    apply: "serve",
    configureServer(servidor) {
      servidor.middlewares.use(async (req, res, siguiente) => {
        if (!req.url?.startsWith("/api/")) return siguiente();
        try {
          const { handlers } = await servidor.ssrLoadModule("/src/api/simulada/handlers.ts");
          const { getResponse } = await import("msw");
          const trozos: Buffer[] = [];
          for await (const t of req) trozos.push(t as Buffer);
          const encabezados = new Headers();
          for (const [k, v] of Object.entries(req.headers)) if (typeof v === "string") encabezados.set(k, v);
          const conCuerpo = req.method !== "GET" && req.method !== "HEAD";
          const pedido = new Request(`http://${req.headers.host}${req.url}`, {
            method: req.method, headers: encabezados, body: conCuerpo ? Buffer.concat(trozos) : undefined,
          });
          const respuesta = await getResponse(handlers, pedido);
          res.statusCode = respuesta?.status ?? 404;
          respuesta?.headers.forEach((valor: string, clave: string) => res.setHeader(clave, valor));
          res.end(respuesta ? Buffer.from(await respuesta.arrayBuffer()) : undefined);
        } catch (e) {
          res.statusCode = 500;
          res.end(String(e));
        }
      });
    },
  };
}

// `npm run dev:celular` (modo "celular"): para probar desde el celular en la misma red Wi-Fi, por http.
export default defineConfig(({ mode }) => {
  const celular = mode === "celular";
  const simulada = loadEnv(mode, process.cwd(), "VITE_").VITE_API_SIMULADA === "1";
  return {
  server: celular ? { host: true } : undefined,
  plugins: [
    ...(simulada ? [apiSimulada()] : []),
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["favicon-48.png", "apple-touch-icon.png"],
      manifest: {
        name: "Mi Campo",
        short_name: "Mi Campo",
        description: "Gestión del campo: lluvias, labores, compras y stock.",
        lang: "es-AR",
        start_url: "/",
        display: "standalone",
        background_color: "#16391f",
        theme_color: "#16391f",
        // MiC: el logo cuadrado. "maskable" lleva margen para que Android lo recorte en círculo sin cortar las letras.
        icons: [
          { src: "icono-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
          { src: "icono-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
          { src: "icono-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        // RNF-20: red primero. Con internet siempre baja la versión nueva; lo guardado solo se usa sin conexión.
        // No se precachea nada: el service worker no puede servir una versión vieja si hay red.
        globPatterns: [],
        navigateFallback: null,
        runtimeCaching: [
          {
            urlPattern: ({ request, url }) =>
              url.origin === self.location.origin && !url.pathname.startsWith("/api/") &&
              ["document", "script", "style", "image", "font", "manifest"].includes(request.destination),
            handler: "NetworkFirst",
            // Sin tiempo límite: con señal lenta se espera la red. Lo guardado se usa solo si el pedido falla.
            options: { cacheName: "app" },
          },
        ],
      },
    }),
  ],
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/preparar.ts"],
    globals: false,
    css: false,
    // Un test colgado falla rápido en vez de trabar la corrida.
    testTimeout: 10_000,
  },
  };
});
