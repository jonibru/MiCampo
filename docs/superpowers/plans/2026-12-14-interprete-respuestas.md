# Intérprete de respuestas en contexto: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que el bot interprete cada respuesta sabiendo qué preguntó, corte las vueltas sin avance y responda una ayuda fija, sin sumar llamadas al modelo.

**Architecture:** la llamada de corrección que ya existe (`modelo.extraer` con el borrador) recibe además la pregunta; su esquema suma `accion` y `opcion`. El worker guarda la pregunta y un contador de intentos en `mensaje_bot.borrador` y decide con reglas fijas qué hacer con la acción. El clasificador suma la intención `ayuda`.

**Tech Stack:** Python 3.13, psycopg 3, pytest, Anthropic structured outputs.

**Spec:** `docs/superpowers/specs/2026-12-14-interprete-respuestas-design.md`

## Global Constraints

- El modelo no escribe en la base ni redacta respuestas; el "Sí" se decide por reglas (`textos.interpretar_respuesta`), nunca por la acción del modelo (RB-05, RB-09).
- Sin llamadas nuevas al modelo: la interpretación viaja en la llamada `extraer` de la corrección.
- Esquemas dentro de los límites de la API: como mucho 16 uniones y 24 opcionales (`tests/unit/test_esquemas_modelo.py`).
- Cambiar un prompt o esquema sube `prompts.VERSION_PROMPT` a `"2026-12-14.1"`.
- Textos fijos, cortos, en español rioplatense, en `micampo/bot/textos.py`.
- Rama `backend/bot-interprete`; commits en español como jonibru, sin coautor; PR a `development`.

## Review Focus

- Respuesta con opción y otro dato a la vez ("la 1, pero a 4 dólares"): se aplican las dos cosas.
- `opcion` fuera de rango (0, 9 con 5 opciones): se ignora y cuenta como intento sin avance.
- `accion` = `responde` en estado de confirmación: nunca ejecuta; sin cambios vuelve a pedir Sí/Corregir/Cancelar.
- Un borrador viejo sin `pregunta` ni `intentos` (guardado antes del cambio): sigue funcionando.
- La salida por intentos no deja la carga colgada: sigue esperando respuesta y vence a los 30 minutos como siempre.

---

### Task 1: El modelo recibe la pregunta y devuelve acción y opción

**Files:**
- Modify: `backend/micampo/bot/modelo.py` (Protocol `extraer`; `Clasificacion.intencion` suma `"ayuda"`)
- Modify: `backend/micampo/bot/prompts.py` (`INTERPRETACION`, `con_interpretacion`, clasificador con `ayuda`, versión)
- Modify: `backend/micampo/bot/modelo_claude.py` (`extraer` con `pregunta`)
- Modify: `backend/tests/bot/conftest.py` (`ModeloFalso.extraer` con `pregunta`, campo `interpretaciones`)
- Test: `backend/tests/unit/test_esquemas_modelo.py`

**Interfaces:**
- Produces: `ModeloLenguaje.extraer(tipo: str, texto: str, actual: dict | None = None, pregunta: str | None = None) -> tuple[dict, Uso]`. Con `pregunta`, el dict trae además `accion: "responde"|"cancelar"|"ayuda"|"no_se_entiende"` y `opcion: int | None`.
- Produces: `prompts.con_interpretacion(esquema: dict) -> dict` (copia con `accion` obligatoria y `opcion` entero opcional).
- Produces: `ModeloFalso.interpretaciones: dict[str, dict]`, que se mezcla en lo que devuelve `extraer` cuando llega `pregunta` (por defecto `{"accion": "responde", "opcion": None}`).

- [ ] Tests: `test_cada_esquema_entra_en_los_limites_de_la_api` parametrizado también con `con_interpretacion(e)` de cada extractor; `test_la_interpretacion_suma_accion_y_opcion` (accion en required con enum de 4; opcion `{"type": "integer"}` fuera de required; el original no cambia).
- [ ] Implementar; `ModeloClaude.extraer` arma el contenido `"Pregunta del bot:\n{pregunta}\n\nBorrador actual:\n…\n\nRespuesta:\n{texto}"` y usa `sistema + INTERPRETACION` y `con_interpretacion(esquema)`.
- [ ] `pytest tests/unit -q` en verde. Commit.

### Task 2: El worker usa la acción, la opción y corta las vueltas

**Files:**
- Modify: `backend/micampo/bot/worker.py` (`_preguntar`, `_responder`, `_corregir`)
- Modify: `backend/micampo/bot/textos.py` (`SIN_AVANCE`, `AYUDA_PREGUNTA`)
- Test: `backend/tests/bot/test_interprete_bot.py`

**Interfaces:**
- Consumes: Task 1.
- Borrador: `b["pregunta"]` (texto de la última pregunta), `b["intentos"]` (int, 0 por defecto; vuelve a 0 cuando cambian los datos).

Reglas en `_corregir` (cuando no hubo `respuesta_directa`):
1. `extraer(..., pregunta=b.get("pregunta"))`.
2. `accion == "cancelar"` → `_cancelar`.
3. `opcion` entero y `espera == "dato"` → `respuesta_directa(datos, campo, str(opcion), referencia)`; si la toma, sobre ese resultado se aplica `tipo.corregir` con lo extraído (el producto elegido ya no se suma como otro).
4. Sin cambios o `accion in ("ayuda", "no_se_entiende")` → `intentos += 1`. Con 1: prefijo "No te entendí." (o `AYUDA_PREGUNTA` si pidió ayuda) y la misma pregunta. Con 2 o más: `SIN_AVANCE` con el resumen de la carga y la pregunta, botón Cancelar.

- [ ] Tests (modelo falso):
  - `test_elige_la_opcion_que_entendio_el_modelo`: labor con "glifo" y lista; respuesta "el de sesenta y seis, ese" con `opcion=1` → la carga sigue con Glifosato 66% sin repetir la lista.
  - `test_opcion_y_precio_en_la_misma_respuesta` (compra): `opcion=1` e items con precio 4 USD → la confirmación muestra US$ 4.
  - `test_cancelar_dicho_con_otras_palabras`: `accion="cancelar"` → "Listo, no la cargué."
  - `test_dos_respuestas_sin_avance_dan_la_salida`: dos respuestas sin cambios → la segunda trae el texto de `SIN_AVANCE` y el botón Cancelar; no repite la pregunta igual.
  - `test_la_opcion_fuera_de_rango_no_rompe`: `opcion=9` con 5 opciones → "No te entendí." y la pregunta.
  - `test_el_modelo_no_confirma`: en confirmación, `accion="responde"` sin cambios → vuelve a pedir Sí/Corregir/Cancelar y nada se carga.
  - `test_un_borrador_sin_pregunta_guardada_sigue_andando`: se borra `pregunta` e `intentos` del borrador en la base antes de responder → funciona.
- [ ] Implementar. `pytest tests/bot -q` en verde. Commit.

### Task 3: Ayuda fija para mensajes nuevos

**Files:**
- Modify: `backend/micampo/bot/worker.py` (`_mensaje_nuevo`), `backend/micampo/bot/textos.py` (`AYUDA`)
- Modify: `backend/tests/bot/conftest.py` (el clasificador falso devuelve `ayuda` para "qué puedo cargar" / "ayuda")
- Test: `backend/tests/bot/test_interprete_bot.py`

- [ ] Test `test_la_ayuda_responde_lo_que_hace_el_bot`: "¿Qué puedo cargar?" → un mensaje con `AYUDA`, estado `fuera_de_tema` no; queda `consulta_respondida` con borrador `{"ayuda": true}`; una sola llamada al modelo.
- [ ] Implementar. Suite completa `pytest -q -p no:cacheprovider` en verde. Commit.

### Task 4: Guía y PR

- [ ] `docs/guia-bot.md`: cómo responde ahora (opción con otras palabras, salida a los dos intentos, ayuda) y filas del registro en "Corregido".
- [ ] Commit, push, PR a `development`, merge.
