# Pendientes

Solo lo que falta. Al terminar algo se borra de acá (el detalle de lo hecho queda en git y en los pull requests). Lo que contradiga el diseño se consulta antes de hacerlo (CLAUDE.md). Revisado el 19/12/2026.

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

### Cargas y bot

- [ ] Repetir con Claude los casos 11 a 21 del banco: quedaron cortados por falta de crédito en la API.
- [ ] **Inoculante en la siembra, en litros por kilo de semilla.** El inoculante se suele medir así, y hoy la labor solo acepta la dosis por hectárea o el total. Hay que sumar esa forma en la labor (base, bot y panel). Falta definir la unidad exacta (l o cm³, por kg o por cada 100 kg) y de dónde salen los kilos de semilla (la siembra carga semilla en bolsas).
- [ ] Decidir si elegir un producto de la lista enseña ese apodo al establecimiento, y quién puede agregar o borrar apodos.
- [ ] Ordenar primero en las listas los productos que ya se usaron (sin elegirlos solos).
- [ ] Decir en la confirmación de dónde sale el costo, para todas las cargas.
- [ ] Investigar un "Sí" rechazado como "sin carga pendiente" que llegó casi junto con otro mensaje (15/12).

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
- [ ] Cargar en La Victoria el precio por hectárea de la carpida y revisar con el dueño los precios de referencia: son aproximados, cargados el 12/12 (siembra 60, mosquito 9, dron 14, avión 12, fertilización 10, carpidor 25, disco 35, rastra 15, rolo 22; en US$/ha).
- [ ] Confirmar en el bidón la concentración del Roundup líquido (hoy se toma como Glifosato 66%).
- [ ] Consulta con el abogado y plazo de retención de los audios (RNF-04). Hoy no se borran solos.

## Más adelante

- Piloto 2 (enero): cosecha, envíos, stock de granos, ventas, rinde y márgenes.
- Calculadora de margen proyectado por lote (piloto 2).
- Dominio propio (por ejemplo, el panel en `panel.micampo.com.ar`) y página web.
- Mudar el backend a Fly.io.
- Foto de perfil del establecimiento.
- Cambiar el precio de referencia por el bot (hoy, desde el panel).
