# Intérprete de respuestas en contexto (bot)

Aprobado por el equipo el 14/12/2026 (opción 2).

## Para qué

Que el bot no se trabe cuando la respuesta a una pregunta no tiene la forma esperada ("Glifosato 66, pero lo compré a 4 dólares", "el lote Sánchez 1 es el lote 1 del campo Sánchez"), sin sumar llamadas al modelo y bajando las vueltas de mensajes. En las pruebas del 13/12 la transcripción fue correcta; lo que falló fue interpretar la respuesta sin saber qué se había preguntado.

## Objetivos

- El modelo, cuando interpreta una respuesta, ve **la pregunta que hizo el bot** (con la lista numerada, si la hubo).
- Devuelve, además de los datos, una **acción de una lista cerrada**: `responde`, `cancelar`, `ayuda`, `no_se_entiende`, y el **número de opción** elegido si la pregunta tenía lista.
- **Sin vueltas infinitas:** a la segunda respuesta seguida sin avance, un único mensaje con lo que tiene, lo que falta y la salida (Cancelar o el panel). No se repite la misma pregunta.
- **Ayuda fija:** "¿qué puedo cargar?" recibe un texto fijo con lo que el bot hace.

## No objetivos

- El modelo no escribe respuestas ni guarda nada; el "Sí" sigue siendo por reglas (RB-05, RB-07, RB-09).
- No se agregan llamadas al modelo: es la misma llamada de corrección de hoy, con unos 200 tokens más de entrada.
- No es charla libre (RB-27).

## Enfoques considerados

1. Solo más reglas: barato pero no cubre las formas reales de hablar.
2. **Intérprete en contexto (elegido):** mismo costo por llamada, menos mensajes, dentro del diseño.
3. Bot conversacional libre: choca con RB-27, más caro y menos predecible.

## Cómo

- `mensaje_bot.borrador` guarda el texto de la última pregunta (`pregunta`) y las respuestas seguidas sin avance (`intentos`).
- `ModeloLenguaje.extraer(tipo, texto, actual, pregunta=None)`: con `pregunta`, el contenido lleva la pregunta y el esquema suma `accion` (obligatoria) y `opcion` (entero, opcional). Sube `VERSION_PROMPT`.
- Worker, en una corrección:
  - `cancelar` → cancela la carga como el botón.
  - `ayuda` → texto fijo de ayuda para esa pregunta y se repite la pregunta (cuenta como intento).
  - `opcion` con una pregunta de lista → se aplica como si hubiera respondido ese número (`respuesta_directa`), y lo demás que dijo (un precio, una dosis) como corrección.
  - Sin cambios → `intentos + 1`. Con 1: "No te entendí" + la pregunta (como hoy). Con 2 o más: mensaje de salida con el resumen, lo que falta y el botón Cancelar.
- Clasificador: intención nueva `ayuda` → texto fijo `AYUDA`, sin más llamadas.

## Queda al implementador

Textos exactos (cortos, rioplatenses), dónde se resetea `intentos` (cada vez que cambia la pregunta o los datos) y los tests de cada caso con el modelo falso.
