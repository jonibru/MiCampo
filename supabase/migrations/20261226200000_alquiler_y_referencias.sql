-- Campo propio o alquilado y valores de referencia por cultivo (pedido del 24/12/2026; decisiones del 26/12/2026). Son los
-- datos que «¿Cuánto me deja?» (RF-47) va a tomar solos, sin completarlos en cada lote.
--   * alquiler_campo: cómo se tiene cada campo en una campaña. Alquilado va en kilos por ha de un grano, que puede no ser el
--     que se siembra, o en % de lo que se cosecha. Sin una fila está sin definir: no se toma como propio.
--   * referencia_cultivo: el rinde malo, el normal y el bueno, la cosecha y el gasto total por ha que se esperan de un
--     cultivo. Mientras el dueño no pone los suyos, los rindes y la cosecha son los de cultivo; el gasto, sin cargar.
--   * El flete y comisión sigue en valor_referencia; mientras el dueño no pone el suyo, vale el de cultivo.
--   * Un cambio es una fila nueva y rige la última (RN-29). Los carga solo el dueño y los ve quien ve todo: son parte de un
--     margen (RB-18).

alter table public.cultivo
  add column rinde_malo numeric(10, 2),                       -- kg por ha
  add column rinde_normal numeric(10, 2),
  add column rinde_bueno numeric(10, 2),
  add column cosecha_usd_ha numeric(14, 4) check (cosecha_usd_ha >= 0),
  add column flete_comision_usd_t numeric(14, 4) check (flete_comision_usd_t >= 0),
  add constraint cultivo_rindes_check check (
    num_nulls(rinde_malo, rinde_normal, rinde_bueno) in (0, 3)
    and rinde_malo >= 0 and rinde_malo <= rinde_normal and rinde_normal <= rinde_bueno);

select app.rechazar_no_finitos('public.cultivo');
update public.cultivo c set rinde_malo = v.malo, rinde_normal = v.normal, rinde_bueno = v.bueno,
       cosecha_usd_ha = 60, flete_comision_usd_t = 56
  from (values ('Soja', 1500, 2200, 3000), ('Girasol', 1300, 1900, 2500), ('Maíz', 3500, 4500, 6000),
               ('Trigo', 800, 1200, 2000), ('Sorgo', 1200, 1700, 2300)) v (nombre, malo, normal, bueno)
 where c.nombre = v.nombre;

create table public.referencia_cultivo (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  cultivo_id uuid not null references public.cultivo (id),
  rinde_malo numeric(10, 2),                                  -- kg por ha
  rinde_normal numeric(10, 2),
  rinde_bueno numeric(10, 2),
  cosecha_usd_ha numeric(14, 4) check (cosecha_usd_ha >= 0),
  gasto_total_usd_ha numeric(14, 4) check (gasto_total_usd_ha >= 0),   -- sin la cosecha ni el alquiler
  -- Fecha local en que se cargó: desde ahí rige. La pone el sistema.
  vigente_desde date not null default (now() at time zone 'America/Argentina/Buenos_Aires')::date,
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  creado_en timestamptz not null default now(),
  -- Orden exacto de carga: la última es la que rige.
  orden bigint generated always as identity,
  unique (establecimiento_id, id),
  constraint referencia_cultivo_rindes_check check (
    num_nulls(rinde_malo, rinde_normal, rinde_bueno) in (0, 3)
    and rinde_malo >= 0 and rinde_malo <= rinde_normal and rinde_normal <= rinde_bueno)
);
create index referencia_cultivo_vigente_idx on public.referencia_cultivo (establecimiento_id, cultivo_id, orden desc);
comment on table public.referencia_cultivo is
  'Lo que se espera de un cultivo por ha: rindes, cosecha y gasto total. Rige la última fila de cada cultivo.';

create table public.alquiler_campo (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  campo_id uuid not null,
  campana_anio smallint not null check (campana_anio between 2000 and 2100),
  modo text not null check (modo in ('propio', 'alquilado_kg', 'alquilado_pct')),
  kg_ha numeric(10, 2) check (kg_ha > 0),
  cultivo_id uuid references public.cultivo (id),             -- el grano en que se pagan los kilos
  pct numeric(5, 2) check (pct > 0 and pct <= 100),
  vigente_desde date not null default (now() at time zone 'America/Argentina/Buenos_Aires')::date,
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  creado_en timestamptz not null default now(),
  orden bigint generated always as identity,
  unique (establecimiento_id, id),
  foreign key (establecimiento_id, campo_id) references public.campo (establecimiento_id, id),
  constraint alquiler_campo_pago_check check (
    (modo = 'alquilado_kg') = (kg_ha is not null) and (modo = 'alquilado_kg') = (cultivo_id is not null)
    and (modo = 'alquilado_pct') = (pct is not null))
);
create index alquiler_campo_vigente_idx on public.alquiler_campo (establecimiento_id, campo_id, campana_anio, orden desc);
comment on table public.alquiler_campo is
  'Si un campo es propio o alquilado en una campaña, y cuánto se paga. Rige la última fila de cada campo y campaña.';

do $$
declare t text;
begin
  foreach t in array array['referencia_cultivo', 'alquiler_campo'] loop
    perform app.proteger_tabla(format('public.%I', t)::regclass, p_carga => true);
    perform app.rechazar_no_finitos(format('public.%I', t)::regclass);
    execute format('revoke insert, update on public.%I from micampo_app', t);
    execute format('create policy %I on public.%I as restrictive for select to micampo_app '
                   'using ((select app.visibilidad()) = ''todo'')', t || '_visibilidad', t);
    execute format('create policy %I on public.%I as restrictive for insert to micampo_app '
                   'with check ((select app.es_dueno()))', t || '_solo_dueno', t);
  end loop;
end
$$;
grant insert (establecimiento_id, cultivo_id, rinde_malo, rinde_normal, rinde_bueno, cosecha_usd_ha, gasto_total_usd_ha)
  on public.referencia_cultivo to micampo_app;
grant insert (establecimiento_id, campo_id, campana_anio, modo, kg_ha, cultivo_id, pct) on public.alquiler_campo to micampo_app;

-- Lo que ya se había puesto lote por lote pasa a su campo. Si dos lotes del mismo campo no coinciden, queda sin definir.
insert into public.alquiler_campo (establecimiento_id, campo_id, campana_anio, modo, kg_ha, cultivo_id, pct, creado_por)
select p.establecimiento_id, l.campo_id, c.campana_anio, min(p.campo), min(p.alquiler_kg_ha),
       case when min(p.campo) = 'alquilado_kg' then (array_agg(c.cultivo_id))[1] end, min(p.alquiler_pct),
       (array_agg(p.creado_por order by p.creado_en))[1]
  from public.proyeccion p
  join public.ciclo c on c.id = p.ciclo_id
  join public.lote l on l.id = c.lote_id
 where c.campana_anio is not null
 group by p.establecimiento_id, l.campo_id, c.campana_anio
having count(distinct (p.campo, p.alquiler_kg_ha, p.alquiler_pct,
                       case when p.campo = 'alquilado_kg' then c.cultivo_id end)) = 1;
