-- «Hecho a mano» en ¿Cuánto me deja? (decisión del 26/12/2026; RF-47): el precio y el flete que se ponen ahí valen solo para
-- esa cuenta. Hasta ahora cambiaban el del grano para todos los lotes. Las guardadas de antes quedan sin precio propio y siguen
-- con el del grano, como hasta hoy.

alter table public.proyeccion
  add column precio_usd_t numeric(14, 4) check (precio_usd_t > 0),
  add column flete_comision_usd_t numeric(14, 4) check (flete_comision_usd_t >= 0),
  add constraint proyeccion_precio_check check ((precio_usd_t is null) = (flete_comision_usd_t is null));

select app.rechazar_no_finitos('public.proyeccion');
grant insert (precio_usd_t, flete_comision_usd_t), update (precio_usd_t, flete_comision_usd_t) on public.proyeccion to micampo_app;
