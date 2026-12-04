-- Desmonte (RF-02, RN-18, RN-12, RN-15, RN-01, RN-16; decisión del 4/12/2026).
--
--   * Pasa ha de monte a limpias en el lote, como máximo las ha de monte que quedan. Si el lote tiene un ciclo en
--     preparación, toma las ha nuevas (app.lote_ha_limpias_al_ciclo, RN-12); los ciclos cerrados conservan las suyas.
--   * Solo antes de la siembra: con el lote sin ciclo o con el ciclo en preparación. Con el ciclo abierto se rechaza.
--   * Su costo va al establecimiento, no al lote ni a su ciclo (RN-15, RN-18). Se dice por ha o total, en US$ por
--     defecto o en pesos con el tipo de cambio actual; costo_usd lo calcula la base (RN-01).
--   * Lo carga el dueño o el encargado (el encargado carga cualquier dato); el encargado anula solo lo suyo.
--   * Al anularlo se revierte: las ha vuelven a ser de monte. Si el lote ya no tiene esas ha limpias (el dueño las
--     corrigió) o alguna labor del ciclo vigente tiene más ha que las que quedarían (RN-34), se rechaza.
-- No había datos reales (confirmado por el equipo): un desmonte de prueba queda con su costo como total en US$.

alter table public.desmonte
  add column moneda text not null default 'USD' check (moneda in ('USD', 'ARS')),
  add column costo_ha numeric(16, 4) check (costo_ha is null or costo_ha >= 0),
  add column costo_total numeric(18, 2) check (costo_total is null or costo_total >= 0),
  add column tipo_cambio numeric(14, 4) check (tipo_cambio is null or tipo_cambio > 0),
  add column tipo_cambio_fuente text check (tipo_cambio_fuente in ('automatico', 'manual'));

update public.desmonte set costo_total = costo_usd;

alter table public.desmonte
  add constraint desmonte_un_costo_check check ((costo_ha is null) <> (costo_total is null)),
  add constraint desmonte_pesos_check
    check ((moneda = 'ARS') = (tipo_cambio is not null and tipo_cambio_fuente is not null));

comment on column public.desmonte.costo_usd is
  'Calculado por la base: el costo dicho (por ha × ha, o total) en US$. Va al establecimiento, no al lote (RN-18).';

-- Antes de guardar: el costo en US$ con el tipo de cambio actual. El backend manda solo lo dicho.
create function app.desmonte_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tc record;
begin
  if (new.costo_ha is null) = (new.costo_total is null) then
    raise exception 'va el costo por ha o el total, uno de los dos' using errcode = '23514';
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
  new.costo_usd := round(coalesce(new.costo_total, new.ha * new.costo_ha) / coalesce(new.tipo_cambio, 1), 2);
  return new;
end
$$;
create trigger desmonte_antes_de_insertar before insert on public.desmonte
  for each row execute function app.desmonte_antes_de_insertar();

-- Después de guardar: pasa las ha en el lote. Con permisos del sistema, porque el lote lo cambia solo el dueño
-- (RF-01) y el encargado también desmonta. El lote se bloquea primero: dos desmontes a la vez no pasan de las ha
-- de monte que hay.
create function app.desmonte_pasar_ha() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  v_lote public.lote;
begin
  select * into v_lote from public.lote
  where establecimiento_id = new.establecimiento_id and id = new.lote_id for update;
  if exists (select 1 from public.ciclo where establecimiento_id = new.establecimiento_id
             and lote_id = new.lote_id and estado = 'abierto') then
    raise exception 'el lote ya está sembrado: el desmonte se carga antes de la siembra' using errcode = '23514',
      hint = 'lote_sembrado';
  end if;
  if new.ha > v_lote.ha_monte then
    raise exception 'el lote tiene % ha de monte: no se pueden desmontar %',
      replace(trim_scale(v_lote.ha_monte)::text, '.', ','), replace(trim_scale(new.ha)::text, '.', ',')
      using errcode = '23514', hint = 'ha_de_monte';
  end if;
  update public.lote set ha_monte = ha_monte - new.ha, ha_limpias = ha_limpias + new.ha where id = new.lote_id;
  return null;
end
$$;
create trigger desmonte_pasar_ha after insert on public.desmonte
  for each row execute function app.desmonte_pasar_ha();

-- Al anular: las ha vuelven a ser de monte.
create function app.desmonte_revertir() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  v_lote public.lote;
begin
  select * into v_lote from public.lote
  where establecimiento_id = new.establecimiento_id and id = new.lote_id for update;
  if v_lote.ha_limpias < new.ha then
    raise exception 'el lote tiene % ha limpias: no se puede deshacer un desmonte de % ha',
      replace(trim_scale(v_lote.ha_limpias)::text, '.', ','), replace(trim_scale(new.ha)::text, '.', ',')
      using errcode = '23514';
  end if;
  update public.lote set ha_limpias = ha_limpias - new.ha, ha_monte = ha_monte + new.ha where id = new.lote_id;
  return null;
end
$$;
create trigger desmonte_revertir after update of anulada_en on public.desmonte
  for each row when (old.anulada_en is null and new.anulada_en is not null)
  execute function app.desmonte_revertir();

-- Se carga y se anula; para corregirlo se anula y se vuelve a cargar (RN-09). El costo en US$ y el tipo de cambio
-- los pone la base.
revoke insert, update on public.desmonte from micampo_app;
grant insert (establecimiento_id, lote_id, fecha, ha, moneda, costo_ha, costo_total) on public.desmonte to micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.desmonte to micampo_app;

select app.rechazar_no_finitos('public.desmonte');

revoke execute on all functions in schema app from public;
