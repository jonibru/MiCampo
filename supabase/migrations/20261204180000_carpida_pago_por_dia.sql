-- Temporales de la carpida y de la labor "otra": se pagan por día y por persona, no por hora (decisión del equipo,
-- 4/12/2026; RN-17, RF-27).
--
--   costo = personas × días × pago por día
--
-- Se elimina "horas por día". El pago por día de referencia se carga en pesos (por defecto) o en US$:
--   * valor_referencia.moneda: 'USD' o 'ARS'. Solo el pago por día de los temporales puede ir en pesos; el resto de
--     los valores sigue en US$.
--   * En pesos se guarda lo dicho (valor_ars), el tipo de cambio vigente el día en que se carga y su fuente, y en
--     `valor` queda el equivalente en US$ (RN-01, RN-16). Todo lo que usa valores de referencia sigue leyendo `valor`
--     en US$: el paso a dólares se hace una sola vez, al cargar el valor (decisión del equipo, 4/12/2026: es lo más
--     simple y la diferencia con el dólar del día de cada labor es despreciable).
--   * Si no hay tipo de cambio cargado para ese día, el valor en pesos no se guarda.
-- El pago por día dicho en la labor sigue como el pago por hora: en la moneda de la labor, con su tipo de cambio.
--
-- No había datos reales (confirmado por el equipo): las carpidas de prueba se convierten (pago por día = horas por
-- día × pago por hora, así el costo no cambia) y los valores de referencia por hora se borran.

-- Valores de referencia ----------------------------------------------------------------------------------------

alter table public.valor_referencia
  add column moneda text not null default 'USD' check (moneda in ('USD', 'ARS')),
  add column valor_ars numeric(16, 4) check (valor_ars is null or valor_ars >= 0),
  add column tipo_cambio numeric(14, 4) check (tipo_cambio is null or tipo_cambio > 0),
  add column tipo_cambio_fuente text check (tipo_cambio_fuente in ('automatico', 'manual'));

delete from public.valor_referencia where concepto in ('pago_hora_temporal', 'horas_dia_temporal');

-- Se cambian las reglas que nombraban los conceptos por hora (el check de la columna y el de las horas por día).
do $$
declare r record;
begin
  for r in
    select conname from pg_catalog.pg_constraint
    where conrelid = 'public.valor_referencia'::regclass and contype = 'c'
      and pg_catalog.pg_get_constraintdef(oid) like '%horas_dia_temporal%'
  loop
    execute format('alter table public.valor_referencia drop constraint %I', r.conname);
  end loop;
end
$$;

alter table public.valor_referencia
  add constraint valor_referencia_concepto_check
    check (concepto in ('servicio_labor', 'pulverizacion', 'pago_dia_temporal', 'precio_grano', 'flete', 'embolsado')),
  add constraint valor_referencia_pesos_check
    check ((moneda = 'ARS') = (valor_ars is not null and tipo_cambio is not null and tipo_cambio_fuente is not null)),
  add constraint valor_referencia_pesos_concepto_check
    check (moneda = 'USD' or concepto = 'pago_dia_temporal');

comment on column public.valor_referencia.valor is
  'En US$, siempre: servicio y pulverización por ha, pago por día de un temporal, precio del grano por t, flete por '
  'camión, embolsado por t. Si se cargó en pesos, es valor_ars / tipo_cambio.';
comment on column public.valor_referencia.valor_ars is 'Lo dicho en pesos (solo con moneda ARS, RN-01).';

-- Las reglas de antes, más la moneda: en pesos, la base toma el tipo de cambio vigente el día desde el que rige el
-- valor y calcula `valor` en US$. El backend no manda ni el tipo de cambio ni `valor` en pesos.
create or replace function app.valor_referencia_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tipo public.tipo_labor;
  v_tc record;
begin
  if new.tipo_labor_id is not null then
    select * into v_tipo from public.tipo_labor where id = new.tipo_labor_id;
    if v_tipo.costeo <> 'por_ha' then
      raise exception '% no tiene precio por ha: se costea con temporales o con un costo dicho', v_tipo.nombre
        using errcode = '23514';
    end if;
    if (new.concepto = 'pulverizacion') <> (v_tipo.equipo is not null) then
      raise exception 'el precio de una pulverización va por equipo y el de las demás labores como servicio'
        using errcode = '23514';
    end if;
  end if;
  new.tipo_cambio := null;
  new.tipo_cambio_fuente := null;
  if new.moneda = 'ARS' then
    if new.concepto <> 'pago_dia_temporal' then
      raise exception 'este valor de referencia va en US$' using errcode = '23514';
    end if;
    if new.valor_ars is null then
      raise exception 'falta el valor en pesos' using errcode = '23514';
    end if;
    select * into v_tc from app.tipo_cambio_vigente(new.vigente_desde);
    if v_tc.id is null then
      raise exception 'no hay tipo de cambio cargado para el %', to_char(new.vigente_desde, 'DD/MM/YYYY')
        using errcode = '23514';
    end if;
    new.tipo_cambio := v_tc.valor;
    new.tipo_cambio_fuente := v_tc.fuente;
    new.valor := round(new.valor_ars / v_tc.valor, 4);
  elsif new.valor_ars is not null then
    raise exception 'el valor en pesos va solo con moneda ARS' using errcode = '23514';
  end if;
  return new;
end
$$;

grant insert (moneda, valor_ars) on public.valor_referencia to micampo_app;

-- Carpida -----------------------------------------------------------------------------------------------------

alter table public.carpida
  add column pago_dia numeric(16, 4) check (pago_dia is null or pago_dia >= 0),
  add column pago_dia_usd numeric(14, 4);

update public.carpida set
  pago_dia = round(horas_dia * pago_hora, 4),
  pago_dia_usd = round(horas_dia * pago_hora_usd, 4);

alter table public.carpida
  drop column costo_usd,
  drop column horas_dia,
  drop column pago_hora,
  drop column pago_hora_usd;

alter table public.carpida
  add column costo_usd numeric(16, 2) generated always as (round(personas * dias * pago_dia_usd, 2)) stored;

comment on column public.carpida.pago_dia is
  'Pago por día y por persona dicho en la labor, en la moneda de la labor; nulo si sale del valor de referencia.';
comment on column public.carpida.pago_dia_usd is
  'En US$: el dicho pasado con el tipo de cambio de la labor, o el valor de referencia vigente a su fecha. Nulo: '
  'costo incompleto hasta que se cargue el valor de referencia (RN-10).';

create or replace function app.carpida_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  l public.labor;
  v_costeo text;
begin
  l := app.labor_admite_agregados(new.labor_id);
  select costeo into v_costeo from public.tipo_labor where id = l.tipo_labor_id;
  if v_costeo <> 'temporales' then
    raise exception 'los temporales se cargan solo en una carpida o en una labor "otra"' using errcode = '23514';
  end if;
  if l.costo_declarado is not null or l.precio_ha_declarado is not null then
    raise exception 'la labor ya tiene un costo dicho: va ese costo o los temporales, no los dos'
      using errcode = '23514';
  end if;
  if l.personal_propio then
    raise exception 'la labor la hizo personal propio: no lleva temporales' using errcode = '23514';
  end if;
  new.pago_dia_usd := case
    when new.pago_dia is not null then round(new.pago_dia / coalesce(l.tipo_cambio, 1), 4)
    else (select valor from app.valor_referencia_vigente('pago_dia_temporal', l.fecha))
  end;
  return new;
end
$$;

revoke insert on public.carpida from micampo_app;
grant insert (establecimiento_id, labor_id, personas, dias, pago_dia) on public.carpida to micampo_app;

-- Un pago por día de referencia nuevo completa las carpidas que quedaron sin pago (excepción de RN-10).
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
      returning l.id
    loop
      perform app.recalcular_costos_labor(r.id);
    end loop;
  elsif new.concepto = 'pago_dia_temporal' then
    for r in
      update public.carpida c set pago_dia_usd = new.valor
      from public.labor l
      where c.establecimiento_id = new.establecimiento_id and l.id = c.labor_id and l.anulada_en is null
        and c.pago_dia_usd is null
      returning c.labor_id
    loop
      perform app.recalcular_costos_labor(r.labor_id);
    end loop;
  end if;
  return null;
end
$$;

-- Las columnas nuevas, sin NaN ni infinitos (test_contrato.py).
select app.rechazar_no_finitos('public.valor_referencia');
select app.rechazar_no_finitos('public.carpida');

revoke execute on all functions in schema app from public;
