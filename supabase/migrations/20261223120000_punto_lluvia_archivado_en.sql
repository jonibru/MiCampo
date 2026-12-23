-- Lluvia general o por puntos (pedido del 23/12/2026; RF-35).
--
-- Al cargar por puntos, el que queda sin dato cuenta como 0. Para que agregar o archivar un punto no cambie los días ya
-- cargados, en cada día cuentan los puntos que estaban en uso al cargarlo: hace falta saber cuándo se archivó cada uno.
-- La cuenta la hace el backend (micampo/operaciones/lluvias.py).

alter table public.punto_lluvia add column archivado_en timestamptz;
select app.rechazar_no_finitos('public.punto_lluvia');
update public.punto_lluvia set archivado_en = now() where archivado;

-- La fecha la pone siempre la base, a partir de `archivado`.
create function app.punto_lluvia_archivado_en() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if not new.archivado then
    new.archivado_en := null;
  elsif tg_op = 'UPDATE' and old.archivado then
    new.archivado_en := old.archivado_en;
  else
    new.archivado_en := now();
  end if;
  return new;
end
$$;
create trigger punto_lluvia_archivado_en before insert or update on public.punto_lluvia
  for each row execute function app.punto_lluvia_archivado_en();

alter table public.punto_lluvia
  add constraint punto_lluvia_archivado_con_fecha check (archivado = (archivado_en is not null));

comment on column public.punto_lluvia.archivado_en is 'Cuándo se archivó; nulo si está en uso. La pone la base.';

revoke execute on all functions in schema app from public;
