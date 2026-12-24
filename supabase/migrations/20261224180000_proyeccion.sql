-- Calculadora de margen, «¿Cuánto me deja?» (mejoras de diciembre, punto 2; 24/12/2026).
--
-- Lo que el dueño supone para un lote en una campaña: tres rindes, lo que falta gastar, la cosecha y el alquiler. El
-- resultado se calcula y no se guarda. Es una estimación: no cambia costos, stock ni el margen real.
--   * Una por ciclo. Se edita en el lugar; lo anterior queda en la auditoría.
--   * El precio del grano y el flete y comisión no van acá: son del grano y valen para todos los lotes, así que son
--     valores de referencia (valor_referencia, un cambio es una fila nueva).
--   * La escribe solo el dueño, como los valores de referencia (RN-29). La ve quien ve todo: es un margen (RB-18).

create table public.proyeccion (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  ciclo_id uuid not null,
  rinde_malo numeric(10, 2) not null check (rinde_malo >= 0),          -- los rindes, en kg por ha
  rinde_normal numeric(10, 2) not null,
  rinde_bueno numeric(10, 2) not null,
  -- Los gastos salen de las labores cargadas más lo que falta gastar, o van todos a mano si el lote no tiene todo cargado.
  gastos_a_mano_usd_ha numeric(14, 4) check (gastos_a_mano_usd_ha >= 0),
  falta_gastar_usd_ha numeric(14, 4) check (falta_gastar_usd_ha >= 0),
  -- Cuánto iba gastado al guardar: si después se cargan labores, se avisa que «falta gastar» puede estar contado dos veces.
  gastado_al_guardar_usd_ha numeric(14, 2) check (gastado_al_guardar_usd_ha >= 0),
  cosecha_usd_ha numeric(14, 4) not null check (cosecha_usd_ha >= 0),
  campo text not null check (campo in ('propio', 'alquilado_kg', 'alquilado_pct')),
  alquiler_kg_ha numeric(10, 2) check (alquiler_kg_ha > 0),
  alquiler_pct numeric(5, 2) check (alquiler_pct > 0 and alquiler_pct <= 100),
  creado_por uuid not null default app.usuario_id() references public.usuario (id),
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, id),
  unique (establecimiento_id, ciclo_id),
  foreign key (establecimiento_id, ciclo_id) references public.ciclo (establecimiento_id, id),
  constraint proyeccion_rindes_check check (rinde_malo <= rinde_normal and rinde_normal <= rinde_bueno),
  constraint proyeccion_gastos_check check (
    (gastos_a_mano_usd_ha is null) = (falta_gastar_usd_ha is not null)
    and (falta_gastar_usd_ha is null) = (gastado_al_guardar_usd_ha is null)),
  constraint proyeccion_alquiler_check check (
    (campo = 'alquilado_kg') = (alquiler_kg_ha is not null) and (campo = 'alquilado_pct') = (alquiler_pct is not null))
);
comment on table public.proyeccion is
  'Lo que el dueño estima para un lote en una campaña (calculadora de margen). El resultado se calcula, no se guarda.';

select app.proteger_tabla('public.proyeccion', p_carga => true);
select app.rechazar_no_finitos('public.proyeccion');
revoke insert, update on public.proyeccion from micampo_app;
grant insert (establecimiento_id, ciclo_id, rinde_malo, rinde_normal, rinde_bueno, gastos_a_mano_usd_ha,
              falta_gastar_usd_ha, gastado_al_guardar_usd_ha, cosecha_usd_ha, campo, alquiler_kg_ha, alquiler_pct),
      update (rinde_malo, rinde_normal, rinde_bueno, gastos_a_mano_usd_ha, falta_gastar_usd_ha,
              gastado_al_guardar_usd_ha, cosecha_usd_ha, campo, alquiler_kg_ha, alquiler_pct)
  on public.proyeccion to micampo_app;
create policy proyeccion_visibilidad on public.proyeccion as restrictive for select to micampo_app
  using ((select app.visibilidad()) = 'todo');
create policy proyeccion_solo_dueno_insert on public.proyeccion as restrictive for insert to micampo_app
  with check ((select app.es_dueno()));
create policy proyeccion_solo_dueno_update on public.proyeccion as restrictive for update to micampo_app
  using ((select app.es_dueno()));

-- Flete y comisión del grano, en US$ por tonelada. El concepto 'flete' que ya existe es otra cosa: US$ por camión, para
-- los envíos (RN-27).
alter table public.valor_referencia
  drop constraint valor_referencia_concepto_check,
  drop constraint valor_referencia_check1,
  drop constraint valor_referencia_check2,
  add constraint valor_referencia_concepto_check check (concepto in (
    'servicio_labor', 'pulverizacion', 'pago_dia_temporal', 'precio_grano', 'flete', 'embolsado', 'flete_comision')),
  add constraint valor_referencia_del_grano_check check (
    case when concepto in ('precio_grano', 'flete', 'embolsado', 'flete_comision')
      then cultivo_id is not null and campana_anio is not null
      else cultivo_id is null and campana_anio is null end);

revoke execute on all functions in schema app from public;
