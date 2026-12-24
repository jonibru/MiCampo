"""Consulta de margen del bot: «¿cuánto me deja Las 80?», «¿y si rinde 2.500?», «¿con cuánto empato?» (mejoras de diciembre,
punto 2; RB-17, RB-18, HU-07).

El modelo solo elige el lote, el campo o el cultivo y, si se dice, el rinde para probar, tal como se dijeron. Los números
salen de micampo.operaciones.proyecciones, la misma operación del panel, con lo que el dueño guardó en la calculadora: el bot
no carga ni cambia nada.

- Un lote: el margen con rinde normal, malo y bueno, o con el rinde dicho, y el rinde para no perder.
- Un campo, un cultivo o ninguno: una línea por lote.
- El rinde se responde siempre en kg/ha. Un número chico sin unidad («si rinde 25») no se adivina: se pregunta.
- Solo quien ve todo (el dueño, o el encargado al que le habilitó los márgenes).
"""
from decimal import Decimal

import psycopg

from micampo.bot import consulta_gasto, consulta_lote
from micampo.bot.cargas.comun import a_decimal, fmt_numero, fmt_plata
from micampo.operaciones import proyecciones as op
from micampo.operaciones.comun import ve_todo

KG = {"kg": 1, "qq": 100, "t": 1000}             # kilos que tiene cada unidad en la que se dice un rinde
MINIMO_SIN_UNIDAD = 100                          # por debajo, no son kilos: serán quintales o toneladas
MAX_LINEAS = 10

FALTA_LOTE = ("¿De qué lote? Preguntame de nuevo con el nombre del lote, por ejemplo «¿cuánto me deja el lote 3?».")
NO_ENTENDI_RINDE = ("No entendí con qué rinde. Decímelo en kilos por ha, por ejemplo «¿cuánto me deja el lote 3 si rinde "
                    "2.500 kilos?».")
DONDE = "Se carga en el panel: Más, «¿Cuánto me deja?»."
ESTIMACION = "Es una estimación con lo que está puesto en la calculadora."


def _kg_ha(eleccion: dict) -> Decimal | None | str:
    """El rinde dicho, en kg por ha; None si no se dijo, "error" si no se entiende."""
    if eleccion.get("rinde") is None:
        return None
    dicho, unidad = a_decimal(eleccion["rinde"]), eleccion.get("rinde_unidad")
    if dicho is None or (unidad is None and dicho < MINIMO_SIN_UNIDAD):
        return "error"
    kg = dicho * KG.get(unidad, 1)
    return kg if 0 < kg <= op.RINDE_MAXIMO else "error"


def _deja(importe: Decimal) -> str:
    return f"te deja {fmt_plata(importe, 'USD')}" if importe >= 0 else f"perdés {fmt_plata(-importe, 'USD')}"


def _kg(rinde: Decimal) -> str:
    return f"{fmt_numero(rinde)} kg/ha"


def _un_lote(c: op.Calculadora, lugar: consulta_lote.Lugar, rinde: Decimal | None) -> str:
    cuenta = c.cuenta
    if cuenta is None:
        return f"Todavía no está hecha la cuenta {lugar.de} ({c.ciclo}). {DONDE}"
    elegido = rinde if rinde is not None else c.guardada.normal
    con = f"con {_kg(elegido)}" if rinde is not None else f"con rinde normal ({_kg(elegido)})"
    del_lote = fmt_plata(abs(cuenta.del_lote(elegido, c.ha)), "USD")
    lineas = [f"{lugar.en[0].upper()}{lugar.en[1:]}, {c.ciclo}: {con} {_deja(cuenta.por_ha(elegido))} por ha, {del_lote} en "
              f"las {fmt_numero(c.ha)} ha."]
    if rinde is None:
        lineas += [f"- Con rinde {e.nombre} ({_kg(e.rinde)}) {_deja(e.por_ha)} por ha"
                   for e in c.resultado.escenarios if e.nombre != "normal"]
    minimo = cuenta.para_no_perder()
    lineas.append(f"Para no perder tenés que sacar {_kg(minimo)}." if minimo is not None else
                  "Con ese precio y ese flete no hay rinde que alcance para no perder." if cuenta.precio_t <= cuenta.flete_t else
                  "Con ese alquiler no hay rinde que alcance para no perder.")
    if c.cargado_despues is not None:
        lineas.append(f"Ojo: desde que se guardó se cargaron {fmt_plata(c.cargado_despues, 'USD')} por ha; fijate si lo que "
                      "falta gastar sigue igual.")
    if c.incompletas and c.guardada.gastos_a_mano_ha is None:
        lineas.append(f"Ojo: {c.incompletas} {'labor tiene' if c.incompletas == 1 else 'labores tienen'} el costo incompleto; "
                      "puede dejar menos.")
    return "\n".join([*lineas, ESTIMACION])


def _linea(c: op.Calculadora, rinde: Decimal | None) -> str:
    cuenta = c.cuenta
    if cuenta is None:
        return f"- {c.lote}, {c.ciclo}: sin calcular"
    minimo = cuenta.para_no_perder()
    return (f"- {c.lote}, {c.ciclo}: {_deja(cuenta.por_ha(rinde if rinde is not None else c.guardada.normal))}"
            .replace("te deja ", "") + (f" (para no perder, {_kg(minimo)})" if minimo is not None else ""))


def _varios(calculadoras: list[op.Calculadora], rinde: Decimal | None) -> str:
    if not any(c.cuenta for c in calculadoras):
        return f"Todavía no está hecha la cuenta de ningún lote. {DONDE}"
    con = f"con {_kg(rinde)}" if rinde is not None else "con rinde normal"
    lineas = [f"Cuánto deja cada lote por ha, {con}:", *(_linea(c, rinde) for c in calculadoras[:MAX_LINEAS])]
    if len(calculadoras) > MAX_LINEAS:
        lineas.append(f"Y {len(calculadoras) - MAX_LINEAS} más en el panel.")
    if any(c.cuenta is None for c in calculadoras):
        lineas.append(f"Los que faltan: {DONDE[0].lower()}{DONDE[1:]}")
    return "\n".join([*lineas, ESTIMACION])


def responder(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    detalle = {"consulta": "margen", **{k: eleccion.get(k) for k in ("lote", "campo", "cultivo", "rinde", "rinde_unidad")}}
    if not ve_todo(conn):                                       # RB-18
        return op.SIN_PERMISO, {**detalle, "resultado": "sin_permiso"}
    rinde = _kg_ha(eleccion)
    if rinde == "error":
        return NO_ENTENDI_RINDE, {**detalle, "resultado": "sin_rinde"}
    cultivo = consulta_gasto._cultivo(conn, eleccion.get("cultivo"))
    if isinstance(cultivo, str):
        return cultivo, {**detalle, "resultado": "sin_cultivo"}
    lugar = None
    if eleccion.get("lote") or eleccion.get("campo"):
        lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"), falta=FALTA_LOTE,
                                             pregunta="¿cuánto me deja", todo=True)
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
    if lugar is not None and not lugar.es_campo:
        c = op.calculadora(conn, lugar.lote_ids[0])
        if c is None:
            return (f"{lugar.en[0].upper()}{lugar.en[1:]} todavía no tiene cultivo: la cuenta se puede hacer después de cargar la "
                    "siembra."), {**detalle, "resultado": "sin_ciclo"}
        por_ha = c.cuenta and str(c.cuenta.por_ha(rinde if rinde is not None else c.guardada.normal))
        return _un_lote(c, lugar, rinde), {**detalle, "resultado": "uno", "lote_id": str(c.lote_id), "por_ha": por_ha}
    lotes = [c for c in op.calculadoras(conn).lotes if (cultivo is None or c.cultivo_id == cultivo[0])
             and (lugar is None or c.lote_id in lugar.lote_ids)]
    if not lotes:
        que = f" con {cultivo[1].lower()}" if cultivo else " con un cultivo"
        return f"No hay lotes{que} en curso.", {**detalle, "resultado": "sin_lotes"}
    return _varios(lotes, rinde), {**detalle, "resultado": "varios", "lotes": [str(c.lote_id) for c in lotes]}
