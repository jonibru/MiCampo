-- Campos archivados: un campo que ya no se trabaja pero tiene historial sale de las listas sin borrarse.
-- Diseño: RN-07, RN-09, RF-01. Decisión del 4/12/2026 (contrato del panel).
-- Suma: el nombre de un ciclo sin cultivo pasa a ser 'en preparación' (decisión del 4/12/2026).

-- Sus lotes, ciclos, labores y costos quedan intactos. Solo el dueño lo cambia: lo cubre el trigger
-- campo_solo_dueno (20261204150000). No hace falta grant: proteger_tabla ya concedió update de la tabla
-- entera sobre campo, que alcanza a la columna nueva.
alter table public.campo add column archivado boolean not null default false;

-- No se archiva un campo con algún lote en un ciclo abierto o en preparación: primero se cierran los lotes.
-- Desarchivar siempre se puede. Corre con permisos del sistema para ver los ciclos sin depender de la
-- visibilidad del rol (la fila del campo ya pasó la política de update del establecimiento).
create function app.campo_archivar_sin_ciclos() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  if exists (
    select 1 from public.ciclo c
    join public.lote l on l.establecimiento_id = c.establecimiento_id and l.id = c.lote_id
    where l.establecimiento_id = new.establecimiento_id and l.campo_id = new.id
      and c.estado in ('en_preparacion', 'abierto')
  ) then
    raise exception 'cerrá los lotes de este campo antes de archivarlo'
      using errcode = '23514', hint = 'ciclo_abierto';
  end if;
  return new;
end
$$;
create trigger campo_archivar_sin_ciclos before update of archivado on public.campo
  for each row when (not old.archivado and new.archivado)
  execute function app.campo_archivar_sin_ciclos();

-- Nombre de un ciclo sin cultivo: 'en preparación' en lugar de 'sin cultivo' (decisión del 4/12/2026).
-- Misma firma: el grant a micampo_app de 20261125160000 se mantiene.
create or replace function app.nombre_ciclo(p_ciclo uuid) returns text
language sql stable set search_path = ''
as $$
  select coalesce(cu.nombre || ' ' || c.campana_anio || '/' || lpad(((c.campana_anio + 1) % 100)::text, 2, '0'),
                  cu.nombre, 'en preparación')
  from public.ciclo c left join public.cultivo cu on cu.id = c.cultivo_id
  where c.id = p_ciclo
$$;

-- Las funciones de trigger no necesitan grant: el backend no las llama directamente.
revoke execute on all functions in schema app from public;
