-- Bot: mensajes (también funcionan como cola) y eventos (la línea de tiempo de cada mensaje).
-- RB-01, RB-02, RB-13, RB-14, RB-22, RB-25, RNF-05, RNF-12, HU-04, HU-09.
--
-- Cuando llega un mensaje todavía no hay contexto de establecimiento (y puede venir de un número
-- desconocido, RB-15). Por eso el backend no escribe estas tablas directamente: lo hace con funciones
-- del esquema app. Lo que sí puede es leer, con RLS, los mensajes de su establecimiento (historial, RF-38).

create table public.mensaje_bot (
  id uuid primary key default gen_random_uuid(),
  canal text not null default 'whatsapp' check (canal in ('whatsapp')),
  id_canal text not null check (length(btrim(id_canal)) > 0),
  telefono text not null,
  usuario_id uuid references public.usuario (id),
  establecimiento_id uuid references public.establecimiento (id),
  tipo text not null check (tipo in ('audio', 'texto')),
  texto text,
  media_id text,
  ruta_audio text,
  enviado_en timestamptz not null,
  transcripcion text,
  borrador jsonb,
  correcciones jsonb,
  estado text not null default 'recibido' check (estado in (
    'recibido', 'procesando', 'esperando_confirmacion', 'confirmado', 'ejecutado', 'cancelado',
    'en_espera', 'vencido', 'rechazado', 'fuera_de_tema', 'pendiente_piloto2', 'consulta_respondida', 'error')),
  modo text not null default 'confirmado' check (modo in ('confirmado', 'sombra')),
  version_prompt text,
  version_modelos text,
  proveedor text,
  tokens_entrada integer check (tokens_entrada is null or tokens_entrada >= 0),
  tokens_salida integer check (tokens_salida is null or tokens_salida >= 0),
  costo_usd numeric(12, 6) check (costo_usd is null or costo_usd >= 0),
  duracion_ms integer check (duracion_ms is null or duracion_ms >= 0),
  error text,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  -- Idempotencia (RB-02, HU-04): el mismo id de mensaje del canal se procesa una sola vez.
  unique (canal, id_canal),
  unique (establecimiento_id, id),
  check ((tipo = 'texto') = (texto is not null)),
  check ((tipo = 'audio') = (media_id is not null)),
  check (establecimiento_id is null or usuario_id is not null)
);
create index mensaje_bot_cola_idx on public.mensaje_bot (estado, enviado_en) where estado in ('recibido', 'en_espera');
-- Un solo mensaje en proceso por persona a la vez, aunque haya varios workers (RB-22).
create unique index mensaje_bot_uno_en_proceso_uk on public.mensaje_bot (usuario_id) where estado = 'procesando';
create index mensaje_bot_usuario_idx on public.mensaje_bot (usuario_id, estado);
create index mensaje_bot_establecimiento_idx on public.mensaje_bot (establecimiento_id, enviado_en desc);

create table public.evento_bot (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid references public.establecimiento (id),
  mensaje_id uuid not null,
  paso text not null check (paso in (
    'recibido', 'audio_descargado', 'transcripto', 'borrador', 'validacion', 'pregunta',
    'respuesta_usuario', 'confirmado', 'ejecutado', 'error')),
  detalle jsonb,
  duracion_ms integer check (duracion_ms is null or duracion_ms >= 0),
  -- Hora real de cada paso (no la de inicio de la transacción), para que la línea de tiempo quede en orden.
  creado_en timestamptz not null default clock_timestamp(),
  foreign key (establecimiento_id, mensaje_id) references public.mensaje_bot (establecimiento_id, id)
);
create index evento_bot_mensaje_idx on public.evento_bot (mensaje_id, creado_en);

select app.proteger_tabla('public.mensaje_bot');
select app.proteger_tabla('public.evento_bot');

-- El backend solo lee (con RLS); escribe con las funciones de abajo.
revoke insert, update on public.mensaje_bot, public.evento_bot from micampo_app;

-- Encola un mensaje recibido por el webhook. Si el mismo mensaje llega dos veces, devuelve el
-- existente con nuevo = false (RB-02). Identifica a la persona por su teléfono y toma el último
-- establecimiento con el que trabajó (o el único que tiene).
create function app.encolar_mensaje(
  p_canal text,
  p_id_canal text,
  p_telefono text,
  p_tipo text,
  p_texto text,
  p_media_id text,
  p_enviado_en timestamptz
) returns table (mensaje_id uuid, nuevo boolean, usuario_id uuid, establecimiento_id uuid)
language plpgsql security definer set search_path = ''
as $$
declare
  v_usuario uuid;
  v_est uuid;
  v_id uuid;
  -- WhatsApp manda el número sin "+" (5491122334455); la base lo guarda con "+".
  v_tel text := '+' || regexp_replace(coalesce(p_telefono, ''), '[^0-9]', '', 'g');
begin
  select u.id, u.ultimo_establecimiento_id into v_usuario, v_est
  from public.usuario u
  where u.telefono_whatsapp = v_tel and u.activo;

  if v_usuario is not null then
    -- El último establecimiento solo vale si la membresía sigue activa.
    if v_est is null or not exists (select 1 from public.membresia m
                                    where m.usuario_id = v_usuario and m.establecimiento_id = v_est and m.activa) then
      select m.establecimiento_id into v_est
      from public.membresia m
      where m.usuario_id = v_usuario and m.activa
      order by m.creado_en
      limit 1;
    end if;
  end if;

  insert into public.mensaje_bot (canal, id_canal, telefono, usuario_id, establecimiento_id,
                                  tipo, texto, media_id, enviado_en)
  values (p_canal, p_id_canal, v_tel, v_usuario, v_est, p_tipo, p_texto, p_media_id, p_enviado_en)
  on conflict (canal, id_canal) do nothing
  returning id into v_id;

  if v_id is null then
    return query select mb.id, false, mb.usuario_id, mb.establecimiento_id
                 from public.mensaje_bot mb where mb.canal = p_canal and mb.id_canal = p_id_canal;
    return;
  end if;

  insert into public.evento_bot (establecimiento_id, mensaje_id, paso)
  values (v_est, v_id, 'recibido');
  return query select v_id, true, v_usuario, v_est;
end
$$;

-- Toma el próximo mensaje para procesar (RB-22). Reglas por persona:
--   * si tiene un mensaje procesándose, no se toma otro suyo;
--   * si tiene un borrador esperando su respuesta, se toma su próximo mensaje nuevo, porque puede ser
--     la respuesta ("Sí", "Corregir", "Cancelar"). Si no lo es, el worker lo deja 'en_espera';
--   * si no tiene nada pendiente, primero vuelven los mensajes 'en_espera' y después los nuevos.
-- Dentro de cada persona, en el orden en que se enviaron (los grabados sin señal llegan juntos y se
-- confirman en orden).
create function app.tomar_mensaje()
returns setof public.mensaje_bot
language plpgsql security definer set search_path = ''
as $$
declare
  r record;
begin
  for r in
    select mb.id, mb.usuario_id
    from public.mensaje_bot mb
    where (
        mb.estado = 'recibido'
        or (mb.estado = 'en_espera' and not exists (
              select 1 from public.mensaje_bot otro
              where otro.usuario_id = mb.usuario_id and otro.estado = 'esperando_confirmacion'))
      )
      and (mb.usuario_id is null or not exists (
            select 1 from public.mensaje_bot otro
            where otro.usuario_id = mb.usuario_id and otro.estado = 'procesando'))
    order by mb.enviado_en, mb.creado_en
  loop
    -- Con varios workers, uno por persona a la vez: si otro worker ya está con esta persona (aunque
    -- todavía no confirmó), se pasa a la siguiente. El candado dura hasta el fin de la transacción.
    if r.usuario_id is not null
       and not pg_catalog.pg_try_advisory_xact_lock(pg_catalog.hashtextextended(r.usuario_id::text, 0)) then
      continue;
    end if;
    -- Otro worker pudo haber terminado de tomar un mensaje de esta persona recién: se vuelve a mirar.
    if r.usuario_id is not null and exists (
         select 1 from public.mensaje_bot otro where otro.usuario_id = r.usuario_id and otro.estado = 'procesando') then
      continue;
    end if;
    perform 1 from public.mensaje_bot where id = r.id and estado in ('recibido', 'en_espera') for update skip locked;
    if not found then
      continue;
    end if;
    begin
      return query
        update public.mensaje_bot set estado = 'procesando', actualizado_en = now()
        where id = r.id
        returning *;
      return;
    exception when unique_violation then
      continue;  -- respaldo: el índice único no deja dos en proceso de la misma persona
    end;
  end loop;
end
$$;

-- Verifica que el mensaje sea del establecimiento del contexto (RNF-16). Los mensajes sin establecimiento
-- (número desconocido) solo se tocan sin contexto, como hace el worker antes de identificar a alguien.
-- Devuelve el establecimiento del mensaje.
create function app.mensaje_del_contexto(p_mensaje uuid) returns uuid
language plpgsql stable security definer set search_path = ''
as $$
declare
  v_est uuid;
begin
  select establecimiento_id into v_est from public.mensaje_bot where id = p_mensaje;
  if not found then
    raise exception 'el mensaje no existe' using errcode = '22023';
  end if;
  if v_est is distinct from app.establecimiento_id() then
    raise exception 'el mensaje es de otro establecimiento' using errcode = '42501';
  end if;
  return v_est;
end
$$;

-- Actualiza lo que el bot va sabiendo de un mensaje. Los valores nulos no pisan lo que ya había.
-- p_metricas acepta: version_prompt, version_modelos, proveedor, tokens_entrada, tokens_salida,
-- costo_usd, duracion_ms, modo.
create function app.actualizar_mensaje(
  p_mensaje uuid,
  p_estado text default null,
  p_transcripcion text default null,
  p_borrador jsonb default null,
  p_correcciones jsonb default null,
  p_ruta_audio text default null,
  p_error text default null,
  p_metricas jsonb default null
) returns public.mensaje_bot
language plpgsql security definer set search_path = ''
as $$
declare
  r public.mensaje_bot;
begin
  perform app.mensaje_del_contexto(p_mensaje);
  -- Un mensaje terminado no vuelve atrás: evita procesarlo dos veces (RB-02).
  if p_estado is not null and exists (
    select 1 from public.mensaje_bot
    where id = p_mensaje and estado <> p_estado
      and estado in ('ejecutado', 'cancelado', 'vencido', 'rechazado', 'fuera_de_tema', 'consulta_respondida')
  ) then
    raise exception 'el mensaje ya terminó: no cambia de estado' using errcode = '23514';
  end if;
  update public.mensaje_bot set
    estado = coalesce(p_estado, estado),
    transcripcion = coalesce(p_transcripcion, transcripcion),
    borrador = coalesce(p_borrador, borrador),
    correcciones = coalesce(p_correcciones, correcciones),
    ruta_audio = coalesce(p_ruta_audio, ruta_audio),
    error = coalesce(p_error, error),
    version_prompt = coalesce(p_metricas ->> 'version_prompt', version_prompt),
    version_modelos = coalesce(p_metricas ->> 'version_modelos', version_modelos),
    proveedor = coalesce(p_metricas ->> 'proveedor', proveedor),
    tokens_entrada = coalesce((p_metricas ->> 'tokens_entrada')::integer, tokens_entrada),
    tokens_salida = coalesce((p_metricas ->> 'tokens_salida')::integer, tokens_salida),
    costo_usd = coalesce((p_metricas ->> 'costo_usd')::numeric, costo_usd),
    duracion_ms = coalesce((p_metricas ->> 'duracion_ms')::integer, duracion_ms),
    modo = coalesce(p_metricas ->> 'modo', modo),
    actualizado_en = now()
  where id = p_mensaje
  returning * into r;
  if not found then
    raise exception 'el mensaje no existe' using errcode = '22023';
  end if;
  return r;
end
$$;

-- Agrega un paso a la línea de tiempo del mensaje (HU-09).
create function app.registrar_evento(
  p_mensaje uuid,
  p_paso text,
  p_detalle jsonb default null,
  p_duracion_ms integer default null
) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  v_est uuid;
  v_id uuid;
begin
  v_est := app.mensaje_del_contexto(p_mensaje);
  insert into public.evento_bot (establecimiento_id, mensaje_id, paso, detalle, duracion_ms)
  values (v_est, p_mensaje, p_paso, p_detalle, p_duracion_ms)
  returning id into v_id;
  return v_id;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function
  app.encolar_mensaje(text, text, text, text, text, text, timestamptz),
  app.tomar_mensaje(),
  app.actualizar_mensaje(uuid, text, text, jsonb, jsonb, text, text, jsonb),
  app.registrar_evento(uuid, text, jsonb, integer)
  to micampo_app;
