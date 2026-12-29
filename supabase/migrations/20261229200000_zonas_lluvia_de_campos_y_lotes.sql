-- La zona de lluvia de cada campo, con excepción por lote (pedido del 29/12/2026; RF-35, RF-38).
--
-- Cada campo puede tener una o dos zonas (punto_lluvia): dos, si está en el medio, y vale el promedio. El lote usa las de su
-- campo, salvo que tenga las propias. Sin zona, vale el promedio de todas, como hasta ahora: nada cambia hasta que se elija.
-- Son columnas y no una tabla aparte: así las cambia solo el dueño y quedan en la auditoría, como el resto del campo y del
-- lote. Los mm los calcula el backend (micampo/operaciones/lluvias.py).

alter table public.campo
  add column punto_lluvia_id uuid,
  add column punto_lluvia_2_id uuid,
  add constraint campo_punto_lluvia_fkey foreign key (establecimiento_id, punto_lluvia_id)
    references public.punto_lluvia (establecimiento_id, id),
  add constraint campo_punto_lluvia_2_fkey foreign key (establecimiento_id, punto_lluvia_2_id)
    references public.punto_lluvia (establecimiento_id, id),
  add constraint campo_puntos_lluvia_distintos check (
    punto_lluvia_2_id is null or (punto_lluvia_id is not null and punto_lluvia_id <> punto_lluvia_2_id));

alter table public.lote
  add column punto_lluvia_id uuid,
  add column punto_lluvia_2_id uuid,
  add constraint lote_punto_lluvia_fkey foreign key (establecimiento_id, punto_lluvia_id)
    references public.punto_lluvia (establecimiento_id, id),
  add constraint lote_punto_lluvia_2_fkey foreign key (establecimiento_id, punto_lluvia_2_id)
    references public.punto_lluvia (establecimiento_id, id),
  add constraint lote_puntos_lluvia_distintos check (
    punto_lluvia_2_id is null or (punto_lluvia_id is not null and punto_lluvia_id <> punto_lluvia_2_id));

comment on column public.campo.punto_lluvia_id is 'La zona de lluvia del campo. Nula: el promedio de todas.';
comment on column public.campo.punto_lluvia_2_id is 'La segunda zona, si el campo está entre dos: vale el promedio de las dos.';
comment on column public.lote.punto_lluvia_id is 'La zona de lluvia propia del lote. Nula: la de su campo.';
comment on column public.lote.punto_lluvia_2_id is 'La segunda zona propia, si el lote está entre dos.';
