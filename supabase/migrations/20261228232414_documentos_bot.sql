-- Fotos y PDF de facturas por el bot (RB-02, RB-07, RF-04, RN-09, RNF-16, RNF-17). Pedido del 28/12/2026.
--
-- La persona manda la factura de un insumo, el sistema la lee y arma el mismo borrador que una compra dicha con palabras.
-- Nada se carga sin el "Sí". Acá va lo que necesita la base: el tipo de mensaje, dónde se guarda el archivo y el número de
-- la factura en la compra, para avisar si ya estaba cargada.

-- Mensajes ---------------------------------------------------------------------------------------------------------
-- Un documento trae media_id, como un audio, y puede traer un texto (lo que se escribe debajo de la foto).
alter table public.mensaje_bot drop constraint mensaje_bot_tipo_check;
alter table public.mensaje_bot add constraint mensaje_bot_tipo_check check (tipo in ('audio', 'texto', 'documento'));
alter table public.mensaje_bot drop constraint mensaje_bot_check;
alter table public.mensaje_bot add constraint mensaje_bot_texto_check
  check (case tipo when 'texto' then texto is not null when 'audio' then texto is null else true end);
alter table public.mensaje_bot drop constraint mensaje_bot_check1;
alter table public.mensaje_bot add constraint mensaje_bot_media_check check ((tipo <> 'texto') = (media_id is not null));

comment on column public.mensaje_bot.ruta_audio is
  'Dónde quedó el archivo del mensaje: el audio en la carpeta audios-whatsapp, o la foto o el PDF en documentos-whatsapp.';
comment on column public.mensaje_bot.transcripcion is
  'Lo que dice el audio. En un documento, el resumen de lo que se leyó.';

-- Los pasos nuevos en la línea de tiempo del mensaje (HU-09).
alter table public.evento_bot drop constraint evento_bot_paso_check;
alter table public.evento_bot add constraint evento_bot_paso_check check (paso in (
  'recibido', 'audio_descargado', 'transcripto', 'borrador', 'validacion', 'pregunta',
  'respuesta_usuario', 'confirmado', 'ejecutado', 'error', 'respuesta', 'en_espera', 'recordatorio',
  'documento_descargado', 'documento_leido'));

-- La carpeta -------------------------------------------------------------------------------------------------------
-- Privada y aparte de la de audios. La usa el mismo usuario técnico, que solo puede subir y leer: no hay reglas de UPDATE ni
-- de DELETE (ver 20261208120000_audios_bot.sql).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('documentos-whatsapp', 'documentos-whatsapp', false, 26214400,
        array['image/jpeg', 'image/png', 'image/webp', 'application/pdf'])
on conflict (id) do update set
  public = false,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

create policy "bot_documentos_sube" on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'documentos-whatsapp'
    and (auth.jwt() -> 'app_metadata' ->> 'micampo') = 'bot_audios'
  );

create policy "bot_documentos_lee" on storage.objects
  for select to authenticated
  using (
    bucket_id = 'documentos-whatsapp'
    and (auth.jwt() -> 'app_metadata' ->> 'micampo') = 'bot_audios'
  );

-- La factura de la compra ------------------------------------------------------------------------------------------
-- Vacíos si la compra no vino de una factura. No son únicos: una factura repetida se avisa y decide la persona.
alter table public.compra
  add column comprobante text check (comprobante ~ '^([ABCM] )?[0-9]{4,5}-[0-9]{8}$'),
  add column proveedor_cuit text check (proveedor_cuit ~ '^[0-9]{11}$');

-- El backend las pone al cargar y no las cambia más (RN-09).
grant insert (comprobante, proveedor_cuit) on public.compra to micampo_app;

comment on column public.compra.comprobante is 'Letra, punto de venta y número de la factura: «A 0003-00012345».';
comment on column public.compra.proveedor_cuit is 'CUIT de quien emitió la factura, sin guiones.';

create index compra_comprobante_idx on public.compra (establecimiento_id, proveedor_cuit, comprobante)
  where comprobante is not null and anulada_en is null;
