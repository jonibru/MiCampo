-- Cosecha, silobolsas, acopio y ventas (pedido de Maxi, 28/12/2026; RF-14, RF-16, RF-30, RF-41, RN-20, RN-33).
--
-- Los kilos de la cosecha se cargan una sola vez y de ahí salen el rinde del lote, el stock de granos y el margen.
--   * app.cargar_cosecha carga juntos la cosecha, su movimiento de granos y, si hace falta, la silobolsa nueva (RNF-01).
--   * Una silobolsa puede llevar grano de varios lotes y de varios días: cada carga es una cosecha con su lote. Los
--     movimientos que tocan el bolsón ahora dicen de qué silobolsa son.
--   * La cosecha puede salir vendida derecho del lote (destino 'directa'). RN-06 la había sacado: cambia por este pedido.
--   * Una venta puede ir sin precio y completarse después. Lleva condición, 1 salvo que se diga 2, y el comprador si se dice.
--   * Dos salidas nuevas: 'alquiler' (grano que se le entrega al dueño del campo) y 'vaciado' (la bolsa quedó vacía: lo que
--     sobraba en los papeles sale del stock, y el rinde no se corrige).
-- No modifica los kilos de ninguna carga hecha.

-- La cosecha vendida derecho del lote --------------------------------------------------------------------------------

alter table public.cosecha drop constraint cosecha_destino_check;
alter table public.cosecha add constraint cosecha_destino_check check (destino in ('bolson', 'acopio', 'directa'));
alter table public.cosecha drop constraint cosecha_origen_check;
alter table public.cosecha add constraint cosecha_origen_check check (origen in ('bot', 'panel', 'administrador'));
alter table public.movimiento_grano drop constraint movimiento_grano_origen_check;
alter table public.movimiento_grano add constraint movimiento_grano_origen_check
  check (origen in ('bot', 'panel', 'administrador'));

-- Los movimientos ----------------------------------------------------------------------------------------------------

alter table public.movimiento_grano
  add column condicion smallint check (condicion in (1, 2)),
  add column comprador text,
  add column campo_id uuid,
  add constraint movimiento_grano_campo_fkey foreign key (establecimiento_id, campo_id)
    references public.campo (establecimiento_id, id);
create index movimiento_grano_campo_idx on public.movimiento_grano (establecimiento_id, campo_id) where campo_id is not null;
update public.movimiento_grano set condicion = 1 where tipo = 'venta';

-- El control del precio de las ventas no tiene nombre: se busca por lo que dice, y si no aparece justo uno no se aplica nada.
do $$
declare v_nombres text[];
begin
  select array_agg(conname) into v_nombres from pg_catalog.pg_constraint
  where conrelid = 'public.movimiento_grano'::regclass and contype = 'c'
    and pg_catalog.pg_get_constraintdef(oid) ~ 'tipo = ''venta''.*precio_bruto_t_usd IS NOT NULL';
  if coalesce(array_length(v_nombres, 1), 0) <> 1 then
    raise exception 'se esperaba un solo control del precio en movimiento_grano y hay %', coalesce(v_nombres::text, '0');
  end if;
  execute format('alter table public.movimiento_grano drop constraint %I', v_nombres[1]);
end
$$;
alter table public.movimiento_grano
  drop constraint movimiento_grano_kg_check,
  drop constraint movimiento_grano_tipo_check,
  drop constraint movimiento_grano_sentido,
  drop constraint movimiento_grano_silobolsa_con_bolsa,
  add constraint movimiento_grano_kg_check check (kg > 0 or (tipo = 'vaciado' and kg = 0)),
  add constraint movimiento_grano_tipo_check
    check (tipo in ('cosecha', 'silobolsa', 'envio', 'venta', 'ajuste', 'alquiler', 'vaciado')),
  add constraint movimiento_grano_sentido check (coalesce(case tipo
    when 'cosecha' then desde is null and hacia is not null
    when 'silobolsa' then desde is null and hacia = 'bolson'
    when 'envio' then desde = 'bolson' and hacia = 'acopio'
    when 'venta' then desde in ('bolson', 'acopio') and hacia = 'vendido'
    when 'ajuste' then desde in ('bolson', 'acopio') and hacia is null
    when 'alquiler' then desde in ('bolson', 'acopio') and hacia is null
    when 'vaciado' then desde = 'bolson' and hacia is null
  end, false)),
  -- La silobolsa va en lo que entra o sale del bolsón. Lo cargado antes de esta migración puede no tenerla.
  add constraint movimiento_grano_silobolsa_con_bolsa check (
    case when silobolsa_id is null then tipo not in ('silobolsa', 'vaciado')
         else desde is not distinct from 'bolson' or hacia is not distinct from 'bolson' end),
  add constraint movimiento_grano_precio_de_lo_vendido
    check (precio_bruto_t_usd is null or hacia is not distinct from 'vendido'),
  add constraint movimiento_grano_condicion_de_lo_vendido
    check ((condicion is not null) = (hacia is not distinct from 'vendido')),
  add constraint movimiento_grano_comprador_de_lo_vendido
    check (comprador is null or hacia is not distinct from 'vendido'),
  add constraint movimiento_grano_comprador_largo check (length(comprador) <= 120),
  add constraint movimiento_grano_comprador_visible check (comprador is null or comprador ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  add constraint movimiento_grano_campo_del_alquiler check ((campo_id is not null) = (tipo = 'alquiler'));
create unique index movimiento_grano_vaciado_idx on public.movimiento_grano (silobolsa_id)
  where tipo = 'vaciado' and anulada_en is null;

comment on column public.movimiento_grano.silobolsa_id is 'La silobolsa a la que entra o de la que sale el grano.';
comment on column public.movimiento_grano.condicion is 'De lo vendido: 1 salvo que se diga 2.';
comment on column public.movimiento_grano.precio_bruto_t_usd is 'De lo vendido. Nulo: todavía no se sabe.';
comment on column public.movimiento_grano.campo_id is 'De un alquiler pagado con grano: el campo que se paga.';

-- Lo que se revisa al cargar un movimiento de una silobolsa. Corre con permisos del sistema para ver la bolsa y sus
-- movimientos; quién puede cargar lo sigue decidiendo el RLS de movimiento_grano.
create function app.movimiento_de_silobolsa() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  s record;
  v_vaciada date;
begin
  select nombre, cultivo_id, anulada_en, fecha into s from public.silobolsa
  where id = new.silobolsa_id and establecimiento_id = new.establecimiento_id
  for no key update;
  if not found then
    return new;                                            -- la rechaza la clave foránea
  end if;
  if s.anulada_en is not null then
    raise exception 'la silobolsa «%» está anulada', s.nombre using errcode = '23514', hint = 'silobolsa_anulada';
  end if;
  if s.cultivo_id <> new.cultivo_id then
    raise exception 'la silobolsa «%» tiene %: no se le mezcla otro grano', s.nombre,
      (select lower(nombre) from public.cultivo where id = s.cultivo_id) using errcode = '23514', hint = 'cultivo_distinto';
  end if;
  if new.desde = 'bolson' and new.fecha < s.fecha then
    raise exception 'la silobolsa «%» se armó el %: no pudo salir grano antes', s.nombre, to_char(s.fecha, 'DD/MM/YYYY')
      using errcode = '23514', hint = 'antes_de_armarla';
  end if;
  select fecha into v_vaciada from public.movimiento_grano
  where silobolsa_id = new.silobolsa_id and tipo = 'vaciado' and anulada_en is null;
  if found and (new.tipo = 'vaciado' or new.fecha > v_vaciada) then
    raise exception 'la silobolsa «%» quedó vacía el %', s.nombre, to_char(v_vaciada, 'DD/MM/YYYY')
      using errcode = '23514', hint = 'silobolsa_vacia';
  end if;
  if new.tipo = 'vaciado' and exists (
    select 1 from public.movimiento_grano
    where silobolsa_id = new.silobolsa_id and anulada_en is null and fecha > new.fecha) then
    raise exception 'la silobolsa «%» tiene cargas después de esa fecha', s.nombre
      using errcode = '23514', hint = 'cargas_posteriores';
  end if;
  return new;
end
$$;
create trigger movimiento_de_silobolsa before insert on public.movimiento_grano
  for each row when (new.silobolsa_id is not null and new.tipo <> 'silobolsa')
  execute function app.movimiento_de_silobolsa();

-- Lo vendido es condición 1 si no se dice otra cosa. Los kilos de una silobolsa armada los carga solo app.cargar_silobolsa.
create function app.movimiento_de_grano_vendido() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and new.tipo = 'silobolsa' and new.silobolsa_id is not null then
    raise exception 'los kilos de una silobolsa armada se cargan con la silobolsa' using errcode = '42501';
  end if;
  if new.hacia = 'vendido' then
    new.condicion := coalesce(new.condicion, 1);
  end if;
  return new;
end
$$;
create trigger movimiento_de_grano_vendido before insert on public.movimiento_grano
  for each row execute function app.movimiento_de_grano_vendido();

grant insert (silobolsa_id, condicion, comprador, campo_id) on public.movimiento_grano to micampo_app;
-- El precio que faltaba. Quién puede lo decide app.reglas_carga: el encargado, solo en lo que cargó.
grant update (precio_bruto_t_usd) on public.movimiento_grano to micampo_app;

-- Cargar la cosecha --------------------------------------------------------------------------------------------------

-- Devuelve el id de la cosecha. Corre con permisos del sistema, así que revisa a mano lo que harían el RLS y
-- app.origen_de_carga, como app.cargar_silobolsa.
create function app.cargar_cosecha(
  p_ciclo uuid, p_fecha date, p_kg numeric, p_destino text,
  p_silobolsa uuid default null, p_nombre_nueva text default null, p_lote_silobolsa uuid default null,
  p_acopio uuid default null, p_precio_t numeric default null, p_condicion integer default null,
  p_comprador text default null, p_humedad numeric default null, p_vacia uuid default null
) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  c record;
  v_silobolsa uuid := p_silobolsa;
  v_ref uuid; v_embolsado numeric;
  v_id uuid;
begin
  if app.establecimiento_id() is null or not coalesce(app.es_miembro(), false) then
    raise exception 'no tenés permiso para cargar cosechas en este establecimiento' using errcode = '42501';
  end if;
  if (app.origen() = 'administrador') is distinct from app.es_administrador_en_contexto() then
    raise exception 'el origen administrador solo lo pone el ingreso del administrador' using errcode = '42501';
  end if;
  select id, lote_id, cultivo_id, campana_anio, fecha_inicio into c from public.ciclo
  where id = p_ciclo and establecimiento_id = app.establecimiento_id();
  if not found then
    raise exception 'el ciclo no existe' using errcode = '22023';
  end if;
  if p_fecha < c.fecha_inicio then
    raise exception 'el ciclo de % empezó el %: no se pudo cosechar antes', app.nombre_ciclo(c.id),
      to_char(c.fecha_inicio, 'DD/MM/YYYY') using errcode = '23514', hint = 'antes_de_la_siembra';
  end if;
  if (p_destino = 'bolson') is distinct from (p_silobolsa is not null or p_nombre_nueva is not null)
     or (p_silobolsa is not null and p_nombre_nueva is not null) then
    raise exception 'falta decir en qué silobolsa va el grano' using errcode = '22023', hint = 'falta_silobolsa';
  end if;
  if p_vacia is not null and (p_nombre_nueva is null or not exists (
    select 1 from public.producto
    where id = p_vacia and establecimiento_id = app.establecimiento_id() and categoria = 'silobolsa')) then
    raise exception 'esa silobolsa vacía no existe' using errcode = '22023';
  end if;

  if p_destino = 'bolson' then
    select id, valor into v_ref, v_embolsado from app.valor_referencia_vigente('embolsado', p_fecha, null, c.cultivo_id, c.campana_anio);
  end if;
  insert into public.cosecha
    (establecimiento_id, ciclo_id, fecha, kg, humedad_pct, destino, acopio_id, valor_referencia_id, precio_embolsado_t_usd,
     costo_embolsado_usd)
  values
    (app.establecimiento_id(), p_ciclo, p_fecha, p_kg, p_humedad, p_destino, p_acopio,
     case when p_destino = 'bolson' then v_ref end, case when p_destino = 'bolson' then v_embolsado end,
     case when p_destino = 'bolson' then round(p_kg / 1000 * v_embolsado, 2) end)
  returning id into v_id;

  if p_nombre_nueva is not null then
    insert into public.silobolsa (establecimiento_id, nombre, lote_id, cultivo_id, fecha)
    values (app.establecimiento_id(), p_nombre_nueva, p_lote_silobolsa, c.cultivo_id, p_fecha)
    returning id into v_silobolsa;
    if p_vacia is not null then
      insert into public.movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo, silobolsa_id)
      values (app.establecimiento_id(), p_vacia, p_fecha, -1, 'uso', v_silobolsa);
    end if;
  end if;

  insert into public.movimiento_grano
    (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, acopio_id, cosecha_id, silobolsa_id, precio_bruto_t_usd, condicion,
     comprador)
  values
    (app.establecimiento_id(), c.cultivo_id, p_fecha, p_kg, 'cosecha',
     case p_destino when 'directa' then 'vendido' else p_destino end, p_acopio, v_id, v_silobolsa, p_precio_t,
     case when p_destino = 'directa' then coalesce(p_condicion, 1) end, p_comprador);
  return v_id;
end
$$;

-- Anular --------------------------------------------------------------------------------------------------------------

-- Anular la cosecha anula sus kilos. Si la silobolsa se había armado con ella y no le queda nada adentro, también se anula.
create function app.cosecha_despues_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  v_silobolsa uuid;
  v_motivo text := coalesce(new.motivo_anulacion, 'cosecha anulada');
begin
  update public.movimiento_grano set
    anulada_en = new.anulada_en, anulada_por = new.anulada_por, motivo_anulacion = v_motivo
  where cosecha_id = new.id and anulada_en is null
  returning silobolsa_id into v_silobolsa;
  if v_silobolsa is null then
    return null;
  end if;
  perform 1 from public.silobolsa where id = v_silobolsa for no key update;
  if exists (select 1 from public.movimiento_grano
             where silobolsa_id = v_silobolsa and anulada_en is null and hacia = 'bolson') then
    return null;
  end if;
  if exists (select 1 from public.movimiento_grano where silobolsa_id = v_silobolsa and anulada_en is null) then
    raise exception 'de la silobolsa «%» ya salió grano: primero hay que anular esas salidas',
      (select nombre from public.silobolsa where id = v_silobolsa) using errcode = '23514', hint = 'silobolsa_con_salidas';
  end if;
  update public.silobolsa set
    anulada_en = new.anulada_en, anulada_por = new.anulada_por, motivo_anulacion = v_motivo
  where id = v_silobolsa and anulada_en is null;
  return null;
end
$$;
create trigger cosecha_despues_de_anular after update of anulada_en on public.cosecha
  for each row when (old.anulada_en is null and new.anulada_en is not null)
  execute function app.cosecha_despues_de_anular();

-- Una silobolsa con cosechas o salidas no se anula por su cuenta: se perderían esas cargas.
create function app.silobolsa_antes_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if exists (select 1 from public.movimiento_grano
             where silobolsa_id = new.id and anulada_en is null and tipo <> 'silobolsa') then
    raise exception 'la silobolsa «%» tiene cosechas o salidas cargadas: primero hay que anularlas', new.nombre
      using errcode = '23514', hint = 'silobolsa_con_cargas';
  end if;
  return new;
end
$$;
create trigger silobolsa_antes_de_anular before update of anulada_en on public.silobolsa
  for each row when (old.anulada_en is null and new.anulada_en is not null)
  execute function app.silobolsa_antes_de_anular();

create or replace function app.movimiento_grano_antes_de_actualizar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and new.anulada_en is distinct from old.anulada_en then
    if old.tipo = 'silobolsa' then
      raise exception 'los kilos de una silobolsa se anulan anulando la silobolsa' using errcode = '42501';
    elsif old.tipo = 'cosecha' then
      raise exception 'los kilos de una cosecha se anulan anulando la cosecha' using errcode = '42501';
    end if;
  end if;
  return new;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.cargar_cosecha(uuid, date, numeric, text, uuid, text, uuid, uuid, numeric, integer, text, numeric,
                                             uuid) to micampo_app;
