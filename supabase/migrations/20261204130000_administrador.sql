-- Administrador de plataforma (RF-42, RNF-16, RNF-18).
--
-- Durante el piloto el administrador corrige datos entrando al panel como el establecimiento, con las mismas
-- operaciones y validaciones que el usuario, nunca con SQL directo. Diseño (RNF-16):
--   * una marca de administrador en el usuario, que solo se pone a mano en la base;
--   * el backend verifica la marca antes de fijar un establecimiento del que no es miembro, y nunca confía en lo
--     que manda la pantalla;
--   * entra a un establecimiento por vez, por el mismo camino que los demás, sin políticas del tipo "el
--     administrador ve todo";
--   * cada ingreso queda en la auditoría (RNF-18) y sus cambios llevan origen "administrador" (RF-42, RF-38).
--
-- Cómo: app.entrar_como_administrador(establecimiento) verifica la marca en la base, fija el contexto de la
-- transacción con origen 'administrador' y anota el ingreso. Mientras dura esa transacción, app.es_miembro() y
-- app.es_dueno() responden que sí para ese establecimiento y solo para ese; las políticas no cambian.

alter table public.usuario add column es_administrador boolean not null default false;
-- El backend no la puede cambiar: sus permisos de UPDATE sobre usuario son por columna (nombre, email,
-- ultimo_establecimiento_id), y esta no está. Se pone a mano: update usuario set es_administrador = true ...

-- La auditoría registra los ingresos del administrador (RNF-18).
alter table public.auditoria drop constraint auditoria_accion_check;
alter table public.auditoria add constraint auditoria_accion_check
  check (accion in ('insert', 'update', 'delete', 'ingreso'));

-- Las cargas aceptan el origen 'administrador' (RF-42). Se reemplaza el control de origen de cada tabla de cargas.
do $$
declare
  r record;
begin
  for r in
    select c.conrelid::regclass as tabla, c.conname
    from pg_catalog.pg_constraint c
    join pg_catalog.pg_class t on t.oid = c.conrelid
    join pg_catalog.pg_namespace n on n.oid = t.relnamespace
    where n.nspname = 'public' and c.contype = 'c'
      and pg_catalog.pg_get_constraintdef(c.oid) = 'CHECK ((origen = ANY (ARRAY[''bot''::text, ''panel''::text])))'
  loop
    execute format('alter table %s drop constraint %I', r.tabla, r.conname);
    execute format('alter table %s add constraint %I check (origen in (''bot'', ''panel'', ''administrador''))',
                   r.tabla, r.conname);
  end loop;
end
$$;

-- Para encontrar rápido el ingreso de la transacción en curso.
create index auditoria_ingreso_idx on public.auditoria (establecimiento_id, usuario_id, creado_en)
  where accion = 'ingreso';

-- ¿El usuario del contexto es un administrador que entró a este establecimiento en esta transacción?
-- No alcanza con armar el contexto a mano (set_config): además del origen 'administrador', tiene que estar el
-- ingreso de esta misma transacción en la auditoría (now() es la hora de inicio de la transacción), que solo
-- escribe app.entrar_como_administrador. Así no hay acceso del administrador sin registro (RNF-18).
create function app.es_administrador_en_contexto() returns boolean
language sql stable security definer set search_path = ''
as $$
  select app.establecimiento_id() is not null
     and coalesce(current_setting('app.administrador', true), '') = app.establecimiento_id()::text
     and app.origen() = 'administrador'
     and exists (select 1 from public.usuario u where u.id = app.usuario_id() and u.es_administrador and u.activo)
     and exists (select 1 from public.auditoria a
                 where a.accion = 'ingreso' and a.establecimiento_id = app.establecimiento_id()
                   and a.usuario_id = app.usuario_id() and a.creado_en = now())
$$;

create or replace function app.es_miembro() returns boolean
language sql stable security definer set search_path = ''
as $$
  select exists (
    select 1
    from public.membresia m
    join public.usuario u on u.id = m.usuario_id
    where m.usuario_id = app.usuario_id()
      and m.establecimiento_id = app.establecimiento_id()
      and m.activa and u.activo
  ) or app.es_administrador_en_contexto()
$$;

-- El administrador corrige como el dueño (anula, vuelve a cargar, cambia precios), con las mismas reglas. Lo que
-- no le corresponde (personas, configuración, mensajes del bot) se frena más abajo.
create or replace function app.es_dueno() returns boolean
language sql stable security definer set search_path = ''
as $$
  select exists (
    select 1
    from public.membresia m
    join public.usuario u on u.id = m.usuario_id
    where m.usuario_id = app.usuario_id()
      and m.establecimiento_id = app.establecimiento_id()
      and m.rol = 'dueno' and m.activa and u.activo
  ) or app.es_administrador_en_contexto()
$$;

-- Fijar el contexto de nuevo saca del modo administrador: no se arrastra a otro establecimiento ni a otra persona.
-- El origen 'administrador' no se puede pedir acá; solo lo pone app.entrar_como_administrador.
create or replace function app.fijar_contexto(
  p_usuario uuid,
  p_establecimiento uuid,
  p_origen text,
  p_mensaje uuid default null
) returns void
language plpgsql set search_path = ''
as $$
begin
  if p_origen is null or p_origen not in ('bot', 'panel', 'sistema') then
    raise exception 'origen inválido: %', coalesce(p_origen, 'null') using errcode = '22023';
  end if;
  perform set_config('app.usuario_id', coalesce(p_usuario::text, ''), true);
  perform set_config('app.establecimiento_id', coalesce(p_establecimiento::text, ''), true);
  perform set_config('app.origen', p_origen, true);
  perform set_config('app.mensaje_id', coalesce(p_mensaje::text, ''), true);
  perform set_config('app.administrador', '', true);
end
$$;

-- Entrada del administrador a un establecimiento, para la transacción en curso. Antes, el backend fija el
-- contexto con el usuario administrador (app.fijar_contexto(admin, null, 'panel')).
create function app.entrar_como_administrador(p_establecimiento uuid) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  v_usuario uuid := app.usuario_id();
begin
  if v_usuario is null or not exists (
    select 1 from public.usuario u where u.id = v_usuario and u.es_administrador and u.activo
  ) then
    raise exception 'solo un administrador puede entrar a un establecimiento ajeno' using errcode = '42501';
  end if;
  if p_establecimiento is null or not exists (select 1 from public.establecimiento where id = p_establecimiento) then
    raise exception 'el establecimiento no existe' using errcode = '22023';
  end if;
  perform set_config('app.establecimiento_id', p_establecimiento::text, true);
  perform set_config('app.origen', 'administrador', true);
  perform set_config('app.mensaje_id', '', true);
  perform set_config('app.administrador', p_establecimiento::text, true);
  insert into public.auditoria (establecimiento_id, tabla, registro_id, accion, usuario_id, origen)
  values (p_establecimiento, 'establecimiento', p_establecimiento, 'ingreso', v_usuario, 'administrador');
end
$$;

-- El origen 'administrador' en una carga lo pone solo el modo administrador, y en ese modo toda carga lo lleva: ni un
-- usuario común se hace pasar por el administrador (RF-38) ni el administrador carga como si fuera el panel.
-- Como app.reglas_carga, solo frena lo que hace el backend (micampo_app).
create function app.origen_de_carga() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and (new.origen = 'administrador') is distinct from app.es_administrador_en_contexto() then
    raise exception 'el origen administrador solo lo pone el ingreso del administrador' using errcode = '42501';
  end if;
  return new;
end
$$;

do $$
declare
  r record;
begin
  for r in
    select c.table_name from information_schema.columns c
    where c.table_schema = 'public' and c.column_name = 'origen'
      and exists (select 1 from information_schema.columns k where k.table_schema = 'public'
                  and k.table_name = c.table_name and k.column_name = 'creado_por')
  loop
    execute format('create trigger %I before insert on public.%I for each row execute function app.origen_de_carga()',
                   r.table_name || '_origen_de_carga', r.table_name);
  end loop;
end
$$;

-- Las tablas de cargas que se creen de acá en adelante reciben el mismo trigger al protegerlas.
create or replace function app.proteger_tabla(
  p_tabla regclass,
  p_carga boolean default false,
  p_borrable boolean default false
) returns void
language plpgsql set search_path = ''
as $$
declare
  v_nombre text := (select relname from pg_catalog.pg_class where oid = p_tabla);
  v_filtro text := 'establecimiento_id = app.establecimiento_id() and (select app.es_miembro())';
  v_insert text := v_filtro || case when p_carga then ' and creado_por = app.usuario_id()' else '' end;
begin
  execute format('alter table %s enable row level security', p_tabla);
  execute format('alter table %s force row level security', p_tabla);
  execute format('revoke all on %s from public', p_tabla);
  if exists (select 1 from pg_catalog.pg_roles where rolname = 'anon') then
    execute format('revoke all on %s from anon, authenticated', p_tabla);
  end if;
  execute format('grant select, insert, update on %s to micampo_app', p_tabla);
  execute format('create policy %I on %s for select to micampo_app using (%s)',
                 v_nombre || '_select', p_tabla, v_filtro);
  execute format('create policy %I on %s for insert to micampo_app with check (%s)',
                 v_nombre || '_insert', p_tabla, v_insert);
  execute format('create policy %I on %s for update to micampo_app using (%s) with check (%s)',
                 v_nombre || '_update', p_tabla, v_filtro, v_filtro);
  if p_borrable then
    execute format('grant delete on %s to micampo_app', p_tabla);
    execute format('create policy %I on %s for delete to micampo_app using (%s)',
                   v_nombre || '_delete', p_tabla, v_filtro);
  end if;
  execute format('create trigger %I after insert or update or delete on %s for each row execute function app.auditar()',
                 v_nombre || '_auditar', p_tabla);
  if p_carga and exists (select 1 from pg_catalog.pg_attribute
                         where attrelid = p_tabla and attname = 'origen' and not attisdropped) then
    execute format('create trigger %I before insert on %s for each row execute function app.origen_de_carga()',
                   v_nombre || '_origen_de_carga', p_tabla);
  end if;
end
$$;

-- Alcance del administrador (decisión del equipo, 3/12/2026): solo corrige datos. Dentro del establecimiento al que
-- entró trabaja como el dueño sobre los datos: cargas (crear, corregir, anular), precios y valores de referencia,
-- ciclos, campos, lotes, productos, acopios y camiones, y ve el historial (RF-38). No toca:
--   * personas: no invita encargados, no da de alta ni de baja membresías ni cambia roles, no cambia datos de usuarios;
--   * la configuración del establecimiento: nombre, equipos de pulverización y lo que ve el encargado;
--   * los mensajes del bot de las personas (sus textos y audios transcriptos).
-- Se frena con triggers (también alcanzan a las funciones SECURITY DEFINER, como app.invitar_encargado) y con
-- políticas restrictivas de lectura.
create function app.administrador_solo_corrige() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if app.es_administrador_en_contexto() then
    raise exception 'el administrador corrige datos; no cambia personas ni la configuración del establecimiento'
      using errcode = '42501';
  end if;
  return coalesce(new, old);
end
$$;

create trigger membresia_administrador before insert or update on public.membresia
  for each row execute function app.administrador_solo_corrige();
create trigger usuario_administrador before insert or update on public.usuario
  for each row execute function app.administrador_solo_corrige();
create trigger establecimiento_administrador before update on public.establecimiento
  for each row execute function app.administrador_solo_corrige();

create policy mensaje_bot_no_administrador on public.mensaje_bot as restrictive for select to micampo_app
  using (not (select app.es_administrador_en_contexto()));
create policy evento_bot_no_administrador on public.evento_bot as restrictive for select to micampo_app
  using (not (select app.es_administrador_en_contexto()));

-- Para el panel: si el usuario de la sesión es administrador (GET /api/yo).
create function app.soy_administrador() returns boolean
language sql stable security definer set search_path = ''
as $$
  select exists (select 1 from public.usuario u where u.id = app.usuario_id() and u.es_administrador and u.activo)
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.es_administrador_en_contexto(), app.es_miembro(), app.es_dueno(),
  app.fijar_contexto(uuid, uuid, text, uuid), app.entrar_como_administrador(uuid), app.soy_administrador()
  to micampo_app;
