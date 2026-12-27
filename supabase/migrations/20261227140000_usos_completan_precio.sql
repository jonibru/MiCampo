-- Un uso de silobolsa, repuesto u otro cargado antes de que el producto tuviera precio toma el primero que se cargue, igual
-- que los insumos de una labor (RN-10, RF-19; pedido del dueño del 27/12/2026). Su costo suma en el gasto del
-- establecimiento y, sin esto, quedaba en cero para siempre.
--
-- Solo cambia el filtro de tipo del primer update. Lo que ya tenía precio y lo anulado no se tocan. Un uso no tiene línea
-- de labor: el resto de la función sigue siendo para las labores.
create or replace function app.completar_insumos_sin_precio(p_producto uuid, p_precio_usd numeric) returns void
language plpgsql security definer set search_path = ''
as $$
declare r record;
begin
  if p_precio_usd is null then
    return;
  end if;
  update public.movimiento_stock set precio_unitario_usd = p_precio_usd
  where producto_id = p_producto and tipo in ('labor', 'uso_repuesto', 'uso')
    and precio_unitario_usd is null and anulada_en is null;
  for r in
    with completadas as (
      update public.labor_insumo i
      set precio_unitario_usd = p_precio_usd, costo_usd = round(i.cantidad_producto * p_precio_usd, 2)
      from public.labor l
      where i.producto_id = p_producto and i.precio_unitario_usd is null
        and l.id = i.labor_id and l.anulada_en is null
      returning i.labor_id
    )
    select distinct labor_id from completadas
  loop
    perform app.recalcular_costos_labor(r.labor_id);
  end loop;
end
$$;

revoke execute on all functions in schema app from public;
