-- El precio de una compra con 8 decimales (RF-04, RN-01): «5000 kilos a 30,55 la tonelada» son 0,03055 el kilo. Con 4
-- decimales quedaba en 0,0306 y el total en 153 en vez de 152,75. Lo mismo al pasar a dólares un precio en pesos.
--   * Cambian las columnas de compra_item y el pasaje a dólares. Las compras ya cargadas no se recalculan (RN-10).
--   * El precio de referencia del producto y el de sus movimientos de stock siguen con 4 decimales.

alter table public.compra_item
  alter column precio_unitario type numeric(20, 8),
  alter column precio_unitario_usd type numeric(18, 8),
  alter column precio_con_iva type numeric(20, 8);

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
      when v_compra.moneda = 'ARS' then round(new.precio_unitario / v_compra.tipo_cambio, 8)
      else new.precio_unitario
    end;
  end if;
  return new;
end
$$;

revoke execute on all functions in schema app from public;
