---
name: Mi Campo
description: El campo dibujado arriba y los datos en tarjetas claras. Para leer al sol y tocar con el pulgar.
colors:
  fondo: "#f2f4eb"
  blanco: "#ffffff"
  texto: "#163d2e"
  texto-suave: "#516358"
  monte: "#123c2d"
  monte-claro: "#1b4d3b"
  claro-sobre-monte: "#edf4e2"
  verde: "#1f6042"
  verde-oscuro: "#174c34"
  verde-claro: "#e3efdb"
  amarillo: "#ffda59"
  amarillo-oscuro: "#f5c934"
  amarillo-borde: "#e5bc32"
  aviso: "#fff1c5"
  aviso-borde: "#eacc70"
  aviso-texto: "#493610"
  aviso-suave: "#64501f"
  borde: "#d9e1d6"
  borde-boton: "#b9c7b8"
  borde-control: "#758b7d"
  rojo: "#a3301c"
  rojo-oscuro: "#832413"
  rojo-claro: "#fbeae4"
  lluvia: "#1f6575"
  lluvia-texto: "#18556c"
  lluvia-suave: "#31576a"
  lluvia-claro: "#e6f2f4"
  lluvia-borde: "#cfe3e7"
  riel: "#e9ece3"
  foco: "#0878db"
  surco-soja: "#267347"
  surco-maiz: "#e5ac33"
  surco-trigo: "#eab888"
  surco-sorgo: "#6f3522"
  surco-algodon: "#aebcb0"
  surco-girasol: "#d65a16"
  surco-preparacion: "#a7764a"
typography:
  display:
    fontFamily: "Saira, Archivo, system-ui, sans-serif"
    fontSize: "1.45rem"
    fontWeight: 800
    lineHeight: 1.12
    letterSpacing: "-0.03em"
  title:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1.15rem"
    fontWeight: 700
    lineHeight: 1.22
    letterSpacing: "-0.02em"
  value:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1.5rem"
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: "-0.03em"
  body:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.4
  secondary:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.35
  label:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
rounded:
  chico: "8px"
  boton: "12px"
  tarjeta: "16px"
  encabezado: "20px"
spacing:
  sm: "8px"
  md: "14px"
  columnas: "16px"
  toque: "52px"
components:
  button-primary:
    backgroundColor: "{colors.verde}"
    textColor: "{colors.blanco}"
    rounded: "{rounded.boton}"
    height: "52px"
    padding: "0 18px"
  button-primary-hover:
    backgroundColor: "{colors.verde-oscuro}"
  button-secondary:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.texto}"
    rounded: "{rounded.boton}"
    height: "52px"
    padding: "0 18px"
  button-selected:
    backgroundColor: "{colors.monte}"
    textColor: "{colors.blanco}"
    rounded: "{rounded.boton}"
  button-danger:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.rojo}"
    rounded: "{rounded.boton}"
  button-load:
    backgroundColor: "{colors.amarillo}"
    textColor: "{colors.texto}"
    rounded: "{rounded.tarjeta}"
    height: "60px"
  card:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.texto}"
    rounded: "{rounded.tarjeta}"
    padding: "14px"
  header:
    backgroundColor: "{colors.monte}"
    textColor: "{colors.blanco}"
    rounded: "{rounded.encabezado}"
  input:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.texto}"
    rounded: "10px"
    height: "52px"
    padding: "8px 12px"
  nav-active:
    backgroundColor: "{colors.verde-claro}"
    textColor: "{colors.verde}"
    rounded: "{rounded.boton}"
---

# Design System: Mi Campo

Describe el panel web tal como está construido. Los valores viven en las variables de `frontend/src/estilos.css`: si cambia uno, se cambia ahí y acá. La dirección la eligió el equipo el 24/12/2026 a partir de una maqueta propia y reemplaza a "Desde arriba" (23/12/2026). Una decisión de estilo nueva se consulta antes de aplicarla.

## Overview

**Creative North Star: "El campo en la puerta"**

Al abrir el panel se ve el campo dibujado: lomas, silos, sol y surcos detrás del nombre del establecimiento. Abajo, los datos en tarjetas blancas de borde fino sobre un fondo claro. El dibujo dice dónde se está; las tarjetas dicen qué pasa y qué falta hacer.

Todo lo demás es sobrio: números alineados, un color por cultivo y una acción por vez. Se usa al sol, con una mano y con el dedo grueso; si un recurso visual no ayuda a eso, no va.

**Key Characteristics:**

- Verde monte arriba, en una franja finita; fondo claro y tarjetas blancas. El paisaje va solo en Inicio, en la compu.
- Amarillo para "Cargar" y para la sección en la que se está en la compu. Verde para la acción de cada pantalla. Crema para lo que falta hacer o revisar.
- Cada cultivo tiene su color, siempre con el nombre al lado.
- Dos letras: Saira inclinada, la del logo, para el título de cada pantalla; Archivo para todo lo demás.
- Dibujos propios para lo que se reconoce de lejos: la silobolsa y la pulverizadora.

## Colors

### Primary

- **Verde monte** (#123c2d): franja del logo, encabezado de cada pantalla, lo elegido de un grupo y los filtros puestos.
- **Verde** (#1f6042): la acción principal, los enlaces y los importes destacados. Apretado o con el puntero encima, #174c34.
- **Verde claro** (#e3efdb): sección activa en el celular, etiquetas, notas y fondo de los íconos.

### Secondary

- **Amarillo** (#ffda59): "Cargar", la sección activa en la compu, la línea que cierra la franja y el renglón de arriba del encabezado. No se usa para otra acción.
- **Aviso** (#fff1c5, con borde #eacc70 y texto #493610): "Para revisar" y lo que hay que mirar.

### Tertiary: los cultivos

Soja #267347, maíz #e5ac33, trigo #eab888, sorgo #6f3522, algodón #aebcb0, girasol #d65a16, en preparación #a7764a. Un cultivo sin color propio usa el de la soja; un lote sin ciclo, el de preparación. La lluvia va en azul (#1f6575 en barras, #18556c en texto, #e6f2f4 de fondo).

En qué se va el gasto (29/12/2026) va en ciruela, que no es de ningún cultivo: servicios #5d3f66, insumos #a184a8 y otros #d6c8d9.

### Neutral

- **Fondo** (#f2f4eb) y **blanco**: la pantalla y las tarjetas.
- **Texto** (#163d2e) y **texto suave** (#516358): principal y secundario.
- **Borde** (#d9e1d6): tarjetas y separadores. **Borde de control** (#758b7d): campos de formulario. **Riel** (#e9ece3): lo que falta para llenar una barra.
- **Rojo** (#a3301c) sobre **rojo claro** (#fbeae4): errores y anular.

### Named Rules

**The Color No Va Solo Rule.** El color de un cultivo o de un estado va siempre acompañado del texto que dice lo mismo.

**The Amarillo Es Cargar Rule.** El amarillo lleno queda para "Cargar" y para marcar la sección en la compu. La acción de una pantalla es verde.

**The Contraste al Sol Rule.** Texto con contraste de 4,5:1 o más, bordes de control de 3:1 o más. El par de texto más justo es el texto suave sobre verde claro (5,4:1).

## Typography

**Títulos de pantalla:** Saira 800 inclinada, como el logo. **Todo lo demás:** Archivo variable. Las dos se sirven desde la app (`frontend/src/fuentes/`), con la del sistema de reserva.

### Hierarchy

- **Display** (Saira 800 inclinada, 1.45rem; 1.75rem en la compu y hasta 2.6rem en su Inicio): el título de cada pantalla, blanco sobre verde monte. En Inicio es el nombre del establecimiento.
- **Title** (Archivo 700, 1.15rem; 1.24rem en la compu): título de una tarjeta.
- **Value** (800, 1.2 a 1.5rem; 1.75rem en la compu): el número que manda en una tarjeta.
- **Body** (400, 1.0625rem = 17 px, 1.4): texto base; 700 para el dato de un renglón.
- **Secondary** (0.9375rem = 15 px): dónde, cuándo, aclaraciones.
- **Label** (600, 0.875rem = 14 px): etiquetas, unidades y la barra de abajo. Es el mínimo.

Las cifras usan ancho fijo (`tabular-nums`).

### Named Rules

**The Cuatro Pesos Rule.** Solo 400, 600, 700 y 800 (`--peso-texto`, `--peso-medio`, `--peso-fuerte`, `--peso-numero`).

**The Por Ha Rule.** Un costo por ha lleva dos decimales y dice siempre "por ha": "US$ 82,10 por ha" (`porHa`). Un total va sin centavos: "US$ 18.474" (`enTotal`). Los precios por unidad, las facturas y lo que se revisa antes de cargar van exactos.

**The Catorce Rule.** Ningún texto baja de 14 px. En el celular, el aviso de WeatherAPI va en 13 px (pedido del dueño, 30/12/2026).

**The Saira Titula Rule.** Saira va solo en el título de la pantalla: no se usa en tarjetas, botones ni números.

## Layout

Primero el celular: se prueba a 360 px de ancho. Una columna de hasta 40rem, con 14 px a los costados y entre tarjetas.

**Desde 900 px** (`src/ui/pantalla.ts`) cambia a la versión de la compu:

- Las secciones pasan arriba, en una fila, y quedan a la vista al bajar.
- El contenido llega a 72rem. Donde hay con qué llenarlas van dos columnas (`.dos-columnas`, `.tablero`, `.inicio__tablero`, `.pasos`), en el mismo orden de lectura que en el celular.
- Lo que va en una sola columna no pasa de 46rem y queda al medio.

Todo lo que se toca mide 52 px de alto o más (48 px en la barra de la compu).

## Elevation & Depth

Casi plano: la profundidad sale del blanco sobre el fondo claro y del borde fino.

- **Tarjeta** (`0 2px 3px rgb(17 50 31 / 0.03)`): apenas se nota.
- **Flota** (`0 10px 28px -8px rgb(9 46 28 / 0.4)`): solo los diálogos.

El foco es un anillo azul de 3 px (#0878db) con halo blanco, visible sobre cualquier fondo.

## Shapes

8 px para etiquetas y días del calendario, 12 px para botones y filas tocables, 16 px para tarjetas y 20 px para el encabezado. Los diálogos usan 1.4rem.

## Components

### Encabezado

Una franja verde monte finita (26/12/2026), para que los datos empiecen arriba: el título y el detalle debajo. El botón para volver, en amarillo y de 52 px (30/12/2026), va en el celular en la esquina de arriba a la izquierda, solo la flecha y a la altura de la lupa; en la compu, con borde y el nombre de la pantalla a la que vuelve, al lado del título. Si no entran en un renglón, el título baja entero. En el celular va de lado a lado, pegada a la del logo; en la compu es una tarjeta, con el detalle a la derecha. Donde no hay a dónde volver, la compu dice arriba el establecimiento; en el celular lo ve solo quien tiene más de un establecimiento, para saber en cuál está. El paisaje queda en Inicio, en la compu.

### Navigation

- **Celular:** barra de abajo con Inicio, Lotes, Cargar, Historial y Más. "Cargar" va en el medio, en amarillo; la sección activa, en verde claro.
- **Compu:** barra de arriba con Inicio, Lotes, Historial, Lluvias, Cuentas de rendimiento (solo quien ve los márgenes) y Más, y "Cargar" a la derecha. La sección activa va en amarillo. Entre 900 y 1060 px se sacan los íconos, no los nombres.

Comparar lotes y Gastos están en Más; en el celular, también Lluvias y Cuentas de rendimiento. En la compu, Más no repite lo que está en la barra. A Calcular aplicación se entra desde el lote. El logo va centrado en el celular y a la izquierda en la compu.

### Buscador

La lupa va a la derecha de la franja del logo; en la compu dice "Buscar" y también se abre con Ctrl+K. Encuentra lotes, productos, pantallas y lo que se carga, hasta cinco de cada uno, sin importar tildes ni mayúsculas. Enter abre lo primero. Quien no ve costos o márgenes no encuentra esas pantallas. Lotes tiene su propia búsqueda cuando hay más de seis.

### Plegable

Un resumen que se abre ahí mismo (`Plegable`), con la flecha hacia abajo. La cabeza dice lo importante y no se mueve: el gasto del lote, un tipo de labor con cada una de sus labores (fecha, ha, costo por ha y total) y "En preparación" en Gastos.

### Esperas y errores

La animación del chimango, en blancos y grises de chapa, sale solo al abrir el panel. Dentro de una pantalla se esperan los datos con renglones grises (`Cargando`). Lo que no se pudo traer avisa siempre igual y se reintenta ahí mismo (`AvisoReintentar`).

### Buttons

**Principal:** verde lleno, a lo ancho. **Secundario:** blanco con borde fino. **Elegido:** verde monte. **Peligro:** borde rojo; rojo lleno solo para confirmar que se anula o se borra. El texto no se parte en dos renglones, salvo `boton--texto`.

**Firme** (`.firme`, 30/12/2026): un punto medio entre recto y redondeado, con esquinas de 8 px (10 px los paneles y los pop ups) y líneas de 1 px, en la compu y en el celular. Lo pidió el dueño solo para el pronóstico de Lluvias y sus pop ups, que van en el medio de la pantalla. En el celular (menos de 900 px) los botones miden un 10 % menos.

**Pronóstico** (`.pronostico`, `.columnas`, `.dia-abierto`, `.grafico`, `.franjas`, 30/12/2026): sobre la tarjeta blanca, con los botones verdes de siempre. Una sola caja con tres columnas, una por día: franja verde monte con el día y su fecha arriba y "Hoy", "Mañana" o "Pasado" más chico, y el resto en celeste (`--caja`): muy claro en el celular; en la compu baja en degradé desde el celeste de los días hasta casi blanco al final de los gráficos. El viento es un rango con una flecha que apunta hacia dónde va; las horas de sol llevan un sol dibujado en lugar del nombre. "Ver horas" va disimulado, en un blanco apenas marcado sobre el celeste. Al tocar un día, su detalle se despliega debajo de la caja. "Mostrar gráficos" abre tres, uno arriba del otro y con las mismas horas: temperatura en línea roja, probabilidad de lluvia en barras azules y viento en línea verde; nunca dos escalas en uno, y cada escala es la misma para los tres días. Cada uno tiene su eje horizontal fino y su eje vertical con unos pocos valores de referencia. Al pasar el cursor o tocar, una burbuja junto al punto dice la hora y el valor, o "sin dato"; con las flechas salen las de los tres. En la compu van en cada columna; en el celular, en el detalle del día. Los dibujos del cielo son de línea, como los íconos del panel (`DibujoCielo.tsx`). Un dato que falta es "—", con "Sin dato" para los lectores de pantalla.

### Cards / Containers

La tarjeta (`.hoja`) es el único contenedor. Adentro se separa con espacio y líneas de 1 px, no con otra tarjeta. En una lista de datos (`.datos`) cada renglón lleva su aire y una línea fina arriba; dos que se leen juntos, como el costo por ha y el total, van sin línea entre ellos (`.datos__junto`). `.dato` es la tarjeta de un solo número, y se toca entera.

### Órdenes pendientes (Inicio)

Tarjeta blanca, arriba de todo, con "Nueva orden" al lado del título; sin pendientes queda en ese renglón. Después, un renglón por orden, con el dibujo del mosquito y el botón "Hecha" sin relleno, para que no tape al resto de Inicio. Cada orden se marca como hecha con un toque, sin preguntar. La marcada se pone verde **en el mismo lugar**, dice qué se cargó y ofrece Deshacer: si se moviera, debajo del dedo quedaría el botón de otra. Se ven tres para hacer; el resto, en Órdenes.

### Color del cultivo

Una marca fina y vertical (`.punto`) al lado del nombre, en texto oscuro y sin fondo. En la ficha de un lote el nombre del cultivo va en 13 px: es la única letra de menos de 14 px, para que "En preparación" entre en un renglón. El mismo color va en su parte de la barra (`.reparto`) en Estado productivo.

### Tres rindes

En «Cuentas de rendimiento», un renglón por rinde (bajo, normal y bueno): el casillero, lo que deja por ha en grande y con dos decimales, el % y lo que deja el lote, sin centavos. El rinde normal va sobre verde monte, con lo que deja en amarillo. La unidad va en el título de cada columna. Una pérdida lleva el signo menos y va en rojo (rosado sobre el verde). En la compu, esa tarjeta queda a la vista mientras se cambian los números.

Dos solapas: "Datos del lote", que solo se mira, y "Hecho a mano", con los casilleros. En la primera, si falta un dato no hay tabla: se dice cuál falta, con el botón para cargarlo. En Lotes sembrados, lo que falta se dice una sola vez arriba, primero lo que destraba más lotes.

### Stock de insumos

Una tarjeta por tipo, cerrada, con cuántos productos tiene y lo que valen (solo quien ve costos). Al tocarla se abren sus productos en renglones de dos líneas: a la izquierda el nombre y el precio, a la derecha cuánto queda y para cuántas ha da, con la dosis usada. Lo negativo va en rojo y dicho en palabras. Al buscar, lo encontrado aparece ya abierto.

### Calcular aplicación

Cada producto lleva la dosis a la izquierda y, a la derecha y en grande, lo que lleva. El stock va debajo, chico: informa y no frena. Si falta, en ocre y con cuánto falta.

Es también la orden para el plaguero, desde "Cargar" con ese título. Lo que ya se sabe va resumido en un renglón con un botón al lado: las ha del lote ("Hacer una parte") y el equipo con su tanque y su caldo ("Cambiar"). El casillero aparece solo si hay que cambiarlo o falta. "Crear orden" la guarda ahí mismo.

### Elegir un lote

En Calcular aplicación y en la orden, un renglón con la lista del celular (`SelectorLote`), agrupada por campo. Si se entra desde un lote, ya viene elegido.

### Barras

De lado, con el número escrito al lado (`.medidor`). Verde si es una cantidad, del color del cultivo si es un lote y azul si es lluvia. En Comparar lotes, la diferencia sale del medio hacia el lote que más gastó, con el importe escrito.

### Lluvia por zona

En Lluvias, debajo del pronóstico, tres botones ("Última lluvia", "30 días" y "90 días") y un renglón por zona, siempre en el mismo orden, con los mm en azul y sin barras: cada zona se lee sola, no contra la que más llovió. Al tocarla se abre su pantalla. Las mediciones van en una tabla, con una fila por fecha y una columna por zona; empieza con seis fechas y, si no entra de ancho, se corre de costado con la fecha fija. **0** es que se midió y no llovió; **—**, que no se midió. En Inicio, en el celular, la tarjeta va a lo ancho y debajo de Gastos. Si falta una medición, el acumulado dice "Falta 1 medición" (en Inicio, "Parcial"), en ocre.

### Stock en Inicio

Hasta tres productos en negativo, de lo que más falta a lo que menos, en rojo y con "En negativo" escrito; el resto, en Stock. Sin ninguno, dice "Nada en negativo". Los productos sin precio y las labores con costo incompleto van en "Para revisar", en un renglón.

### Tanque de gasoil

En Gasoil, una barra con forma de tanque (`TanqueGasoil`). Se llena hasta donde quedan litros a favor, comparado con lo que había en la última compra. Abajo lleva la escala en litros, de a un cuarto. Los litros van siempre escritos. Compras y Gasoil son una sola entrada en Más: dos solapas arriba (`SolapasCompras`) pasan de una a la otra, y volver no cambia.

### Propio o alquilado, y valores por cultivo

En Campos y lotes, un renglón entre el nombre del campo y sus lotes dice la campaña y cómo se trabaja ("Alquilado, 400 kg de soja por ha", o "Sin definir"), con un botón a la derecha. En Valores de referencia, dos solapas: "Por labor" y "Por cultivo". Cada cultivo muestra los tres rindes en columnas y se edita en un diálogo. Solo los ve quien ve todo.

### Dibujos

Están en `src/ui/dibujos.tsx`, como formas planas con los colores del sistema. Son decorativos: el lector de pantalla los saltea y lo que muestran está escrito al lado.

### Chips

Filtros puestos en verde monte, con una cruz para sacarlos de a uno. Las etiquetas de estado (`.chapa`) van en verde claro o en color aviso.

### Inputs / Fields

Blancos, borde de control, 52 px de alto, la etiqueta siempre arriba. La unidad va adentro, a la derecha. Con error: borde rojo y el mensaje debajo, que dice cómo seguir.

### IVA

Solo si está prendido. Una compra cierra con una lista de datos: costo, el IVA de cada alícuota y el total con IVA en grande. En el gasto de un lote va en un recuadro verde claro, con "Va aparte: no está sumado al total.". Es la única caja adentro de una tarjeta: marca que ese número es de otra cuenta.

### Interruptor

Prende o apaga algo en el momento, sin otra pantalla ni confirmación (`.interruptor`). Va a la derecha de un renglón de Más y se toca el renglón entero. Prendido, verde y a la derecha; apagado, en borde de control y a la izquierda.

### Diálogos

En el celular suben desde abajo (240 ms); en la compu van al centro, con 34rem de ancho máximo.

### Flechas

A la derecha: lleva a otra pantalla. Hacia abajo: despliega ahí mismo.

### Movimiento

Entradas cortas (240 a 260 ms) con salida suave `cubic-bezier(0.22, 1, 0.36, 1)`; las barras crecen en 600 ms. Con "reducir movimiento" todo se apaga.

## Do's and Don'ts

### Do:

- **Do** usar las variables de `estilos.css` para todo color, radio y medida.
- **Do** escribir siempre el dato que muestra un color, una barra o un dibujo.
- **Do** decir "Sin costo todavía" cuando falta el valor de referencia; **US$ 0** es solo para un cero real.
- **Do** probar cada cambio a 360 px y en la compu, con nombres largos y con siete cultivos.
- **Do** mantener 52 px de alto en todo lo que se toca.

### Don't:

- **Don't** bajar ningún texto de 14 px ni sumar otra familia tipográfica.
- **Don't** usar el amarillo lleno para una acción que no sea "Cargar".
- **Don't** poner una tarjeta adentro de otra.
- **Don't** marcar tarjetas con una franja de color al costado.
- **Don't** mover de lugar algo que se acaba de tocar.
- **Don't** usar la flecha hacia abajo en algo que cambia de pantalla.
