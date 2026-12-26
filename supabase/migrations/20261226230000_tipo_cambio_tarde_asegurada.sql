-- Asegura las descargas del tipo de cambio de las 16:00 y las 19:15 (26/12/2026; RF-21, RN-16).
--
-- 20261226220000_tipo_cambio_tarde.sql, si no encontraba pg_cron, solo dejaba un NOTICE: podía quedar aplicada sin los
-- trabajos y sin que nadie lo notara. Acá se vuelven a programar, y de otra forma: con pg_cron instalado se programan
-- sí o sí (si no se puede, la migración falla); sin pg_cron (un Postgres común, o las bases de los tests) no se
-- programa nada y queda una advertencia. cron.schedule con nombre reemplaza al anterior: si ya estaban, no se duplican.
do $$
declare
  v_instalado boolean := exists (select 1 from pg_extension where extname = 'pg_cron');
begin
  if not v_instalado
     and exists (select 1 from pg_available_extensions where name = 'pg_cron')
     and current_database() = coalesce(current_setting('cron.database_name', true), 'postgres') then
    create extension pg_cron with schema pg_catalog;
    v_instalado := true;
  end if;
  if v_instalado then
    perform cron.schedule('tipo-cambio-tarde', '0 19 * * 1-5', 'select app.actualizar_tipo_cambio()');
    perform cron.schedule('tipo-cambio-noche', '15 22 * * 1-5', 'select app.actualizar_tipo_cambio()');
  else
    raise warning 'tipo de cambio: sin pg_cron en esta base, no quedó programada la descarga de las 16:00 y las 19:15';
  end if;
end
$$;
