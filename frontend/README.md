# Panel web

PWA instalable en el celular (RF-32): consulta, corrección y carga manual. Usa las mismas operaciones y validaciones que el bot, a través de la API del backend. El contrato está en [`docs/api-panel.md`](../docs/api-panel.md).

## Stack

Vite + React + TypeScript · TanStack Query (datos y caché) · supabase-js solo para el login · vite-plugin-pwa (red primero, RNF-20) · Vitest + Testing Library + MSW (tests y API simulada).

## Correr

```bash
cd frontend
npm install
cp .env.example .env      # con VITE_API_SIMULADA=1 no hace falta backend ni Supabase
npm run dev               # http://localhost:5173
npm run dev:celular       # http://<IP-de-la-compu>:5173, para abrirlo desde el celular en la misma Wi-Fi
npm test                  # todos los tests
npm run build             # verifica tipos y arma dist/ (sitio estático)
```

La API simulada corre en el servidor de desarrollo (`vite.config.ts`), sin service worker: funciona también desde el celular por http. Su estado vive en el servidor: se mantiene al recargar y vuelve al inicial al reiniciar `npm run dev`. Se entra con `dueno@prueba.com` o `encargado@prueba.com` y cualquier contraseña de 8 caracteres o más. `baja@prueba.com` muestra el acceso dado de baja. Para probar Crear cuenta, el código es `CAMP-7878-WXYZ` (sirve una vez por arranque).

## Reglas del panel

- **Fácil en el campo:** letras grandes (base de 17 px, ningún texto menor a 14 px), botones de 52 px de alto o más, contraste AA y foco visible sobre cualquier fondo. Se prueba a 360 px de ancho.
- **Estética ("Desde arriba", 23/12/2026):** el campo visto desde el aire. Una franja verde con el título claro arriba, fondo salvia, hojas blancas (`.hoja`), cada lote como una parcela con los surcos del color de su cultivo (`.surco`), caminos de tierra clara entre los lotes de un campo y amarillo para la acción principal. El sistema completo (colores, letra, medidas, componentes y qué no hacer) está en [`DESIGN.md`](../DESIGN.md). Colores y medidas solo como variables de `estilos.css`. Al cambiar de pantalla el contenido entra subiendo (`.pantalla-entra`) y lo que se despliega corre su altura (`.plegable`); todo se apaga con "reducir movimiento". Las fuentes se sirven desde la app (`src/fuentes/`, nunca de Google Fonts): Archivo para leer, Montserrat para los títulos y Saira solo para el nombre del establecimiento.
- **Flechas:** a la derecha (`.flecha`) si el toque lleva a otra pantalla; hacia abajo (`.plegable__flecha`) si despliega ahí mismo.
- **Celular y compu:** una sola columna hasta 1100 px; desde ahí, dos donde hay con qué llenarlas (`.tablero`, `.dos-columnas`, `.inicio__tablero`, `.pasos`), en el mismo orden de lectura.
- **Navegación (RF-43, 15/12/2026):** barra de abajo con Inicio, Lotes, Historial y Más, y botón flotante "+ Cargar" (labor, lluvia, gasoil que trajeron y compra de insumos o gasoil). En Más: gastos, productos y stock, compras, gasoil (lo que queda a favor y su historial), valores de referencia, campos y lotes y la cuenta (Salir). Historial abre en las cargas de los últimos 30 días por día, cada una ampliable, con filtros por tipo, lote, persona y fechas, y el calendario de lluvias para desplegar abajo. Cada pantalla abre con `Encabezado` (título y, si depende de una sección, el enlace para volver).
- **Números como texto:** mm, ha e importes viajan y se formatean como texto (`util/numeros.ts`), nunca como número de coma flotante.
- **Fechas de Argentina:** `util/fechas.ts`. "Hoy" lo decide el backend al guardar.
- **Revisar y guardar:** toda carga pasa primero por `.../revisar` (mismos avisos que el bot) y después se guarda.
- **Cargas sin duplicados:** una carga nunca se reintenta sola y el botón frena el doble toque.
- **Caché en memoria y en el celular:** frescura de 30 s para cargas, 5 min para configuración y 30 min para catálogo. Se vuelve a pedir al volver a la pestaña y después de cada carga o anulación. Lo que se vio también se guarda en el celular (`src/api/guardado.ts`, `localStorage`, por persona, hasta 7 días): al abrir se muestra al instante y se actualiza atrás, con la línea "Datos de… · actualizando…" (`src/ui/DatosGuardados.tsx`); sin señal se ven esos datos en vez de un error. Al salir o entrar otra cuenta se borra. El service worker no guarda nada de `/api`.
- **Silobolsas (RN-33, 23/12/2026):** se cargan desde "+ Cargar" y se ven en Más → Silobolsas, con el total por grano. El dueño y el encargado hacen lo mismo; no llevan importes. Dónde está se elige siempre (la casa es una opción más) y el lote de origen es opcional.
- **Órdenes para el plaguero (23/12/2026):** se arman desde "+ Cargar" y se ven en Más → Órdenes. La cuenta de cada tachada se hace mientras se escribe (`util/tachadas.ts`), con los mismos casos de prueba que el backend. Se guarda sin revisión, porque no mueve stock; "Marcar como hecha" carga la labor con un solo toque, con los datos de la orden y fecha de hoy; los avisos de stock se muestran después. Cada insumo se carga en su propia pestaña (`pantallas/ordenes/DialogoInsumo.tsx`): se elige de la lista o por el nombre, se pone la dosis y entra con "Confirmar insumo". El tanque y el caldo se cargan en Valores de referencia.
- **Permisos por rol (RB-18):** el backend no manda lo que el rol no puede ver; el panel además lo oculta según `visibilidad` (`puedeVerCostos`, `puedeVerTodo` en `sesion.tsx`).
- **Crear cuenta (RF-23):** `/crear-cuenta`, sin sesión, enlazada desde Entrar. El texto de los términos está en `src/terminos.ts`: si cambia una palabra, cambia la versión, ahí y en el backend. La tarjeta para activar el WhatsApp (`src/ui/ActivarWhatsApp.tsx`) sale en Inicio mientras falte.
- **Todo con tests:** cada pantalla tiene los suyos en `tests/`, con los criterios de aceptación de las HU como casos.

## Estructura

- `src/api/`: cliente, tipos del contrato, consultas por módulo y `simulada/` (la API de mentira).
- `src/auth/`: login (Supabase o simulado).
- `src/pantallas/`: una por sección.
- `src/ui/`: piezas comunes (avisos, diálogo, encabezado de pantalla, íconos).
- `src/fuentes/`: las fuentes Archivo, Montserrat y Saira, con sus licencias (OFL).
- `tests/`: `preparar.ts` fija la fecha (3/12/2026) y levanta la simulada; `abrir.tsx` abre el panel como dueño, encargado o sin sesión.
