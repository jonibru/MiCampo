-- Tipo de cambio actual (decisión del equipo, 4/12/2026; RN-16, RF-21, RN-01).
--
-- Antes: una carga en pesos tomaba el tipo de cambio vigente a su fecha (el último cargado hasta ese día), o el que
-- se dijera (quedaba como manual). Ahora:
--   * Toda carga en pesos usa el tipo de cambio actual: el último cargado, sea cual sea la fecha de la carga. Una
--     labor de ayer o de hace un mes usa el de hoy (la precisión no hace falta y así no hay casos raros).
--   * El tipo de cambio no se dice en las cargas: solo en la venta se puede elegir uno (si no, va el actual). Hoy la
--     venta lleva precio en US$; lo único en pesos de una venta es el flete de sus camiones.
--   * La descarga trae la última cotización oficial (micampo.tipo_cambio) a la apertura y antes del cierre.
-- Con esto, a nadie le aparece "no hay tipo de cambio": solo pasaría con la tabla vacía, antes de la primera descarga.

-- La última cotización cargada. app.tipo_cambio_vigente mantiene su firma (la usan los triggers de compra, labor,
-- costo general, movimiento de grano y valor de referencia) pero ya no mira la fecha.
create function app.tipo_cambio_actual()
returns table (id uuid, valor numeric, fuente text, fecha_hora timestamptz)
language sql stable set search_path = ''
as $$
  select t.id, t.valor, t.fuente, t.fecha_hora
  from public.tipo_cambio t
  where t.tipo_dolar = 'divisa_mayorista'
  order by t.fecha_hora desc
  limit 1
$$;

create or replace function app.tipo_cambio_vigente(p_fecha date)
returns table (id uuid, valor numeric, fuente text, fecha_hora timestamptz)
language sql stable set search_path = ''
as $$
  select * from app.tipo_cambio_actual()
$$;

comment on function app.tipo_cambio_vigente(date) is
  'El tipo de cambio actual (el último cargado). La fecha no se usa desde el 4/12/2026: toda carga va con el de hoy.';

-- El tipo de cambio dicho: solo en una venta. Corre antes que los triggers que completan el tipo de cambio (los
-- triggers de una tabla se disparan por orden alfabético). Solo para el backend: el administrador de la base no
-- pasa por acá.
create function app.tipo_cambio_solo_en_venta() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user <> 'micampo_app' or (new.tipo_cambio is null and new.tipo_cambio_fuente is null) then
    return new;
  end if;
  -- Por separado: solo movimiento_grano tiene la columna tipo.
  if tg_table_name = 'movimiento_grano' then
    if new.tipo = 'venta' then
      return new;
    end if;
  end if;
  raise exception 'el tipo de cambio no se dice: se usa el actual' using errcode = '23514';
end
$$;

create trigger a_tipo_cambio_solo_en_venta before insert on public.labor
  for each row execute function app.tipo_cambio_solo_en_venta();
create trigger a_tipo_cambio_solo_en_venta before insert on public.compra
  for each row execute function app.tipo_cambio_solo_en_venta();
create trigger a_tipo_cambio_solo_en_venta before insert on public.costo_general
  for each row execute function app.tipo_cambio_solo_en_venta();
create trigger a_tipo_cambio_solo_en_venta before insert on public.movimiento_grano
  for each row execute function app.tipo_cambio_solo_en_venta();

grant execute on function app.tipo_cambio_actual() to micampo_app;

revoke execute on all functions in schema app from public;
