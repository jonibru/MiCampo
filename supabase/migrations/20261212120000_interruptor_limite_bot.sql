-- Bot: interruptor de apagado y límite diario de mensajes por persona (RB-12, HU-10, RNF-16).
--
-- Interruptor: apaga el bot entero sin desplegar. Mientras está apagado, los mensajes se siguen guardando en
-- mensaje_bot pero no se procesan ni se llama al modelo; cada persona (cada teléfono) recibe el aviso de pausa una
-- sola vez por apagada. Cada cambio es una fila nueva de interruptor_bot (no se pisa la anterior): el estado vigente
-- es la última fila, y sin filas el bot está prendido. Lo maneja el administrador.
--
-- Límite: 50 mensajes por persona por día de Argentina (por la hora en que se envió el mensaje). Desde el 51, el bot
-- responde una vez "llegaste al límite de hoy" y no llama al modelo; los siguientes quedan rechazados sin respuesta.
-- Se cuentan los mensajes de la persona en todos sus establecimientos (el límite es por persona); los frenados por
-- la pausa no cuentan, porque no se procesaron.
--
-- La decisión la toma la base (app.controlar_mensaje), en el mismo paso en que el worker toma el mensaje, así no
-- depende de la memoria del proceso ni da distinto según el día.

create table public.interruptor_bot (
  id uuid primary key default gen_random_uuid(),
  encendido boolean not null,
  motivo text check (motivo ~ '[^[:space:]   -‍    ⁠　﻿]'),
  creado_por uuid references public.usuario (id),
  creado_en timestamptz not null default clock_timestamp()
);
create index interruptor_bot_creado_idx on public.interruptor_bot (creado_en desc);

-- Tabla global (sin establecimiento): el backend no la lee ni la escribe directo; usa las funciones de abajo.
alter table public.interruptor_bot enable row level security;
alter table public.interruptor_bot force row level security;
revoke all on public.interruptor_bot from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on public.interruptor_bot from anon, authenticated;
  end if;
end
$$;
create trigger interruptor_bot_auditar after insert or update or delete on public.interruptor_bot
  for each row execute function app.auditar('global');
select app.rechazar_no_finitos('public.interruptor_bot');

-- Por qué se frenó un mensaje y si se le avisó a la persona con ese mensaje.
alter table public.mensaje_bot
  add column frenado_por text check (frenado_por in ('pausa', 'limite')),
  add column aviso_enviado boolean not null default false,
  add constraint mensaje_bot_aviso_de_freno check (not aviso_enviado or frenado_por is not null);
create index mensaje_bot_usuario_dia_idx on public.mensaje_bot (usuario_id, enviado_en);
create index mensaje_bot_telefono_frenado_idx on public.mensaje_bot (telefono, creado_en) where frenado_por = 'pausa';

-- Prende o apaga el bot. Desde el backend, solo un administrador (app.soy_administrador); desde la consola de la
-- base (rol con permisos de dueño), también, sin usuario.
create function app.cambiar_interruptor_bot(p_encendido boolean, p_motivo text default null) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  v_id uuid;
begin
  if session_user = 'micampo_app' and not app.soy_administrador() then
    raise exception 'solo un administrador prende o apaga el bot' using errcode = '42501';
  end if;
  if p_encendido is null then
    raise exception 'falta decir si el bot queda prendido o apagado' using errcode = '22023';
  end if;
  insert into public.interruptor_bot (encendido, motivo, creado_por)
  values (p_encendido, p_motivo, app.usuario_id())
  returning id into v_id;
  return v_id;
end
$$;

-- ¿El bot está prendido? (la última fila del interruptor; sin filas, prendido)
create function app.bot_encendido() returns boolean
language sql stable security definer set search_path = ''
as $$
  select coalesce((select encendido from public.interruptor_bot order by creado_en desc, id desc limit 1), true)
$$;

-- Decide qué hacer con un mensaje que el worker acaba de tomar (está 'procesando'). Devuelve:
--   'procesar'        sigue el flujo normal;
--   'pausa_avisar'    bot apagado, primer mensaje de este teléfono desde que se apagó: avisar la pausa;
--   'pausa'           bot apagado, ya se le avisó: no se responde;
--   'limite_avisar'   pasó los 50 mensajes de hoy, primer mensaje frenado del día: avisar el límite;
--   'limite'          pasó el límite y ya se le avisó: no se responde.
-- Si frena el mensaje, lo deja 'rechazado' con el motivo y la línea de tiempo anotada. Como app.tomar_mensaje, la
-- usa solo el worker, sin contexto (todavía no sabe de quién es el mensaje y la cuenta es por persona).
create function app.controlar_mensaje(p_mensaje uuid, p_limite integer default 50) returns text
language plpgsql security definer set search_path = ''
as $$
declare
  m public.mensaje_bot;
  v_apagado_desde timestamptz;
  v_dia date;
  v_previos integer;
  v_freno text;
  v_avisar boolean;
begin
  if app.usuario_id() is not null or app.establecimiento_id() is not null then
    raise exception 'los mensajes los controla solo el worker, sin contexto de usuario ni de establecimiento'
      using errcode = '42501';
  end if;
  if p_limite is null or p_limite < 1 then
    raise exception 'el límite tiene que ser 1 o más' using errcode = '22023';
  end if;
  select * into m from public.mensaje_bot where id = p_mensaje for update;
  if not found then
    raise exception 'el mensaje no existe' using errcode = '22023';
  end if;
  if m.estado <> 'procesando' then
    raise exception 'el mensaje no está en proceso' using errcode = '23514';
  end if;

  if not app.bot_encendido() then
    select creado_en into v_apagado_desde from public.interruptor_bot order by creado_en desc, id desc limit 1;
    v_freno := 'pausa';
    v_avisar := not exists (
      select 1 from public.mensaje_bot o
      where o.telefono = m.telefono and o.frenado_por = 'pausa' and o.aviso_enviado
        and o.creado_en >= v_apagado_desde and o.id <> m.id);
  elsif m.usuario_id is not null then
    v_dia := (m.enviado_en at time zone 'America/Argentina/Buenos_Aires')::date;
    select count(*) into v_previos
    from public.mensaje_bot o
    where o.usuario_id = m.usuario_id and o.id <> m.id
      and o.frenado_por is distinct from 'pausa'
      and o.enviado_en >= (v_dia::timestamp at time zone 'America/Argentina/Buenos_Aires')
      and o.enviado_en < ((v_dia + 1)::timestamp at time zone 'America/Argentina/Buenos_Aires')
      and (o.enviado_en, o.creado_en, o.id) < (m.enviado_en, m.creado_en, m.id);
    if v_previos >= p_limite then
      v_freno := 'limite';
      v_avisar := not exists (
        select 1 from public.mensaje_bot o
        where o.usuario_id = m.usuario_id and o.frenado_por = 'limite' and o.aviso_enviado and o.id <> m.id
          and o.enviado_en >= (v_dia::timestamp at time zone 'America/Argentina/Buenos_Aires')
          and o.enviado_en < ((v_dia + 1)::timestamp at time zone 'America/Argentina/Buenos_Aires'));
    end if;
  end if;

  if v_freno is null then
    return 'procesar';
  end if;
  update public.mensaje_bot set
    estado = 'rechazado', frenado_por = v_freno, aviso_enviado = v_avisar,
    error = case v_freno when 'pausa' then 'bot en pausa' else 'límite diario de mensajes' end,
    actualizado_en = now()
  where id = m.id;
  insert into public.evento_bot (establecimiento_id, mensaje_id, paso, detalle)
  values (m.establecimiento_id, m.id, 'error',
          jsonb_build_object('motivo', case v_freno when 'pausa' then 'bot en pausa'
                                                    else 'límite diario de mensajes' end,
                             'aviso', v_avisar));
  return v_freno || case when v_avisar then '_avisar' else '' end;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.cambiar_interruptor_bot(boolean, text), app.bot_encendido(),
  app.controlar_mensaje(uuid, integer)
  to micampo_app;
