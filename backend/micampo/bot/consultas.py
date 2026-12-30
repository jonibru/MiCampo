"""Consultas del bot: un conjunto fijo, con datos calculados por el sistema (RB-17).

El modelo solo elige la consulta y sus parámetros (por ejemplo, "lluvia" y "este_mes"). El período se convierte en
fechas acá, con reglas fijas, y el número sale de la misma operación que usa el panel: el bot responde con los
mismos números que el panel (HU-07).

Permisos por rol (RB-18): las lluvias y el stock los ven el dueño y el encargado; el stock se dice en cantidades,
nunca con importes. El gasto por lote y campaña (consulta_gasto) y lo que deja un lote según la
calculadora (consulta_margen), o según lo que se cosechó, pasan por app.visibilidad antes de responder. Las comparaciones
(consulta_comparacion), las ventas, el alquiler en grano y el resumen de la cosecha (consulta_ventas) dicen los kilos a todos y la
plata solo a quien la ve (pedido de Maxi del 29/12/2026).

Gasoil (RF-45, decisión del 23/12/2026): lo comprado y lo que trajeron, sin ser stock ni costo. «¿Cuánto me queda?» se
responde con el saldo a favor (saldo_combustible) y un período, con las mismas cargas que lista el panel
(listar_combustible): fechas y litros para los dos roles; el precio anotado, solo para quien ve costos (RB-18).

Stock (HU-12, RB-32): el producto se busca como en las cargas (nombre, marca o alias; app.buscar_productos) y el
número sale de listar_productos, la misma operación de GET /api/productos. Si hay varios parecidos se listan
numerados con su stock y la consulta queda esperando la elección («el 2», «el 66», «Glifosato 79%»), como la de los
lotes (consulta_lote.Elegir): no bloquea nada y vence a los 30 minutos. Si no hay ninguno, se dice.
"""
import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

import psycopg

from micampo.bot import (
    consulta_comparacion, consulta_compras, consulta_gasto, consulta_granos, consulta_listas, consulta_lluvia, consulta_lote,
    consulta_margen, consulta_pronostico, consulta_ventana, consulta_ventas,
)
from micampo.bot.cargas.comun import fmt_numero, fmt_plata, lineas_iva
from micampo.bot.cargas.productos import con_equivalencia, los_que_coinciden
from micampo.bot.textos import normalizar
from micampo.fechas import MESES
from micampo.operaciones.combustible import CombustibleCargado, listar_combustible, saldo_combustible
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.gastos import campana_actual, fechas_campana
from micampo.operaciones.iva import juntar
from micampo.operaciones.lluvias import por_punto, resumen_lluvia
from micampo.operaciones.puntos_lluvia import buscar_punto, es_general, listar_puntos
from micampo.operaciones.productos import RESULTADOS, buscar_productos, listar_productos, listar_repuestos

PERIODOS = ("hoy", "ayer", "esta_semana", "semana_pasada", "ultimos_dias", "este_mes", "mes_pasado", "mes",
            "este_anio", "anio")
# Las consultas que pueden quedar esperando que se elija de una lista (consulta_lote.Elegir): un lote o un producto.
CON_ELECCION = ("historial", "gasto", "margen", "rinde", "comparacion", "alquiler", "quien_cargo", "stock",
                "lluvia", "lluvia_por_zona", "ventana", *consulta_pronostico.CONSULTAS)
CONSULTAS = ("lluvia", "lluvia_por_zona", "stock", "repuestos", "gasoil", "historial", "gasto", "margen", "rinde", "lotes", "productos",
             "silobolsas", "comparacion", "ventas", "alquiler", "resumen", "precio", "quien_cargo", "compras", "ventana",
             *consulta_pronostico.CONSULTAS, "no_disponible")
MAX_CARGAS_GASOIL = 5
MAX_DIAS_DETALLE = 7
MAX_REPUESTOS = 10

NO_DISPONIBLE = ("Por ahora te puedo decir cuánto llovió, cuánto gasoil tenés a favor o se cargó, cuánto stock tenés de "
                 "un producto o de los repuestos de una máquina, la lista de tus lotes, de tus productos o de tus "
                 "silobolsas, cuánto rindió un lote y a dónde fue el grano, comparar lotes, campos, variedades o "
                 "insumos, qué vendiste, un resumen de la cosecha, qué se hizo en un lote o un campo, quién cargó algo, qué compraste y a cuánto, cuánto se lleva gastado en un "
                 "lote, una campaña o el establecimiento, cuánto te deja un lote, si va a llover y cuándo conviene pulverizar. Lo demás fijate en el panel.")
NO_ENTENDI_PERIODO = "No entendí de qué período. Probá, por ejemplo: «¿cuánto llovió este mes?»."
FALTA_LOTE = consulta_lote.FALTA_LOTE
NO_ENTENDI_LABOR = consulta_lote.NO_ENTENDI_LABOR
NO_ENTENDI_PRODUCTO = "No entendí de qué producto. Probá, por ejemplo: «¿cuánto glifosato me queda?»."
SIN_GASOIL = ("Todavía no hay gasoil cargado. Decime «compré 5000 litros de gasoil» o «trajeron 2000 litros de gasoil» "
              "y llevo la cuenta de lo que tenés a favor.")
NO_ES_EL_TANQUE = "Es lo que falta que te traigan, no lo que hay en el tanque."


@dataclass(frozen=True)
class Periodo:
    desde: date
    hasta: date
    nombre: str      # cómo se dice en la respuesta: "este mes", "en octubre de 2026"


def _fmt(d: date) -> str:
    return f"{d.day}/{d.month}"


def _mes(anio: int, mes: int, referencia: date) -> tuple[date, date]:
    return date(anio, mes, 1), min(date(anio, mes, monthrange(anio, mes)[1]), referencia)


def resolver_periodo(eleccion: dict, referencia: date) -> Periodo | None:
    """Convierte el período elegido por el modelo en fechas. Nunca pasa de la referencia (el día del mensaje)."""
    p = eleccion.get("periodo")
    mes, anio, dias = eleccion.get("mes"), eleccion.get("anio"), eleccion.get("dias")
    if p == "hoy":
        return Periodo(referencia, referencia, "hoy")
    if p == "ayer":
        ayer = referencia - timedelta(days=1)
        return Periodo(ayer, ayer, "ayer")
    if p == "esta_semana":
        return Periodo(referencia - timedelta(days=referencia.weekday()), referencia, "esta semana")
    if p == "semana_pasada":
        lunes = referencia - timedelta(days=referencia.weekday() + 7)
        return Periodo(lunes, lunes + timedelta(days=6), "la semana pasada")
    if p == "ultimos_dias":
        if not isinstance(dias, int) or not 1 <= dias <= 366:
            return None
        return Periodo(referencia - timedelta(days=dias - 1), referencia, f"los últimos {dias} días")
    if p == "este_mes":
        return Periodo(*_mes(referencia.year, referencia.month, referencia), "este mes")
    if p == "mes_pasado":
        anio_, mes_ = (referencia.year, referencia.month - 1) if referencia.month > 1 else (referencia.year - 1, 12)
        return Periodo(*_mes(anio_, mes_, referencia), f"en {MESES[mes_ - 1]}")
    if p == "mes":
        if not isinstance(mes, int) or not 1 <= mes <= 12:
            return None
        if anio is None:   # sin año: el último que ya empezó
            anio = referencia.year if mes <= referencia.month else referencia.year - 1
        if not isinstance(anio, int) or not 1 <= anio <= referencia.year or date(anio, mes, 1) > referencia:
            return None
        return Periodo(*_mes(anio, mes, referencia), f"en {MESES[mes - 1]} de {anio}")
    if p == "este_anio":
        return Periodo(date(referencia.year, 1, 1), referencia, f"en lo que va de {referencia.year}")
    if p == "anio":
        if not isinstance(anio, int) or anio > referencia.year or anio < 2000:
            return None
        return Periodo(date(anio, 1, 1), min(date(anio, 12, 31), referencia), f"en {anio}")
    return None


def _periodo_lluvia(eleccion: dict, referencia: date) -> Periodo | None:
    campana = eleccion.get("campana")
    if campana is not None:
        actual = campana_actual(referencia)
        anio = {"actual": actual, "anterior": actual - 1, "anio": eleccion.get("anio")}.get(campana)
        if type(anio) is not int or not 2000 <= anio <= actual:
            return None
        desde, hasta = fechas_campana(anio)
        return Periodo(desde, min(hasta, referencia), f"en la campaña {anio}/{(anio + 1) % 100:02d}")
    return resolver_periodo({**eleccion, "periodo": eleccion.get("periodo") or "este_mes"}, referencia)


def _mm(valor) -> str:
    return f"{valor:.1f}".removesuffix(".0").replace(".", ",")


_UNIDADES = {"l": ("l", "l"), "kg": ("kg", "kg"), "bolsa": ("bolsa", "bolsas"), "unidad": ("unidad", "unidades"), "m": ("m", "m")}


def _cantidad(stock, unidad: str) -> str:
    """«120 l», «1 bolsa», «-5 kg»."""
    uno, varias = _UNIDADES.get(unidad, (unidad, unidad))
    return f"{fmt_numero(stock, 3)} {uno if stock == 1 else varias}"


def _sufijo_negativo(stock) -> str:
    """RB-32: el stock negativo se permite, pero se avisa que hay que revisarlo."""
    return " Está en negativo: conviene revisarlo (puede faltar cargar una compra)." if stock < 0 else ""


def _es_gasoil(dicho) -> bool:
    return isinstance(dicho, str) and bool(re.search(r"\b(gasoil|gas oil|combustible|nafta)\b", normalizar(dicho)))


def _stock_elegido(conn: psycopg.Connection, producto_id: str, detalle: dict) -> tuple[str, dict]:
    """El producto elegido de la lista: su stock, con el mismo número que GET /api/productos."""
    stock = next(((e, s) for e, s in listar_productos(conn) if str(e.producto_id) == producto_id), None)
    if stock is None:                                # lo borraron, o el id no es de este establecimiento
        return "Ese producto ya no está entre tus productos.", {**detalle, "resultado": "sin_producto"}
    e, s = stock
    return (f"Stock de {e.nombre}: {_cantidad(s, e.unidad)}." + _sufijo_negativo(s),
            {**detalle, "resultado": "uno", "producto_id": str(e.producto_id), "stock": str(s)})


def _stock(conn: psycopg.Connection, dicho, referencia: date) -> tuple[str, dict]:
    texto = " ".join(dicho.split()) if isinstance(dicho, str) else ""
    detalle = {"consulta": "stock", "producto": texto or None}
    if texto.startswith(consulta_lote.POR_ID):       # elegido de una lista: lo pone el sistema, nunca el modelo
        return _stock_elegido(conn, texto[len(consulta_lote.POR_ID):], detalle)
    if len(normalizar(texto)) < 2:
        return NO_ENTENDI_PRODUCTO, detalle
    if _es_gasoil(texto):
        return _gasoil_a_favor(conn, detalle, referencia)
    propios = los_que_coinciden(conn, texto, [e for e in buscar_productos(conn, texto, para="stock")
                                              if e.producto_id is not None])
    if not propios:
        repuestos = _repuestos_que_coinciden(conn, texto)     # «cubiertas», «filtros»: también son productos
        if repuestos:
            return _lista_repuestos(repuestos, f"los repuestos que coinciden con «{texto}»", detalle)
        return f"No encontré «{texto}» entre tus productos.", {**detalle, "resultado": "sin_producto"}
    stocks = {e.producto_id: s for e, s in listar_productos(conn)}
    exactos = [e for e in propios if e.similitud >= 1]
    if len(propios) == 1 or len(exactos) == 1:
        e = exactos[0] if exactos else propios[0]
        s = stocks[e.producto_id]
        nombre = con_equivalencia({"producto_dicho": texto}, e.nombre)
        return (f"Stock de {nombre}: {_cantidad(s, e.unidad)}." + _sufijo_negativo(s),
                {**detalle, "resultado": "uno", "producto_id": str(e.producto_id), "stock": str(s)})
    varios = propios[:RESULTADOS]
    lineas = [f"{con_equivalencia({'producto_dicho': texto}, e.nombre)}: {_cantidad(stocks[e.producto_id], e.unidad)}"
              + (" (en negativo, revisalo)" if stocks[e.producto_id] < 0 else "") for e in varios]
    intro = f"Tengo varios parecidos a «{texto}»:"
    respuesta = consulta_lote.Elegir("\n".join([intro, *(f"{k}. {l}" for k, l in enumerate(lineas, 1)),
                                                 consulta_lote.CUAL]))
    respuesta.opciones = [(e.nombre, str(e.producto_id)) for e in varios]
    # Si no puede quedar esperando (hay una carga sin confirmar), la lista sin números y el nombre completo.
    respuesta.sin_elegir = (intro + "\n" + "\n".join(f"- {l}" for l in lineas)
                            + f"\nSi querés uno solo, decime el nombre completo, por ejemplo «{varios[0].nombre}».")
    return respuesta, {**detalle, "resultado": "varios", "productos": [str(e.producto_id) for e in varios]}


def _repuestos_que_coinciden(conn: psycopg.Connection, dicho) -> list:
    """Repuestos cuyo nombre, tipo, modelo o rodado nombran todas las palabras dichas («filtros del john deere»);
    sin texto, todos. Las palabras sueltas de relleno no cuentan."""
    palabras = [p for p in normalizar(dicho if isinstance(dicho, str) else "").split()
                if p not in {"de", "del", "la", "el", "los", "las", "para", "un", "una", "mi", "mis", "que", "hay"}]
    todos = listar_repuestos(conn)
    if not palabras:
        return todos
    def coincide(r) -> bool:
        pajar = normalizar(f"{r.nombre} {r.tipo_repuesto} {r.modelo} {r.rodado or ''}")
        return all(p in pajar or p.removesuffix("es") in pajar or p.removesuffix("s") in pajar for p in palabras)
    return [r for r in todos if coincide(r)]


def _lista_repuestos(repuestos: list, que: str, detalle: dict) -> tuple[str, dict]:
    lineas = [f"- {r.nombre} ({r.modelo}{', ' + r.rodado if r.rodado else ''}): {_cantidad(r.stock, 'unidad')}"
              + (" (en negativo, revisalo)" if r.stock < 0 else "") for r in repuestos[:MAX_REPUESTOS]]
    mas = len(repuestos) - MAX_REPUESTOS
    texto = f"Stock de {que}:\n" + "\n".join(lineas) + (f"\nY {mas} más en el panel." if mas > 0 else "")
    return texto, {**detalle, "resultado": "repuestos", "repuestos": [str(r.producto_id) for r in repuestos]}


def _repuestos(conn: psycopg.Connection, dicho) -> tuple[str, dict]:
    texto = " ".join(dicho.split()) if isinstance(dicho, str) else ""
    detalle = {"consulta": "repuestos", "producto": texto or None}
    encontrados = _repuestos_que_coinciden(conn, texto)
    if not encontrados:
        return (f"No tengo repuestos cargados para «{texto}»." if texto else "No tenés repuestos cargados.",
                {**detalle, "resultado": "sin_repuestos"})
    return _lista_repuestos(encontrados, f"repuestos para «{texto}»" if texto else "tus repuestos", detalle)


def _que_gasoil(c: CombustibleCargado, cuando: str = "") -> str:
    """«compra de 5.000 l el 3/12», «trajeron 2.000 l el 3/12», «compra de 1.000 l, ya traídos, el 3/12»."""
    que = f"{'trajeron' if c.tipo == 'entrega' else 'compra de'} {fmt_numero(c.litros)} l"
    if c.tipo == "compra_entregada":
        que += ", ya traídos" + ("," if cuando else "")
    return que + cuando


def _gasoil_a_favor(conn: psycopg.Connection, detalle: dict, referencia: date) -> tuple[str, dict]:
    """«¿Cuánto gasoil me queda?»: lo comprado que falta que traigan, con el mismo número que el panel."""
    s = saldo_combustible(conn)
    detalle = {**detalle, "resultado": "gasoil", "a_favor": str(s.a_favor)}
    if not s.comprado and not s.traido:
        return SIN_GASOIL, detalle
    totales = f"compraste {fmt_numero(s.comprado)} l y te trajeron {fmt_numero(s.traido)} l."
    if s.a_favor > 0:
        lineas = [f"Tenés {fmt_numero(s.a_favor)} l de gasoil a favor: {totales}"]
    elif s.a_favor == 0:
        lineas = [f"No te queda gasoil a favor: {totales}"]
    else:
        lineas = [f"Te trajeron {fmt_numero(-s.a_favor)} l de gasoil más de lo que figura comprado: {totales}",
                  "Ojo: fijate si falta cargar una compra."]
    ultima = next(iter(listar_combustible(conn, date.min, referencia)), None)
    if ultima is not None:
        anio = f"/{ultima.fecha.year}" if ultima.fecha.year != referencia.year else ""
        lineas.append(f"Lo último: {_que_gasoil(ultima, f' el {_fmt(ultima.fecha)}{anio}')}.")
    return "\n".join(lineas + ([NO_ES_EL_TANQUE] if s.a_favor > 0 else [])), detalle


def _gasoil(conn: psycopg.Connection, eleccion: dict, referencia: date) -> tuple[str, dict]:
    """Qué gasoil se compró y trajeron, y cuándo. Sin período, el último año (para «¿cuándo trajeron gasoil?»)."""
    if eleccion.get("periodo") is None:
        periodo = Periodo(referencia - timedelta(days=364), referencia, "en el último año")
    else:
        periodo = resolver_periodo(eleccion, referencia)
        if periodo is None:
            return NO_ENTENDI_PERIODO, {"consulta": "gasoil", "periodo": None}
    cargas = listar_combustible(conn, periodo.desde, periodo.hasta)
    if periodo.desde.year != periodo.hasta.year:         # «del 4/12 al 3/12» no se entiende sin el año
        rango = f"del {_fmt(periodo.desde)}/{periodo.desde.year} al {_fmt(periodo.hasta)}/{periodo.hasta.year}"
    else:
        rango = (f"del {_fmt(periodo.desde)} al {_fmt(periodo.hasta)}" if periodo.desde != periodo.hasta
                 else f"el {_fmt(periodo.desde)}")
    comprado = sum(c.litros for c in cargas if c.tipo != "entrega")
    traido = sum(c.litros for c in cargas if c.tipo != "compra")
    a_favor = saldo_combustible(conn).a_favor
    detalle = {"consulta": "gasoil", "desde": periodo.desde.isoformat(), "hasta": periodo.hasta.isoformat(),
               "comprado": str(comprado), "traido": str(traido), "a_favor": str(a_favor), "cargas": len(cargas)}
    hoy = f"Hoy tenés {fmt_numero(a_favor)} l a favor." if a_favor > 0 else None
    if not cargas:
        return f"No hay cargas de gasoil {periodo.nombre} ({rango})." + (f"\n{hoy}" if hoy else ""), detalle
    titulo = f"Gasoil {periodo.nombre} ({rango}): "
    if len(cargas) == 1:
        lineas = [f"{titulo}{_que_gasoil(cargas[0], f' el {_fmt(cargas[0].fecha)}')}."]
    else:
        total = " y ".join(([f"se compraron {fmt_numero(comprado)} l"] if comprado else [])
                           + ([f"trajeron {fmt_numero(traido)} l"] if traido else []))
        recientes = cargas[:MAX_CARGAS_GASOIL]
        lineas = [f"{titulo}{total}:", *(f"- {_fmt(c.fecha)}: {_que_gasoil(c)}" for c in recientes)]
        if len(cargas) > len(recientes):
            lineas.append(f"Y {len(cargas) - len(recientes)} más en el panel.")
    con_precio = [c.total_usd for c in cargas if c.total_usd is not None]
    if con_precio and ve_costos(conn):                    # RB-18: los importes, solo para quien ve costos
        anotado = sum(con_precio)
        compras = sum(1 for c in cargas if c.tipo != "entrega" or c.total_usd is not None)
        en = f" (en {len(con_precio)} de {compras} compras)" if len(con_precio) < compras else ""
        iva = juntar(c.iva for c in cargas)
        if iva.lineas:                                    # prendido: lo comprado, separado del IVA
            lineas += [f"Precio anotado{en}, no suma a los costos.", *lineas_iva(iva, iva.sumar("base_usd"))]
        else:
            lineas.append(f"Precio anotado: {fmt_plata(anotado, 'USD')}{en}, no suma a los costos.")
        detalle["total_usd"] = str(anotado)
    return "\n".join(lineas + ([hoy] if hoy else [])), detalle


def responder(conn: psycopg.Connection, eleccion: dict, referencia: date,
              clima: consulta_ventana.Clima | None = None) -> tuple[str, dict]:
    """Calcula y arma la respuesta. Devuelve el texto y el detalle para la traza del mensaje. `clima`: el pronóstico ya
    pedido, solo para la ventana y el pronóstico."""
    if eleccion.get("consulta") == "ventana":
        return consulta_ventana.responder(conn, eleccion, clima)
    if eleccion.get("consulta") in consulta_pronostico.CONSULTAS:
        return consulta_pronostico.responder(conn, eleccion, clima)
    if eleccion.get("consulta") == "stock":
        return _stock(conn, eleccion.get("producto"), referencia)
    if eleccion.get("consulta") == "historial":
        periodo = None
        if eleccion.get("periodo") is not None:
            periodo = resolver_periodo(eleccion, referencia)
            if periodo is None:
                return NO_ENTENDI_PERIODO, {"consulta": "historial", "periodo": None}
        return consulta_lote.responder(conn, eleccion, referencia, periodo)
    if eleccion.get("consulta") == "gasoil":
        return _gasoil(conn, eleccion, referencia)
    if eleccion.get("consulta") == "gasto":
        periodo = None
        if eleccion.get("periodo") is not None:
            periodo = resolver_periodo(eleccion, referencia)
            if periodo is None:
                return NO_ENTENDI_PERIODO, {"consulta": "gasto", "periodo": None}
        return consulta_gasto.responder(conn, eleccion, referencia, periodo)
    if eleccion.get("consulta") == "compras":
        if _es_gasoil(eleccion.get("producto")):         # el gasoil no es una compra de productos (RF-45)
            return _gasoil(conn, eleccion, referencia)
        periodo = None
        if eleccion.get("periodo") is not None:
            periodo = resolver_periodo(eleccion, referencia)
            if periodo is None:
                return NO_ENTENDI_PERIODO, {"consulta": "compras", "periodo": None}
        return consulta_compras.responder(conn, eleccion, referencia, periodo)
    if eleccion.get("consulta") == "margen":
        return consulta_margen.responder(conn, eleccion)
    if eleccion.get("consulta") == "comparacion":
        return consulta_comparacion.responder(conn, eleccion, referencia)
    if eleccion.get("consulta") == "ventas":
        periodo = None
        if eleccion.get("periodo") is not None:
            periodo = resolver_periodo(eleccion, referencia)
            if periodo is None:
                return NO_ENTENDI_PERIODO, {"consulta": "ventas", "periodo": None}
        return consulta_ventas.ventas(conn, eleccion, periodo)
    if eleccion.get("consulta") in ("alquiler", "resumen", "precio"):
        return getattr(consulta_ventas, eleccion["consulta"])(conn, eleccion)
    if eleccion.get("consulta") == "rinde":
        return consulta_granos.rinde(conn, eleccion)
    if eleccion.get("consulta") == "repuestos":
        return _repuestos(conn, eleccion.get("producto"))
    if eleccion.get("consulta") == "lotes":
        return consulta_listas.lotes(conn, eleccion)
    if eleccion.get("consulta") == "productos":
        return consulta_listas.productos(conn, eleccion)
    if eleccion.get("consulta") == "silobolsas":
        return consulta_listas.silobolsas(conn, eleccion)
    if eleccion.get("consulta") == "quien_cargo":
        periodo = None
        if eleccion.get("periodo") is not None:
            periodo = resolver_periodo(eleccion, referencia)
            if periodo is None:
                return NO_ENTENDI_PERIODO, {"consulta": "quien_cargo", "periodo": None}
        return consulta_listas.quien(conn, eleccion, referencia, periodo)
    consulta = eleccion.get("consulta")
    if consulta not in ("lluvia", "lluvia_por_zona"):
        return NO_DISPONIBLE, {"consulta": eleccion.get("consulta")}
    lugar_siembra = None
    if eleccion.get("periodo") == "desde_siembra":
        lugar_siembra = consulta_lote.resolver_lugar(
            conn, eleccion.get("lote"), eleccion.get("campo"), falta=consulta_lluvia.FALTA_SIEMBRA, pregunta="¿cuánto llovió en")
        detalle = {"consulta": consulta, "periodo": "desde_siembra"}
        if isinstance(lugar_siembra, str):
            return lugar_siembra, detalle
        if len(lugar_siembra.lote_ids) != 1:
            return consulta_lluvia.FALTA_SIEMBRA, detalle
        desde = consulta_lluvia.primera_siembra(conn, lugar_siembra, referencia)
        if desde is None:
            return f"No hay una siembra cargada para el ciclo actual {lugar_siembra.de} en el último año.", detalle
        periodo = Periodo(desde, referencia, f"desde la siembra {lugar_siembra.de}")
    else:
        periodo = _periodo_lluvia(eleccion, referencia)
    if periodo is None:
        return NO_ENTENDI_PERIODO, {"consulta": consulta, "periodo": None}
    rango = (f"del {_fmt(periodo.desde)} al {_fmt(periodo.hasta)}" if periodo.desde != periodo.hasta
             else f"el {_fmt(periodo.desde)}")
    if consulta == "lluvia_por_zona":
        return consulta_lluvia.responder_por_zona(conn, periodo, rango, eleccion.get("orden"))
    if lugar_siembra is not None:
        return consulta_lluvia.responder(conn, lugar_siembra, periodo, rango)
    lote, campo = eleccion.get("lote"), eleccion.get("campo")
    dicho = eleccion.get("punto")
    if not dicho or es_general(dicho):
        dicho = lote or campo
    # Primero como zona, salvo que se haya elegido un lote de una lista o se nombren el lote y su campo.
    exacto = (lote or "").startswith(consulta_lote.POR_ID) or lote and campo
    punto = buscar_punto(conn, dicho) if dicho and not exacto else None
    if dicho and punto is None:                  # un lote o un campo
        lugar = consulta_lluvia.lugar_dicho(conn, eleccion, dicho)
        if isinstance(lugar, str):
            return lugar, {"consulta": "lluvia", "punto": dicho, "resultado": "sin_lugar"}
        if lugar is not None and not lugar.todo:
            return consulta_lluvia.responder(conn, lugar, periodo, rango)
        if lugar is None:
            hay = ", ".join(p.nombre for p in listar_puntos(conn))
            return (f"No tengo un punto de lluvia «{dicho}». " + (f"Los que hay: {hay}." if hay else "Todavía no hay ninguno."),
                    {"consulta": "lluvia", "punto": dicho, "resultado": "sin_punto"})
    en = f" en {punto.nombre}" if punto else ""
    r = resumen_lluvia(conn, periodo.desde, periodo.hasta, punto.id if punto else None)
    detalle = {"consulta": "lluvia", "desde": periodo.desde.isoformat(), "hasta": periodo.hasta.isoformat(),
               "total_mm": str(r.total_mm), "dias": len(r.dias)}
    if not r.dias:
        return f"No hay lluvias cargadas{en} {periodo.nombre} ({rango}).", detalle
    puntos = [] if punto else por_punto(conn, periodo.desde, periodo.hasta)
    media = " de promedio" if len(puntos) > 1 else ""
    if punto:
        detalle["punto"] = str(punto.id)
    dias = "1 día" if len(r.dias) == 1 else f"{len(r.dias)} días"
    texto = f"{periodo.nombre[0].upper()}{periodo.nombre[1:]} ({rango}) llovieron {_mm(r.total_mm)} mm{en}{media} en {dias}"
    if len(r.dias) == 1 and media:
        return texto + ":" + "".join(f"\n- {nombre}: {_mm(mm)} mm" for _, nombre, mm in puntos), detalle
    if 1 < len(r.dias) <= MAX_DIAS_DETALLE:
        return texto + ":" + "".join(f"\n- {_fmt(f)}: {_mm(mm)} mm" for f, mm in r.dias), detalle
    return texto + ".", detalle
