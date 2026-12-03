/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icono.svg"],
      manifest: {
        name: "Mi Campo",
        short_name: "Mi Campo",
        description: "Gestión del campo: lluvias, labores, compras y stock.",
        lang: "es-AR",
        start_url: "/",
        display: "standalone",
        background_color: "#ffffff",
        theme_color: "#2e7d32",
        icons: [{ src: "icono.svg", sizes: "any", type: "image/svg+xml", purpose: "any maskable" }],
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
            options: { cacheName: "app", networkTimeoutSeconds: 10 },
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
});
