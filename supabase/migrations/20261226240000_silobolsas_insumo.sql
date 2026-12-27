-- Silobolsas como insumo y unidades por categoría (pedido del dueño, 26/12/2026; RF-03, RN-03, RN-14, RN-36).
--   * Categoría nueva 'silobolsa': las bolsas vacías que se compran, por unidad. No tiene nada que ver con la tabla
--     silobolsa (el grano guardado): armar una no descuenta bolsas vacías.
--   * 'otro' admite litros, kilos o unidades. 'repuesto' sigue por unidad, con tipo y modelo. El resto no cambia:
--     semillas en bolsas y los demás en litros o kilos.
--   * Lo que se cuenta por unidad no es insumo de una labor (antes, solo los repuestos se contaban así).
-- No modifica ningún dato: los controles nuevos aceptan todo lo que aceptaban los anteriores. Va antes que el backend.

-- El control «repuesto si y solo si por unidad» no tiene nombre propio: se busca por lo que dice, y si en una tabla no
-- aparece justo uno la migración no aplica nada.
do $$
declare
  v_tabla text;
  v_nombres text[];
begin
  foreach v_tabla in array array['producto', 'catalogo_producto'] loop
    select array_agg(conname) into v_nombres from pg_catalog.pg_constraint
    where conrelid = ('public.' || v_tabla)::regclass and contype = 'c'
      and pg_catalog.pg_get_constraintdef(oid) like '%''repuesto''%'
      and pg_catalog.pg_get_constraintdef(oid) like '%''unidad''%';
    if coalesce(array_length(v_nombres, 1), 0) <> 1 then
      raise exception 'se esperaba un solo control de unidad de repuestos en % y hay %', v_tabla,
        coalesce(v_nombres::text, '0');
    end if;
    execute format('alter table public.%I drop constraint %I', v_tabla, v_nombres[1]);
  end loop;
end
$$;

alter table public.producto
  drop constraint producto_categoria_check,
  add constraint producto_categoria_check check (categoria in
    ('herbicida', 'insecticida', 'fungicida', 'coadyuvante', 'fertilizante', 'semilla', 'silobolsa', 'repuesto', 'otro')),
  add constraint producto_unidad_por_categoria check (
    case
      when categoria in ('repuesto', 'silobolsa') then unidad = 'unidad'
      when categoria = 'otro' then true
      else unidad <> 'unidad'
    end);

-- En el catálogo, el primer dígito del código indica la categoría: las silobolsas son el 9.
alter table public.catalogo_producto
  drop constraint catalogo_producto_categoria_check,
  add constraint catalogo_producto_categoria_check check (categoria in
    ('herbicida', 'insecticida', 'fungicida', 'coadyuvante', 'fertilizante', 'semilla', 'silobolsa', 'repuesto', 'otro')),
  add constraint catalogo_producto_unidad_por_categoria check (
    case
      when categoria in ('repuesto', 'silobolsa') then unidad = 'unidad'
      when categoria = 'otro' then true
      else unidad <> 'unidad'
    end),
  drop constraint catalogo_producto_codigo_categoria_check,
  add constraint catalogo_producto_codigo_categoria_check check (
    codigo between 1001 and 9999 and codigo % 1000 <> 0 and codigo / 1000 = case categoria
      when 'herbicida' then 1 when 'insecticida' then 2 when 'fungicida' then 3 when 'coadyuvante' then 4
      when 'fertilizante' then 5 when 'semilla' then 6 when 'repuesto' then 7 when 'otro' then 8 else 9 end);

-- La misma función de 20261218120000_bolsas_enteras.sql, con un control más: lo que va por unidad (RN-36).
create or replace function app.labor_insumo_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  l public.labor;
  v_codigo text;
  p public.producto;
  v_factor numeric;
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
  if p.unidad = 'unidad' then
    raise exception '% se cuenta por unidad: no es un insumo de una labor', p.nombre using errcode = '23514';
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
  if new.dosis_ha is not null then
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
  new.precio_unitario_usd := p.precio_promedio_usd;
  new.costo_usd := round(new.cantidad_producto * p.precio_promedio_usd, 2);
  return new;
end
$$;

revoke execute on all functions in schema app from public;
