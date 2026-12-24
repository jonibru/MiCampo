-- Órdenes de trabajo para el plaguero (mejoras de diciembre, punto B; 23/12/2026).
--
-- La orden dice qué se aplica en un lote y con qué equipo; las tachadas se calculan con esos datos y no se guardan.
--   * No mueve stock ni costos: eso lo hace la labor cuando el plaguero termina.
--   * El estado no es una columna: está hecha si tiene una labor vigente (labor.orden_id), así que anular la labor la
--     devuelve a pendiente. Una orden tiene, como mucho, una labor vigente.
--   * No se edita: se anula y se hace otra (RN-09). Las cargan el dueño y el encargado; el encargado anula las suyas, y
--     cualquiera de los dos marca como hecha la del otro (carga la labor, no cambia la orden).
--   * El tanque y el caldo de cada equipo los carga el dueño (equipo_pulverizador) y se pueden cambiar en cada orden.

-- Tanque y caldo de cada equipo. Como los valores de referencia, un cambio es una fila nueva y rige la última. Por ahora
-- hay uno por tipo de equipo; si un productor tiene dos mosquitos, acá va el nombre de cada uno.
create table public.equipo_pulverizador (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  equipo text not null check (equipo in ('mosquito', 'dron')),
  tanque_l numeric(10, 2) not null check (tanque_l > 0),
  caldo_l_ha numeric(10, 2) not null check (caldo_l_ha > 0),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  creado_en timestamptz not null default now(),
  -- Orden exacto de carga: el último es el que rige.
  orden bigint generated always as identity,
  unique (establecimiento_id, id)
);
create index equipo_pulverizador_vigente_idx on public.equipo_pulverizador (establecimiento_id, equipo, orden desc);
comment on table public.equipo_pulverizador is
  'Tanque y caldo de cada equipo, para proponerlos en las órdenes de trabajo. Rige la última fila de cada equipo.';

select app.proteger_tabla('public.equipo_pulverizador', p_carga => true);
select app.rechazar_no_finitos('public.equipo_pulverizador');
revoke insert, update on public.equipo_pulverizador from micampo_app;
grant insert (establecimiento_id, equipo, tanque_l, caldo_l_ha) on public.equipo_pulverizador to micampo_app;
create policy equipo_pulverizador_solo_dueno on public.equipo_pulverizador as restrictive for insert to micampo_app
  with check ((select app.es_dueno()));

create table public.orden_trabajo (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  -- Correlativo por establecimiento; lo pone el sistema. Una anulada no libera el suyo.
  numero integer not null check (numero > 0),
  lote_id uuid not null,
  fecha date not null,
  ha numeric(10, 2) not null check (ha > 0),
  equipo text not null check (equipo in ('mosquito', 'dron')),
  tanque_l numeric(10, 2) not null check (tanque_l > 0),
  caldo_l_ha numeric(10, 2) not null check (caldo_l_ha > 0),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  origen text not null default app.origen() check (origen in ('bot', 'panel', 'administrador')),
  mensaje_id uuid default app.mensaje_id(),
  anulada_en timestamptz,
  anulada_por uuid references public.usuario (id),
  motivo_anulacion text,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  unique (establecimiento_id, numero),
  foreign key (establecimiento_id, lote_id) references public.lote (establecimiento_id, id),
  check ((anulada_en is null) = (anulada_por is null))
);
create index orden_trabajo_lote_idx on public.orden_trabajo (establecimiento_id, lote_id);
comment on table public.orden_trabajo is
  'Órdenes para el plaguero. Está hecha si tiene una labor vigente (labor.orden_id); las tachadas se calculan.';

create table public.orden_insumo (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  orden_id uuid not null,
  producto_id uuid not null,
  dosis_ha numeric(14, 4) not null check (dosis_ha > 0),   -- en la unidad del producto: litros o kilos por ha
  posicion smallint not null check (posicion > 0),          -- el orden en que se dijeron
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  unique (orden_id, producto_id),
  unique (orden_id, posicion),
  foreign key (establecimiento_id, orden_id) references public.orden_trabajo (establecimiento_id, id),
  foreign key (establecimiento_id, producto_id) references public.producto (establecimiento_id, id)
);
create index orden_insumo_orden_idx on public.orden_insumo (establecimiento_id, orden_id);
create index orden_insumo_producto_idx on public.orden_insumo (establecimiento_id, producto_id);

select app.proteger_tabla('public.orden_trabajo', p_carga => true);
select app.proteger_tabla('public.orden_insumo');
select app.rechazar_no_finitos('public.orden_trabajo');
select app.rechazar_no_finitos('public.orden_insumo');

revoke insert, update on public.orden_trabajo from micampo_app;
grant insert (establecimiento_id, lote_id, fecha, ha, equipo, tanque_l, caldo_l_ha) on public.orden_trabajo to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.orden_trabajo to micampo_app;
create trigger orden_trabajo_reglas_carga before update on public.orden_trabajo
  for each row execute function app.reglas_carga();
revoke insert, update on public.orden_insumo from micampo_app;
grant insert (establecimiento_id, orden_id, producto_id, dosis_ha, posicion) on public.orden_insumo to micampo_app;

-- El número: uno más que el último del establecimiento, anuladas incluidas. El candado hace que dos órdenes a la vez
-- no tomen el mismo.
create function app.orden_trabajo_numerar() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('orden_trabajo:' || new.establecimiento_id, 0));
  select coalesce(max(o.numero), 0) + 1 into new.numero
  from public.orden_trabajo o where o.establecimiento_id = new.establecimiento_id;
  return new;
end
$$;
create trigger orden_trabajo_numerar before insert on public.orden_trabajo
  for each row execute function app.orden_trabajo_numerar();

-- Los productos de la orden se cargan con ella, en la misma transacción (now() es la hora en que empezó).
create function app.orden_insumo_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if exists (select 1 from public.orden_trabajo o where o.id = new.orden_id and o.creado_en <> now()) then
    raise exception 'la orden ya está guardada: para cambiarla, anulala y hacé otra' using errcode = '23514';
  end if;
  if exists (select 1 from public.producto p where p.id = new.producto_id and p.unidad not in ('l', 'kg')) then
    raise exception 'en una orden van productos en litros o en kilos' using errcode = '23514';
  end if;
  return new;
end
$$;
create trigger orden_insumo_antes_de_insertar before insert on public.orden_insumo
  for each row execute function app.orden_insumo_antes_de_insertar();

-- La labor que hizo la orden ----------------------------------------------------------------------------------------
alter table public.labor
  add column orden_id uuid,
  add constraint labor_orden_fkey foreign key (establecimiento_id, orden_id)
    references public.orden_trabajo (establecimiento_id, id);
create unique index labor_orden_vigente_idx on public.labor (orden_id) where orden_id is not null and anulada_en is null;
create index labor_orden_idx on public.labor (establecimiento_id, orden_id) where orden_id is not null;
comment on column public.labor.orden_id is 'La orden de trabajo que se hizo con esta labor. Nulo: se cargó sin orden.';
grant insert (orden_id) on public.labor to micampo_app;

-- La labor es del lote y del equipo de la orden; la fecha, las ha y las dosis pueden ser otras (lo que pasó de verdad).
-- El candado (for share) espera a quien esté anulando la orden en ese momento.
create function app.labor_de_una_orden() returns trigger
language plpgsql set search_path = ''
as $$
declare o public.orden_trabajo;
begin
  select * into o from public.orden_trabajo where id = new.orden_id for share;
  if not found then
    raise exception 'la orden no existe' using errcode = '22023';
  end if;
  if o.anulada_en is not null then
    raise exception 'la orden está anulada' using errcode = '23514';
  end if;
  if o.lote_id is distinct from new.lote_id then
    raise exception 'la orden es para otro lote' using errcode = '23514';
  end if;
  if o.equipo is distinct from (select t.equipo from public.tipo_labor t where t.id = new.tipo_labor_id) then
    raise exception 'la orden es para otro equipo' using errcode = '23514';
  end if;
  return new;
end
$$;
create trigger labor_de_una_orden before insert on public.labor
  for each row when (new.orden_id is not null) execute function app.labor_de_una_orden();

-- Una orden hecha no se anula: primero se anula su labor, que la devuelve a pendiente.
create function app.orden_trabajo_antes_de_anular() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if exists (select 1 from public.labor l where l.orden_id = new.id and l.anulada_en is null) then
    raise exception 'la orden ya está hecha: anulá primero la labor' using errcode = '23514', hint = 'orden_hecha';
  end if;
  return new;
end
$$;
create trigger orden_trabajo_antes_de_anular before update of anulada_en on public.orden_trabajo
  for each row when (old.anulada_en is null and new.anulada_en is not null)
  execute function app.orden_trabajo_antes_de_anular();

revoke execute on all functions in schema app from public;
