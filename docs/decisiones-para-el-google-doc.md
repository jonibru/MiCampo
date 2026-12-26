# Decisiones que faltan pasar al Google Doc

El documento que manda es el Google Doc "MiC - Documento de Diseño". Acá queda **solo lo decidido que todavía no está ahí**. Al pasar un punto, se borra de este archivo y se actualiza `diseno.md`.

**Falta pasar lo del 25/12/2026, que está abajo.** Todo lo decidido entre el 13/12 y el 24/12 está en el Doc: cada decisión en el "Registro de decisiones", con su fecha, y las reglas en su requisito.

El código, las migraciones y otros documentos que nombran este archivo, o `decisiones-13-12.md`, `decisiones-15-12.md`, `decisiones-17-12.md` o `decisiones-18-12-cuenta.md`, se refieren a esas decisiones: se buscan por fecha en `diseno.md`. El detalle completo (textos anteriores, motivos y los términos aprobados el 19/12) está en el historial de git de este archivo.

---

## 25/12/2026: dosis, concentración y semilla en el bot

Sale de las conversaciones del 23 al 25/12. **Todavía no está en el Google Doc.**

#### RB-08, se agrega

> Si se dice una cantidad sin aclarar si es por ha o el total, y puede ser cualquiera de las dos, se pregunta "¿por ha o en total?" (25/12/2026).

#### RB-26, se agrega

> Si se dice una concentración que el producto encontrado no tiene, no se elige solo: va la lista con "Ninguno, crearlo nuevo". Si la persona corrige la concentración, se toma esa y se conserva la dosis (25/12/2026).

#### RB-29, se agrega

> Si el producto todavía no se usó, se señala una dosis de menos de 0,005 o de más de 20 l o kg por ha (600 en fertilizantes). Una siembra sin semilla también se avisa (25/12/2026).

#### Registro de decisiones, filas nuevas

| 25 Dic 2026 | El bot pregunta "¿por ha o en total?" y avisa una dosis imposible aunque el producto no tenga usos anteriores (RB-08, RB-29) | "100 cc de Curanto" quedó cargado como 1,3 cc por ha |
|---|---|---|
| 25 Dic 2026 | La concentración dicha no se cambia sin preguntar (RB-26) | "Glufosinato 80%" quedaba en 20% y corregirlo llevó seis mensajes |
| 25 Dic 2026 | Saludos, agradecimientos y "¿qué podés hacer?" se contestan con textos fijos (RB-27) | Baja el costo y la demora |

---

## 25/12/2026: el Historial muestra 6 meses

**Antes:** los últimos 30 días y 3 cargas a la vista. La siembra de algodón de Zago (6/11) no aparecía.

#### RF-38, se agrega

> Sin filtros muestra los últimos 6 meses, de a 15 cargas, con un botón "Mostrar más" (25/12/2026).

#### Registro de decisiones, fila nueva

| 25 Dic 2026 | El Historial muestra los últimos 6 meses, de a 15 cargas (RF-38) | Con 30 días, una siembra de hace un mes y medio parecía perdida |
|---|---|---|
