# Decisiones del 13/12/2026: para pasar al documento de diseño

Las tomó el equipo el 13/12/2026. Este archivo es la constancia hasta que se registren en el Google Doc "MiC - Documento de Diseño", que es el que manda. Ahí van en el registro de decisiones y modifican los requisitos que se nombran.

## 1. Precio de referencia: el último precio de compra, no el promedio ponderado

**Modifica RN-04, RF-04, RF-05 y RN-30.**

- Cada producto (insumos, semillas, repuestos) tiene un **precio de referencia**.
- **Compra con precio:** se usa el precio dicho, y el precio de referencia del producto pasa a ser ese. La confirmación lo aclara a quien ve costos, por ejemplo: "El precio de referencia del Glifosato 66% pasa de US$ 4 a US$ 4,5 el litro."
- **Compra sin precio:** se valúa al precio de referencia, que no cambia. La confirmación dice cuál es ("a US$ 5,3 el litro, precio de referencia"), y la persona puede corregirlo ahí mismo. Si lo corrige, pasa a ser una compra con precio.
- **Los costos ya cargados no cambian** (RN-10): una labor queda con el precio vigente al cargarla.
- **Anular la compra que fijó el precio** vuelve al precio de referencia anterior.
- **El cambio manual del precio de referencia** de cualquier producto o servicio se hace desde el panel, en cualquier momento (dueño, o encargado con costos habilitados). Por el bot queda como limitación: se agrega más adelante si hace falta.
- **Orden:** vale lo último que se informó, sea una compra con precio o un cambio manual: por la fecha de la compra (un cambio manual cuenta con el día en que se hizo) y, el mismo día, lo último cargado. Así, una factura vieja cargada tarde no pisa un precio más nuevo. (Confirmado por el equipo el 13/12.)
- **Gasoil:** la compra de gasoil sin precio también se valúa al precio de referencia del gasoil, que es el último precio por litro cargado, y la confirmación lo muestra para poder corregirlo. Hoy el precio es obligatorio (pendiente de implementar).

**Motivo:** con precios que suben (por ejemplo, un 30% después de seis meses de compras), el promedio ponderado tarda en alcanzar el precio real y los costos quedan por debajo. El último precio es el valor de reposición y se entiende sin explicación.

**Reemplaza:** el promedio ponderado de RN-04 y RF-05, y la nota "Promedio con stock negativo".

## 2. El bot pregunta lo menos posible

Criterio general: cada pregunta de más le cuesta tiempo a quien carga, mensajes y tokens. Se ajustan estos casos, vistos en las pruebas del 13/12:

- **Respuestas a una lista:** valen el número en cifras o en palabras ("uno", "la segunda") y el nombre de la opción ("Glifosato 66%", "el 66"). Antes solo valía "1".
- **Marca o alias:** si lo dicho es una marca o un alias de un producto (por ejemplo, "Roundup" es el Glifosato 79%), se toma ese producto y la confirmación aclara la equivalencia: "Roundup (equivale a Glifosato 79%)".
- **Unidad que no es la del producto:** si dijo litros y el producto va en kilos, no se bloquea la carga. Se pregunta una vez la dosis en su unidad ("Glifosato 79% se carga en kilos. ¿Cuánto se usó? … en kilos"), y una respuesta como "2,5 kilos por hectárea" se toma sin pasar por el modelo.
- **"No dije X, dije Y":** si la persona rechaza el producto elegido, ese producto no se vuelve a proponer, y se ofrece crear el que dijo con su nombre. Se conserva la dosis que ya había dicho.
- **Lote con el campo adentro:** "el lote de Sánchez 1" encuentra el Lote 1 del Campo Sánchez.

## 3. Dominio propio desde el principio (propuesta, a decidir)

- Registrar un dominio, por ejemplo `micampo.com.ar` en NIC Argentina. El panel vive en un subdominio (`panel.`), y así se puede cambiar de proveedor sin que los usuarios reinstalen la app.
- Más adelante, para la venta masiva, el dominio principal lleva la página web con la información de la aplicación y el contacto para contratarla.

## 4. Términos y condiciones (12/12, más tarde)

- Postergados para el piloto: el equipo informa por mensaje y da el alta directamente.
- Retención de audios propuesta en 30 días, a confirmar.
