-- Sin temporales: la carpida manual se costea por ha y la labor "otra" con un costo dicho (decisión del equipo,
-- 17/12/2026; docs/decisiones-17-12.md; modifica RN-17, RF-27, la tabla `carpida` y la decisión del 26/11).
--
--   * Carpida manual: costeo 'por_ha', como las demás labores. Precio del servicio por ha de los valores de
--     referencia (`servicio_labor`), vigente a la fecha de la labor (RN-29), o el costo que diga el usuario
--     (por ha o total). Sin ninguno de los dos, costo incompleto. A diferencia de las demás, el costo dicho no exige
--     "contratada" (RF-10 no aplica a la carpida).
--   * "Otra": costeo 'costo_dicho', sin valor de referencia. Solo el costo que diga el usuario; sin él, costo
--     incompleto.
--   * Ya no se cargan temporales (`carpida`), personal propio ni el pago por día de referencia (`pago_dia_temporal`).
--   * Nada se borra. Las labores viejas con temporales o con personal propio conservan su detalle y su costo
--     (RN-10): ningún recálculo ni valor de referencia nuevo los cambia. Los valores `pago_dia_temporal` quedan
--     archivados (`archivado_en`): siguen en la tabla, pero ya no rigen.
--
-- En la nube, al 17/12/2026, no había carpidas ni labores "otra" cargadas, y había un solo pago por día de
-- referencia (se archiva).

-- Tipos de labor ------------------------------------------------------------------------------------------------

do $$
declare r record;
begin
  for r in
    select conname from pg_catalog.pg_constraint
    where conrelid = 'public.tipo_labor'::regclass and contype = 'c'
      and pg_catalog.pg_get_constraintdef(oid) like '%temporales%'
  loop
    execute format('alter table public.tipo_labor drop constraint %I', r.conname);
  end loop;
end
$$;

update public.tipo_labor set costeo = 'por_ha' where codigo = 'carpida';
update public.tipo_labor set costeo = 'costo_dicho' where codigo = 'otra';

alter table public.tipo_labor
  add constraint tipo_labor_costeo_check check (costeo in ('por_ha', 'costo_dicho'));

comment on column public.tipo_labor.costeo is
  'por_ha: valor de referencia del servicio × ha, o el costo dicho (en las labores con implemento, solo si fue '
  'contratada; en la carpida, siempre). costo_dicho: solo el costo que dice el usuario ("otra"). 17/12/2026.';

-- Valores de referencia: el pago por día de los temporales queda archivado ----------------------------------------

alter table public.valor_referencia
  add column archivado_en timestamptz;
select app.rechazar_no_finitos('public.valor_referencia');

comment on column public.valor_referencia.archivado_en is
  'Cuándo dejó de regir el concepto, por un cambio de diseño (no lo pone el backend). Ej.: pago_dia_temporal, '
  'archivado el 17/12/2026 porque la carpida pasó a costearse por ha. Una fila archivada no rige para nada.';

update public.valor_referencia set archivado_en = now()
where concepto = 'pago_dia_temporal' and archivado_en is null;

-- Un valor archivado no rige.
create or replace function app.valor_referencia_vigente(
  p_concepto text, p_fecha date, p_tipo_labor uuid default null, p_cultivo uuid default null,
  p_campana integer default null
) returns table (id uuid, valor numeric)
language sql stable set search_path = ''
as $$
  select v.id, v.valor
  from public.valor_referencia v
  where v.establecimiento_id = app.establecimiento_id()
    and v.concepto = p_concepto
    and v.tipo_labor_id is not distinct from p_tipo_labor
    and v.cultivo_id is not distinct from p_cultivo
    and v.campana_anio is not distinct from p_campana
    and v.archivado_en is null
  order by (v.vigente_desde <= p_fecha) desc,
           case when v.vigente_desde <= p_fecha then v.vigente_desde end desc nulls last,
           v.vigente_desde, v.orden desc
  limit 1
$$;

-- Los valores nuevos: todos en US$, y ya no el pago por día de los temporales.
create or replace function app.valor_referencia_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tipo public.tipo_labor;
begin
  if new.concepto = 'pago_dia_temporal' then
    raise exception 'el pago por día de los temporales ya no se carga: la carpida se costea por ha'
      using errcode = '23514';
  end if;
  if new.tipo_labor_id is not null then
    select * into v_tipo from public.tipo_labor where id = new.tipo_labor_id;
    if v_tipo.costeo <> 'por_ha' then
      raise exception '% no tiene precio por ha: se costea con el costo que dice el usuario', v_tipo.nombre
        using errcode = '23514';
    end if;
    if (new.concepto = 'pulverizacion') <> (v_tipo.equipo is not null) then
      raise exception 'el precio de una pulverización va por equipo y el de las demás labores como servicio'
        using errcode = '23514';
    end if;
  end if;
  if new.moneda <> 'USD' or new.valor_ars is not null then
    raise exception 'este valor de referencia va en US$' using errcode = '23514';
  end if;
  new.tipo_cambio := null;
  new.tipo_cambio_fuente := null;
  new.archivado_en := null;
  return new;
end
$$;

-- El backend ya no manda importes en pesos a los valores de referencia.
revoke insert (moneda, valor_ars) on public.valor_referencia from micampo_app;

-- Un valor nuevo completa las labores que quedaron sin precio del servicio (excepción de RN-10). No toca las que se
-- costearon con temporales o con personal propio, aunque sean carpidas: su costo quedó fijo.
create or replace function app.valor_referencia_despues_de_insertar() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare r record;
begin
  if new.concepto in ('servicio_labor', 'pulverizacion') then
    for r in
      update public.labor l set precio_servicio_ha_usd = new.valor, valor_referencia_id = new.id
      where l.establecimiento_id = new.establecimiento_id and l.tipo_labor_id = new.tipo_labor_id
        and l.anulada_en is null and l.precio_servicio_ha_usd is null and l.costo_declarado is null
        and not l.personal_propio
        and not exists (select 1 from public.carpida c where c.labor_id = l.id)
      returning l.id
    loop
      perform app.recalcular_costos_labor(r.id);
    end loop;
  end if;
  return null;
end
$$;

-- Labores ---------------------------------------------------------------------------------------------------------

comment on column public.labor.personal_propio is
  'Solo en labores viejas (antes del 17/12/2026): carpida u "otra" hecha por personal propio, servicio en cero. '
  'Ya no se carga.';

-- El costo del servicio: personal propio (viejo), costo dicho, precio por ha (dicho o de referencia) o, en las
-- labores viejas, sus temporales. Ya no depende del costeo del tipo: una carpida vieja conserva su costo.
create or replace function app.recalcular_costos_labor(p_labor uuid) returns void
language plpgsql security definer set search_path = ''
as $$
declare
  l public.labor;
  v_servicio numeric;
  v_insumos numeric;
  v_sin_precio boolean;
begin
  select * into l from public.labor where id = p_labor;
  v_servicio := case
    when l.personal_propio then 0
    when l.costo_declarado is not null then round(l.costo_declarado / coalesce(l.tipo_cambio, 1), 2)
    when l.precio_servicio_ha_usd is not null then round(l.precio_servicio_ha_usd * l.ha, 2)
    else (select c.costo_usd from public.carpida c where c.labor_id = p_labor)
  end;
  select coalesce(sum(costo_usd), 0), coalesce(bool_or(precio_unitario_usd is null), false)
    into v_insumos, v_sin_precio
  from public.labor_insumo where labor_id = p_labor;
  update public.labor set
    costo_servicio_usd = v_servicio,
    costo_insumos_usd = v_insumos,
    costo_total_usd = coalesce(v_servicio, 0) + v_insumos,
    costo_total_ha_usd = round((coalesce(v_servicio, 0) + v_insumos) / l.ha, 2),
    costo_incompleto = v_servicio is null or v_sin_precio
  where id = p_labor;
end
$$;

-- Lo mismo que antes, salvo: no se carga personal propio, y la carpida acepta el costo dicho sin "contratada".
create or replace function app.labor_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tipo public.tipo_labor;
  v_ciclo public.ciclo;
  v_equipos text[];
  v_tc record;
  v_ref record;
begin
  select * into v_tipo from public.tipo_labor where id = new.tipo_labor_id;
  if v_tipo.codigo = 'otra' and length(btrim(coalesce(new.descripcion, ''))) = 0 then
    raise exception 'una labor "otra" lleva una descripción de lo que se hizo' using errcode = '23514';
  end if;
  if (v_tipo.codigo = 'siembra') <> (new.cultivo_id is not null) then
    raise exception 'el cultivo se indica en la siembra, y solo en la siembra' using errcode = '23514';
  end if;
  if new.personal_propio then
    raise exception 'el personal propio ya no se carga: la carpida se costea por ha y "otra" con un costo dicho'
      using errcode = '23514';
  end if;
  -- RF-10: en las labores con precio por ha, el costo real se carga solo si fue contratada. La carpida manual, no.
  if v_tipo.costeo = 'por_ha' and v_tipo.codigo <> 'carpida' and not new.contratado
     and (new.precio_ha_declarado is not null or new.costo_declarado is not null) then
    raise exception 'el costo real del servicio se carga solo si la labor fue contratada' using errcode = '23514';
  end if;
  -- RN-11: una pulverización propia solo con equipos que tiene el establecimiento.
  if v_tipo.equipo is not null and not new.contratado then
    select equipos_pulverizacion into v_equipos from public.establecimiento where id = new.establecimiento_id;
    if not (v_tipo.equipo = any (coalesce(v_equipos, '{}'))) then
      raise exception 'el establecimiento no tiene % propio: ¿la pulverización fue contratada?',
        case v_tipo.equipo when 'avion' then 'avión' else v_tipo.equipo end
        using errcode = '23514', hint = 'equipo_no_propio';
    end if;
  end if;
  -- RN-01: importes en pesos con el tipo de cambio vigente a la fecha de la labor, o el que se diga.
  new.tipo_cambio_fuente := null;
  if new.moneda = 'ARS' then
    if new.tipo_cambio is null then
      select * into v_tc from app.tipo_cambio_vigente(new.fecha);
      if v_tc.id is null then
        raise exception 'no hay tipo de cambio cargado para el %', to_char(new.fecha, 'DD/MM/YYYY')
          using errcode = '23514';
      end if;
      new.tipo_cambio := v_tc.valor;
      new.tipo_cambio_fuente := v_tc.fuente;
    else
      new.tipo_cambio_fuente := 'manual';
    end if;
  elsif new.tipo_cambio is not null then
    raise exception 'el tipo de cambio va solo con importes en pesos' using errcode = '23514';
  end if;

  -- RN-02: el ciclo sale de la fecha. RN-12 y RF-08: como máximo las ha limpias del ciclo.
  new.ciclo_id := app.ciclo_para_labor(new.lote_id, new.fecha, new.cultivo_id);
  select * into v_ciclo from public.ciclo where id = new.ciclo_id;
  if new.ha > v_ciclo.ha_limpias then
    raise exception 'el lote tiene % ha limpias en este ciclo y la labor dice % ha',
      v_ciclo.ha_limpias, new.ha using errcode = '23514', hint = 'ha_de_mas';
  end if;

  -- Precio del servicio por ha: el dicho o el de referencia vigente a la fecha (RN-10, RN-11, RN-29).
  new.valor_referencia_id := null;
  new.precio_servicio_ha_usd := null;
  if new.precio_ha_declarado is not null then
    new.precio_servicio_ha_usd := round(new.precio_ha_declarado / coalesce(new.tipo_cambio, 1), 4);
  elsif new.costo_declarado is null and v_tipo.costeo = 'por_ha' then
    select * into v_ref from app.valor_referencia_vigente(
      case when v_tipo.equipo is null then 'servicio_labor' else 'pulverizacion' end, new.fecha, new.tipo_labor_id);
    new.valor_referencia_id := v_ref.id;
    new.precio_servicio_ha_usd := v_ref.valor;
  end if;
  -- Los costos los completa app.recalcular_costos_labor al terminar de insertar.
  new.costo_servicio_usd := null;
  new.costo_insumos_usd := 0;
  new.costo_total_usd := 0;
  new.costo_total_ha_usd := 0;
  new.costo_incompleto := true;
  return new;
end
$$;

-- Temporales: solo los de antes del 17/12/2026, para leer ----------------------------------------------------------

comment on table public.carpida is
  'Temporales de carpidas y labores "otra" cargadas antes del 17/12/2026 (personas × días × pago por día). Solo '
  'para leer: ya no se cargan. Su costo quedó fijo en la labor (RN-10).';

create or replace function app.carpida_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  raise exception 'los temporales ya no se cargan: la carpida se costea por ha y "otra" con un costo dicho'
    using errcode = '23514';
end
$$;

revoke insert on public.carpida from micampo_app;

revoke execute on all functions in schema app from public;
