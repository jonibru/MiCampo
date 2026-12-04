-- Bot: mensajes que quedaron trabados en 'procesando' (RNF-08, RB-22).
--
-- El worker toma un mensaje (app.tomar_mensaje lo pasa a 'procesando') y lo termina en pocos segundos. Si el
-- proceso se corta en el medio (reinicio del servidor, Render que se duerme), el mensaje queda en 'procesando' y,
-- como hay un solo mensaje en proceso por persona, la cola de esa persona se traba para siempre. Esta función los
-- devuelve a la cola pasado un tiempo y deja el paso en la línea de tiempo del mensaje. Como app.tomar_mensaje,
-- la usa solo el worker, sin contexto.

create function app.liberar_mensajes_trabados(p_minutos integer default 10) returns integer
language plpgsql security definer set search_path = ''
as $$
declare
  v_cantidad integer;
begin
  if app.usuario_id() is not null or app.establecimiento_id() is not null then
    raise exception 'los mensajes trabados los libera solo el worker, sin contexto de usuario ni de establecimiento'
      using errcode = '42501';
  end if;
  if p_minutos is null or p_minutos < 1 then
    raise exception 'los minutos tienen que ser 1 o más' using errcode = '22023';
  end if;
  with liberados as (
    update public.mensaje_bot set estado = 'recibido', actualizado_en = now()
    where estado = 'procesando' and actualizado_en < now() - make_interval(mins => p_minutos)
    returning id, establecimiento_id
  )
  insert into public.evento_bot (establecimiento_id, mensaje_id, paso, detalle)
  select establecimiento_id, id, 'error',
         jsonb_build_object('motivo', 'quedó trabado procesándose; vuelve a la cola')
  from liberados;
  get diagnostics v_cantidad = row_count;
  return v_cantidad;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.liberar_mensajes_trabados(integer) to micampo_app;
