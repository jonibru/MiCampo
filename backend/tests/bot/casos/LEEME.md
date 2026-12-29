# Banco de casos del bot

Cada archivo `.toml` es una conversación real (o muy parecida a una real) con lo que el bot tendría que hacer. Se corren con el bot de verdad (Claude) antes de cambiar un prompt, un esquema o una regla:

```
cd backend
MICAMPO_EVAL=1 pytest tests/bot/test_casos.py -v
```

Para probar con otro modelo y anotar, por caso, si pasó, el costo y la demora del modelo (una línea JSON por caso):

```
MICAMPO_EVAL=1 MICAMPO_EVAL_MODELO=claude-sonnet-5-5 MICAMPO_EVAL_SALIDA=sonnet.jsonl pytest tests/bot/test_casos.py
```

Sin `MICAMPO_EVAL=1` solo se revisa que los casos estén bien escritos (eso corre siempre, también en CI).

## De dónde salen

Del reporte de métricas (`python -m herramientas.metricas_bot`): cada conversación trabada, vencida o corregida después tiene su id de mensaje. Se mira su línea de tiempo (`mensaje_bot` y `evento_bot`) y se escribe el caso con lo que **tendría que haber pasado**.

## Formato

```toml
nombre = "El precio de un producto en una labor no traba la carga"
origen = "Conversación del 17/12/2026 14:09, ESTANCIA VICTORIA (mensaje 6633ff80-…)"
causa = "esquema"          # transcripcion | clasificador | extractor | esquema | regla | texto | flujo | alcance | catalogo | ninguna
estado = "falla_conocida"  # opcional: "pasa" (por defecto) o "falla_conocida"
nota = "La labor no tiene dónde guardar el precio; el modelo lo pone en kg_por_bolsa"   # opcional

# Opcional: productos que el establecimiento ya tiene (además del catálogo base, que siempre está).
[[productos]]
nombre = "Zq producto"
categoria = "herbicida"
unidad = "l"

# Opcional: lotes además de los del escenario, en uno de sus campos.
[[lotes]]
campo = "Campo Casa"
nombre = "Monte"
ha = 80

# Opcional: lotes sembrados, para poder cosecharlos.
[[siembras]]
campo = "Campo Sanchez"
lote = "Lote 3"
cultivo = "Girasol"
gasto_ha = 100          # opcional: lo ya gastado, en US$ por ha
variedad = "ACA 861"    # opcional: entonces la siembra se carga como labor, con su semilla

# Opcional: una pulverización con uno de los productos del caso, en un lote sembrado (dosis por ha).
[[aplicaciones]]
campo = "Campo Sanchez"
lote = "Lote 3"
producto = "Boro"
dosis = 1

# Opcional: los precios de un grano, en US$ (precio y flete por tonelada, cosecha por ha), y el alquiler de un campo.
[[referencias]]
cultivo = "Girasol"
precio = 350
flete = 50
cosecha = 60
gasto_total = 200       # opcional, por ha: hace falta para estimar un lote sin cosechar

[[alquileres]]
campo = "Campo Sanchez"
modo = "alquilado_pct"  # propio, alquilado_kg o alquilado_pct
alquiler = 20           # con alquilado_kg, también cultivo = "Girasol"

# Opcional: grano ya cosechado, dos días antes, en una silobolsa, en un acopio o vendido.
[[cosechas]]
campo = "Campo Sanchez"
lote = "Lote 3"
t = 100
silobolsa = "Casa-01"   # o acopio = "Unión Agrícola", o vendida = true (con precio y comprador, opcionales)
humedad = 12.5          # opcional

# Opcional: lo que salió después, el día anterior: envio (con a), venta, alquiler (con campo), ajuste (con motivo) o vaciado.
[[salidas]]
tipo = "venta"
silobolsa = "Casa-01"   # o acopio, con cultivo
t = 30
precio = 340
comprador = "Molinos"

[[turnos]]
persona = "Hoy aplicamos cipermetrina, 2,5 litros por hectárea en el lote 2 de Sánchez."
contiene = ["Cipermetrina", "2,5 l/ha"]      # todo esto tiene que aparecer en lo que responde el bot
no_contiene = ["Todavía no puedo cargar"]      # y nada de esto

[[turnos]]
persona = ["Te quedó otra pendiente", "Sí"]   # una lista: los mensajes llegan juntos, antes de que el bot conteste

[resultado]
cargadas = { labor = 1, compra = 1 }   # cargas hechas en el establecimiento al final (lluvia, labor, compra, combustible, silobolsa)
productos_creados = ["Cipermetrina"]   # productos nuevos que tuvo que crear el bot (lista vacía: ninguno)
# Cómo tiene que quedar el grano, en toneladas. De cada lote, lo que se quiera controlar; queda es el margen, en US$ enteros.
silobolsas = { "Casa-01" = 70 }
acopios = {}
sin_precio = 0
lotes = { "Campo Sanchez/Lote 3" = { t = 100, rinde = 1250, vendido = 30, queda = 9000 } }
```

- Los textos se comparan sin mayúsculas, acentos ni signos.
- El establecimiento es como el del piloto: Campo Casa (Lote molino, Lote frente), Campo Sanchez (Lote 1, 2 y 3) y Belgrano (Las 80). La fecha es el jueves 3/12/2026.
- Los audios van como su texto transcripto, tal cual lo devolvió el transcriptor (con sus errores, si el caso es de transcripción).

## Estados

- **pasa**: tiene que andar. Si se rompe, el cambio que lo rompió no entra.
- **falla_conocida**: es un problema anotado que todavía no se arregló. El test se espera rojo (xfail). Si pasa, el resumen lo muestra como **XPASS** (correr con `-rX`) sin poner la corrida en rojo, porque el modelo no responde siempre igual. Cuando un cambio lo arregla y pasa varias veces seguidas, se cambia a `pasa` en el mismo PR.

Para ver por qué falla una falla conocida (corre sin la marca xfail):

```
MICAMPO_EVAL=1 MICAMPO_EVAL_DETALLE=1 pytest tests/bot/test_casos.py -k precio -v
```

Las respuestas del modelo no son siempre iguales: un caso que falla una vez de cada tantas también es un problema. Ante la duda, correrlo dos o tres veces.
