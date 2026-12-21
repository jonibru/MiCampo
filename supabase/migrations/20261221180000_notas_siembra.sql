-- Notas de la siembra (pedido del 21/12/2026; RF-08).
--
-- Texto opcional, solo de la siembra (también de la resiembra), para lo que se quiera dejar anotado de cómo se sembró: por
-- ejemplo, «11 semillas por metro». Es descriptivo: no entra en ningún cálculo de costos ni de stock. La distancia entre
-- surcos sigue en su columna (distancia_surcos_cm).
-- Nulo o con algún carácter visible, nunca vacío; hasta 500 caracteres. Las labores ya cargadas quedan sin notas.

alter table public.labor
  add column notas text,
  add constraint labor_notas_visible
    check (notas is null
           or notas ~ '[^[:space:]   -‍    ⁠　﻿]'),
  add constraint labor_notas_largo check (length(notas) <= 500),
  add constraint labor_notas_siembra check (notas is null or cultivo_id is not null);

comment on column public.labor.notas is
  'Notas de la siembra (por ejemplo, semillas por metro). Opcional y solo en la siembra. No cambia costos ni stock.';

-- Se dice al cargar; como el resto de la labor, después no se edita (RN-35).
grant insert (notas) on public.labor to micampo_app;
