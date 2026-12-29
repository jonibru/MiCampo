-- El monto en pesos de una factura que se cargó en dólares (RN-01, RN-09, RN-10). Aprobado por el dueño el 28/12/2026.
--
-- Una factura en pesos que se paga en dólares se carga en dólares, al cambio del papel (decisión del 28/12/2026). Hasta acá los
-- pesos y ese cambio se perdían. Ahora quedan al lado, como dato: no entran en el total, el stock ni el precio de referencia.
--   * Van en columnas propias. compra.tipo_cambio y compra.monto_ars siguen siendo solo de las compras en pesos: ahí el cambio es
--     el del sistema y pasa los precios a dólares; acá ya vinieron pasados, con el del papel. Así el backend que está publicado
--     sigue leyendo bien todas las compras, también las nuevas.
--   * Las compras ya cargadas quedan sin el dato: no se completan.

alter table public.compra
  add column monto_original_ars numeric(18, 2) check (monto_original_ars > 0),
  add column tipo_cambio_original numeric(14, 4) check (tipo_cambio_original > 0),
  add column tipo_cambio_original_fuente text check (tipo_cambio_original_fuente in ('factura')),
  add constraint compra_monto_original_completo check (
    num_nonnulls(monto_original_ars, tipo_cambio_original, tipo_cambio_original_fuente) in (0, 3)),
  add constraint compra_monto_original_en_dolares check (monto_original_ars is null or moneda = 'USD');
select app.rechazar_no_finitos('public.compra');

-- El backend las pone al cargar y no las cambia más: para corregir, se anula y se vuelve a cargar (RN-09).
grant insert (monto_original_ars, tipo_cambio_original, tipo_cambio_original_fuente) on public.compra to micampo_app;

comment on column public.compra.monto_original_ars is
  'El total en pesos de la factura, con impuestos, si estaba en pesos y se cargó en dólares. Es un dato: no suma en ningún lado.';
comment on column public.compra.tipo_cambio_original is
  'El tipo de cambio con que se pasó esa factura a dólares. El de una compra en pesos es tipo_cambio.';
comment on column public.compra.tipo_cambio_original_fuente is 'De dónde salió ese tipo de cambio: «factura», el que dice el papel.';
