# Crear cuenta con código de invitación: para pasar al documento de diseño

Pedido y decidido el 18/12/2026 para el piloto 1. Este archivo deja constancia hasta que se registre en el Google Doc "MiC - Documento de Diseño", que es el que manda. El texto de cada punto está listo para pegar. **El texto de los términos falta aprobarlo** (está al final).

**Decisión:**

1. **Solo con código de invitación** (se aparta de RF-23). Lo genera el equipo con un comando, sirve una vez y vence (7 días, salvo que se pida otro plazo). En la base queda su hash, no el código. No hay pantalla para generarlos.
2. **Sin confirmar el email por correo, por ahora** (se aparta de RF-23 y RNF-19). La cuenta queda lista al crearla.
3. **Pantalla aparte**, enlazada desde Entrar, en una sola hoja: código, nombre del establecimiento, nombre, WhatsApp, email y contraseña.
4. **Términos sin casilla:** un texto corto al lado del botón, con "Leer" para desplegarlo. Se guarda quién los aceptó, cuándo y qué versión.
5. **El teléfono se verifica mandándole al bot un código que muestra Inicio.** Vence a los 30 minutos y admite 5 intentos. Hasta entonces el bot no toma cargas de esa cuenta, pero el panel se usa igual. Los usuarios que ya existían y los encargados invitados por un dueño no tienen que hacer nada.
6. **Una clave secreta de Supabase en el backend, solo para el alta** (precisa RNF-16). Crea la cuenta de acceso, que es lo único que no se puede hacer con el rol `micampo_app`. Va en su propia variable de Render, se usa en un solo archivo y nunca llega al panel ni a los registros. Con esto el registro público de Supabase queda cerrado.

**Motivo:** son un par de personas más y el equipo las conoce. El código evita que entre cualquiera y hace innecesario, por ahora, configurar un servicio de correo. El teléfono sí se verifica, porque es lo que identifica a la persona en el bot.

**Cómo se evita que algo quede a medias:** el código se gasta y el usuario se crea en la misma transacción de la base, que se confirma recién cuando existe la cuenta de acceso. Si algo falla, no queda nada y el código sigue sirviendo.

## Texto nuevo para el Google Doc

### RF-23 (Usuarios), se agrega al final

**Nuevo (18/12/2026):** En el piloto la cuenta se crea con un código de invitación de un solo uso, con vencimiento, que genera el equipo. El email no se confirma por correo por ahora. Los términos y el consentimiento de audios van en un texto corto junto al botón de crear la cuenta, sin casilla, y se guarda quién los aceptó, cuándo y qué versión. El teléfono se verifica mandándole al bot el código de 6 números que muestra Inicio (vence a los 30 minutos, 5 intentos); hasta entonces el bot no toma cargas de esa cuenta. Un teléfono o un email que ya están en el sistema no se pueden usar para crear otra cuenta, y el aviso no dice de quién son.

### RNF-04 (Privacidad), se agrega al final

**Nuevo (18/12/2026):** En el piloto los audios no se borran solos y los términos lo dicen así. El plazo propuesto de 30 días queda sin confirmar: no se promete hasta que el sistema lo cumpla. La consulta con el abogado sigue pendiente.

### RNF-16 (Seguridad), se agrega al final

**Nuevo (18/12/2026):** Única excepción a "la clave de servicio es solo para tareas internas": el backend usa una clave secreta de Supabase propia para crear la cuenta de acceso en el alta (y borrarla si el alta falla). No la usa para leer ni escribir datos: eso sigue pasando por `micampo_app` y RLS.

### RNF-19 (Seguridad), se agrega al final

**Nuevo (18/12/2026):** El registro público de Supabase Auth queda cerrado: las cuentas las crea el backend después de validar el código. La confirmación del email y el correo propio quedan para después del piloto. El alta tiene su propio límite de intentos (20 cada 10 minutos en total).

### Modelo de datos

**usuario:** agregar a los campos: "teléfono por verificar (sí o no), versión de los términos aceptada y fecha de aceptación".

**invitacion (tabla nueva, global):** hash del código, para quién es, vencimiento, cuándo se usó y qué usuario lo usó.

### Registro de decisiones, filas nuevas

| 18 Dic 2026 | En el piloto la cuenta se crea con un código de invitación de un solo uso que genera el equipo, sin confirmar el email por correo (RF-23, RNF-19) | Son pocas personas y conocidas; evita configurar un servicio de correo y que se registre cualquiera |
|---|---|---|
| 18 Dic 2026 | Los términos se aceptan al crear la cuenta, con un texto corto junto al botón y sin casilla; se guarda quién, cuándo y qué versión (RF-23, RNF-04) | Menos pasos, y queda registro de qué texto aceptó cada persona |
| 18 Dic 2026 | El backend usa una clave secreta de Supabase propia, solo para crear la cuenta de acceso en el alta (RNF-16) | Permite cerrar el registro público de Supabase; los datos siguen pasando por RLS |

## Texto de los términos (versión 2026-12-18, falta aprobarlo)

Al lado del botón: *Al crear la cuenta aceptás los términos y que guardemos tus audios.* **Leer**

> **Mi Campo está en prueba.** Registra las labores, lluvias, compras, stock y costos de tu campo con lo que mandás por WhatsApp o cargás en el panel. Puede fallar o cambiar: revisá los números antes de decidir con ellos.
>
> **Qué guardamos.** Tu nombre, email y teléfono, los datos de tu establecimiento, y los mensajes y audios que le mandás al bot, con su transcripción.
>
> **Para qué.** Para cargar tus datos, responderte y corregir errores. No los vendemos ni los usamos para publicidad.
>
> **Quién los ve.** Vos, las personas de tu establecimiento y el equipo de Mi Campo cuando hace falta revisar o corregir algo. Para funcionar usamos servicios de otras empresas (WhatsApp, alojamiento, transcripción e inteligencia artificial), algunos fuera del país.
>
> **Cuánto tiempo.** Mientras dure la prueba. No se borran solos.
>
> **Cómo pedir que se borren.** Escribile a quien te dio el código de invitación. Borramos tu cuenta, tus mensajes y tus audios. En las copias de respaldo pueden quedar hasta 30 días más.

El sistema no borra audios: no hay ninguna tarea que lo haga y el bot no tiene permiso. Por eso el texto no promete un plazo. El borrado a pedido lo hace el equipo a mano, con acceso de administrador; **falta armar y probar ese procedimiento** antes de que alguien lo pida.

Para cambiar el texto: `frontend/src/terminos.ts`, y la versión ahí y en `backend/micampo/operaciones/cuenta.py` (un test controla que coincidan).
