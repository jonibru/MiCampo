# Pendientes

Solo lo que falta. Al terminar algo se borra de acá (el detalle de lo hecho queda en git y en los pull requests). Lo que contradiga el diseño se consulta antes de hacerlo (CLAUDE.md). Revisado el 20/12/2026.

## En curso

- **Precio dicho de un producto nuevo** ("Randap, a 8 dólares el litro"): hoy se ignora. A decidir: si el encargado sin costos puede fijarlo o queda para que lo confirme el dueño (RN-30, RB-18).

## Para hacer

### Para que funcione "Crear cuenta" (quedó para después, 20/12)

El código ya está publicado y la migración aplicada; hasta hacer esto, el botón no puede crear cuentas.

- [ ] Supabase → Authentication → Sign In / Providers: apagar **Allow new users to sign up** (al 18/12 está abierto).
- [ ] Supabase → Settings → API Keys: crear una clave secreta solo para el alta.
- [ ] Render → `micampo-backend` → Environment: `SUPABASE_SECRET_KEY` (esa clave) y `BOT_TELEFONO` (el número del bot con `+`). Los pasos están en `backend/README.md`, "Crear cuentas".

### Cuentas

- [ ] Meta: agregar cada teléfono nuevo (el número de prueba admite 5).
- [ ] Armar y probar el borrado a pedido de la cuenta, los mensajes y los audios de una persona: los términos lo ofrecen.
- [ ] Conciliar con el Google Doc, que dice que el administrador habilita cada cuenta (RF-23, decisión del 4/12): hoy alcanza con el código de invitación.

### Bot: lo que trabó las cargas del 20/12

Sale de los registros de ese día (51 mensajes, La Victoria y Zago). Entre paréntesis, prioridad y riesgo de tocarlo.

- [ ] **Avisar cuando una carga queda sin confirmar** (alta, riesgo medio). El vencimiento de 30 minutos (RB-22) solo se mira cuando la persona vuelve a escribir: la siembra de Kovalchuk (Zago, 19/12) quedó sin cargar y nadie se enteró. Aprobado: recordatorio a los 30 minutos. Cómo: el worker revisa cada tanto las preguntas sin respuesta y manda un recordatorio único, dentro de las 24 h de WhatsApp. Cuidar que no avise dos veces ni choque con un "Sí" que llega en ese momento.
- [ ] **No volver a preguntar la variedad si ya se dijo** (alta, riesgo bajo). "Soja 60i62" y "soja 67i70" muestran la lista; "67i70" solo, no. Cómo: en `cargas/productos.py`, si una sola opción contiene todas las palabras dichas (sin "variedad", "semilla" ni el cultivo), elegirla. Si coinciden dos, se sigue preguntando (RB-26).
- [ ] **"60 y 62" es 60i62** (alta, riesgo bajo). La transcripción lo separó y el bot armó dos semillas. Cómo: en siembras, unir "NN y NN" solo si esa variedad existe en el catálogo o en el establecimiento. Además, si un mismo producto queda dos veces en una labor, preguntar en vez de sumarlo.
- [ ] **"Misma dosis que el lote X"** (alta, riesgo medio). Anduvo en dos lotes; en otro cargó la pulverización sin productos y sin avisar. Cómo: el modelo solo indica de qué lote copiar y el sistema copia los productos de la última labor de ese tipo, mostrándolos antes del Sí. Una pulverización o fertilización sin productos se avisa siempre en la confirmación.
- [ ] **Varios lotes en un mensaje** (alta, riesgo medio): "lote 4 y 5", "se sembró soja en todos los lotes de Kuzmac". Hoy responde que no encuentra el lote. Cómo: separarlo en una carga por lote y usar la confirmación en grupo que ya existe (RB-05), con la lista de lotes y hectáreas a la vista. Si se dice un total ("270 bolsas entre los dos"), preguntar cómo se reparte.
- [ ] **Avisar posibles cargas duplicadas** (alta, riesgo bajo). Si el lote ya tiene una labor del mismo tipo en los 3 días anteriores o posteriores, decirlo en la confirmación con fecha, productos y quién la cargó. Avisa, no bloquea. Mismas reglas en el panel. Caso a revisar: Zago, Lote 152, tiene dos siembras vigentes (17/12 y 20/12) y el mismo Cletodim (140 l) en dos labores.
- [ ] **Respuestas más cortas** (alta, riesgo bajo). Ya van separadas con renglones en blanco y sin el aviso de stock negativo (21/12). Falta acortar: un renglón por producto y un solo renglón cuando falta el precio de varios. Acordar antes el formato con ejemplos.
- [ ] **"No me cargaste los productos"** después de cargar (media, riesgo medio): mostró la misma labor sin preguntar cuáles. Cómo: tomarlo como corrección y pedir los productos que faltan.
- [ ] **Datos dichos que el bot no guarda** (baja, riesgo bajo): "11 plantas por metro" se ignoró sin avisar. Cómo: una línea "No lo anoté: …".
- [ ] **Revisar dos cargas juntas** (media, riesgo bajo): probar dos cargas en un audio y dos audios seguidos, y corregir o sacar una antes del Sí (HU-21, RB-22).

### Cargas y bot

- [ ] **Partes bajas de un lote** (baja, riesgo alto si se hace completo). Propuesta: no crear sublotes por ahora; cargar la labor con las hectáreas trabajadas y, a lo sumo, una nota "parte baja". Separarlas de verdad cambia ciclos, costos y rinde.
- [ ] **Inoculante en la siembra** (media, riesgo medio). Falta que el equipo confirme cómo se carga. Se mide en litros por kilo de semilla o por "dosis", que son los litros cada 50 kg; hoy la labor solo acepta la dosis por hectárea o el total. Hay que sumar esas dos formas (base, bot y panel). Falta definir de dónde salen los kilos de semilla (la siembra la carga en bolsas) y crear la categoría "inoculante" con sus productos.
- [ ] **Instructivo "Cómo arrancar a usarlo"** (alta, riesgo bajo): primero crear todos los lotes en el panel y después, idealmente, los valores de referencia de todas las labores. Cómo: un mensaje corto la primera vez que la persona escribe, repetible con "ayuda", y los mismos pasos en el panel. Al 20/12, Zago y Viento Norte no tienen ningún valor de referencia y sus labores quedan sin costo de servicio.
- [ ] Repetir con Claude los casos 11 a 21 del banco: quedaron cortados por falta de crédito en la API. Sumar los casos del 20/12.
- [ ] Decidir si elegir un producto de la lista enseña ese apodo al establecimiento, y quién puede agregar o borrar apodos.
- [ ] Ordenar primero en las listas los productos que ya se usaron (sin elegirlos solos).
- [ ] Decir en la confirmación de dónde sale el costo, para todas las cargas.
- [ ] Investigar un "Sí" rechazado como "sin carga pendiente" que llegó casi junto con otro mensaje (15/12).

### Precios del catálogo

- [ ] Revisar en el panel los productos que ya tenían su precio: el catálogo no pisa el de un establecimiento. Al 21/12 siguen con el precio viejo: La Victoria (aceite 13,90; paraquat 3,90; sulfentrazone 22,50), Viento Norte (aceite 13,90; glifosato 66% 5,30; sulfentrazone 22,50), Zago (sulfentrazone 22,50) y Venado (glifosato 66% 5,30; glufosinato 7). Las labores ya cargadas no cambian de costo (RN-10).
- [ ] 2,4-D Dedalo a US$ 3,80 el litro: confirmar la concentración en el bidón antes de cargarlo como producto aparte del 2,4-D 89% (US$ 4,95).

### Varias personas en un establecimiento

- [ ] **Revisar que la integración entre varias personas ande bien** (puede que ya esté bien armada). Lo que hay hoy: roles dueño y encargado, permisos de costos (RB-18), cada uno confirma sus cargas por separado y cada carga guarda quién la hizo. Probar con dos o tres teléfonos a la vez: cargas simultáneas, stock compartido, quién puede corregir o anular lo de quién.
- [ ] Pantalla **Personas**: invitar encargados, dar de baja un número y elegir qué ven (RF-23, RF-28). Hoy se hace por SQL.
- [ ] Invitar a otro dueño (propuesta, sin decidir). Hoy puede haber varios, pero el segundo se da de alta por SQL. A decidir: si un dueño puede dar de baja a otro (sin dejar el establecimiento sin dueño) y si hay un titular.

### Panel

- [ ] "Olvidé mi contraseña" (RF-23, RNF-19). Para productores necesita correo propio (SMTP).
- [ ] Tipo de cambio cargado a mano (RF-21).
- [ ] En el detalle de un lote: reabrir el ciclo (solo el dueño) y cambiar la campaña (RF-34, RF-39).
- [ ] Repuestos y su uso, y ajustes de stock (RF-19).
- [ ] Lista de granos con humedad base y precio de referencia (RF-33).
- [ ] Administrador: elegir el establecimiento (RF-42) y ver las trazas del bot.
- [ ] Escuchar el audio original desde el historial y exportar a Excel (RF-38, RF-22).
- [ ] Equipos propios de pulverización (sacado del panel el 17/12, sin urgencia).

### Del equipo

- [ ] **Audios en la nube:** al 18/12 había 70 audios transcriptos y ninguno guardado en Storage. Revisar en Render las cuatro variables de "Audios del bot" (`backend/README.md`).
- [ ] Pasar al Google Doc lo que está en `decisiones-para-el-google-doc.md`.
- [ ] Revisar con el dueño los precios de referencia de Venado: son aproximados, del 12/12. El mosquito está a 9 US$/ha y la selectiva a 4,5: la selectiva tendría que ser un poco más cara. Zago y Viento Norte solo tienen los tres precios del 21/12 (disco 25, desterronador 7, selectiva 4,5).
- [ ] Confirmar en el bidón la concentración del Roundup líquido (hoy se toma como Glifosato 66%).
- [ ] Consulta con el abogado y plazo de retención de los audios (RNF-04). Hoy no se borran solos.

## Más adelante

- Piloto 2 (enero): cosecha, envíos, stock de granos, ventas, rinde y márgenes.
- Calculadora de margen proyectado por lote (piloto 2).
- Dominio propio (por ejemplo, el panel en `panel.micampo.com.ar`) y página web.
- Mudar el backend a Fly.io.
- Foto de perfil del establecimiento.
- Cambiar el precio de referencia por el bot (hoy, desde el panel).
