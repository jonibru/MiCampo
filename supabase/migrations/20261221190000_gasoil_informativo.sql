-- Gasoil sin costo (pedido del 21/12/2026; RF-45, RN-11, RN-15). El precio de referencia de cada labor ya incluye el
-- combustible: sumar la compra de gasoil al gasto del establecimiento lo contaba dos veces.
--   * Una carga de gasoil es una nota: fecha y litros. El precio es opcional y queda solo para verlo.
--   * No suma a ningún costo: el gasto del establecimiento (backend, operaciones/gastos.py) ya no lo toma.
--   * Sin precio no hay tipo de cambio ni importes en US$. Con precio, todo sigue como antes (RN-01, RN-16).
-- Las cargas anteriores no cambian: conservan su precio, ahora como dato informativo.

alter table public.combustible
  alter column total_usd drop not null,
  alter column precio_litro_usd drop not null,
  drop constraint combustible_check1,
  drop constraint combustible_check2,
  add constraint combustible_un_solo_precio check (precio_litro is null or total is null),
  add constraint combustible_importes_del_precio check (
    case when precio_litro is null and total is null then
      tipo_cambio is null and tipo_cambio_fuente is null and total_usd is null and precio_litro_usd is null
    else
      total_usd is not null and precio_litro_usd is not null
      and (moneda = 'ARS') = (tipo_cambio is not null and tipo_cambio_fuente is not null)
    end);

comment on table public.combustible is
  'Cargas de gasoil: nota informativa, no costo ni stock; el precio es opcional. Decisión del 21/12/2026.';
comment on column public.combustible.total_usd is
  'Lo que salió la carga, en US$, si se dijo el precio. Informativo: no suma a ningún costo.';

create or replace function app.combustible_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tc record;
  v_total numeric;
begin
  if new.precio_litro is not null and new.total is not null then
    raise exception 'va el precio por litro o el total, uno de los dos' using errcode = '23514';
  end if;
  new.tipo_cambio := null;
  new.tipo_cambio_fuente := null;
  new.total_usd := null;
  new.precio_litro_usd := null;
  if new.precio_litro is null and new.total is null then
    return new;
  end if;
  if new.moneda = 'ARS' then
    select * into v_tc from app.tipo_cambio_actual();
    if v_tc.id is null then
      raise exception 'todavía no hay tipo de cambio cargado' using errcode = '23514';
    end if;
    new.tipo_cambio := v_tc.valor;
    new.tipo_cambio_fuente := v_tc.fuente;
  end if;
  v_total := coalesce(new.total, round(new.litros * new.precio_litro, 2));
  new.total_usd := round(v_total / coalesce(new.tipo_cambio, 1), 2);
  new.precio_litro_usd := round(coalesce(new.precio_litro, new.total / new.litros) / coalesce(new.tipo_cambio, 1), 4);
  return new;
end
$$;

revoke execute on all functions in schema app from public;
