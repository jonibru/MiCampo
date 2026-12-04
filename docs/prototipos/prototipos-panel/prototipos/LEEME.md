# Prototipos del panel (4/12/2026)

Son referencia de diseño, no código para copiar. Usan un formato de maqueta (`<sc-if>`, `<sc-for>`, `{{ }}`) que
no se abre solo en el navegador: se leen como código. Los datos son inventados.

| Archivo | Muestra |
|---|---|
| `inicio-historial-lote.dc.html` | Inicio, Historial, detalle de lote, barra de abajo y "Cargar datos". Tema elegido: **verde medio** (ignorar los otros) |
| `labor.dc.html` | Carga de labor en una sola pantalla, revisión y "Listo" |
| `actividad.dc.html` | Detalle de una actividad y anulación |

Si un prototipo choca con el diseño o con `docs/api-panel.md`, mandan esos dos; avisar.

## Estilo
- Fuente Archivo. Servirla desde la app (la PWA no debe depender de Google Fonts).
- Fondo verde medio `#3A7A4C`, tarjetas blancas, amarillo suave `#F0CE5A` para la acción principal.
- Texto `#10301C`; secundario `#43604C`; verdes `#1D6B35` y `#145226`; verde claro `#EEF6EA`; aviso `#FBF3D3`.
- Tarjetas con radio de 22 px; botones redondeados.
- Texturas de surcos: soja `#2F7D36`/`#4C9A45`, preparación `#7A6A3A`/`#97854F`, maíz `#C79F00`/`#E3C22A`.
- Los tamaños de la maqueta marcan jerarquía, no son literales: se mantienen base 20 px, toques de 52 px o más y
  ningún texto menor a 16 px. Contraste AA y foco visible sobre todos los fondos.

## Estructura (RF-43)
- Barra inferior: Configurar, Inicio, Historial. El activo lleva una pastilla `#FBEBB0` detrás del ícono.
- Botón flotante "Cargar datos" que se achica a "+" al bajar. Abre Labor y Lluvia (Compra cuando exista la pantalla).
- Configurar agrupa campos y lotes, valores de referencia y equipos (pantallas que ya existen, con el estilo nuevo).
- Inicio, en orden: encabezado con el establecimiento; hectáreas por cultivo en **barras verticales**; un solo aviso
  discreto ("2 cosas para revisar") que se despliega con el botón para corregir cada una; lluvia por mes; últimas
  actividades y "Ver todo el historial"; campos que al desplegarse muestran sus lotes (ha limpias grande, ha
  totales chico, cultivo o campaña, última labor).

## Historial y lote (RF-38, RF-44)
- Historial agrupado por día, con filtros Todo, Labores, Stock, Lluvias. Lo ven todos.
- El dueño además ve anulaciones y filtra por persona. No se escuchan audios.
- Lote: costo por ha del ciclo actual en grande y acumulado más chico, y sus actividades.
- El encargado sin costos habilitados no ve ningún importe (RB-18).

## Labor (RF-44)
- Una sola pantalla. Si la revisión trae avisos: "Guardar igual" o "Corregir".
- Carpida con temporales: personas, días y pago por día por persona, en pesos por defecto (RN-17).
- No se pide tipo de cambio en ninguna carga.

## No incluido
Canales, cunetas y obras generales; compras; cosecha, envíos, ventas y márgenes.
