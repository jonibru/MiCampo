-- Labores nuevas y resiembra (pedido del 20/12/2026; RF-08, RN-11, RN-29).
--
--   * "Disco" pasa a llamarse "Disco desencontrado": hay un solo disco. Es el mismo tipo (código 'disco'), así que las
--     labores y los valores de referencia ya cargados no cambian.
--   * Rolo desterronador: otro implemento, con su precio por ha.
--   * Pulverización selectiva: se hace con mosquito y lleva productos, pero tiene su propio precio por ha.
--   * Resiembra: es una siembra (cultivo, semilla, ciclo, precio de referencia de la siembra) con una marca, para que se
--     lea "Resiembra" en el bot y en el panel. Va al mismo ciclo que la siembra del mismo cultivo.
--
-- Los precios de referencia son de cada establecimiento: no se cargan acá.

update public.tipo_labor set nombre = 'Disco desencontrado' where codigo = 'disco';

insert into public.tipo_labor (codigo, nombre, equipo, costeo) values
  ('pulverizacion_selectiva', 'Pulverización selectiva', 'mosquito', 'por_ha'),
  ('rolo_desterronador', 'Rolo desterronador', null, 'por_ha');

-- La siembra es la única labor con cultivo (app.labor_antes_de_insertar): alcanza con pedirlo.
alter table public.labor
  add column resiembra boolean not null default false,
  add constraint labor_resiembra_siembra check (not resiembra or cultivo_id is not null);

comment on column public.labor.resiembra is
  'La siembra es una resiembra (de una parte o de todo el lote). Solo cambia cómo se nombra: costos, stock y ciclo son '
  'los de una siembra.';

-- Se dice al cargar; como el resto de la labor, después no se edita (RN-35).
grant insert (resiembra) on public.labor to micampo_app;
