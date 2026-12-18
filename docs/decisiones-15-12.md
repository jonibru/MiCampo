# Decisión del 15/12/2026: sin chequeo de equipo propio en la pulverización

Para pasar al Google Doc "MiC - Documento de Diseño". Hecho en `backend/pulverizacion-y-correcciones` (18/12/2026).

## Qué cambia

Una pulverización con dron o avión se carga aunque el establecimiento no los tenga como propios, sin preguntar si fue contratada. El chequeo castigaba a quien tiene dron y no lo cargó. El servicio se costea con el precio de referencia de ese equipo. El costo real se sigue cargando solo si la labor fue contratada (RF-10 no cambia).

## Texto para pegar

### RN-11 (Labores): reemplazar la celda entera

**Nuevo:**

> El costo operativo de una labor es el precio de referencia del servicio para ese tipo de labor × ha, sea propia o contratada; el costo real se carga solo si la labor fue contratada ("contraté servicio"), por hectárea o total, en dólares o en pesos; la carpida manual y la labor "otra" siguen RN-17 (la carpida admite un costo dicho sin ser contratada). Toda pulverización tiene equipo: mosquito por defecto, o dron o avión solo si el usuario lo dice explícitamente; la confirmación siempre muestra el equipo. El equipo no tiene que ser propio ni estar cargado en el establecimiento, y no se pregunta si la pulverización fue contratada por el equipo usado. El combustible no se calcula por ahora

Incluye el cambio de RN-11 de `docs/decisiones-17-12.md` (la carpida admite un costo dicho).

**Se saca:** "Una pulverización propia solo puede usar equipos que el establecimiento tiene (por defecto, solo mosquito); si no, el bot pregunta si fue contratada."

### Registro de decisiones (fila nueva)

| Fecha | Decisión | Motivo |
|---|---|---|
| 15 Dic 2026 | Una pulverización con dron o avión se carga sin exigir que el equipo sea propio ni que esté marcada como contratada (RN-11) | El chequeo frenaba a quien tiene el equipo y no lo cargó; la confirmación ya muestra el equipo |
