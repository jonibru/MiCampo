-- Bolsas enteras (decisión del equipo, 17/12/2026; RN-13, RN-14).
--
-- No hay fracciones de bolsa: todo producto que se cuenta en bolsas mueve bolsas enteras, redondeadas para arriba.
--   * En una labor, la dosis queda como se dijo (por ejemplo, 60 kg/ha) y lo que sale del stock es el total
--     convertido a bolsas y redondeado para arriba por carga: 60 kg/ha en 77 ha, con bolsas de 40 kg, son 115,5 →
--     116 bolsas. El costo sale de las 116 (RN-10).
--   * En una compra, una cantidad con fracción se redondea para arriba (10,5 → 11), y el total con ella.
--   * Ningún otro movimiento de stock puede dejar una fracción de bolsa: se rechaza al insertarlo. Los movimientos
--     ya cargados no cambian (al anular solo se marcan, no se inserta nada); se corrigen anulando y volviendo a cargar.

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

create or replace function app.compra_item_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_compra record;
  v_referencia numeric;
begin
  select moneda, tipo_cambio, anulada_en into v_compra
  from public.compra where id = new.compra_id;
  if v_compra.anulada_en is not null then
    raise exception 'la compra está anulada' using errcode = '42501';
  end if;
  -- Las bolsas van enteras: una compra con fracción se redondea para arriba (decisión del 17/12/2026).
  if (select unidad from public.producto where id = new.producto_id) = 'bolsa' then
    new.cantidad := ceil(new.cantidad);
  end if;
  -- Lo pone el sistema: no se puede declarar un precio como «de referencia».
  new.precio_de_referencia := new.precio_unitario is null;
  if new.precio_unitario is null then
    select precio_promedio_usd into v_referencia from public.producto where id = new.producto_id;
    new.precio_unitario_usd := v_referencia;
    new.precio_unitario := case
      when v_referencia is null then null
      when v_compra.moneda = 'ARS' then round(v_referencia * v_compra.tipo_cambio, 4)
      else v_referencia
    end;
  else
    new.precio_unitario_usd := case
      when v_compra.moneda = 'ARS' then round(new.precio_unitario / v_compra.tipo_cambio, 4)
      else new.precio_unitario
    end;
  end if;
  return new;
end
$$;

-- La regla en el stock: un movimiento nuevo de un producto en bolsas va con bolsas enteras.
create function app.movimiento_bolsas_enteras() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if new.cantidad <> trunc(new.cantidad)
     and (select unidad from public.producto where id = new.producto_id) = 'bolsa' then
    raise exception 'las bolsas van enteras' using errcode = '23514';
  end if;
  return new;
end
$$;
create trigger movimiento_stock_bolsas_enteras before insert on public.movimiento_stock
  for each row execute function app.movimiento_bolsas_enteras();

revoke execute on all functions in schema app from public;
