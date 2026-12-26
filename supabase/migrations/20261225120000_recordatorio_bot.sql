-- Recordatorio de lo que quedó sin confirmar (RB-22, decisión del 25/12/2026).
--
-- El vencimiento de una pregunta solo se mira cuando la persona vuelve a escribir: el 19/12 una siembra quedó sin
-- confirmar y nadie se enteró. Ahora el worker busca cada minuto las preguntas sin responder y manda un recordatorio.
--
-- Los plazos los decide el backend al preguntar (una carga: a los 30 minutos, vence a las 3 horas; anular o corregir: a
-- los 10, vence a los 30) y quedan en mensaje_bot.borrador: "recordar_en", que se saca al recordar, y "vence_en". El
-- estado sigue en la base: un reinicio del servicio no lo pierde ni lo repite.

-- El paso nuevo en la línea de tiempo del mensaje (HU-09).
alter table public.evento_bot drop constraint evento_bot_paso_check;
alter table public.evento_bot add constraint evento_bot_paso_check check (paso in (
  'recibido', 'audio_descargado', 'transcripto', 'borrador', 'validacion', 'pregunta',
  'respuesta_usuario', 'confirmado', 'ejecutado', 'error', 'respuesta', 'en_espera', 'recordatorio'));

-- Las preguntas sin responder son muy pocas y se miran cada minuto.
create index mensaje_bot_esperando_idx on public.mensaje_bot (usuario_id) where estado = 'esperando_confirmacion';

-- El próximo mensaje cuya pregunta toca recordar, o nada. Como app.tomar_mensaje, corre con permisos del sistema porque
-- busca en todos los establecimientos, y la usa solo el worker, sin contexto. No cambia nada: el worker anota y manda
-- con el contexto de la persona (RNF-16).
--
-- Toma el mismo candado por persona que app.tomar_mensaje, hasta el fin de la transacción. El worker la deja abierta
-- mientras anota (en otra transacción) y manda: así ningún otro worker lo repite y un «Sí» que llega justo espera a que
-- salga, en lugar de cruzarse. No se recuerda si:
--   * la persona tiene un mensaje sin atender: puede ser la respuesta;
--   * la pregunta ya venció, o su último mensaje es de hace 24 horas o más (WhatsApp no deja escribirle);
--   * el bot está en pausa (RB-12), o la persona ya no es del establecimiento.
create function app.tomar_recordatorio(p_ahora timestamptz) returns setof public.mensaje_bot
language plpgsql security definer set search_path = ''
as $$
declare
  r record;
begin
  if app.usuario_id() is not null or app.establecimiento_id() is not null then
    raise exception 'los recordatorios los toma solo el worker, sin contexto de usuario ni de establecimiento'
      using errcode = '42501';
  end if;
  if p_ahora is null then
    raise exception 'falta la hora' using errcode = '22023';
  end if;
  if not app.bot_encendido() then
    return;
  end if;
  for r in
    select mb.id, mb.usuario_id
    from public.mensaje_bot mb
    where mb.estado = 'esperando_confirmacion' and (mb.borrador ->> 'recordar_en')::timestamptz <= p_ahora
    order by (mb.borrador ->> 'recordar_en')::timestamptz
  loop
    if not pg_catalog.pg_try_advisory_xact_lock(pg_catalog.hashtextextended(r.usuario_id::text, 0)) then
      continue;
    end if;
    -- Con el candado tomado se mira de nuevo: pudo haberse respondido o recordado recién.
    return query
      select mb.* from public.mensaje_bot mb
      where mb.id = r.id and mb.estado = 'esperando_confirmacion'
        and (mb.borrador ->> 'recordar_en')::timestamptz <= p_ahora
        and (mb.borrador ->> 'vence_en')::timestamptz > p_ahora
        and not exists (select 1 from public.mensaje_bot otro
                        where otro.usuario_id = mb.usuario_id and otro.estado in ('recibido', 'procesando'))
        and exists (select 1 from public.mensaje_bot otro
                    where otro.usuario_id = mb.usuario_id and otro.enviado_en > p_ahora - interval '24 hours')
        and exists (select 1 from public.membresia m join public.usuario u on u.id = m.usuario_id
                    where m.usuario_id = mb.usuario_id and m.establecimiento_id = mb.establecimiento_id
                      and m.activa and u.activo);
    if found then
      return;
    end if;
  end loop;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.tomar_recordatorio(timestamptz) to micampo_app;
