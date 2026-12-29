-- La ubicación de cada campo, para pedir el pronóstico y decir la mejor ventana para pulverizar (pedido del 29/12/2026).
--
-- Un punto por campo alcanza: el pronóstico viene en cuadros de varios kilómetros. Es opcional: sin ubicación, no hay
-- ventana y lo demás sigue igual. Como el nombre del campo, la cambia solo el dueño y queda en la auditoría. El pronóstico
-- no se guarda: se pide en el momento (micampo/pronostico.py).

alter table public.campo
  add column latitud numeric(8, 5),
  add column longitud numeric(8, 5),
  add constraint campo_ubicacion_completa check ((latitud is null) = (longitud is null)),
  add constraint campo_ubicacion_valida check (latitud between -90 and 90 and longitud between -180 and 180);

select app.rechazar_no_finitos('public.campo');

comment on column public.campo.latitud is 'Ubicación del campo, en grados decimales. Nula: sin cargar.';
