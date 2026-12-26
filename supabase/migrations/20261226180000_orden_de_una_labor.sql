-- La orden de trabajo de una aplicación ya cargada (pedido del 26/12/2026; RF-46).
--
-- Hasta acá la labor nacía de una orden. Ahora también se puede armar la orden de una labor que ya está cargada: la orden
-- se guarda y esta labor pasa a ser la que la hizo, así queda «hecha» y nadie la carga dos veces. Valen las mismas reglas
-- que al cargar una labor con su orden (app.labor_de_una_orden): mismo lote, mismo equipo, orden sin anular y una sola
-- labor vigente por orden. No cambia stock ni costos.
grant update (orden_id) on public.labor to micampo_app;

-- La orden se pone una sola vez: no se cambia por otra ni se saca (para eso se anula la labor, RN-09). El encargado, solo
-- en las suyas, y en una anulada nadie: ya lo cuida app.reglas_carga.
create function app.labor_orden_una_vez() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if old.orden_id is not null or new.orden_id is null then
    raise exception 'la labor ya tiene su orden' using errcode = '23514';
  end if;
  return new;
end
$$;
create trigger labor_orden_una_vez before update of orden_id on public.labor
  for each row when (new.orden_id is distinct from old.orden_id) execute function app.labor_orden_una_vez();
create trigger labor_sumar_orden before update of orden_id on public.labor
  for each row when (new.orden_id is distinct from old.orden_id) execute function app.labor_de_una_orden();

revoke execute on all functions in schema app from public;
