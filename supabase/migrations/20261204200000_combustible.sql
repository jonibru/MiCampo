-- Combustible (decisión del equipo, 4/12/2026): las compras de gasoil se cargan como costo del establecimiento, no
-- como stock. "Hoy trajeron 5000 litros de gasoil a 2050 pesos el litro".
--   * Costo del establecimiento (RN-15): no entra en el costo de una labor ni en el margen por lote (el precio de
--     referencia del servicio ya incluye el combustible, RN-11).
--   * No es stock: no se descuenta ni se sabe cuánto queda (el stock de combustible sigue fuera, sección 6).
--   * Solo gasoil por ahora.
--   * El precio va por litro o total (uno de los dos), en pesos por defecto o en US$. En pesos, con el tipo de
--     cambio actual (RN-16); no se dice. Se guarda lo dicho y el equivalente en US$ (RN-01).
--   * Lo cargan el dueño y el encargado. El encargado sin costos habilitados ve la carga, sin importes (RB-18; lo
--     resuelve el backend, como en las labores).
--   * Se anula, no se borra (RN-09); el encargado anula solo lo suyo (app.reglas_carga).

create table public.combustible (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  fecha date not null,
  litros numeric(12, 2) not null check (litros > 0),
  -- Lo dicho, en su moneda (RN-01): el precio por litro o el total.
  moneda text not null default 'ARS' check (moneda in ('USD', 'ARS')),
  precio_litro numeric(16, 4) check (precio_litro is null or precio_litro > 0),
  total numeric(18, 2) check (total is null or total > 0),
  tipo_cambio numeric(14, 4) check (tipo_cambio is null or tipo_cambio > 0),
  tipo_cambio_fuente text check (tipo_cambio_fuente in ('automatico', 'manual')),
  -- Calculados por el sistema: lo que suma en los costos del establecimiento.
  total_usd numeric(16, 2) not null check (total_usd >= 0),
  precio_litro_usd numeric(14, 4) not null check (precio_litro_usd >= 0),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  origen text not null default app.origen() check (origen in ('bot', 'panel', 'administrador')),
  mensaje_id uuid default app.mensaje_id(),
  anulada_en timestamptz,
  anulada_por uuid references public.usuario (id),
  motivo_anulacion text,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  check ((anulada_en is null) = (anulada_por is null)),
  check ((precio_litro is null) <> (total is null)),
  check ((moneda = 'ARS') = (tipo_cambio is not null and tipo_cambio_fuente is not null))
);
create index combustible_fecha_idx on public.combustible (establecimiento_id, fecha);

comment on table public.combustible is
  'Compras de gasoil: costo del establecimiento (RN-15), no stock. Decisión del equipo del 4/12/2026.';

select app.proteger_tabla('public.combustible', p_carga => true);
select app.rechazar_no_finitos('public.combustible');

-- El tipo de cambio actual y los importes en US$ los pone la base: el backend manda solo lo dicho.
create function app.combustible_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tc record;
  v_total numeric;
begin
  if (new.precio_litro is null) = (new.total is null) then
    raise exception 'va el precio por litro o el total, uno de los dos' using errcode = '23514';
  end if;
  new.tipo_cambio := null;
  new.tipo_cambio_fuente := null;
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
create trigger combustible_antes_de_insertar before insert on public.combustible
  for each row execute function app.combustible_antes_de_insertar();

-- Se carga y se anula; para corregirla se anula y se vuelve a cargar (RN-09).
revoke insert, update on public.combustible from micampo_app;
grant insert (establecimiento_id, fecha, litros, moneda, precio_litro, total) on public.combustible to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.combustible to micampo_app;
create trigger combustible_reglas_carga before update on public.combustible
  for each row execute function app.reglas_carga();

revoke execute on all functions in schema app from public;
