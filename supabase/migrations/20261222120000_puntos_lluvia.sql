-- Puntos de lluvia (pedido del 22/12/2026; RF-35).
--
-- Lugares donde se mide la lluvia («casa», «Rivas», «estancia»). Cada medición es una lluvia con su punto; sin punto es
-- «general», como todas las cargadas hasta hoy. Los mm de un día son el promedio de los puntos medidos ese día (lo de
-- cada punto se suma antes) y los calcula el backend (micampo/operaciones/lluvias.py).
-- Los crean el dueño y el encargado; los renombra y archiva solo el dueño. No se borran: se archivan (RN-07).

create table public.punto_lluvia (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  nombre text not null,
  archivado boolean not null default false,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  constraint punto_lluvia_nombre_visible check (nombre ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  constraint punto_lluvia_nombre_largo check (length(nombre) <= 60),
  -- «General» es la lluvia sin punto.
  constraint punto_lluvia_nombre_general check (app.normalizar(nombre) <> 'general')
);
create unique index punto_lluvia_nombre_idx on public.punto_lluvia (establecimiento_id, app.normalizar(nombre));

create function app.punto_lluvia_cambia_solo_dueno() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and not app.es_dueno() then
    raise exception 'solo el dueño puede renombrar o archivar un punto de lluvia' using errcode = '42501';
  end if;
  return new;
end
$$;
create trigger punto_lluvia_cambia_solo_dueno before update on public.punto_lluvia
  for each row execute function app.punto_lluvia_cambia_solo_dueno();

select app.proteger_tabla('public.punto_lluvia');
select app.rechazar_no_finitos('public.punto_lluvia');

alter table public.lluvia
  add column punto_id uuid,
  add constraint lluvia_punto_fkey foreign key (establecimiento_id, punto_id)
    references public.punto_lluvia (establecimiento_id, id);
create index lluvia_punto_idx on public.lluvia (establecimiento_id, punto_id) where punto_id is not null;

comment on column public.lluvia.punto_id is 'Dónde se midió. Nulo: general, sin un punto.';

revoke execute on all functions in schema app from public;
