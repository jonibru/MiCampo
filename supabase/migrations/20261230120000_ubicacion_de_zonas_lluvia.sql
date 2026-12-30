-- Ubicación opcional de la zona de lluvia para el pronóstico de sus campos.
alter table public.punto_lluvia
  add column latitud numeric(8, 5),
  add column longitud numeric(8, 5),
  add constraint punto_lluvia_ubicacion_completa check ((latitud is null) = (longitud is null)),
  add constraint punto_lluvia_ubicacion_valida check (latitud between -90 and 90 and longitud between -180 and 180);

select app.rechazar_no_finitos('public.punto_lluvia');

-- El encargado puede seguir creando zonas sin ubicación. El trigger existente protege cualquier actualización.
create or replace function app.punto_lluvia_cambia_solo_dueno() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and not app.es_dueno() then
    if tg_op = 'UPDATE' or new.latitud is not null or new.longitud is not null then
      raise exception 'solo el dueño puede cambiar un punto de lluvia o cargar su ubicación' using errcode = '42501';
    end if;
  end if;
  return new;
end
$$;

create trigger punto_lluvia_ubicacion_solo_dueno before insert on public.punto_lluvia
  for each row execute function app.punto_lluvia_cambia_solo_dueno();

comment on column public.punto_lluvia.latitud is 'Ubicación de la zona de lluvia, en grados decimales. Nula: sin cargar.';

revoke execute on all functions in schema app from public;
