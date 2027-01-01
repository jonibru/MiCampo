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
- **Estética (24/12/2026):** el campo dibujado en el encabezado verde monte, fondo claro y tarjetas blancas de borde fino (`.hoja`). El color de cada cultivo va en un punto (`.punto`) o en su parte de una barra, siempre con el nombre al lado. El amarillo queda para "Cargar". El sistema completo (colores, letra, medidas, componentes y qué no hacer) está en [`DESIGN.md`](../DESIGN.md). Colores y medidas solo como variables de `estilos.css`. Los dibujos están en `src/ui/dibujos.tsx`. Al cambiar de pantalla el contenido entra subiendo (`.pantalla-entra`) y lo que se despliega corre su altura (`.plegable`); todo se apaga con "reducir movimiento". Las fuentes se sirven desde la app (`src/fuentes/`, nunca de Google Fonts): Saira para el título de cada pantalla y Archivo para todo lo demás.
- **Flechas:** a la derecha (`.flecha`) si el toque lleva a otra pantalla; hacia abajo (`.plegable__flecha`) si despliega ahí mismo.
- **Celular y compu:** una sola columna hasta 900 px; desde ahí, dos donde hay con qué llenarlas (`.tablero`, `.dos-columnas`, `.inicio__tablero`, `.pasos`), en el mismo orden de lectura. El corte está en `src/ui/pantalla.ts` (`useCompu`).
- **Navegación (RF-43, 24/12/2026):** en el celular, barra de abajo con Inicio, Lotes, Cargar, Historial y Más. En la compu, barra de arriba con Inicio, Lotes, Historial, Lluvias, Calculadora (solo quien ve todo), Más y Cargar. "Cargar" abre labor, orden para el plaguero, lluvia, gasoil que trajeron, compra y silobolsa. Más agrupa trabajo y existencias (órdenes, stock de insumos, silobolsas, gasoil, compras), análisis (comparar lotes, gastos, lluvias), configuración (campos y lotes, valores de referencia, zonas de lluvia) y la cuenta. Cada pantalla abre con `Encabezado` (título y, si depende de una sección o se llegó desde otra pantalla, el botón para volver: en el celular, la flecha de la esquina de arriba a la izquierda).
- **Inicio (27/12/2026):** hectáreas por cultivo, lluvias y gastos (solo quien ve costos), órdenes pendientes, stock en negativo contado por tipo, los tres últimos trabajos y, al final, "Para revisar". En el celular, una columna con lluvia y gasto lado a lado; en la compu, tres columnas. El gasto muestra el % de servicios, insumos y otros solo si suman el total. Una orden se marca como hecha con un toque y se puede deshacer ahí mismo (`pantallas/inicio/OrdenesPendientes.tsx`).
- **Lluvia por zona (1/1/2027):** en Inicio, con dos zonas o más, el acumulado de 30 días de cada una (hasta tres). En Lluvias, última lluvia, 30 o 90 días (`?periodo=`) y la tabla de mediciones. El detalle de una zona (`/lluvias/zona/:id`) suma lo que llovió desde la siembra de cada lote que la usa, solo con lo medido ahí y la general. La cuenta es una sola (`util/lluviaPorZona.ts`) y sale de un pedido del último año (`useLluviaPorZona`).
- **Cargar labor (26/12/2026):** desde el detalle de un lote, "Agregar laboreo" la abre con ese lote elegido (`?lote=`). Con "Cargar en varios lotes" la misma labor queda como una carga por lote, todas o ninguna (`POST /api/labores/varias`): las ha se ven por lote y los totales de insumos o de costo se reparten según ellas, a la vista antes de guardar.
- **Lotes (24/12/2026):** cada campo con sus lotes debajo, por nombre y con los números como números (Lote 2 antes que Lote 10), y se pueden ordenar por actividad (la última labor arriba) o por costo por ha de la campaña (solo quien ve costos; muestra también el total). El filtro y el orden van en la dirección (`?ver=`, `?cultivo=`, `?orden=`).
- **Cuentas de rendimiento (27/12/2026):** `/cuanto-me-deja`, solo para quien ve todo. La calculadora de un cultivo, en un lote (opcional) o en 100 ha: trae el precio, los rindes, la cosecha y el flete del cultivo; las labores y los insumos son los del lote, si ya tiene ese cultivo, o van a mano (`pantallas/margen/Cuentas.tsx`, `util/cuentas.ts`). No guarda nada. El % es lo que deja sobre gastos, cosecha y alquiler.
- **¿Cuánto me deja? (24/12/2026):** los lotes sembrados, en `/cuanto-me-deja/sembrados`, solo para quien ve todo. Se entra desde Inicio, Comparar lotes, Más, la barra de la compu y el detalle de un lote (`pantallas/margen/`).
- **¿Para cuántas ha alcanza? (24/12/2026):** `/cobertura`. Con lo que hay en stock, menos lo que se llevan las órdenes pendientes, y la dosis, dice para cuántas ha da, qué se termina primero y cuánto falta. Es una cuenta (`util/cobertura.ts`): no guarda nada.
- **Comparar lotes (24/12/2026):** `/analisis`. Los del mismo cultivo y campaña: gasto por ha (solo quien ve costos), qué se hizo en cada uno y la lluvia desde la siembra.
- **Números como texto:** mm, ha e importes viajan y se formatean como texto (`util/numeros.ts`), nunca como número de coma flotante.
- **Fechas de Argentina:** `util/fechas.ts`. "Hoy" lo decide el backend al guardar.
- **Revisar y guardar:** toda carga pasa primero por `.../revisar` (mismos avisos que el bot) y después se guarda.
- **Cargas sin duplicados:** una carga nunca se reintenta sola y el botón frena el doble toque.
- **Caché en memoria y en el celular:** frescura de 30 s para cargas, 5 min para configuración y 30 min para catálogo. Se vuelve a pedir al volver a la pestaña y después de cada carga o anulación. Lo que se vio también se guarda en el celular (`src/api/guardado.ts`, `localStorage`, por persona, hasta 7 días): al abrir se muestra al instante y se actualiza atrás, con la línea "Datos de… · actualizando…" (`src/ui/DatosGuardados.tsx`); sin señal se ven esos datos en vez de un error. Al salir o entrar otra cuenta se borra. Ante un 403 `sin_acceso` (baja) se borra del celular y la pantalla se tapa en todas las pestañas, sin guardar nada más hasta que un `/api/yo` pedido después responda que la persona tiene acceso; la memoria se borra cuando `/api/yo` confirma la baja o no puede contestar. La respuesta de una carga pedida desde otra cuenta o antes de un corte no se escribe en la caché; si no fue una baja, lo editado se vuelve a pedir. El service worker no guarda nada de `/api`.
- **Silobolsas (RN-33, 23/12/2026):** se cargan desde "Cargar" y se ven en Más → Silobolsas, con el total por grano. El dueño y el encargado hacen lo mismo; no llevan importes. Dónde está se elige siempre (la casa es una opción más) y el lote de origen es opcional.
- **Órdenes para el plaguero (23/12/2026):** se arman desde "Cargar" y se ven en Más → Órdenes. La cuenta de cada tachada se hace mientras se escribe (`util/tachadas.ts`), con los mismos casos de prueba que el backend. Se guarda sin revisión, porque no mueve stock; "Marcar como hecha" carga la labor con un solo toque, con los datos de la orden y fecha de hoy; los avisos de stock se muestran después. Cada insumo se carga en su propia pestaña (`pantallas/ordenes/DialogoInsumo.tsx`): se elige de la lista o por el nombre, se pone la dosis y entra con "Confirmar insumo". El tanque y el caldo se cargan en Valores de referencia.
- **Permisos por rol (RB-18):** el backend no manda lo que el rol no puede ver; el panel además lo oculta según `visibilidad` (`puedeVerCostos`, `puedeVerTodo` en `sesion.tsx`).
- **Acceso (RF-23)**. Sin sesión, cualquier dirección muestra Ingresar y al entrar se conserva el destino. Abajo, "¿Tenés una invitación? Crear cuenta" lleva a `/crear-cuenta`. El alta requiere una invitación de un solo uso. El panel valida los seis campos en `src/auth/alta.ts` y la API vuelve a validarlos. Si cambia el texto de `src/terminos.ts`, cambia la versión ahí y en el backend. Inicio muestra `src/ui/ActivarWhatsApp.tsx` hasta verificar el celular.
- **Todo con tests:** cada pantalla tiene los suyos en `tests/`, con los criterios de aceptación de las HU como casos.

## Estructura

- `src/api/`: cliente, tipos del contrato, consultas por módulo y `simulada/` (la API de mentira).
- `src/auth/`: login (Supabase o simulado).
- `src/pantallas/`: una por sección.
- `src/ui/`: piezas comunes (avisos, diálogo, encabezado de pantalla, íconos, dibujos).
- `src/fuentes/`: las fuentes Archivo y Saira, con sus licencias (OFL).
- `tests/`: `preparar.ts` fija la fecha (3/12/2026) y levanta la simulada; `abrir.tsx` abre el panel como dueño, encargado o sin sesión; `datos.ts` suma órdenes y siembras de prueba y pasa a la pantalla de la compu.
