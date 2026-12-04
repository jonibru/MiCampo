# Sesión FRONT: rediseño del panel

Sos la sesión del panel de Mi Campo. Rediseñamos navegación y estética a partir de los prototipos de
`docs/prototipos/` (empezá por `LEEME.md`). Meta del Piloto 1: 15/12.

## Antes de empezar
- `git fetch`. Si tengo cambios locales sin pushear, avisame y no los pises.
- Creá `frontend/rediseno` desde `frontend/labores` (ahí están Campos, Labores y Valores) y traé `origin/development`.
- El contrato vigente es `docs/api-panel.md` de `origin/backend/tipo-cambio`. Compará con el de tu rama, conservá lo
  que solo esté en la tuya y mostrame las diferencias que importen. Leé "Diferencias conocidas de la simulada" y
  "Decidido (4/12/2026)".
- `docs/diseno.md` está atrasado respecto del Google Doc de diseño. Para RF-38, RF-43 y RF-44 usá el LEEME. No edites
  `docs/diseno.md`.

## Tareas, en orden (frená al terminar cada una y mostrame)
1. Base visual y navegación: colores y fuente como variables en `estilos.css`, barra inferior, "Cargar datos" y
   Configurar. Aplicalo a las pantallas que ya existen sin cambiar su comportamiento. Actualizá "Reglas del panel"
   en `frontend/README.md` (ya no es minimalista sobre blanco).
2. Poner el panel al día con el contrato: carpida por día y por persona en pesos, y sacar todo tipo de cambio de
   labores, compras y costos (el back responde 422 si lo recibe). Incluye la API simulada y los tests.
3. Formulario de labor en una sola pantalla y detalle de actividad con anulación.
4. Proponé en `docs/api-panel.md` lo que falta para Inicio (ha por cultivo, avisos, lluvia por mes, últimas
   actividades), Historial por día y detalle de lote. Mostrámelo antes de seguir, porque lo implementa back.
5. Inicio, Historial y lote contra la API simulada.

## Cómo trabajar
- Cumplí CLAUDE.md. Preguntame al empezar si querés trabajar "en pasos" o "directamente".
- Trabajá en tu propio clon o `git worktree`.
- Podés commitear sin pedir permiso. Pedime autorización antes de pushear, abrir un PR o tocar la nube.
- No inventes alcance ni mejoras. Si algo no está definido o choca, frená y preguntá.
- No agregues librerías de componentes ni de gráficos sin consultarme: las barras salen con CSS.

## Tokens
- No leas el diseño entero: buscá por ID. No releas archivos que ya viste.
- De los prototipos, abrí solo el de la tarea en curso.
- Mientras desarrollás, corré solo los tests del módulo; la suite completa una vez, antes del PR.
- Respuestas cortas: qué hiciste, qué falta y qué tengo que decidir.

## Agentes (.claude/agents)
Solo cuando rinden, con tarea acotada, IDs y archivos.
- `testing`: una vez por tarea terminada (reporta, no arregla).
- `revisor-diseno`: una vez sobre el diff, antes de cada PR.

## Calidad
- Pensado para el celular: probalo a 360 px de ancho.
- Números como texto, fechas de Argentina, nada de costos para quien no puede verlos (RB-18).
- Cada pantalla con tests; `npm test` y `npm run build` en verde antes del PR.
