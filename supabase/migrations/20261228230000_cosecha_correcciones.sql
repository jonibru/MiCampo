-- Correcciones a la cosecha y los granos (revisión de Joni del 28/12/2026; RF-14, RF-16, RF-41, RN-01, RN-09, RN-10, RN-32,
-- RB-18). Va después de 20261228200000_cosecha_y_granos.sql. No cambia los kilos de ninguna carga hecha.
--
--   * Una silobolsa que ya se dio por vacía no pierde kilos: lo que se carga atrasado corrige cuánto sobraba al vaciarla, y lo que
--     entró o salió de ella no se anula sin deshacer antes el vaciado.
--   * Una salida mayor que lo que había queda marcada para revisar (RN-32).
--   * El precio ya puesto de una venta lo cambia solo quien ve todo (RB-18).
--   * La cosecha de una silobolsa que ya estaba cargada se puede unir con esos kilos, en lugar de contarlos dos veces.
--   * El precio de embolsar que se carga después completa las cosechas que quedaron sin ese costo, como en las labores.
--   * Una venta puede ir en pesos, con el tipo de cambio del día o el que se diga (RN-01, RF-16).

-- El precio de venta dicho en pesos ----------------------------------------------------------------------------------

alter table public.movimiento_grano
  add column precio_moneda text not null default 'USD' check (precio_moneda in ('USD', 'ARS')),
  add column precio_dicho_t numeric(18, 2) check (precio_dicho_t > 0),
  add column precio_tipo_cambio numeric(14, 4) check (precio_tipo_cambio > 0),
  add column precio_tipo_cambio_fuente text check (precio_tipo_cambio_fuente in ('automatico', 'manual')),
  add constraint movimiento_grano_precio_en_pesos check (
    case when precio_moneda = 'ARS'
         then precio_dicho_t is not null and precio_tipo_cambio is not null and precio_tipo_cambio_fuente is not null
              and precio_bruto_t_usd is not null
         else precio_dicho_t is null and precio_tipo_cambio is null and precio_tipo_cambio_fuente is null end);
select app.rechazar_no_finitos('public.movimiento_grano');
comment on column public.movimiento_grano.precio_dicho_t is
  'De una venta en pesos: el precio por tonelada que se dijo. En dólares va en precio_bruto_t_usd, que calcula la base.';
grant insert (precio_moneda, precio_dicho_t, precio_tipo_cambio) on public.movimiento_grano to micampo_app;
grant update (precio_moneda, precio_dicho_t, precio_tipo_cambio) on public.movimiento_grano to micampo_app;

create function app.movimiento_grano_precio_en_pesos() returns trigger
language plpgsql set search_path = ''
as $$
declare v_tc record;
begin
  if tg_op = 'UPDATE' and new.precio_moneda = old.precio_moneda and new.precio_dicho_t is not distinct from old.precio_dicho_t
     and new.precio_tipo_cambio is not distinct from old.precio_tipo_cambio then
    return new;
  end if;
  if new.precio_moneda = 'ARS' and new.precio_dicho_t is null then
    raise exception 'falta el precio en pesos' using errcode = '23514';
  end if;
  select * into v_tc from app.tipo_cambio_de_carga(new.precio_moneda, new.precio_tipo_cambio, new.fecha);
  new.precio_tipo_cambio := v_tc.tipo_cambio;
  new.precio_tipo_cambio_fuente := v_tc.fuente;
  if new.precio_moneda = 'ARS' then
    new.precio_bruto_t_usd := round(new.precio_dicho_t / v_tc.tipo_cambio, 4);
  end if;
  return new;
end
$$;
create trigger movimiento_grano_precio_en_pesos before insert or update on public.movimiento_grano
  for each row execute function app.movimiento_grano_precio_en_pesos();

-- Cuánto hay ---------------------------------------------------------------------------------------------------------

-- Los kilos de una silobolsa o de un grano en un acopio, sin contar el vaciado. Puede dar negativo (RN-32).
create function app.grano_en(p_establecimiento uuid, p_silobolsa uuid, p_acopio uuid, p_cultivo uuid) returns numeric
language sql stable security definer set search_path = ''
as $$
  select coalesce(sum(case when m.hacia = 'bolson' or (p_silobolsa is null and m.hacia = 'acopio') then m.kg else -m.kg end), 0)
  from public.movimiento_grano m
  where m.establecimiento_id = p_establecimiento and m.anulada_en is null and m.tipo <> 'vaciado'
    and case when p_silobolsa is not null then m.silobolsa_id = p_silobolsa
             else m.acopio_id = p_acopio and m.cultivo_id = p_cultivo and 'acopio' in (m.desde, m.hacia) end
$$;

-- Como en 20261228200000, y además: cuánto sobraba al vaciar lo calcula la base, con la silobolsa bloqueada, y se corrige si
-- después se carga algo de antes de esa fecha.
create or replace function app.movimiento_de_silobolsa() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  s record;
  v record;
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
  select id, fecha into v from public.movimiento_grano
  where silobolsa_id = new.silobolsa_id and tipo = 'vaciado' and anulada_en is null;
  if found and (new.tipo = 'vaciado' or new.fecha > v.fecha) then
    raise exception 'la silobolsa «%» quedó vacía el %', s.nombre, to_char(v.fecha, 'DD/MM/YYYY')
      using errcode = '23514', hint = 'silobolsa_vacia';
  end if;
  if new.tipo = 'vaciado' then
    if exists (select 1 from public.movimiento_grano
               where silobolsa_id = new.silobolsa_id and anulada_en is null and fecha > new.fecha) then
      raise exception 'la silobolsa «%» tiene cargas después de esa fecha', s.nombre
        using errcode = '23514', hint = 'cargas_posteriores';
    end if;
    new.kg := greatest(app.grano_en(new.establecimiento_id, new.silobolsa_id, null, null), 0);
  elsif v.id is not null then
    update public.movimiento_grano set kg = greatest(
      app.grano_en(new.establecimiento_id, new.silobolsa_id, null, null) + case when new.hacia = 'bolson' then new.kg else -new.kg end, 0)
    where id = v.id;
  end if;
  return new;
end
$$;

-- RN-32: lo que sale de más se permite, se avisa y queda marcado.
create function app.movimiento_grano_revisar() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if new.desde is not null and new.tipo <> 'vaciado' and (new.silobolsa_id is not null or new.desde = 'acopio') then
    new.revisar := app.grano_en(new.establecimiento_id, case when new.desde = 'bolson' then new.silobolsa_id end, new.acopio_id,
                                new.cultivo_id) < new.kg;
  end if;
  return new;
end
$$;
create trigger movimiento_grano_revisar before insert on public.movimiento_grano
  for each row execute function app.movimiento_grano_revisar();

-- Lo mismo al anular algo que había entrado y ya se usó: se marca la última salida de ese lugar.
create function app.movimiento_grano_despues_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare v_silobolsa uuid := case when new.hacia = 'bolson' then new.silobolsa_id end;
begin
  if app.grano_en(new.establecimiento_id, v_silobolsa, new.acopio_id, new.cultivo_id) < 0 then
    update public.movimiento_grano set revisar = true where id = (
      select m.id from public.movimiento_grano m
      where m.establecimiento_id = new.establecimiento_id and m.anulada_en is null and m.tipo <> 'vaciado'
        and case when v_silobolsa is not null then m.desde = 'bolson' and m.silobolsa_id = v_silobolsa
                 else m.desde = 'acopio' and m.acopio_id = new.acopio_id and m.cultivo_id = new.cultivo_id end
      order by m.fecha desc, m.orden desc limit 1);
  end if;
  return null;
end
$$;
create trigger movimiento_grano_despues_de_anular after update of anulada_en on public.movimiento_grano
  for each row when (old.anulada_en is null and new.anulada_en is not null and new.hacia in ('bolson', 'acopio')
                     and new.tipo <> 'silobolsa')
  execute function app.movimiento_grano_despues_de_anular();

-- Lo que no se puede cambiar -------------------------------------------------------------------------------------------

create or replace function app.movimiento_grano_antes_de_actualizar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if new.anulada_en is not null and old.anulada_en is null and old.tipo not in ('vaciado', 'silobolsa')
     and old.silobolsa_id is not null and exists (
       select 1 from public.movimiento_grano
       where silobolsa_id = old.silobolsa_id and tipo = 'vaciado' and anulada_en is null) then
    raise exception 'la silobolsa «%» ya se dio por vacía: primero hay que deshacer eso',
      (select nombre from public.silobolsa where id = old.silobolsa_id) using errcode = '23514', hint = 'silobolsa_vaciada';
  end if;
  if current_user <> 'micampo_app' then
    return new;
  end if;
  if new.anulada_en is distinct from old.anulada_en then
    if old.tipo = 'silobolsa' then
      raise exception 'los kilos de una silobolsa se anulan anulando la silobolsa' using errcode = '42501';
    elsif old.tipo = 'cosecha' then
      raise exception 'los kilos de una cosecha se anulan anulando la cosecha' using errcode = '42501';
    end if;
  end if;
  if old.precio_bruto_t_usd is not null and app.visibilidad() is distinct from 'todo'
     and (new.precio_bruto_t_usd, new.precio_moneda, new.precio_dicho_t, new.precio_tipo_cambio)
         is distinct from (old.precio_bruto_t_usd, old.precio_moneda, old.precio_dicho_t, old.precio_tipo_cambio) then
    raise exception 'esa venta ya tiene precio: lo cambia quien ve los márgenes' using errcode = '42501';
  end if;
  return new;
end
$$;

-- El precio de embolsar que llega después (RN-10) -----------------------------------------------------------------------

-- Completa las cosechas embolsadas de ese grano y campaña que quedaron sin el costo. Las que ya lo tienen no cambian.
create function app.valor_referencia_completa_embolsado() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  update public.cosecha co set
    valor_referencia_id = new.id, precio_embolsado_t_usd = new.valor, costo_embolsado_usd = round(co.kg / 1000 * new.valor, 2)
  from public.ciclo c
  where c.id = co.ciclo_id and co.establecimiento_id = new.establecimiento_id and co.destino = 'bolson'
    and co.anulada_en is null and co.costo_embolsado_usd is null
    and co.cultivo_id = new.cultivo_id and c.campana_anio = new.campana_anio;
  return null;
end
$$;
create trigger valor_referencia_completa_embolsado after insert on public.valor_referencia
  for each row when (new.concepto = 'embolsado') execute function app.valor_referencia_completa_embolsado();

-- Unir una cosecha con los kilos que la silobolsa ya tenía ---------------------------------------------------------------

-- Una silobolsa tiene un solo movimiento vigente con lo que se le puso al armarla; los anulados quedan (RN-09).
drop index public.movimiento_grano_silobolsa_idx;
create unique index movimiento_grano_silobolsa_idx on public.movimiento_grano (silobolsa_id)
  where tipo = 'silobolsa' and anulada_en is null;

alter table public.cosecha
  add column movimiento_previo_id uuid,
  add constraint cosecha_movimiento_previo_fkey foreign key (establecimiento_id, movimiento_previo_id)
    references public.movimiento_grano (establecimiento_id, id);
comment on column public.cosecha.movimiento_previo_id is
  'Los kilos con que se había armado la silobolsa, que pasaron a ser de esta cosecha. Si se anula, vuelven a la silobolsa.';
create index cosecha_movimiento_previo_idx on public.cosecha (establecimiento_id, movimiento_previo_id)
  where movimiento_previo_id is not null;

-- Como en 20261228200000, y además: el precio puede ir en pesos y, con p_unir, los kilos son los que la silobolsa ya tenía desde
-- que se armó: pasan a ser de la cosecha, con la fecha que tenían, y no entran de nuevo. Si la cosecha dice otra cantidad, vale esa.
drop function app.cargar_cosecha(uuid, date, numeric, text, uuid, text, uuid, uuid, numeric, integer, text, numeric, uuid);
create function app.cargar_cosecha(
  p_ciclo uuid, p_fecha date, p_kg numeric, p_destino text,
  p_silobolsa uuid default null, p_nombre_nueva text default null, p_lote_silobolsa uuid default null,
  p_acopio uuid default null, p_precio_t numeric default null, p_condicion integer default null,
  p_comprador text default null, p_humedad numeric default null, p_vacia uuid default null,
  p_moneda text default 'USD', p_tipo_cambio numeric default null, p_unir boolean default false
) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare
  c record;
  v_silobolsa uuid := p_silobolsa;
  v_fecha date := p_fecha;
  v_previo uuid;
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
  if (p_destino = 'bolson') is distinct from (p_silobolsa is not null or p_nombre_nueva is not null)
     or (p_silobolsa is not null and p_nombre_nueva is not null) then
    raise exception 'falta decir en qué silobolsa va el grano' using errcode = '22023', hint = 'falta_silobolsa';
  end if;
  if p_vacia is not null and (p_nombre_nueva is null or not exists (
    select 1 from public.producto
    where id = p_vacia and establecimiento_id = app.establecimiento_id() and categoria = 'silobolsa')) then
    raise exception 'esa silobolsa vacía no existe' using errcode = '22023';
  end if;
  if p_unir then
    perform 1 from public.silobolsa
    where id = p_silobolsa and establecimiento_id = app.establecimiento_id() for no key update;
    update public.movimiento_grano set
      anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = 'pasó a ser una cosecha'
    where silobolsa_id = p_silobolsa and establecimiento_id = app.establecimiento_id() and tipo = 'silobolsa'
      and anulada_en is null and cultivo_id = c.cultivo_id
    returning id, fecha into v_previo, v_fecha;
    if v_previo is null then
      raise exception 'esa silobolsa ya no tiene esos kilos para unir con la cosecha' using errcode = '23514', hint = 'sin_que_unir';
    end if;
  end if;
  if v_fecha < c.fecha_inicio then
    raise exception 'el ciclo de % empezó el %: no se pudo cosechar antes', app.nombre_ciclo(c.id),
      to_char(c.fecha_inicio, 'DD/MM/YYYY') using errcode = '23514', hint = 'antes_de_la_siembra';
  end if;

  if p_destino = 'bolson' then
    select id, valor into v_ref, v_embolsado
    from app.valor_referencia_vigente('embolsado', v_fecha, null, c.cultivo_id, c.campana_anio);
  end if;
  insert into public.cosecha
    (establecimiento_id, ciclo_id, fecha, kg, humedad_pct, destino, acopio_id, valor_referencia_id, precio_embolsado_t_usd,
     costo_embolsado_usd, movimiento_previo_id)
  values
    (app.establecimiento_id(), p_ciclo, v_fecha, p_kg, p_humedad, p_destino, p_acopio,
     case when p_destino = 'bolson' then v_ref end, case when p_destino = 'bolson' then v_embolsado end,
     case when p_destino = 'bolson' then round(p_kg / 1000 * v_embolsado, 2) end, v_previo)
  returning id into v_id;

  if p_nombre_nueva is not null then
    insert into public.silobolsa (establecimiento_id, nombre, lote_id, cultivo_id, fecha)
    values (app.establecimiento_id(), p_nombre_nueva, p_lote_silobolsa, c.cultivo_id, v_fecha)
    returning id into v_silobolsa;
    if p_vacia is not null then
      insert into public.movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo, silobolsa_id)
      values (app.establecimiento_id(), p_vacia, v_fecha, -1, 'uso', v_silobolsa);
    end if;
  end if;

  insert into public.movimiento_grano
    (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, acopio_id, cosecha_id, silobolsa_id, precio_bruto_t_usd, condicion,
     comprador, precio_moneda, precio_dicho_t, precio_tipo_cambio)
  values
    (app.establecimiento_id(), c.cultivo_id, v_fecha, p_kg, 'cosecha',
     case p_destino when 'directa' then 'vendido' else p_destino end, p_acopio, v_id, v_silobolsa,
     case when p_moneda = 'USD' then p_precio_t end,
     case when p_destino = 'directa' then coalesce(p_condicion, 1) end, p_comprador, p_moneda,
     case when p_moneda = 'ARS' then p_precio_t end, p_tipo_cambio);
  return v_id;
end
$$;

-- Si la cosecha se había unido con los kilos de la silobolsa, al anularla esos kilos vuelven, como estaban.
create or replace function app.cosecha_despues_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  v_silobolsa uuid;
  v_motivo text := coalesce(new.motivo_anulacion, 'cosecha anulada');
begin
  if new.movimiento_previo_id is not null then
    insert into public.movimiento_grano
      (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, silobolsa_id, creado_por, origen, mensaje_id)
    select establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, silobolsa_id, creado_por, origen, mensaje_id
    from public.movimiento_grano where id = new.movimiento_previo_id;
  end if;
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

revoke execute on all functions in schema app from public;
grant execute on function app.cargar_cosecha(uuid, date, numeric, text, uuid, text, uuid, uuid, numeric, integer, text, numeric,
                                             uuid, text, numeric, boolean) to micampo_app;
