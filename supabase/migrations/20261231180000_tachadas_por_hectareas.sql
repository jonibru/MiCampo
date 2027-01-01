-- Las tachadas de una orden, dichas por sus hectáreas («2 de 55»; pedido de Maxi del 31/12/2026, RF-46).
--   * orden_tachada lleva una fila por medida: cuántas y de cuántas ha. Sin filas, se calculan con el tanque y el caldo, como
--     hasta ahora.
--   * Con las tachadas dichas, el tanque y el caldo pueden faltar: rara vez se habla de litros.
--   * De un producto se puede decir cuánto va en cada tachada («30 kilos de sulfato por tachada», «una bolsa por tanque») en vez
--     de la dosis por ha.
alter table public.orden_trabajo
  alter column tanque_l drop not null,
  alter column caldo_l_ha drop not null;
comment on table public.orden_trabajo is
  'Órdenes para el plaguero. Está hecha si tiene una labor vigente (labor.orden_id); qué va en cada tachada se calcula.';
comment on column public.orden_trabajo.caldo_l_ha is
  'Litros por ha. Nulo, con las tachadas dichas: es el tanque lleno en la más grande.';

create table public.orden_tachada (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  orden_id uuid not null,
  posicion smallint not null check (posicion > 0),          -- el orden en que se dijeron
  cantidad smallint not null check (cantidad between 1 and 200),
  ha numeric(12, 4) not null check (ha > 0),                -- de cada una; con 4 decimales, para repartir en partes iguales
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  unique (orden_id, posicion),
  foreign key (establecimiento_id, orden_id) references public.orden_trabajo (establecimiento_id, id)
);
create index orden_tachada_orden_idx on public.orden_tachada (establecimiento_id, orden_id);
comment on table public.orden_tachada is 'Las tachadas dichas de una orden, por medida. Sin filas: salen del tanque y el caldo.';

select app.proteger_tabla('public.orden_tachada');
select app.rechazar_no_finitos('public.orden_tachada');
revoke insert, update on public.orden_tachada from micampo_app;
grant insert (establecimiento_id, orden_id, posicion, cantidad, ha) on public.orden_tachada to micampo_app;

-- Se cargan con la orden, en la misma transacción, igual que sus productos.
create function app.orden_tachada_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if exists (select 1 from public.orden_trabajo o where o.id = new.orden_id and o.creado_en <> now()) then
    raise exception 'la orden ya está guardada: para cambiarla, anulala y hacé otra' using errcode = '23514';
  end if;
  return new;
end
$$;
create trigger orden_tachada_antes_de_insertar before insert on public.orden_tachada
  for each row execute function app.orden_tachada_antes_de_insertar();

-- Sin tanque o sin caldo, tiene que tener las tachadas: si no, no hay con qué calcularla. Se mira al terminar la transacción.
create function app.orden_trabajo_con_que_calcular() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if not exists (select 1 from public.orden_tachada t where t.orden_id = new.id) then
    raise exception 'a la orden le faltan las tachadas, o el tanque y el caldo' using errcode = '23514';
  end if;
  return null;
end
$$;
create constraint trigger orden_trabajo_con_que_calcular after insert on public.orden_trabajo
  deferrable initially deferred
  for each row when (new.tanque_l is null or new.caldo_l_ha is null)
  execute function app.orden_trabajo_con_que_calcular();

-- Lo que se dijo por tachada. dosis_ha queda igual, como la que resulta (el total ÷ las ha), para los costos y los promedios.
alter table public.orden_insumo
  add column por_tachada numeric(14, 4) check (por_tachada > 0),
  add column envase text check (envase in ('bolsa', 'bidon')),
  add column envase_trae numeric(12, 3) check (envase_trae > 0),
  add constraint orden_insumo_envase check ((envase is null) = (envase_trae is null) and (envase is null or por_tachada is not null));
comment on column public.orden_insumo.por_tachada is
  'Cuánto va en cada tachada, sea del tamaño que sea, en la unidad del producto. Nulo: va por ha.';
comment on column public.orden_insumo.envase_trae is
  'Los kilos o litros de cada bolsa o bidón. La próxima orden con ese producto lo toma de acá.';
select app.rechazar_no_finitos('public.orden_insumo');
grant insert (por_tachada, envase, envase_trae) on public.orden_insumo to micampo_app;

revoke execute on all functions in schema app from public;
