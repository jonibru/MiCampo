-- Cultivos nuevos: Vicia y Trébol (pedido del 28/12/2026; RF-02, RF-37). La cosecha y el flete toman los predeterminados.
-- Sin humedad base ni rindes de referencia, como el algodón: nadie los definió. Si ya están cargados, no se tocan.
insert into public.cultivo (codigo, nombre) values (8, 'Vicia'), (9, 'Trébol')
on conflict (nombre) do nothing;
