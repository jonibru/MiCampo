-- IVA de insumos y gasoil (pedido del 26/12/2026). Los costos se siguen guardando sin IVA: el IVA no se suma en ningún
-- lado, se calcula al mostrarlo (backend, operaciones/iva.py). Prenderlo o apagarlo no cambia ningún costo guardado (RN-10).
--   * El interruptor es de cada establecimiento, lo cambia solo el dueño (la política establecimiento_update) y arranca
--     apagado: quien no lo prende no ve nada de IVA.
--   * En una compra de insumos cargada con el IVA adentro se guarda el precio sin IVA, que es el costo, y al lado el que
--     se dijo, para que el total con IVA dé exactamente lo que se pagó.
--   * El precio del gasoil se guarda como se dijo, con la marca de si trae el IVA adentro. Lo cargado hasta hoy lo trae
--     (lo confirmó el dueño el 26/12/2026) y es lo habitual, así que es el valor por defecto.
-- Lo ya cargado no se modifica.

alter table public.establecimiento add column muestra_iva boolean not null default false;
comment on column public.establecimiento.muestra_iva is
  'Si el panel y el bot muestran el IVA de insumos y gasoil. No cambia los costos guardados. Lo cambia solo el dueño.';
grant update (muestra_iva) on public.establecimiento to micampo_app;

alter table public.compra_item add column precio_con_iva numeric(16, 4)
  constraint compra_item_precio_con_iva check (
    precio_con_iva is null or (precio_unitario is not null and precio_con_iva >= precio_unitario));
comment on column public.compra_item.precio_con_iva is
  'El precio por unidad que se dijo, en la moneda de la compra, si traía el IVA adentro. precio_unitario va siempre sin IVA.';
select app.rechazar_no_finitos('public.compra_item');
grant insert (precio_con_iva) on public.compra_item to micampo_app;

alter table public.combustible add column precio_con_iva boolean not null default true;
comment on column public.combustible.precio_con_iva is
  'Si el precio dicho (precio_litro o total) trae el IVA adentro. Sin precio no dice nada.';
grant insert (precio_con_iva) on public.combustible to micampo_app;
