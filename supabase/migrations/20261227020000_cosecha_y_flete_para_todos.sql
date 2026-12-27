-- Cosecha y flete predeterminados para todos los cultivos (pedido del 26/12/2026; RF-37, RF-47): US$ 60 por ha y US$ 56 por
-- tonelada. Hasta ahora Cebada y Algodón no tenían. Lo que cargó el dueño de un establecimiento sigue mandando.
alter table public.cultivo
  alter column cosecha_usd_ha set default 60,
  alter column flete_comision_usd_t set default 56;

update public.cultivo
   set cosecha_usd_ha = coalesce(cosecha_usd_ha, 60), flete_comision_usd_t = coalesce(flete_comision_usd_t, 56)
 where cosecha_usd_ha is null or flete_comision_usd_t is null;
