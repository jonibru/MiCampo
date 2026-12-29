-- Corregir una cosecha cuando de esa silobolsa ya salió grano (RF-13, RN-10). Encontrado al probar el bot el 29/12/2026.
--
-- Corregir es anular y volver a cargar en la misma transacción. Si la silobolsa la había armado esa cosecha y ya se había vendido
-- una parte, al anular quedaba sin entradas y con salidas, y la base lo rechazaba: no había forma de arreglar un número mal dicho.
-- Ahora el backend avisa cuál corrige (app.corrige_cosecha, solo por esa transacción): la silobolsa sigue con sus salidas y no
-- se marcan para revisar. El backend no deja terminar si con lo corregido salió más de lo que entró.
-- Anular sin volver a cargar sigue igual: con salidas, se rechaza.

create or replace function app.cosecha_despues_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  v_silobolsa uuid;
  v_motivo text := coalesce(new.motivo_anulacion, 'cosecha anulada');
begin
  if new.movimiento_previo_id is not null then
    insert into public.movimiento_grano
      (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, silobolsa_id, creado_por, origen, mensaje_id)
    select establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, silobolsa_id, creado_por, origen, mensaje_id
    from public.movimiento_grano where id = new.movimiento_previo_id;
  end if;
  update public.movimiento_grano set
    anulada_en = new.anulada_en, anulada_por = new.anulada_por, motivo_anulacion = v_motivo
  where cosecha_id = new.id and anulada_en is null
  returning silobolsa_id into v_silobolsa;
  if v_silobolsa is null then
    return null;
  end if;
  perform 1 from public.silobolsa where id = v_silobolsa for no key update;
  if exists (select 1 from public.movimiento_grano
             where silobolsa_id = v_silobolsa and anulada_en is null and hacia = 'bolson') then
    return null;
  end if;
  if exists (select 1 from public.movimiento_grano where silobolsa_id = v_silobolsa and anulada_en is null) then
    if current_setting('app.corrige_cosecha', true) = new.id::text then
      return null;                                         -- la corrección vuelve a cargar los kilos en esta misma transacción
    end if;
    raise exception 'de la silobolsa «%» ya salió grano: primero hay que anular esas salidas',
      (select nombre from public.silobolsa where id = v_silobolsa) using errcode = '23514', hint = 'silobolsa_con_salidas';
  end if;
  update public.silobolsa set
    anulada_en = new.anulada_en, anulada_por = new.anulada_por, motivo_anulacion = v_motivo
  where id = v_silobolsa and anulada_en is null;
  return null;
end
$$;

create or replace function app.movimiento_grano_despues_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare v_silobolsa uuid := case when new.hacia = 'bolson' then new.silobolsa_id end;
begin
  if new.cosecha_id is not null and current_setting('app.corrige_cosecha', true) = new.cosecha_id::text then
    return null;
  end if;
  if app.grano_en(new.establecimiento_id, v_silobolsa, new.acopio_id, new.cultivo_id) < 0 then
    update public.movimiento_grano set revisar = true where id = (
      select m.id from public.movimiento_grano m
      where m.establecimiento_id = new.establecimiento_id and m.anulada_en is null and m.tipo <> 'vaciado'
        and case when v_silobolsa is not null then m.desde = 'bolson' and m.silobolsa_id = v_silobolsa
                 else m.desde = 'acopio' and m.acopio_id = new.acopio_id and m.cultivo_id = new.cultivo_id end
      order by m.fecha desc, m.orden desc limit 1);
  end if;
  return null;
end
$$;

revoke execute on all functions in schema app from public;
