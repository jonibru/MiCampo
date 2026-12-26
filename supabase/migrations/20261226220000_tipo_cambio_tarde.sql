-- Dos descargas más del tipo de cambio, a las 16:00 y a las 19:15 de Argentina (decisión del 26/12/2026; RF-21, RN-16).
--
-- A las 14:55 DolarApi todavía devuelve el valor de la mañana: el de la tarde lo venían cargando las corridas de GitHub
-- Actions, que salen con horas de atraso. Se suman, de lunes a viernes, las 19:00 y las 22:15 UTC (pg_cron usa UTC).
-- Las de las 10:05 y 14:55 quedan como están. Correr de más no duplica nada (app.guardar_cotizacion_dolarapi).
--
-- Como ellas, solo en la base donde está pg_cron (no en las de los tests). cron.schedule con nombre reemplaza al
-- anterior, así que se puede correr más de una vez.
do $$
begin
  if exists (select 1 from pg_available_extensions where name = 'pg_cron')
     and current_database() = coalesce(current_setting('cron.database_name', true), 'postgres') then
    create extension if not exists pg_cron with schema pg_catalog;
    perform cron.schedule('tipo-cambio-tarde', '0 19 * * 1-5', 'select app.actualizar_tipo_cambio()');
    perform cron.schedule('tipo-cambio-noche', '15 22 * * 1-5', 'select app.actualizar_tipo_cambio()');
  else
    raise notice 'tipo de cambio: sin pg_cron en esta base, no se programa la descarga de la tarde';
  end if;
end
$$;
