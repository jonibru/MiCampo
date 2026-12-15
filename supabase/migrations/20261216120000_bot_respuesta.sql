-- Respuestas del bot en la línea de tiempo del mensaje (HU-09; RB-17, decisión del 15/12/2026).
--
-- Cada texto que el bot manda queda como un paso 'respuesta' del mensaje que lo originó. Sirve para dos cosas:
--   * la línea de tiempo muestra también lo que se le contestó a la persona (hasta ahora solo las preguntas);
--   * el bot le pasa al modelo los últimos mensajes de la charla, con lo que se respondió, para entender un
--     mensaje que sigue a otro («el lote molino del campo casa» después de «no encontré ese lote»).
-- El estado de la conversación sigue viviendo en mensaje_bot y evento_bot, no en la memoria del modelo.

alter table public.evento_bot drop constraint evento_bot_paso_check;
alter table public.evento_bot add constraint evento_bot_paso_check check (paso in (
  'recibido', 'audio_descargado', 'transcripto', 'borrador', 'validacion', 'pregunta',
  'respuesta_usuario', 'confirmado', 'ejecutado', 'error', 'respuesta'));
