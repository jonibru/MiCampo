-- Distancia entre surcos en la siembra (pedido del 17/12/2026, piloto 1; RF-08).
--
-- Dato opcional, en cm, solo de la siembra. Es descriptivo: no entra en ningún cálculo de costos ni de stock.
--   * Rango: de 15 a 100 cm, con un decimal (17,5). Fuera de eso es un error de carga (0,52 en metros, 520).
--   * Solo en la siembra: es la única labor con cultivo (lo exige app.labor_antes_de_insertar), así que alcanza con
--     pedir el cultivo. Va como restricción de la tabla, sin tocar el trigger.
-- Las labores ya cargadas quedan sin el dato.

alter table public.labor
  add column distancia_surcos_cm numeric(4, 1),
  add constraint labor_distancia_surcos_rango check (distancia_surcos_cm between 15 and 100),
  add constraint labor_distancia_surcos_siembra check (distancia_surcos_cm is null or cultivo_id is not null);

comment on column public.labor.distancia_surcos_cm is
  'Distancia entre surcos, en cm. Opcional y solo en la siembra. No cambia costos ni stock.';

-- Sin NaN ni infinitos, como toda columna numérica.
select app.rechazar_no_finitos('public.labor');

-- Se dice al cargar; como el resto de la labor, después no se edita (RN-35).
grant insert (distancia_surcos_cm) on public.labor to micampo_app;
