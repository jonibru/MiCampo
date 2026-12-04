-- Campos y lotes solo del dueño, y ha limpias corregidas que llegan al ciclo abierto.
-- Diseño: RF-01, RN-12, RN-34. Decisiones del 4/12/2026.

-- 1) Corregir las ha limpias de un lote (RF-01, RN-12, RN-34) ------------------------------------------
-- El ciclo abierto o en preparación del lote toma el valor nuevo en la misma transacción. Los ciclos cerrados
-- guardan las ha que tenían (RN-12: un desmonte posterior no cambia márgenes pasados). Si alguna labor vigente
-- del ciclo tiene más ha que las nuevas limpias, se rechaza (RN-34). Las labores y sus costos no se tocan.
-- Corre con permisos del sistema porque el backend no puede escribir ciclo.ha_limpias.
create function app.lote_ha_limpias_al_ciclo() returns trigger
language plpgsql security definer set search_path = ''
as $$
declare
  v_ciclo uuid;
  v_max numeric;
begin
  select id into v_ciclo from public.ciclo
  where establecimiento_id = new.establecimiento_id and lote_id = new.id and estado in ('en_preparacion', 'abierto')
  for update;
  if v_ciclo is null then
    return null;
  end if;
  select max(ha) into v_max from public.labor where ciclo_id = v_ciclo and anulada_en is null;
  if v_max is not null and v_max > new.ha_limpias then
    raise exception 'hay labores de % ha en este ciclo: no podés bajar las ha limpias a %',
      replace(trim_scale(v_max)::text, '.', ','), replace(trim_scale(new.ha_limpias)::text, '.', ',')
      using errcode = '23514', hint = 'ha_de_mas';
  end if;
  update public.ciclo set ha_limpias = new.ha_limpias where id = v_ciclo;
  return null;
end
$$;
create trigger lote_ha_limpias_al_ciclo after update of ha_limpias on public.lote
  for each row when (old.ha_limpias is distinct from new.ha_limpias)
  execute function app.lote_ha_limpias_al_ciclo();

-- 2) Campos y lotes: los crea, cambia y borra solo el dueño (RF-01) -----------------------------------
-- Trigger y no política: en update y delete una política solo filtra filas y no avisa por qué. El encargado
-- los sigue viendo. Las funciones del sistema (security definer) no pasan por acá, y un SELECT ... FOR UPDATE
-- (app.ciclo_para_labor, app.cerrar_lote) no dispara triggers.
create function app.campo_lote_solo_dueno() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and not app.es_dueno() then
    raise exception 'solo el dueño puede crear, cambiar o borrar campos y lotes' using errcode = '42501';
  end if;
  if tg_op = 'DELETE' then
    return old;
  end if;
  return new;
end
$$;
create trigger campo_solo_dueno before insert or update or delete on public.campo
  for each row execute function app.campo_lote_solo_dueno();
create trigger lote_solo_dueno before insert or update or delete on public.lote
  for each row execute function app.campo_lote_solo_dueno();

-- Las funciones de trigger no necesitan grant: el backend no las llama directamente.
revoke execute on all functions in schema app from public;
