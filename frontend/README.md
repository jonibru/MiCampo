# Panel web

PWA instalable en el celular (RF-32): consulta, correcciÃ³n y carga manual. Usa las mismas operaciones y validaciones que el bot, a travÃ©s de la API del backend. El contrato estÃ¡ en [`docs/api-panel.md`](../docs/api-panel.md).

## Stack

Vite + React + TypeScript Â· TanStack Query (datos y cachÃ©) Â· supabase-js solo para el login Â· vite-plugin-pwa (red primero, RNF-20) Â· Vitest + Testing Library + MSW (tests y API simulada).

## Correr

```bash
cd frontend
npm install
cp .env.example .env      # con VITE_API_SIMULADA=1 no hace falta backend ni Supabase
npm run dev               # http://localhost:5173
npm run dev:celular       # https://<IP-de-la-compu>:5173, para abrirlo desde el celular en la misma Wi-Fi
npm test                  # todos los tests
npm run build             # verifica tipos y arma dist/ (sitio estÃ¡tico)
```

Con la API simulada se entra con `dueno@prueba.com` o `encargado@prueba.com` y cualquier contraseÃ±a de 8 caracteres o mÃ¡s. `baja@prueba.com` muestra el acceso dado de baja.

## Reglas del panel

- **FÃ¡cil en el campo:** letras grandes (base de 20 px), botones de 52 px de alto o mÃ¡s, navegaciÃ³n abajo, minimalista, verde y amarillo sobre blanco.
- **NÃºmeros como texto:** mm, ha e importes viajan y se formatean como texto (`util/numeros.ts`), nunca como nÃºmero de coma flotante.
- **Fechas de Argentina:** `util/fechas.ts`. "Hoy" lo decide el backend al guardar.
- **Revisar y guardar:** toda carga pasa primero por `.../revisar` (mismos avisos que el bot) y despuÃ©s se guarda.
- **Cargas sin duplicados:** una carga nunca se reintenta sola y el botÃ³n frena el doble toque.
- **CachÃ© solo en memoria:** frescura de 30 s para cargas, 5 min para configuraciÃ³n y 30 min para catÃ¡logo. Se vuelve a pedir al volver a la pestaÃ±a y despuÃ©s de cada carga o anulaciÃ³n, y se borra al salir. El service worker no guarda nada de `/api`.
- **Permisos por rol (RB-18):** el backend no manda lo que el rol no puede ver; el panel ademÃ¡s lo oculta segÃºn `visibilidad` (`puedeVerCostos`, `puedeVerTodo` en `sesion.tsx`).
- **Todo con tests:** cada pantalla tiene los suyos en `tests/`, con los criterios de aceptaciÃ³n de las HU como casos.

## Estructura

- `src/api/`: cliente, tipos del contrato, consultas por mÃ³dulo y `simulada/` (la API de mentira).
- `src/auth/`: login (Supabase o simulado).
- `src/pantallas/`: una por secciÃ³n.
- `src/ui/`: piezas comunes (avisos, diÃ¡logo).
- `tests/`: `preparar.ts` fija la fecha (3/12/2026) y levanta la simulada; `abrir.tsx` abre el panel como dueÃ±o, encargado o sin sesiÃ³n.
