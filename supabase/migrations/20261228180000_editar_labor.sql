-- Editar una labor ya cargada (pedido del 28/12/2026; propone cambiar RN-35).
--
-- Para quien carga es una edición; por dentro sigue valiendo RN-09: en la misma transacción se anula la labor y se carga
-- otra con los datos corregidos. `corrige_id` dice a cuál corrige: así se sabe quién la cargó primero, quién la editó y qué
-- cambió. Las ya corregidas por el bot antes de esto quedan sin ese dato.
--
-- Corregir conserva el precio que tenía (dueño, 28/12/2026; RN-10, RN-29): el del servicio, salvo que se diga uno nuevo o
-- cambie el tipo de labor, que toma el de referencia actual; el dólar de un costo en pesos que no se cambió; y el de cada
-- producto que ya estaba. Lo que se agrega va con el precio de hoy, como en cualquier carga.

alter table public.labor
  add column corrige_id uuid,
  add constraint labor_corrige_fk foreign key (establecimiento_id, corrige_id) references public.labor (establecimiento_id, id),
  add constraint labor_corrige_otra check (corrige_id <> id);
create unique index labor_corrige_idx on public.labor (corrige_id) where corrige_id is not null;

comment on column public.labor.corrige_id is
  'La labor (anulada) que esta corrige. Nulo si se cargó de cero. Se pone al cargarla y no cambia.';

grant insert (corrige_id) on public.labor to micampo_app;

-- Igual que en 20261218130000, más lo de corrige_id.
create or replace function app.labor_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tipo public.tipo_labor;
  v_ciclo public.ciclo;
  v_tc record;
  v_ref record;
  v_antes public.labor;
begin
  -- Corrige a otra: solo a una que se anuló en esta misma transacción (se anula y se carga juntas, RN-09).
  if new.corrige_id is not null then
    select * into v_antes from public.labor
    where id = new.corrige_id and establecimiento_id = new.establecimiento_id;
    if not found or v_antes.anulada_en is distinct from now() then
      raise exception 'la labor que se corrige no existe o no se anuló al corregirla' using errcode = '23514';
    end if;
  end if;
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
  -- RF-10: en las labores con precio por ha, el costo real se carga solo si fue contratada. La carpida manual, no. Al
  -- corregir una ya cargada se puede cambiar también el de una con máquina propia (pedido del 28/12/2026).
  if new.corrige_id is null and v_tipo.costeo = 'por_ha' and v_tipo.codigo <> 'carpida' and not new.contratado
     and (new.precio_ha_declarado is not null or new.costo_declarado is not null) then
    raise exception 'el costo real del servicio se carga solo si la labor fue contratada' using errcode = '23514';
  end if;
  -- RN-01: importes en pesos con el tipo de cambio vigente a la fecha de la labor, o el que se diga.
  new.tipo_cambio_fuente := null;
  if new.moneda = 'ARS' then
    if new.tipo_cambio is null and v_antes.moneda = 'ARS'
       and (v_antes.fecha = new.fecha or (v_antes.precio_ha_declarado is not distinct from new.precio_ha_declarado
                                          and v_antes.costo_declarado is not distinct from new.costo_declarado)) then
      new.tipo_cambio := v_antes.tipo_cambio;                 -- el mismo dólar con que se había cargado (RN-10)
      new.tipo_cambio_fuente := v_antes.tipo_cambio_fuente;
    elsif new.tipo_cambio is null then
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

  -- Precio del servicio por ha: el dicho, el que tenía la que se corrige o el de referencia actual (RN-10, RN-11, RN-29).
  new.valor_referencia_id := null;
  new.precio_servicio_ha_usd := null;
  if new.precio_ha_declarado is not null then
    new.precio_servicio_ha_usd := round(new.precio_ha_declarado / coalesce(new.tipo_cambio, 1), 4);
  elsif new.costo_declarado is null and v_antes.valor_referencia_id is not null
        and v_antes.tipo_labor_id = new.tipo_labor_id then
    new.valor_referencia_id := v_antes.valor_referencia_id;   -- el valor con que se había costeado (RN-10)
    new.precio_servicio_ha_usd := v_antes.precio_servicio_ha_usd;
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

-- Igual que en 20261226240000, más el precio de una corrección.
create or replace function app.labor_insumo_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  l public.labor;
  v_codigo text;
  p public.producto;
  v_factor numeric;
  v_precio numeric;
  v_antes public.labor_insumo;
begin
  l := app.labor_admite_agregados(new.labor_id);
  select codigo into v_codigo from public.tipo_labor where id = l.tipo_labor_id;
  select * into p from public.producto where id = new.producto_id;
  if not found then
    raise exception 'el producto no existe' using errcode = '22023';
  end if;
  if p.categoria = 'repuesto' then
    raise exception 'los repuestos no son insumos de una labor: se cargan como uso de repuesto' using errcode = '23514';
  end if;
  -- RN-36: silobolsas y «otros» por unidad se compran y suman stock, pero no van al costo de un lote.
  if p.unidad in ('unidad', 'm') then
    raise exception '% se cuenta por %: no es un insumo de una labor', p.nombre,
      case p.unidad when 'm' then 'metro' else 'unidad' end using errcode = '23514';
  end if;
  if p.categoria = 'semilla' and (v_codigo <> 'siembra' or p.cultivo_id is distinct from l.cultivo_id) then
    raise exception 'la semilla % solo se usa en una siembra de su cultivo', p.nombre using errcode = '23514';
  end if;
  if new.dosis_ha is not null and new.cantidad is not null then
    raise exception 'se carga la dosis por ha o la cantidad total, no las dos' using errcode = '23514';
  end if;
  -- RN-14: la unidad del producto. RN-13: las semillas, también en kg o en semillas, se pasan a bolsas.
  if new.unidad = p.unidad then
    v_factor := 1;
  elsif p.unidad = 'bolsa' and new.unidad = 'kg' then
    v_factor := 1 / p.kg_por_bolsa;
  elsif p.unidad = 'bolsa' and new.unidad = 'semilla' and p.semillas_por_bolsa is not null then
    v_factor := 1::numeric / p.semillas_por_bolsa;
  elsif p.unidad = 'bolsa' and new.unidad = 'semilla' then
    raise exception '% no tiene cargadas las semillas por bolsa: cargá la dosis en bolsas o en kg', p.nombre
      using errcode = '23514';
  else
    raise exception '% se carga en %, no en %', p.nombre, p.unidad, new.unidad using errcode = '23514';
  end if;
  -- Una corrección que no toca las ha ni lo que se usó de este producto conserva la dosis y la cantidad juntas: si una se
  -- vuelve a sacar de la otra, se corre un decimal y en bolsas puede descontar una de más.
  if l.corrige_id is not null then
    select i.* into v_antes from public.labor_insumo i join public.labor a on a.id = i.labor_id
    where i.labor_id = l.corrige_id and a.ha = l.ha and i.producto_id = new.producto_id and i.unidad = new.unidad
      and (i.dosis_ha = new.dosis_ha or i.cantidad = new.cantidad)
    order by i.creado_en, i.id limit 1;
  end if;
  if v_antes.id is not null then
    new.dosis_ha := v_antes.dosis_ha;
    new.cantidad := v_antes.cantidad;
  elsif new.dosis_ha is not null then
    new.cantidad := round(new.dosis_ha * l.ha, 3);
  else
    new.dosis_ha := round(new.cantidad / l.ha, 4);
  end if;
  new.cantidad_producto := round(new.cantidad * v_factor, 3);
  -- Las bolsas van enteras: lo que se usa se redondea para arriba (decisión del 17/12/2026).
  if p.unidad = 'bolsa' then
    new.cantidad_producto := ceil(new.cantidad_producto);
  end if;
  if new.cantidad_producto <= 0 then
    raise exception 'la cantidad es demasiado chica' using errcode = '23514';
  end if;
  -- Precio del momento (RN-10): el promedio vigente, el mismo que guarda el movimiento de stock.
  -- Al corregir una labor, un producto que ya estaba conserva el precio con que se cargó.
  if l.corrige_id is not null then
    select i.precio_unitario_usd into v_precio from public.labor_insumo i
    where i.labor_id = l.corrige_id and i.producto_id = new.producto_id and i.precio_unitario_usd is not null
    order by i.creado_en, i.id limit 1;
  end if;
  new.precio_unitario_usd := coalesce(v_precio, p.precio_promedio_usd);
  new.costo_usd := round(new.cantidad_producto * new.precio_unitario_usd, 2);
  return new;
end
$$;

-- Igual que en 20261125160000, más el precio de una corrección.
create or replace function app.labor_insumo_despues_de_insertar() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare l public.labor;
begin
  select * into l from public.labor where id = new.labor_id;
  insert into public.movimiento_stock
    (establecimiento_id, producto_id, fecha, cantidad, tipo, labor_insumo_id, creado_por, origen, mensaje_id)
  values
    (new.establecimiento_id, new.producto_id, l.fecha, -new.cantidad_producto, 'labor', new.id,
     l.creado_por, l.origen, l.mensaje_id);
  -- El movimiento guarda el mismo precio que el insumo (el de una corrección puede no ser el de hoy).
  if l.corrige_id is not null then
    update public.movimiento_stock set precio_unitario_usd = new.precio_unitario_usd
    where labor_insumo_id = new.id and precio_unitario_usd is distinct from new.precio_unitario_usd;
  end if;
  perform app.recalcular_costos_labor(new.labor_id);
  return null;
end
$$;

revoke execute on all functions in schema app from public;
