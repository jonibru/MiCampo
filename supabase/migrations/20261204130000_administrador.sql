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

-- ¿El usuario del contexto es un administrador que entró a este establecimiento en esta transacción?
create function app.es_administrador_en_contexto() returns boolean
language sql stable security definer set search_path = ''
as $$
  select app.establecimiento_id() is not null
     and coalesce(current_setting('app.administrador', true), '') = app.establecimiento_id()::text
     and exists (select 1 from public.usuario u where u.id = app.usuario_id() and u.es_administrador and u.activo)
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

-- El administrador corrige como el dueño (anula, vuelve a cargar, cambia precios), con las mismas reglas.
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
