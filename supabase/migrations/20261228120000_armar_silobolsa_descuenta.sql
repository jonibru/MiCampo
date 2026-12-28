-- Armar una silobolsa descuenta una vacía (decisión del dueño, 28/12/2026; RF-19, RN-09, RN-10, RN-15, RN-32, RN-33).
-- Reemplaza la del 26/12/2026 («armar una silobolsa de grano no descuenta una vacía»): había que cargar además el uso a mano
-- y, sin eso, el gasto no aparecía en ningún lado.
--   * app.cargar_silobolsa recibe qué silobolsa vacía se usó y carga, en la misma transacción, un movimiento 'uso' de una
--     unidad, con su costo del momento. Sin ese dato no descuenta nada: es lo que manda el backend anterior, así que esta
--     migración va antes que el backend y no lo rompe.
--   * El movimiento queda unido a la silobolsa: se anula con ella y no por su cuenta.
-- No modifica ningún dato: las silobolsas ya armadas quedan como están.

alter table public.movimiento_stock
  add column silobolsa_id uuid,
  add constraint movimiento_stock_silobolsa_fkey foreign key (establecimiento_id, silobolsa_id)
    references public.silobolsa (establecimiento_id, id),
  add constraint movimiento_stock_silobolsa_es_uso check (silobolsa_id is null or tipo = 'uso');
create unique index movimiento_stock_silobolsa_idx on public.movimiento_stock (establecimiento_id, silobolsa_id)
  where silobolsa_id is not null;
comment on column public.movimiento_stock.silobolsa_id is
  'La silobolsa de grano que se armó con esta vacía. Nulo: el uso se cargó a mano.';

-- La de 20261223190000_silobolsas.sql, con la silobolsa vacía que se usó. Lo que revisa es lo mismo. Se borra la anterior
-- para que no queden dos con el mismo nombre: la llamada de ocho datos sigue andando.
drop function app.cargar_silobolsa(text, uuid, uuid, date, numeric, text, numeric, uuid);
create function app.cargar_silobolsa(
  p_nombre text, p_lote uuid, p_cultivo uuid, p_fecha date, p_kg numeric,
  p_variedad text default null, p_humedad numeric default null, p_lote_origen uuid default null,
  p_vacia uuid default null
) returns uuid
language plpgsql security definer set search_path = ''
as $$
declare v_id uuid;
begin
  if app.establecimiento_id() is null or not coalesce(app.es_miembro(), false) then
    raise exception 'no tenés permiso para cargar silobolsas en este establecimiento' using errcode = '42501';
  end if;
  if (app.origen() = 'administrador') is distinct from app.es_administrador_en_contexto() then
    raise exception 'el origen administrador solo lo pone el ingreso del administrador' using errcode = '42501';
  end if;
  if p_vacia is not null and not exists (
    select 1 from public.producto
    where id = p_vacia and establecimiento_id = app.establecimiento_id() and categoria = 'silobolsa'
  ) then
    raise exception 'esa silobolsa vacía no existe' using errcode = '22023';
  end if;
  insert into public.silobolsa
    (establecimiento_id, nombre, lote_id, cultivo_id, fecha, variedad, humedad_pct, lote_origen_id)
  values
    (app.establecimiento_id(), p_nombre, p_lote, p_cultivo, p_fecha, p_variedad, p_humedad, p_lote_origen)
  returning id into v_id;
  insert into public.movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, silobolsa_id)
  values (app.establecimiento_id(), p_cultivo, p_fecha, p_kg, 'silobolsa', 'bolson', v_id);
  if p_vacia is not null then
    insert into public.movimiento_stock (establecimiento_id, producto_id, fecha, cantidad, tipo, silobolsa_id)
    values (app.establecimiento_id(), p_vacia, p_fecha, -1, 'uso', v_id);
  end if;
  return v_id;
end
$$;

-- Anular la silobolsa anula sus kilos y devuelve la vacía al stock.
create or replace function app.silobolsa_despues_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  update public.movimiento_grano m set
    anulada_en = new.anulada_en, anulada_por = new.anulada_por,
    motivo_anulacion = coalesce(new.motivo_anulacion, 'silobolsa anulada')
  where m.silobolsa_id = new.id and m.anulada_en is null;
  update public.movimiento_stock m set
    anulada_en = new.anulada_en, anulada_por = new.anulada_por,
    motivo_anulacion = coalesce(new.motivo_anulacion, 'silobolsa anulada')
  where m.establecimiento_id = new.establecimiento_id and m.silobolsa_id = new.id and m.anulada_en is null;
  return null;
end
$$;

create function app.uso_de_silobolsa_antes_de_actualizar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and new.anulada_en is distinct from old.anulada_en then
    raise exception 'el uso de una silobolsa armada se anula anulando la silobolsa' using errcode = '42501';
  end if;
  return new;
end
$$;
create trigger uso_de_silobolsa_antes_de_actualizar before update on public.movimiento_stock
  for each row when (old.silobolsa_id is not null)
  execute function app.uso_de_silobolsa_antes_de_actualizar();

revoke execute on all functions in schema app from public;
grant execute on function app.cargar_silobolsa(text, uuid, uuid, date, numeric, text, numeric, uuid, uuid) to micampo_app;
