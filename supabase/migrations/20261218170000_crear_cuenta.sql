-- Alta de la cuenta desde el panel con código de invitación (RF-23, RNF-04, RNF-16, RNF-19).
-- Decisiones del 18/12/2026: docs/decisiones-18-12-cuenta.md.
--
--   * invitacion: códigos que genera el equipo (python -m micampo.invitacion). Sirven una vez y vencen. Se guarda el
--     hash, nunca el código.
--   * Alta en una sola transacción: app.abrir_alta gasta el código y crea usuario, establecimiento y membresía; el
--     backend crea la cuenta de Supabase Auth y app.vincular_alta las une. Si algo falla no queda nada de este lado y
--     el código sigue sirviendo. El código queda tomado (for update) hasta el final: dos altas a la vez no lo comparten.
--   * Teléfono: una cuenta creada así nace con telefono_por_verificar. Hasta que el código del panel llegue al bot
--     desde ese teléfono, para el bot es un número desconocido: no se guarda de quién es el mensaje, no se bajan
--     audios, no se llama al modelo y no se carga nada.
--   * Los usuarios que ya existen y los encargados invitados (a ellos los nombra el dueño) no quedan por verificar:
--     siguen igual. Por eso la marca es una columna propia y no telefono_verificado_en vacío, que hoy lo está en todos.

-- Códigos de invitación ------------------------------------------------------------------------------------------

create table public.invitacion (
  id uuid primary key default gen_random_uuid(),
  codigo_hash text not null unique check (codigo_hash ~ '^[0-9a-f]{64}$'),
  para text not null check (length(para) <= 120
    and para ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  vence_en timestamptz not null,
  usada_en timestamptz,
  usada_por uuid references public.usuario (id),
  creado_en timestamptz not null default now(),
  check (vence_en > creado_en),
  check ((usada_en is null) = (usada_por is null))
);
create index invitacion_usada_por_idx on public.invitacion (usada_por);
comment on table public.invitacion is
  'Códigos de invitación para crear una cuenta (RF-23). Global: los genera el equipo; el backend no la lee ni la escribe directo.';

alter table public.invitacion enable row level security;
alter table public.invitacion force row level security;
revoke all on public.invitacion from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on public.invitacion from anon, authenticated;
  end if;
end
$$;
create trigger invitacion_auditar after insert or update or delete on public.invitacion
  for each row execute function app.auditar('global');
select app.rechazar_no_finitos('public.invitacion');

-- Usuario: teléfono por verificar y términos aceptados -----------------------------------------------------------
-- El backend no puede cambiar estas columnas: sus permisos de UPDATE sobre usuario son por columna. Si más adelante
-- se acepta otra versión, la anterior queda en auditoria.

alter table public.usuario
  add column telefono_por_verificar boolean not null default false,
  add column terminos_version text
    check (terminos_version ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  add column terminos_aceptados_en timestamptz,
  add constraint usuario_terminos_completos
    check ((terminos_version is null) = (terminos_aceptados_en is null));
select app.rechazar_no_finitos('public.usuario');

-- Alta -----------------------------------------------------------------------------------------------------------

-- Primer paso: gasta el código y crea usuario, establecimiento y membresía de dueño. Deja el contexto en el usuario
-- nuevo. El mismo error para un código que no existe, vencido o usado (hint 'invitacion'). Un teléfono o un email que
-- ya están rechazan el alta por su índice único: nunca se toma un usuario existente (por ejemplo, un encargado
-- invitado sin cuenta).
create function app.abrir_alta(
  p_codigo_hash text, p_nombre text, p_email text, p_telefono text, p_establecimiento text, p_terminos_version text
) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  v_invitacion uuid;
  v_usuario uuid;
begin
  if app.usuario_id() is not null or app.establecimiento_id() is not null then
    raise exception 'el alta de una cuenta va sin usuario ni establecimiento en el contexto' using errcode = '42501';
  end if;
  if p_email is null or p_terminos_version is null then
    raise exception 'faltan datos para crear la cuenta' using errcode = '22023';
  end if;
  -- Otra alta con el mismo código espera acá; cuando la primera termina, se vuelve a mirar si quedó usado.
  select i.id into v_invitacion
  from public.invitacion i
  where i.codigo_hash = p_codigo_hash and i.usada_en is null and i.vence_en > now()
  for update;
  if v_invitacion is null then
    raise exception 'el código de invitación no es válido' using errcode = '22023', hint = 'invitacion';
  end if;

  insert into public.usuario (nombre, telefono_whatsapp, email, telefono_por_verificar,
                              terminos_version, terminos_aceptados_en)
  values (p_nombre, p_telefono, p_email, true, p_terminos_version, now())
  returning id into v_usuario;
  perform app.fijar_contexto(v_usuario, null, 'panel');
  perform app.crear_establecimiento(v_usuario, p_establecimiento);
  update public.invitacion set usada_en = now(), usada_por = v_usuario where id = v_invitacion;
  return v_usuario;
end
$$;

-- Último paso: une la cuenta de Supabase Auth. Solo con el usuario que se creó en esta misma transacción (now() es la
-- hora de inicio de la transacción): no sirve para quedarse con un usuario que ya existía.
create function app.vincular_alta(p_auth_user_id uuid) returns void
language plpgsql security definer set search_path = ''
as $$
begin
  update public.usuario set auth_user_id = p_auth_user_id
  where id = app.usuario_id() and creado_en = now() and auth_user_id is null and telefono_por_verificar
    and p_auth_user_id is not null;
  if not found then
    raise exception 'solo se vincula la cuenta de un alta en curso' using errcode = '42501';
  end if;
end
$$;

-- Una cuenta de Auth que dejó un alta cortada justo en el medio (el servidor se apagó): la creó este mismo camino
-- (app_metadata.micampo = 'alta') y no es de ningún usuario. El backend la borra para que la persona pueda reintentar.
create function app.cuenta_huerfana(p_email text) returns uuid
language sql stable security definer set search_path = ''
as $$
  select a.id from auth.users a
  where lower(a.email) = lower(p_email) and a.raw_app_meta_data ->> 'micampo' = 'alta'
    and not exists (select 1 from public.usuario u where u.auth_user_id = a.id)
$$;

-- Verificación del teléfono --------------------------------------------------------------------------------------

-- El hash lleva el id del usuario: el mismo código en dos cuentas no da el mismo hash.
create function app.hash_codigo_telefono(p_usuario uuid, p_codigo text) returns text
language sql immutable set search_path = ''
as $$ select encode(sha256(convert_to(p_usuario::text || ':' || p_codigo, 'UTF8')), 'hex') $$;

-- Código nuevo para el usuario de la sesión: reemplaza al anterior, vence a los 30 minutos y empieza sin intentos.
-- Devuelve cuándo vence, o nulo si no tiene nada que verificar.
create function app.nuevo_codigo_telefono(p_codigo text) returns timestamptz
language plpgsql security definer set search_path = ''
as $$
declare
  v_vence timestamptz;
begin
  if p_codigo is null or p_codigo !~ '^[0-9]{6}$' then
    raise exception 'el código tiene que ser de 6 números' using errcode = '22023';
  end if;
  update public.usuario set
    codigo_verificacion_hash = app.hash_codigo_telefono(id, p_codigo),
    codigo_vencimiento = now() + interval '30 minutes',
    codigo_intentos = 0
  where id = app.usuario_id() and activo and telefono_por_verificar
  returning codigo_vencimiento into v_vence;
  return v_vence;
end
$$;

-- El worker la llama con un mensaje de un número sin usuario. El teléfono y el texto salen del mensaje guardado, no
-- de quien llama. Devuelve:
--   'nada'        ninguna cuenta espera ese teléfono: número desconocido;
--   'falta'       la cuenta espera el código y el mensaje no trae uno;
--   'vencido'     no hay un código vigente: pedir otro en el panel;
--   'incorrecto'  no es el código (suma un intento);
--   'bloqueado'   5 intentos: ese código ya no sirve, pedir otro;
--   'verificado'  listo: desde el próximo mensaje el bot lo reconoce.
create function app.verificar_telefono(p_mensaje uuid) returns text
language plpgsql security definer set search_path = ''
as $$
declare
  m public.mensaje_bot;
  u public.usuario;
  v_partes text[];
  v_maximo constant integer := 5;
begin
  if app.usuario_id() is not null or app.establecimiento_id() is not null then
    raise exception 'el teléfono lo verifica solo el worker, sin contexto' using errcode = '42501';
  end if;
  select * into m from public.mensaje_bot where id = p_mensaje;
  if not found or m.usuario_id is not null or m.estado <> 'procesando' then
    return 'nada';
  end if;
  select * into u from public.usuario
  where telefono_whatsapp = m.telefono and activo and telefono_por_verificar
  for update;
  if not found then
    return 'nada';
  end if;
  -- 6 números juntos o de a 3 ("482913", "482 913"), solos o dentro de una frase.
  v_partes := regexp_match(coalesce(m.texto, ''), '(?:^|[^0-9])([0-9]{3})[ -]?([0-9]{3})(?:$|[^0-9])');
  if v_partes is null then
    return 'falta';
  end if;
  if u.codigo_verificacion_hash is null or u.codigo_vencimiento <= now() then
    return 'vencido';
  end if;
  if u.codigo_intentos >= v_maximo then
    return 'bloqueado';
  end if;
  if u.codigo_verificacion_hash = app.hash_codigo_telefono(u.id, v_partes[1] || v_partes[2]) then
    update public.usuario set telefono_por_verificar = false, telefono_verificado_en = now(),
      codigo_verificacion_hash = null, codigo_vencimiento = null, codigo_intentos = 0
    where id = u.id;
    return 'verificado';
  end if;
  update public.usuario set codigo_intentos = codigo_intentos + 1 where id = u.id;
  return case when u.codigo_intentos + 1 >= v_maximo then 'bloqueado' else 'incorrecto' end;
end
$$;

-- El bot no conoce un teléfono sin verificar: el único cambio contra la versión de 20261202120100_bot.sql es la
-- condición telefono_por_verificar. Así el mensaje no queda a nombre de la cuenta ni de su establecimiento: si alguien
-- puso un teléfono ajeno, no ve lo que escribe esa persona.
create or replace function app.encolar_mensaje(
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
  where u.telefono_whatsapp = v_tel and u.activo and not u.telefono_por_verificar;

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

-- Invitar por teléfono a una cuenta sin verificar le daría el establecimiento a quien la creó, que puede no ser el
-- dueño del teléfono. Se rechaza hasta que verifique; lo demás, igual que en 20261125120100_acceso.sql.
create or replace function app.invitar_encargado(p_nombre text, p_telefono text) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  v_usuario uuid;
  v_por_verificar boolean;
begin
  if not app.es_dueno() then
    raise exception 'solo el dueño puede invitar' using errcode = '42501';
  end if;
  select id, telefono_por_verificar into v_usuario, v_por_verificar
  from public.usuario where telefono_whatsapp = p_telefono;
  if v_por_verificar then
    raise exception 'ese teléfono todavía no está verificado' using errcode = '23514';
  end if;
  if v_usuario is null then
    insert into public.usuario (nombre, telefono_whatsapp) values (p_nombre, p_telefono)
    returning id into v_usuario;
  end if;
  insert into public.membresia (usuario_id, establecimiento_id, rol)
  values (v_usuario, app.establecimiento_id(), 'encargado')
  on conflict (usuario_id, establecimiento_id) do update set activa = true;
  return v_usuario;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function
  app.abrir_alta(text, text, text, text, text, text),
  app.vincular_alta(uuid),
  app.cuenta_huerfana(text),
  app.nuevo_codigo_telefono(text),
  app.verificar_telefono(uuid)
  to micampo_app;
