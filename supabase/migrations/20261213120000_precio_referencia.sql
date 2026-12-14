-- Precio de referencia de los productos: el último informado, no el promedio ponderado (decisión del 13/12/2026,
-- docs/decisiones-13-12.md; modifica RN-04, RF-04, RF-05 y RN-30).
--
-- * Compra con precio: el precio de referencia pasa a ser el de esa compra.
-- * Compra sin precio: se valúa al precio de referencia, que no cambia. Si el producto no tiene precio, queda sin
--   precio (pendiente para el dueño).
-- * Cambio manual (panel): queda en precio_producto, una fila por cambio; no se pisa el anterior.
-- * Vale lo último que se informó, compra con precio o cambio manual: por la fecha de la compra (un cambio manual
--   cuenta con el día en que se hizo) y, el mismo día, lo último cargado. Una factura vieja cargada tarde no pisa un
--   precio más nuevo. Anular la compra que lo fijó vuelve al anterior.
-- * Los costos ya cargados no cambian (RN-10): cada línea guarda su precio al cargarse.
--
-- La columna sigue llamándose producto.precio_promedio_usd (la leen la API, las labores y la búsqueda), pero desde
-- ahora es el precio de referencia.

-- Cambios manuales del precio de referencia ----------------------------------------------------------------------
create table public.precio_producto (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null,
  producto_id uuid not null,
  precio_usd numeric(14, 4) not null check (precio_usd >= 0),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  creado_en timestamptz not null default now(),
  -- Orden exacto de carga, para desempatar dos cambios en la misma transacción.
  orden bigint generated always as identity,
  unique (establecimiento_id, id),
  foreign key (establecimiento_id, producto_id) references public.producto (establecimiento_id, id)
);
create index precio_producto_producto_idx on public.precio_producto (producto_id, creado_en desc, orden desc);

select app.proteger_tabla('public.precio_producto', p_carga => true);
select app.rechazar_no_finitos('public.precio_producto');
-- Solo se agregan filas, y solo con app.cambiar_precio_producto.
revoke insert, update on public.precio_producto from micampo_app;

-- Compra sin precio: el ítem dice si el precio salió de la referencia ------------------------------------------
alter table public.compra_item add column precio_de_referencia boolean not null default false;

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

-- El precio de referencia: lo último informado ---------------------------------------------------------------------
-- Mantiene el nombre de antes porque la llaman las compras, las anulaciones y los precios pendientes.
create or replace function app.recalcular_precio_promedio(p_producto uuid) returns void
language plpgsql security definer set search_path = ''
as $$
declare v_precio numeric;
begin
  select precio into v_precio from (
    select m.precio_unitario_usd as precio, m.fecha, m.creado_en, m.orden
    from public.movimiento_stock m
    join public.compra_item i on i.id = m.compra_item_id
    where m.producto_id = p_producto and m.tipo = 'compra' and m.anulada_en is null
      and m.precio_unitario_usd is not null and not i.precio_de_referencia
    union all
    select p.precio_usd, (p.creado_en at time zone 'America/Argentina/Buenos_Aires')::date, p.creado_en, p.orden
    from public.precio_producto p
    where p.producto_id = p_producto
  ) informados
  order by fecha desc, creado_en desc, orden desc
  limit 1;
  if v_precio is null then
    select precio_inicial_usd into v_precio from public.producto where id = p_producto;
  end if;
  update public.producto set precio_promedio_usd = round(v_precio, 4)
  where id = p_producto and precio_promedio_usd is distinct from round(v_precio, 4);
end
$$;

-- Cambio manual del precio de referencia (RN-30): el dueño, o el encargado con los costos habilitados. Completa
-- las líneas de labor que se cargaron sin precio (RN-10); las que ya tenían precio no cambian.
create function app.cambiar_precio_producto(p_producto uuid, p_precio_usd numeric) returns void
language plpgsql security definer set search_path = ''
as $$
begin
  if not (app.es_dueno() or app.visibilidad() in ('costos', 'todo')) then
    raise exception 'solo el dueño o quien ve los costos puede cambiar el precio de un producto' using errcode = '42501';
  end if;
  if p_precio_usd is null or p_precio_usd < 0 or p_precio_usd = 'NaN'::numeric or p_precio_usd = 'Infinity'::numeric then
    raise exception 'precio inválido' using errcode = '22023';
  end if;
  if not exists (select 1 from public.producto
                 where id = p_producto and establecimiento_id = app.establecimiento_id()) then
    raise exception 'el producto no existe' using errcode = '22023';
  end if;
  insert into public.precio_producto (establecimiento_id, producto_id, precio_usd)
  values (app.establecimiento_id(), p_producto, p_precio_usd);
  perform app.recalcular_precio_promedio(p_producto);
  perform app.completar_insumos_sin_precio(p_producto, p_precio_usd);
end
$$;

-- Los productos que ya tenían compras con precio pasan a la regla nueva.
select app.recalcular_precio_promedio(p.id)
from public.producto p
where exists (select 1 from public.movimiento_stock m where m.producto_id = p.id and m.tipo = 'compra');

revoke execute on all functions in schema app from public;
grant execute on function app.cambiar_precio_producto(uuid, numeric) to micampo_app;
