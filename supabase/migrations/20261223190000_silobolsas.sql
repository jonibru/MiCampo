-- Silobolsas (decisiones D2 y D9 del 23/12/2026; RN-33, RF-43).
--
-- Cada silobolsa se sigue por separado: dónde está (un lote o la casa), qué grano tiene y, si se sabe, la variedad, la
-- humedad y de qué lote salió. Los kilos no van en la bolsa: son un movimiento de granos de tipo 'silobolsa', que entra
-- al bolsón, así el stock sigue siendo la suma de los movimientos (nunca una columna).
--   * La bolsa y su movimiento se cargan juntos con app.cargar_silobolsa, en la misma transacción (RNF-01): el backend
--     no puede crear uno sin el otro.
--   * Al anular la bolsa se anula también su movimiento (RN-09) y el nombre queda libre.
--   * Las cargan y anulan el dueño y el encargado (este, solo las suyas: app.reglas_carga).

create table public.silobolsa (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  nombre text not null,
  -- Dónde está. Nulo: en la casa.
  lote_id uuid,
  cultivo_id uuid not null references public.cultivo (id),
  variedad text,
  humedad_pct numeric(4, 1) check (humedad_pct is null or (humedad_pct >= 0 and humedad_pct < 100)),
  fecha date not null,
  -- D9: de qué lote salió el grano, si se sabe y es uno solo.
  lote_origen_id uuid,
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  origen text not null default app.origen() check (origen in ('bot', 'panel', 'administrador')),
  mensaje_id uuid default app.mensaje_id(),
  anulada_en timestamptz,
  anulada_por uuid references public.usuario (id),
  motivo_anulacion text,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  foreign key (establecimiento_id, lote_id) references public.lote (establecimiento_id, id),
  foreign key (establecimiento_id, lote_origen_id) references public.lote (establecimiento_id, id),
  check ((anulada_en is null) = (anulada_por is null)),
  constraint silobolsa_nombre_visible check (nombre ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  constraint silobolsa_nombre_largo check (length(nombre) <= 60),
  constraint silobolsa_variedad_visible check (variedad is null or variedad ~ '[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]'),
  constraint silobolsa_variedad_larga check (length(variedad) <= 120)
);
-- El nombre no se repite entre las vigentes; al anular una, queda libre.
create unique index silobolsa_nombre_idx on public.silobolsa (establecimiento_id, app.normalizar(nombre))
  where anulada_en is null;
create index silobolsa_fecha_idx on public.silobolsa (establecimiento_id, fecha);
create index silobolsa_lote_idx on public.silobolsa (establecimiento_id, lote_id) where lote_id is not null;
create index silobolsa_lote_origen_idx on public.silobolsa (establecimiento_id, lote_origen_id)
  where lote_origen_id is not null;

comment on table public.silobolsa is
  'Silobolsas: dónde está cada una y qué grano tiene. Los kilos están en movimiento_grano (tipo silobolsa).';
comment on column public.silobolsa.lote_id is 'Dónde está. Nulo: en la casa.';
comment on column public.silobolsa.lote_origen_id is 'De qué lote salió el grano (D9). Nulo: no se sabe o es de varios.';

select app.proteger_tabla('public.silobolsa', p_carga => true);
select app.rechazar_no_finitos('public.silobolsa');

-- El backend no la crea a mano (app.cargar_silobolsa) ni le cambia los datos: se anula y se vuelve a cargar (RN-09).
revoke insert, update on public.silobolsa from micampo_app;
grant update (anulada_en, anulada_por, motivo_anulacion) on public.silobolsa to micampo_app;
create trigger silobolsa_reglas_carga before update on public.silobolsa
  for each row execute function app.reglas_carga();

-- Los kilos: un tipo nuevo de movimiento de granos -----------------------------------------------------------------
--   silobolsa  lo que se embolsó: entra al bolsón; lo genera app.cargar_silobolsa, nunca el backend por su cuenta
-- La columna silobolsa_id no está en los permisos de insert del backend (como cosecha_id).
alter table public.movimiento_grano
  add column silobolsa_id uuid,
  add constraint movimiento_grano_silobolsa_fkey foreign key (establecimiento_id, silobolsa_id)
    references public.silobolsa (establecimiento_id, id),
  add constraint movimiento_grano_silobolsa_con_bolsa check ((tipo = 'silobolsa') = (silobolsa_id is not null));
create unique index movimiento_grano_silobolsa_idx on public.movimiento_grano (silobolsa_id) where tipo = 'silobolsa';
create index movimiento_grano_de_silobolsa_idx on public.movimiento_grano (establecimiento_id, silobolsa_id)
  where silobolsa_id is not null;
comment on column public.movimiento_grano.silobolsa_id is 'La silobolsa que se llenó con este movimiento.';

-- Los dos controles que nombran los tipos se reemplazan con el tipo nuevo. El segundo no tiene un nombre propio: se
-- busca por lo que dice, y si no aparece justo uno la migración no aplica nada.
alter table public.movimiento_grano drop constraint movimiento_grano_tipo_check;
do $$
declare v_nombres text[];
begin
  select array_agg(conname) into v_nombres from pg_catalog.pg_constraint
  where conrelid = 'public.movimiento_grano'::regclass and contype = 'c'
    and pg_catalog.pg_get_constraintdef(oid) ~* 'case tipo';
  if coalesce(array_length(v_nombres, 1), 0) <> 1 then
    raise exception 'se esperaba un solo control de sentido en movimiento_grano y hay %', coalesce(v_nombres::text, '0');
  end if;
  execute format('alter table public.movimiento_grano drop constraint %I', v_nombres[1]);
end
$$;
alter table public.movimiento_grano
  add constraint movimiento_grano_tipo_check check (tipo in ('cosecha', 'silobolsa', 'envio', 'venta', 'ajuste')),
  add constraint movimiento_grano_sentido check (coalesce(case tipo
    when 'cosecha' then desde is null and hacia in ('bolson', 'acopio')
    when 'silobolsa' then desde is null and hacia = 'bolson'
    when 'envio' then desde = 'bolson' and hacia = 'acopio'
    when 'venta' then desde in ('bolson', 'acopio') and hacia = 'vendido'
    when 'ajuste' then desde in ('bolson', 'acopio') and hacia is null
  end, false));

-- Carga la bolsa con sus kilos y devuelve su id. Corre con permisos del sistema (el backend no puede insertar en
-- silobolsa), así que revisa a mano lo que harían el RLS y app.origen_de_carga. Un lote de otro establecimiento lo
-- rechaza la clave foránea.
create function app.cargar_silobolsa(
  p_nombre text, p_lote uuid, p_cultivo uuid, p_fecha date, p_kg numeric,
  p_variedad text default null, p_humedad numeric default null, p_lote_origen uuid default null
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
  insert into public.silobolsa
    (establecimiento_id, nombre, lote_id, cultivo_id, fecha, variedad, humedad_pct, lote_origen_id)
  values
    (app.establecimiento_id(), p_nombre, p_lote, p_cultivo, p_fecha, p_variedad, p_humedad, p_lote_origen)
  returning id into v_id;
  insert into public.movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, silobolsa_id)
  values (app.establecimiento_id(), p_cultivo, p_fecha, p_kg, 'silobolsa', 'bolson', v_id);
  return v_id;
end
$$;

-- Anular la silobolsa anula sus kilos; los kilos no se anulan por su cuenta.
create function app.silobolsa_despues_de_anular() returns trigger
language plpgsql security definer set search_path = ''
as $$
begin
  update public.movimiento_grano m set
    anulada_en = new.anulada_en, anulada_por = new.anulada_por,
    motivo_anulacion = coalesce(new.motivo_anulacion, 'silobolsa anulada')
  where m.silobolsa_id = new.id and m.anulada_en is null;
  return null;
end
$$;
create trigger silobolsa_despues_de_anular after update of anulada_en on public.silobolsa
  for each row when (old.anulada_en is null and new.anulada_en is not null)
  execute function app.silobolsa_despues_de_anular();

create function app.movimiento_grano_antes_de_actualizar() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if current_user = 'micampo_app' and old.tipo = 'silobolsa' and new.anulada_en is distinct from old.anulada_en then
    raise exception 'los kilos de una silobolsa se anulan anulando la silobolsa' using errcode = '42501';
  end if;
  return new;
end
$$;
create trigger movimiento_grano_antes_de_actualizar before update on public.movimiento_grano
  for each row execute function app.movimiento_grano_antes_de_actualizar();

revoke execute on all functions in schema app from public;
grant execute on function app.cargar_silobolsa(text, uuid, uuid, date, numeric, text, numeric, uuid) to micampo_app;
