---
name: Mi Campo
description: El campo visto desde arriba. Parcelas, surcos y caminos, para leer al sol y tocar con el pulgar.
colors:
  salvia: "#c5d2ab"
  camino: "#f6f1df"
  blanco: "#ffffff"
  tinta: "#16291a"
  tinta-suave: "#46573f"
  verde: "#1d6b35"
  verde-oscuro: "#145226"
  verde-franja: "#1f5c2d"
  verde-monte: "#16391f"
  verde-monte-claro: "#1c4526"
  verde-claro: "#eef3e2"
  verde-elegido: "#dcefd6"
  amarillo: "#ffd23a"
  amarillo-oscuro: "#efbd14"
  amarillo-claro: "#fff5d1"
  pastilla: "#ffe695"
  borde: "#cbd6b8"
  borde-control: "#75876c"
  rojo: "#b3261e"
  rojo-oscuro: "#8f1e18"
  rojo-claro: "#fdecea"
  lluvia: "#2f7487"
  lateral: "#f3f6ea"
  surco-soja: "#2f7d36"
  surco-maiz: "#c79f00"
  surco-trigo: "#f2b872"
  surco-sorgo: "#8a4b2a"
  surco-algodon: "#c9cdc9"
  surco-girasol: "#e2690f"
  surco-preparacion: "#7a6a3a"
typography:
  establecimiento:
    fontFamily: "Saira, Archivo, system-ui, sans-serif"
    fontSize: "2.1rem"
    fontWeight: 800
    lineHeight: 1.1
  display:
    fontFamily: "Montserrat, Archivo, system-ui, sans-serif"
    fontSize: "1.95rem"
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: "0.01em"
  headline:
    fontFamily: "Montserrat, Archivo, system-ui, sans-serif"
    fontSize: "1.375rem"
    fontWeight: 800
    letterSpacing: "0.01em"
  title:
    fontFamily: "Montserrat, Archivo, system-ui, sans-serif"
    fontSize: "1.2rem"
    fontWeight: 800
    lineHeight: 1.2
    letterSpacing: "0.01em"
  body:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.4
  secondary:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.4
  label:
    fontFamily: "Archivo, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 600
rounded:
  chico: "6px"
  boton: "10px"
  hoja: "12px"
spacing:
  camino: "5px"
  sm: "8px"
  md: "16px"
  columnas: "20px"
  toque: "52px"
components:
  button-primary:
    backgroundColor: "{colors.amarillo}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.boton}"
    height: "52px"
    padding: "0 20px"
  button-primary-hover:
    backgroundColor: "{colors.amarillo-oscuro}"
  button-secondary:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.verde-oscuro}"
    rounded: "{rounded.boton}"
    height: "52px"
    padding: "0 20px"
  button-secondary-hover:
    backgroundColor: "{colors.verde-claro}"
  button-selected:
    backgroundColor: "{colors.verde}"
    textColor: "{colors.blanco}"
    rounded: "{rounded.boton}"
  button-danger:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.rojo}"
    rounded: "{rounded.boton}"
  sheet:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.hoja}"
    padding: "18px 16px 16px"
  input:
    backgroundColor: "{colors.blanco}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.boton}"
    height: "52px"
    padding: "8px 12px"
  nav-active:
    backgroundColor: "{colors.pastilla}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.boton}"
---

# Design System: Mi Campo

Describe el panel web tal como está construido. Los valores viven en las variables de `frontend/src/estilos.css`: si cambia uno, se cambia ahí y acá. La dirección la eligió el equipo el 23/12/2026; una decisión de estilo nueva se consulta antes de aplicarla.

## Overview

**Creative North Star: "Desde arriba"**

El productor conoce su campo de dos maneras: parado en el lote y visto desde el aire. El panel usa la segunda. El fondo es el verde salvia del campo a la distancia, cada lote es una parcela con sus surcos en diagonal del color de lo que tiene sembrado, y entre los lotes de un campo corren caminos de tierra clara.

La imagen sirve para leer: el color y los surcos dicen qué hay en cada lote antes de leer el nombre. Todo lo demás es sobrio: una franja verde con el título claro, hojas blancas, números alineados y una sola acción amarilla. Se usa al sol, con una mano y con el dedo grueso; si un recurso visual no ayuda a eso, no va.

**Key Characteristics:**

- Franja verde arriba, fondo salvia parejo, hojas blancas opacas, sin degradados ni transparencias decorativas.
- Surcos solo donde hay un lote (y en Entrar, que es un lote entero).
- Amarillo para lo que se hace, verde para lo elegido, rojo para lo que se anula o falla.
- Una letra para leer (Archivo), una para los títulos (Montserrat) y una para el nombre del establecimiento (Saira).

## Colors

Verdes de campo y tierra clara, con un amarillo que se ve al sol.

### Primary

- **Amarillo cosecha** (#ffd23a): la acción principal y "+ Cargar", siempre con contorno y letra en tinta. Apretado o con el puntero encima, #efbd14.
- **Pastilla** (#ffe695): la sección activa de la navegación y los filtros puestos.
- **Amarillo claro** (#fff5d1): título de pantalla sobre la franja, avisos y "Para revisar".

### Secondary

- **Verde** (#1d6b35): títulos adentro de las hojas, bordes de botones y opción elegida (con letra blanca).
- **Verde oscuro** (#145226): enlaces, texto de botones secundarios y fechas del Historial.
- **Verde franja** (#1f5c2d): la franja del título de cada pantalla.
- **Verde monte** (#16391f): franja de Inicio, barra de arriba en la compu y fondo de Entrar, detrás del logo.
- **Verde claro** (#eef3e2) y **verde elegido** (#dcefd6): fondo de íconos y opciones; fila elegida o apretada.

### Tertiary: los surcos

Cada cultivo tiene su par de tonos (el segundo es el claro del surco): soja #2f7d36 / #4c9a45, maíz #c79f00 / #e3c22a, trigo #f2b872 / #f8d3a3, sorgo #8a4b2a / #a8653f, algodón #c9cdc9 / #e2e5e2, girasol #e2690f / #f28a35, preparación o sin ciclo #7a6a3a / #97854f. Un cultivo sin color propio usa el de la soja. La lluvia va en azul (#2f7487).

### Neutral

- **Salvia** (#c5d2ab): fondo de todas las pantallas.
- **Camino** (#f6f1df): lo que separa los lotes de un campo en Lotes.
- **Tinta** (#16291a) y **tinta suave** (#46573f): texto principal y secundario.
- **Borde** (#cbd6b8): separadores. **Borde de control** (#75876c): campos de formulario.
- **Rojo** (#b3261e) sobre **rojo claro** (#fdecea): errores y anular.

### Named Rules

**The Color No Va Solo Rule.** El color del cultivo o del estado siempre va acompañado del texto que dice lo mismo.

**The Un Solo Amarillo Rule.** En cada hoja o diálogo hay una sola acción amarilla: la que sigue.

**The Contraste al Sol Rule.** Texto con contraste de 4,5:1 o más; títulos grandes y bordes de control, de 3:1 o más. Sobre salvia, el texto chico más justo es la tinta suave (4,9:1); el verde (4,1:1) va ahí solo en títulos grandes.

**The Título con Color Rule.** Ningún título va en tinta: claro sobre la franja, verde sobre lo blanco o lo salvia.

## Typography

**Texto:** Archivo variable, firme y sin adornos. **Títulos:** Montserrat 800, de letras anchas que no se confunden. **Nombre del establecimiento:** Saira 800 inclinada, como el logo; no se usa en otro lado. Las tres se sirven desde la app (`frontend/src/fuentes/`), con la del sistema de reserva.

### Hierarchy

- **Establecimiento** (Saira 800 inclinada, 2.1rem, 1.1): solo en Inicio, blanco, con HOY en amarillo.
- **Display** (Montserrat 800, 1.95rem, 1.15, 0.01em): el título de cada pantalla, amarillo claro sobre la franja.
- **Headline** (Montserrat 800, 1.375rem): título de una sección sobre el fondo, en verde.
- **Title** (Montserrat 800, 1.2rem, 1.2): título de una hoja, de un diálogo (1.3rem) y nombre de un campo, en verde.
- **Body** (400, 1.0625rem = 17 px, 1.4): texto base; 700 para el dato que manda en un renglón.
- **Secondary** (400, 0.9375rem = 15 px): dónde, cuándo, ayudas. También los botones, en 800.
- **Label** (600, 0.875rem = 14 px): etiquetas, navegación de abajo, unidades. Es el mínimo.

El gasto por hectárea va en 2rem (800): es el número más importante de su pantalla. Las cifras usan ancho fijo (`tabular-nums`).

### Named Rules

**The Catorce Rule.** Ningún texto baja de 14 px.

## Layout

Primero el celular: se prueba a 360 px de ancho y también entra en 320. Una columna de hasta 40rem, con 16 px a los costados y entre hojas.

- **Desde 48rem** aparece la barra de arriba con el logo.
- **Desde 900px** la navegación pasa a la izquierda (13rem), el contenido se alinea a la izquierda y lo que va en una columna no pasa de 44rem.
- **Desde 1100px** hay dos columnas donde hay con qué llenarlas (Inicio, Lotes, Campos, Productos, el lote, Historial, Lluvias, Cargar labor, ¿Cuánto me deja?) y tres en Valores de referencia. El orden de lectura no cambia. El contenido no pasa de 72rem.

Todo lo que se toca mide 52 px de alto o más. En el celular la navegación y "+ Cargar" quedan abajo, al alcance del pulgar. "+ Cargar" se achica a un "+" al bajar, y siempre en Historial y Lluvias, donde hay botones contra el borde derecho.

## Elevation & Depth

Casi plano: la profundidad sale del blanco sobre salvia. No hay fondos borrosos.

**Shadow Vocabulary**

- **Hoja** (`0 1px 0 rgb(40 60 20 / 0.14)`): el canto de cada hoja y de las opciones de menú.
- **Flota** (`0 6px 16px -4px rgb(22 41 26 / 0.45)`): solo "+ Cargar" y los diálogos.

El foco es un anillo de tinta de 3 px con halo amarillo de 6 px, visible sobre cualquier fondo.

## Shapes

Tres radios y ninguno más para lo de todos los días: 6 px (parcelas, etiquetas, días del calendario), 10 px (botones, campos y filas tocables) y 12 px (hojas, avisos y "+ Cargar"). Los diálogos usan 16 px.

**La parcela** (`.surco`) es la forma propia del sistema: un rectángulo con surcos a 112 grados (`repeating-linear-gradient`, 9 px del tono fuerte y 5 px del claro). Va a sangre, pegada al borde izquierdo de la fila. Los caminos entre parcelas miden 5 px.

## Components

### Franja del título

De lado a lado, pegada arriba (en la compu, debajo de la barra del logo). Lleva el enlace para volver, el título y el detalle, todo claro. En Inicio es verde monte y termina en una línea amarilla de 5 px, como el logo; en las demás es verde franja, sin línea.

### Buttons

Firmes y con contorno de 2 px. **Principal:** amarillo con contorno en tinta, a lo ancho. **Secundario:** blanco con contorno verde. **Elegido:** verde lleno. **Peligro:** contorno rojo; rojo lleno solo para confirmar que se anula o se borra. Al apretar bajan 1 px y cambian de tono; deshabilitados van al 55 % de opacidad. El texto no se parte en dos renglones, salvo `boton--texto`.

### Parcelas (componente propio)

La fila de un lote en Lotes, en Cargar labor, en Campos y en el resumen del lote. Al elegir un lote en Cargar labor, los surcos se siembran de abajo hacia arriba (420 ms).

### Cards / Containers

La **hoja** (`.hoja`) es el único contenedor: blanca, 12 px de radio, sin borde. Adentro se separa con espacio y líneas de 1 px, no con otra tarjeta.

### Barras de Inicio

Lisas, del color del cultivo, con las hectáreas, el dibujo, el nombre y el porcentaje escritos. Con cinco cultivos o más se acuestan, para que los nombres no se pisen.

### Camión de gasoil (componente propio)

Un camión cisterna de perfil, largo y casi todo tanque, solo en Gasoil. El tanque va amarillo hasta donde quedan litros a favor, comparado con lo que había en la última compra, y se vacía de derecha a izquierda; sin nada a favor queda blanco. Los litros van siempre escritos en grande, al lado o arriba. Debajo, cada carga lleva a la derecha lo que sumó o restó y lo que quedaba.

### Tres rindes

En «¿Cuánto me deja?», una columna por rinde (malo, normal y bueno): arriba el casillero, abajo lo que deja por ha en grande y lo que deja el lote. Cada renglón lleva su título centrado con la unidad, y los separa una línea de 1 px. Una pérdida lleva el signo menos y va en rojo.

### Chips

Filtros puestos en pastilla amarilla suave, con una cruz para sacarlos de a uno. Las etiquetas de estado son chicas, con contorno.

### Inputs / Fields

Blancos, contorno de 2 px en borde de control, 52 px de alto, la etiqueta siempre arriba. La unidad va adentro, a la derecha. Con error: contorno rojo y el mensaje debajo, que dice cómo seguir.

### Navigation

Inicio, Lotes, Historial y Más: abajo en el celular, a la izquierda en la compu. La sección activa lleva pastilla amarilla suave y letra más pesada.

### Diálogos

En el celular suben desde abajo (240 ms); en la compu van al centro, con 34rem de ancho máximo.

### Flechas

A la derecha: lleva a otra pantalla. Hacia abajo: despliega ahí mismo.

### Movimiento

Entradas cortas (240 a 260 ms) con salida suave `cubic-bezier(0.22, 1, 0.36, 1)`; las barras crecen en 600 ms. Con "reducir movimiento" todo se apaga.

## Do's and Don'ts

### Do:

- **Do** usar las variables de `estilos.css` para todo color, radio y medida.
- **Do** reservar los surcos para los lotes; las barras de Inicio son lisas.
- **Do** escribir siempre el dato que muestra un color o una barra.
- **Do** decir "Sin costo todavía" cuando falta el valor de referencia; **US$ 0** es solo para un cero real.
- **Do** probar cada cambio a 360 px y en la compu, con nombres largos y con siete cultivos.
- **Do** mantener 52 px de alto en todo lo que se toca.

### Don't:

- **Don't** bajar ningún texto de 14 px ni sumar otra familia tipográfica.
- **Don't** usar Saira ni la línea amarilla fuera del nombre del establecimiento.
- **Don't** poner una tarjeta adentro de una hoja.
- **Don't** marcar tarjetas con una franja de color al costado: la parcela con surcos es de los lotes, no un adorno.
- **Don't** usar degradados suaves, fondos borrosos ni sombras en lo que no flota.
- **Don't** poner dos acciones amarillas en la misma hoja.
- **Don't** usar la flecha hacia abajo en algo que cambia de pantalla.
