"""Cosecha y granos por el bot (RF-14, RF-16, RF-30, RF-41, RN-20, RN-32, RN-33; RB-05, RB-07, RB-08, RB-18, RB-25; pedido
de Maxi del 28/12/2026).

"Hoy cosechamos 100 toneladas en el lote 3." El bot pregunta lo que falta: a dónde fueron (silobolsa, acopio o ya vendidas), a
qué silobolsa o a qué acopio y, de lo vendido, el precio. Las reglas son las del panel (operaciones/granos.py).

- Una cosecha a varios lugares («180 al silobolsa, 36 a la Unión Agrícola y 30 al puerto») se separa en una carga por lugar, y
  se confirman juntas. Si las partes no suman lo cosechado, se pregunta.
- La silobolsa nueva lleva el nombre del campo donde queda y el número que sigue («Isleta-01», «Casa-02»). Si ese nombre se
  ocupa antes del "Sí", se muestra de nuevo: nunca se guarda con un nombre distinto del que se confirmó (RB-07).
- Los kilos se dicen en toneladas, kilos o quintales. Si dan un rinde imposible, se pregunta si eran kilos.
- El precio va por tonelada, en dólares o en pesos (con el dólar que se diga o el del día), y puede quedar para después. A quien
  no ve los precios no se le pregunta (RB-18). Al corregir otra cosa de una venta, queda el precio que tenga en ese momento,
  también si lo puso otra persona en el panel.
- Un acopio que no está pero se parece a uno que sí («unidad agrícola», mal transcripto) se pregunta antes de crear otro. «No»,
  «otro» o «un acopio nuevo» contestan que es uno nuevo: nunca son el nombre.
- Si esos kilos parecen ya cargados (una silobolsa que se armó antes o la misma cosecha dos veces), se pregunta.
- «La mitad a una bolsa y la mitad a otra» se pasa a kilos con el total de la cosecha, y «vendí la mitad de la Casa-01», con lo que
  había en la bolsa al empezar el mensaje. Una vez cargadas, las toneladas quedan fijas.
- Corregir una cosecha cuando de esa silobolsa ya salió grano se puede, si lo corregido alcanza para lo que salió. Si se corrige
  repartiéndola, cuentan todas las partes juntas. De un acopio se avisa y queda para revisar (RN-32).
- Condición 1, salvo que se diga 2.
- La confirmación dice cuánto queda en la silobolsa y cuánto lleva el lote: ahí se nota una carga repetida.
- Lo que sale del grano guardado son cinco cargas con los mismos datos: envío, venta, alquiler pagado con grano, consumo o
  pérdida y silobolsa que quedó vacía.

Datos del borrador de una cosecha (números e ids como texto):
    {"fecha", "fecha_dicha", "lote_dicho", "campo_dicho", "lote_id", "lote_nombre", "opciones_lote": [{"id", "nombre"}] | None,
     "cultivo_dicho", "ciclo_id", "cultivo_id", "cultivo_nombre", "humedad", "toneladas", "ha",
     "partes": [{"destino", "toneladas", ...}] | None (hasta que se separan), "destino": "silobolsa" | "acopio" | "vendido" | None,
     "silobolsa_dicha", "silobolsa_nueva": bool, "silobolsa_id", "nombre", "nombre_propuesto": bool, "en_la_casa": bool,
     "opciones_silobolsa": [{"id": str | None (una nueva), "nombre"}] | None, "armada": bool (la nueva ya se cargó: es una
     corrección), "acopio_dicho", "acopio_id", "acopio_nombre", "opciones_acopio" (la nueva, sin id), "acopio_nuevo": str | None (el nombre
     que se contestó que es uno nuevo, aunque se parezca a otro), "precio", "precio_despues": bool,
     "en_pesos": bool, "tipo_cambio", "precio_de": id del movimiento del que se conserva el precio, "condicion": 1 | 2, "comprador", "vacia", "sin_vacia", "opciones_vacia", "vacia_mostrada" (como en
     cargas/silobolsa.py), "otros_nombres": [str], "nombres_antes": [str], "kg_antes": str y "kg_en_bolsa": str (de las otras cosechas del mismo
     mensaje; los pone el worker), "comparte": bool (la nueva la arma otra cosecha del mismo mensaje),
     "fraccion": str | None ("0.5"; las toneladas de esa parte salen siempre del total), "resto": True si es lo que falta para el total,
     "lugar_corregido": {"id", "nombre", "faltaba", "cultivo_id", "silobolsa": bool} | None (al corregir, a dónde habían ido los
     kilos), "en_partes": bool (es una parte de una corrección: si alcanza se mira con todas juntas, en el worker),
     "bolsa_antes": {"silobolsa_id", "nombre", "cultivo_id"} | None (la última silobolsa nombrada antes en el mismo mensaje),
     "parecida": {"armada", "silobolsa_id", "que", "kg"} | None, "repetida": "otra" | "misma" | None (lo que se contestó),
     "unir": bool (son los kilos que la silobolsa ya tenía)}
De una salida:
    {"fecha", "fecha_dicha", "silobolsa_dicha", "acopio_dicho", "origen": {"silobolsa_id", "acopio_id", "cultivo_id", "nombre",
     "cultivo"} | None, "opciones_origen", "cultivo_dicho", "toneladas", "todo": bool, "fraccion", "destino_dicho", "acopio_id",
     "acopio_nombre", "opciones_acopio", "precio", "precio_despues", "en_pesos", "tipo_cambio", "precio_de", "condicion",
     "comprador", "camiones", "humedad", "carta_porte", "patente", "motivo", "precio_no_va": bool (dijeron un precio y no es una
     venta), "salidas_antes": [{"origen", "toneladas", "fraccion"}] (las anteriores del mismo mensaje; las pone el worker),
     "campo_dicho", "campo_id", "campo_nombre", "opciones_campo"}
"""
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas.comun import (a_decimal, a_texto, del_borrador, elegido, elegido_por_nombre, fmt_numero, fmt_plata,
                                      numero_suelto, si_o_no)
from micampo.bot.cargas.labor import Labor
from micampo.bot.cargas.lluvia import _y
from micampo.bot.cargas.silobolsa import (_CANTIDAD, _KILOS, _QUINTALES, _SON_KILOS, Silobolsa, _fecha, _limpio, _uuid,
                                          a_toneladas, aviso_sin_vacias, buscar_grano, es_la_casa)
from micampo.bot.textos import LA_CARGO, normalizar
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import granos as op
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import ve_todo
from micampo.operaciones.productos import los_mismos
from micampo.operaciones.silobolsas import con_rotulo, hay_silobolsa

UNA_NUEVA = "Una nueva"
_COMO_SALIO = {"venta": "venta", "envio": "envío", "alquiler": "alquiler", "ajuste": "consumo o pérdida"}
_LA_MISMA = re.compile(r"(?:(?:a|en) )?(?:la |esa )?(?:misma(?: (?:silo ?)?bolsa)?|(?:silo ?)?bolsa de (?:ayer|recien|siempre))")
MAX_OPCIONES = 10
PESOS_DESDE = 5000                               # una tonelada nunca vale tanto en dólares: son pesos
PARECIDO_ACOPIO = 0.75                           # de 0 a 1: desde acá se pregunta si es el que ya está
RINDE_IMPOSIBLE = Decimal(20000)                 # kg por ha: con más, seguro que dijeron kilos
MOTIVOS = {"consumo": "Consumo", "perdida": "Pérdida", "merma": "Merma"}
DESTINOS = [("silobolsa", "En silobolsa"), ("acopio", "En un acopio"), ("vendido", "Ya vendido")]
_DESTINO_OP = {"silobolsa": "bolson", "acopio": "acopio", "vendido": "directa"}
_DICHO_SILOBOLSA = re.compile(r"\b(?:silo ?bolsas?|bolsas?|bolson(?:es)?|embols\w*|silo)\b")
_DICHO_ACOPIO = re.compile(r"\b(?:acopio|acopiador|cooperativa)\b")
_DICHO_VENDIDO = re.compile(r"\b(?:vend\w*|puerto|camion(?:es)?)\b")
_DESPUES = re.compile(r"(?:(?:te|lo|la|el|precio|aviso|digo|paso|mas) )*(?:despues|mas tarde|luego)(?: (?:te|lo|aviso|digo|paso))*|"
                      r"(?:todavia |aun )?no (?:(?:lo|la|me|se|hay|tengo|tiene|esta) )*(?:se|precio|definido|cerrado|sabe|sabemos)"
                      r"(?: todavia| aun)?|ni idea|sin precio|pendiente")
_PRECIO = r"\b(?:a|son|fue|fueron|us|usd|u|s|d|dolares?|dolar|verdes?|pesos?|la|por|el|tonelada|t|tn|de|precio)\b"
_TODO = re.compile(r"(?:(?:saco|sacamos|fue|se fue|era|vendi|vendimos|mande|mandamos) )?(?:tod[oa]s?|todo lo que (?:habia|quedaba)|"
                   r"la bolsa entera|entera|lo que quedaba)(?: el grano| la bolsa)?")
_TERCIOS = (Decimal("0.333333333"), Decimal("0.666666667"))
_LA_MITAD = re.compile(r"(?:(?:fue|era|vendi|vendimos|mande|mandamos) )?(?:la )?mitad(?: de la bolsa)?")
_NOMBRE_NUMERADO = re.compile(r"(.*?\D)[\s\-]*(\d{1,4})")
_ROTULO_BOLSA = re.compile(r"\b(?:silo ?bolsas?|bolsas?|bolson|numero|nro|la|el|n|de|del|en|a|es)\b")
_ES_OTRA = re.compile(r"(?:no,? )?(?:es |son |fue )?otr[ao]s?(?: (?:cosecha|carga|distint[ao]))?|no(?: es la misma)?|distint[ao]s?")
_ES_LA_MISMA = re.compile(r"(?:si,? )?(?:es |son |fue )?(?:la|el|los|las) mism[ao]s?(?: (?:cosecha|carga|kilos))?|si|mism[ao]s?")
_NUEVA = re.compile(r"(?:en |a |es )?(?:una |otra |bolsa |silobolsa )*nueva|otra")
_NO_ES_VENTA = {"envio": "un envío", "alquiler_grano": "un alquiler pagado con grano", "ajuste_grano": "un consumo o una pérdida",
                "silobolsa_vacia": "una silobolsa vacía"}
# «No, es otro» dice que es uno nuevo; «no es nuevo» puede ser lo contrario, y lo lee el modelo.
_ACOPIO_NUEVO = re.compile(r"(?:no )?ese no|no(?: es ese)?|ningun[oa]|(?:no )?(?:(?:es|a|en) )?(?:el |la )?otr[oa](?: acopio)?(?: nuev[oa])?|"
                           r"(?:no |(?:es|a|en) )?(?:(?:un|uno|una|el|acopio) )*nuev[oa](?: acopio)?")


def _clave(nombre: str) -> str:
    """Para comparar nombres de silobolsas: «la silobolsa Casa 1», «casa-01» y «Casa 01» son la misma."""
    t = re.sub(r"[\s\-_.°º]+", " ", _ROTULO_BOLSA.sub(" ", normalizar(nombre).replace("-", " ")))
    return " ".join(p.lstrip("0") or "0" if p.isdigit() else p for p in t.split())


def _buscar_bolsa(dicho: str, nombres: list[str]) -> list[int]:
    """Las silobolsas que pueden ser la que se nombra: «la Casa 2», «la 2», «la de Isleta». Base 0."""
    clave = _clave(dicho)
    if not clave:
        return []
    claves = [_clave(n) for n in nombres]
    return ([k for k, c in enumerate(claves) if c == clave]
            or [k for k, c in enumerate(claves) if set(clave.split()) <= set(c.split())])


def _nombre_nuevo(dicho: str) -> str | None:
    """El nombre para una silobolsa que se nombra y no está: «isleta 3» es «Isleta-03». None si solo se dijo un número."""
    limpio = " ".join(re.sub(r"(?i)\b(?:silo ?bolsas?|bolsas?|bols[oó]n|n[uú]mero|nro)\b|^\s*(?:la|el)\b", " ", dicho).split())
    if not re.search(r"[^\W\d_]", limpio):
        return None
    m = _NOMBRE_NUMERADO.fullmatch(limpio)
    nombre = f"{m.group(1).strip(' -')}-{int(m.group(2)):02d}" if m else limpio
    return nombre[0].upper() + nombre[1:]


def _t(valor) -> str:
    return f"{fmt_numero(valor, 3)} t"


def _kg_t(kg: Decimal) -> str:
    return _t(kg / 1000)


def _precio_t(extraido: dict) -> str | None:
    """El precio dicho, en US$ por tonelada."""
    n = a_decimal(extraido.get("precio"))
    if n is None:
        return None
    por = {"qq": 10, "kg": 1000}.get(extraido.get("precio_por"), 1)
    return format((n * por).normalize(), "f")


def _fecha_dicha(dicha: str | None, referencia: date) -> dict:
    fecha = resolver_fecha(dicha, referencia)
    return {"fecha": fecha.isoformat() if fecha else None, "fecha_dicha": dicha}


def _venta(extraido: dict) -> dict:
    return {"precio": _precio_t(extraido), "precio_despues": False, "en_pesos": extraido.get("en_pesos") is True,
            "tipo_cambio": a_texto(extraido.get("tipo_cambio")), "precio_de": None,
            "condicion": 2 if extraido.get("condicion_2") is True else 1, "comprador": _limpio(extraido.get("comprador"))}


def _corregir_venta(datos: dict, extraido: dict, dicho: str) -> dict:
    n = {}
    if _precio_t(extraido) is not None:
        n.update(precio=_precio_t(extraido), en_pesos=extraido.get("en_pesos") is True, precio_despues=False, precio_de=None,
                 tipo_cambio=a_texto(extraido.get("tipo_cambio")))
    elif extraido.get("tipo_cambio") is not None and datos.get("en_pesos"):
        n.update(tipo_cambio=a_texto(extraido["tipo_cambio"]), precio_de=None)
    if extraido.get("condicion_2") is True:
        n["condicion"] = 2
    elif re.search(r"\bcondicion (?:1|uno)\b|\ben blanco\b", dicho):
        n["condicion"] = 1
    if _limpio(extraido.get("comprador")):
        n["comprador"] = _limpio(extraido["comprador"])
    return n


def _respuesta_precio(texto: str) -> dict | None:
    dicho = normalizar(texto)
    if _DESPUES.fullmatch(dicho) or si_o_no(texto) is False:
        return {"precio": None, "precio_despues": True, "en_pesos": False, "tipo_cambio": None, "precio_de": None}
    n = numero_suelto(texto.replace("$", " ").replace("/", " "), _PRECIO)
    if n is None:
        return None
    en_pesos = "peso" in dicho or n >= PESOS_DESDE       # la confirmación muestra en qué moneda quedó
    return {"precio": a_texto(n), "precio_despues": False, "en_pesos": en_pesos, "tipo_cambio": None, "precio_de": None}


def _falta_precio(conn, datos: dict) -> Revision | None:
    if datos.get("precio") is not None or datos.get("precio_despues"):
        return None
    if not ve_todo(conn):
        datos["precio_despues"] = True           # quien no ve los precios no tiene por qué saberlo (RB-18)
        return None
    return Revision(falta="precio")


PREGUNTA_PRECIO = "¿A cuántos dólares la tonelada? Si todavía no lo sabés, decime «después»."


def _detalle_venta(datos: dict, cargado: op.MovimientoCargado) -> list[str]:
    """`cargado`: la venta como quedaría en la base, que es la que pasa los pesos a dólares."""
    if datos.get("precio") is None:
        precio = "queda el que ya está puesto." if datos.get("precio_de") else "queda pendiente."
    elif datos.get("en_pesos"):
        precio = f"{fmt_plata(datos['precio'], 'ARS')} la tonelada"
        if cargado.precio_t is not None:
            precio += f" ({fmt_plata(cargado.precio_t, 'USD')}, con el dólar a {fmt_plata(cargado.precio_tipo_cambio, 'ARS')})"
        precio += "."
    else:
        precio = f"{fmt_plata(datos['precio'], 'USD')} la tonelada."
    return [f"Precio: {precio}"] + (["Condición 2."] if datos["condicion"] == 2 else [])


def _precio_para_cargar(conn, datos: dict) -> dict:
    if datos.get("precio_de"):
        v = op.precio_actual(conn, UUID(datos["precio_de"]))
        return {"precio": v.precio_t, "moneda": v.moneda, "tipo_cambio": v.tipo_cambio}
    return {"precio": datos.get("precio"), "moneda": "ARS" if datos.get("en_pesos") else "USD",
            "tipo_cambio": datos.get("tipo_cambio")}


def _conservar_precio(conn, movimiento_id: UUID, datos: dict, anterior: dict) -> None:
    """Al corregir otra cosa de una venta ya cargada, queda el precio que tiene ahora, que pudo haberse puesto después en el
    panel. Quien no ve los precios tampoco puede cambiar el que puso otro (RB-18): no se le muestra."""
    actual = op.precio_actual(conn, movimiento_id)
    if actual.precio_t is None:
        return
    claves = ("precio", "en_pesos", "tipo_cambio")
    lo_puso = del_borrador(anterior.get("precio")) == actual.precio_t and bool(anterior.get("en_pesos")) == (actual.moneda == "ARS")
    visible = ve_todo(conn) or lo_puso
    lo_cambia = datos.get("precio") is not None and any(datos.get(c) != anterior.get(c) for c in claves)
    if lo_cambia and visible:
        return
    precio = {"precio": format(actual.precio_t.normalize(), "f"), "en_pesos": actual.moneda == "ARS",
              "tipo_cambio": a_texto(actual.tipo_cambio)} if visible else {"precio": None, "en_pesos": False, "tipo_cambio": None}
    precio |= {"precio_despues": not visible, "precio_de": str(movimiento_id)}
    datos.update(precio)
    anterior.update(precio)


def _lista(que: str, opciones: list[dict] | None, sin_lista: str = "") -> str:
    if not opciones:
        return que + sin_lista
    return que + "\n" + "\n".join(f"{k}. {o['nombre']}" for k, o in enumerate(opciones, 1))


def _elegir(texto: str, opciones: list[dict] | None) -> dict | None:
    """La opción que se contesta: por el número o por el nombre («la Casa 1» es Casa-01)."""
    opciones = opciones or []
    k = elegido(texto, len(opciones))
    if k is None and any(o.get("lugar") for o in opciones):
        dichas = _buscar_bolsa(texto, [o.get("lugar") or "" for o in opciones])
        k = dichas[0] if len(dichas) == 1 else None
    if k is None:
        k = elegido_por_nombre(texto, [o["nombre"] for o in opciones])
    return None if k is None else opciones[k]


def _toneladas_dichas(texto: str) -> str | None:
    dicho = normalizar(texto)
    n = numero_suelto(texto, _CANTIDAD)
    return None if n is None else a_toneladas(n, "kg" if _KILOS.search(dicho) else "qq" if _QUINTALES.search(dicho) else "t")


def _fraccion(p: dict) -> str | None:
    """«La mitad» llega como 0,5 con la unidad parte. Los kilos los saca el sistema (RB-05)."""
    n = a_decimal(p.get("cantidad")) if p.get("unidad") == "parte" else None
    if n is None or not 0 < n <= 1:
        return None
    tercio = next((t for t in _TERCIOS if abs(n - t) < Decimal("0.004")), None)          # «un tercio» viene como 0,33 o 0,333
    return a_texto(tercio or n)


def _se_parecen(a: str, b: str) -> bool:
    """«Unidad Agrícola» y «Unión Agrícola». Es para preguntar, nunca para elegir solo."""
    return SequenceMatcher(None, normalizar(a), normalizar(b)).ratio() >= PARECIDO_ACOPIO


def _resolver_acopio(conn, datos: dict, dicho_en: str, falta: str) -> Revision | None:
    """El acopio que se nombró; si no está, uno nuevo con ese nombre, que la confirmación muestra como nuevo."""
    acopios = op.listar_acopios(conn)
    if datos.get("acopio_id"):
        actual = next((a for a in acopios if str(a.id) == datos["acopio_id"]), None)
        if actual:
            datos["acopio_nombre"] = actual.nombre
            return None
        datos.update(acopio_id=None, acopio_nombre=None)
    dicho = datos.get(dicho_en)
    if not dicho:
        datos["opciones_acopio"] = [{"id": str(a.id), "nombre": a.nombre} for a in acopios[:MAX_OPCIONES]] or None
        return Revision(falta=falta)
    igual = next((a for a in acopios if normalizar(a.nombre) == normalizar(dicho)), None)
    if igual is None:
        k = elegido_por_nombre(dicho, [a.nombre for a in acopios])
        igual = acopios[k] if k is not None else None
    if igual is None and datos.get("acopio_nuevo") != dicho:     # mal transcripto, quedaría el grano repartido en dos acopios
        parecidos = [a for a in acopios if _se_parecen(a.nombre, dicho)][:MAX_OPCIONES - 1]
        if parecidos:
            datos.update(acopio_nombre=None, opciones_acopio=[*({"id": str(a.id), "nombre": a.nombre} for a in parecidos),
                                                              {"id": None, "nombre": f"{dicho[0].upper()}{dicho[1:]} (uno nuevo)"}])
            return Revision(falta=falta)
    nombre = igual.nombre if igual else dicho[0].upper() + dicho[1:]
    datos.update(acopio_id=str(igual.id) if igual else None, acopio_nombre=nombre, opciones_acopio=None)
    return None


def _error(e: ErrorValidacion, campos: dict[str, str]) -> Revision:
    return Revision(falta=campos.get(e.campo, "bloqueo"), error=str(e))


class Cosecha:
    tipo = "cosecha"
    tabla = "cosecha"
    nombre = "la cosecha"
    titulo = "cosecha"
    ejemplo_correccion = "«fueron 95 toneladas», «fue a la Casa-02» o «es del lote 4»"
    campos_si_no = frozenset({"kilos"})

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        partes = [self._parte(p) for p in extraido.get("partes") or []]
        datos = {**_fecha_dicha(extraido.get("fecha_dicha"), referencia),
                 "lote_dicho": _limpio(extraido.get("lote")), "campo_dicho": _limpio(extraido.get("campo")), "lote_id": None,
                 "lote_nombre": None, "opciones_lote": None, "cultivo_dicho": _limpio(extraido.get("grano")), "ciclo_id": None,
                 "cultivo_id": None, "cultivo_nombre": None, "humedad": a_texto(extraido.get("humedad")),
                 "partes": None}
        if len(partes) == 1 and self._es_un_pedazo(partes[0]):                 # «la mitad a una bolsa»: falta la otra mitad
            partes.append(self._parte({}))
        parte = partes[0] if len(partes) == 1 else self._parte({})
        datos["partes"] = partes if len(partes) > 1 else None
        return {**datos, **parte,
                "toneladas": parte["toneladas"] or a_toneladas(extraido.get("cantidad"), extraido.get("unidad"))}

    @staticmethod
    def _es_un_pedazo(parte: dict) -> bool:
        return parte["fraccion"] is not None and Decimal(parte["fraccion"]) < 1

    @staticmethod
    def _parte(p: dict) -> dict:
        """A dónde fue una parte de lo cosechado."""
        destino = p.get("destino")
        return {"destino": destino if destino in _DESTINO_OP else None,
                "toneladas": a_toneladas(p.get("cantidad"), p.get("unidad")), "fraccion": _fraccion(p),
                "silobolsa_dicha": _limpio(p.get("silobolsa")), "silobolsa_nueva": p.get("silobolsa_nueva") is True,
                "silobolsa_id": None, "nombre": None, "nombre_propuesto": False, "en_la_casa": p.get("en_la_casa") is True,
                "opciones_silobolsa": None, "armada": False, "acopio_dicho": _limpio(p.get("acopio")), "acopio_id": None,
                "acopio_nombre": None, "opciones_acopio": None, "vacia": None, "opciones_vacia": None,
                "sin_vacia": p.get("no_descontar_vacia") is True, "parecida": None, "repetida": None, "unir": False,
                **_venta(p)}

    def de_una_labor(self, labor: dict) -> dict:
        """«Fue cosecha de girasol», contestado a una labor sin terminar: se sigue como una cosecha, con lo que ya se sabía."""
        datos = self.desde_extraccion({}, date.min)
        datos.update({k: labor.get(k) for k in ("fecha", "fecha_dicha", "lote_dicho", "campo_dicho", "lote_id", "lote_nombre")},
                     cultivo_dicho=self._grano_nombrado(labor.get("descripcion")))
        return datos

    @staticmethod
    def _grano_nombrado(texto: str | None) -> str | None:
        m = re.search(r"\b(?:de|del)\s+(\w+)", texto or "")
        return m.group(1) if m else None

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        n, dicho = dict(datos), normalizar(texto)
        if extraido.get("fecha_dicha"):
            n.update(_fecha_dicha(extraido["fecha_dicha"], referencia))
        lote, del_campo = _limpio(extraido.get("lote")), _limpio(extraido.get("campo"))
        if (lote or del_campo) and (lote, del_campo) != (datos.get("lote_dicho"), datos.get("campo_dicho")):
            lote = lote or (datos.get("lote_dicho") if campo == "lote" else None)
            n.update(lote_dicho=lote, campo_dicho=del_campo, lote_id=None, lote_nombre=None, opciones_lote=None, ciclo_id=None)
            if datos.get("nombre_propuesto") and not datos.get("armada"):       # el nombre salía del campo del lote
                n.update(nombre=None, nombre_propuesto=False)
        if _limpio(extraido.get("grano")):
            n.update(cultivo_dicho=_limpio(extraido["grano"]), ciclo_id=None)
        if extraido.get("humedad") is not None:
            n["humedad"] = a_texto(extraido["humedad"])
        total = a_toneladas(extraido.get("cantidad"), extraido.get("unidad"))
        partes = [self._parte(p) for p in extraido.get("partes") or []]
        if len(partes) == 1 and self._es_un_pedazo(partes[0]):
            partes.append(self._parte({}))
        if len(partes) > 1:
            sin_decir = campo is not None or any(p["toneladas"] is None for p in partes)      # «60 a la bolsa y el resto…»
            n.update(partes=partes, toneladas=total or (datos.get("toneladas") if sin_decir else None))
        elif partes:
            n.update(self._otro_lugar(datos, partes[0], extraido["partes"][0], dicho))
            total = partes[0]["toneladas"] or total
        if total is not None and len(partes) <= 1:
            n["toneladas"] = total
            if not extraido.get("del_total"):    # «la 1 fueron 40»: ya no es la mitad
                n.update(fraccion=None, resto=False)
        if any(n.get(c) != datos.get(c) for c in ("fecha", "lote_dicho", "campo_dicho", "toneladas", "destino", "silobolsa_dicha",
                                                  "acopio_dicho")):
            n["repetida"] = "misma" if n.get("unir") else None                 # con otros datos, se vuelve a mirar
        claves = ("fecha", "lote_dicho", "campo_dicho", "cultivo_dicho", "toneladas", "humedad", "partes", "destino",
                  "silobolsa_dicha", "silobolsa_nueva", "en_la_casa", "sin_vacia", "acopio_dicho", "precio", "condicion",
                  "comprador")
        return n, [{"campo": c, "antes": datos.get(c), "despues": n.get(c)} for c in claves if n.get(c) != datos.get(c)]

    def _otro_lugar(self, datos: dict, parte: dict, extraida: dict, dicho: str) -> dict:
        """Lo que cambia del destino. «A la Casa-02» o «a la Unión Agrícola» también dicen qué destino es."""
        destino = parte["destino"] or ("silobolsa" if parte["silobolsa_dicha"] or parte["silobolsa_nueva"] else
                                       "acopio" if parte["acopio_dicho"] else datos.get("destino"))
        otro = destino != datos.get("destino")
        n = {k: v for k, v in parte.items() if k != "toneladas"} if otro else {}
        n["destino"] = destino
        if destino == "silobolsa" and (otro or parte["silobolsa_dicha"] or parte["silobolsa_nueva"] or parte["en_la_casa"]):
            n.update(silobolsa_dicha=parte["silobolsa_dicha"], silobolsa_nueva=parte["silobolsa_nueva"] or (
                         parte["en_la_casa"] and not parte["silobolsa_dicha"]),
                     en_la_casa=parte["en_la_casa"], silobolsa_id=None, nombre=None, nombre_propuesto=False,
                     opciones_silobolsa=None, armada=False, unir=False)
        if parte["sin_vacia"]:
            n.update(vacia=None, sin_vacia=True, opciones_vacia=None)
        if destino == "acopio" and parte["acopio_dicho"]:
            n.update(acopio_dicho=parte["acopio_dicho"], acopio_id=None, acopio_nombre=None, opciones_acopio=None)
        if destino == "vendido":
            n.update(_corregir_venta(datos, extraida, dicho))
        return n

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        dicho = normalizar(texto)
        if campo == "fecha":
            fecha = _fecha_dicha(texto.strip(), referencia) if texto.strip() else {}
            return {**datos, **fecha} if fecha.get("fecha") else None
        if campo == "lote":
            o = _elegir(texto, datos.get("opciones_lote"))
            return {**datos, "lote_id": o["id"], "lote_nombre": None, "opciones_lote": None, "ciclo_id": None} if o else None
        if campo == "toneladas":
            t = _toneladas_dichas(texto)
            return {**datos, "toneladas": t} if t is not None else None
        if campo == "kilos":
            son_kilos = True if _SON_KILOS.fullmatch(dicho) else si_o_no(texto)
            if son_kilos is None:
                return self.respuesta_directa(datos, "toneladas", texto, referencia)
            return {**datos, "toneladas": a_toneladas(del_borrador(datos["toneladas"]), "kg") if son_kilos else None}
        if campo == "destino" and len(dicho.split()) <= 4 and not re.search(r"\d", dicho):
            dichos = [d for d, patron in (("silobolsa", _DICHO_SILOBOLSA), ("acopio", _DICHO_ACOPIO), ("vendido", _DICHO_VENDIDO))
                      if patron.search(dicho)]
            return {**datos, "destino": dichos[0]} if len(dichos) == 1 else None
        if campo == "silobolsa":
            if _NUEVA.fullmatch(dicho) or es_la_casa(texto):
                return {**datos, "silobolsa_nueva": True, "en_la_casa": es_la_casa(texto), "opciones_silobolsa": None}
            o = _elegir(texto, datos.get("opciones_silobolsa"))
            if o is None:
                return None
            return {**datos, "silobolsa_id": o["id"], "silobolsa_nueva": o["id"] is None, "opciones_silobolsa": None}
        if campo == "acopio":
            opciones = datos.get("opciones_acopio")
            es_nuevo = _ACOPIO_NUEVO.fullmatch(dicho) is not None
            o = next((x for x in opciones or [] if x["id"] is None), None) if es_nuevo else _elegir(texto, opciones)
            if o:
                nuevo = datos.get("acopio_dicho") if o["id"] is None else None
                return {**datos, "acopio_id": o["id"], "acopio_nuevo": nuevo, "opciones_acopio": None}
            if es_nuevo or dicho.startswith("no "):  # sin un nombre dicho no hay cómo llamarlo: se pregunta de nuevo
                return None
            nombre = re.sub(r"(?i)^\s*(?:(?:a|en|al)\s+)?(?:(?:la|el|lo)\s+)?", "", texto).strip(" .")
            if 0 < len(nombre.split()) <= 5 and "?" not in texto and not re.fullmatch(r"[\d\s]*", nombre):
                return {**datos, "acopio_dicho": nombre, "acopio_id": None, "opciones_acopio": None}
            return None
        if campo == "precio":
            n = _respuesta_precio(texto)
            return {**datos, **n} if n else None
        if campo == "vacia":
            return Silobolsa().respuesta_directa(datos, "vacia", texto, referencia)
        if campo == "repetida":
            es = [r for r, patron in (("otra", _ES_OTRA), ("misma", _ES_LA_MISMA)) if patron.fullmatch(dicho)]
            if not es:
                return None
            n, parecida = {**datos, "repetida": es[0]}, datos.get("parecida") or {}
            if es[0] == "misma" and parecida.get("armada"):
                n.update(unir=True, silobolsa_id=parecida["silobolsa_id"], silobolsa_nueva=False)
            return n
        return None

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        falta = (self._falta_fecha(datos) or self._resolver_lote(conn, datos) or self._resolver_ciclo(conn, datos)
                 or self._resolver_cantidad(conn, datos))
        if falta:
            return falta
        if datos.get("partes"):                  # se separan y se revisa cada una
            return Revision()
        if datos.get("destino") is None:
            return Revision(falta="destino", opciones=DESTINOS)
        cambio, avisos = None, []
        if datos["destino"] == "silobolsa":
            resuelta = self._resolver_silobolsa(conn, datos)
            if isinstance(resuelta, Revision):
                return resuelta
            cambio, avisos = resuelta
        else:
            falta = (_resolver_acopio(conn, datos, "acopio_dicho", "acopio") if datos["destino"] == "acopio"
                     else _falta_precio(conn, datos))
            if falta:
                return falta
        try:
            # Lo que pasaría al guardar, sin guardar: se carga en un punto de guardado y se deshace.
            with conn.transaction(force_rollback=True):
                cosecha = self._preparar(conn, datos, hoy)
                repetida = self._mirar_si_ya_esta(conn, datos, cosecha)
                if repetida:
                    return repetida
                id_ = op.cargar_cosecha(conn, cosecha)
                avisos += [] if datos.get("en_partes") else self.alcanza(conn, datos)
                detalle = self._como_queda(conn, datos)
                if datos["destino"] == "vendido":
                    detalle = _detalle_venta(datos, op.obtener_movimiento(conn, op.movimiento_de_cosecha(conn, id_))) + detalle
        except ErrorValidacion as e:
            if e.codigo in ("silobolsa_llena", "silobolsa_otra_campana"):
                return self._llena(conn, datos, str(e))
            if e.codigo == "sin_que_unir":
                datos.update(unir=False, repetida=None, silobolsa_id=None)
                return self._llena(conn, datos, "Esa silobolsa ya cambió.")
            return _error(e, {"fecha": "fecha", "toneladas": "toneladas", "precio": "precio", "tipo_cambio": "precio",
                              "silobolsa": "silobolsa", "lote_id": "lote", "lugar_corregido": "imposible"})
        return Revision(avisos=avisos, detalle=detalle, cambio=cambio)

    @staticmethod
    def _mirar_si_ya_esta(conn, datos: dict, cosecha: op.DatosCosecha) -> Revision | None:
        """Los mismos kilos ya cargados, en una silobolsa de antes o en otra cosecha: se pregunta para no contarlos dos veces."""
        if datos.get("unir") or datos.get("repetida") == "otra":
            return None
        p = op.cosecha_parecida(conn, cosecha)
        if p is None:
            datos.update(parecida=None, repetida=None)
            return None
        if datos.get("repetida") == "misma":
            return Revision(falta="bloqueo", error="Entonces ya está cargada: no hace falta cargarla de nuevo. Cancelá esta.")
        donde = f"en la {con_rotulo(p.silobolsa)}" if p.silobolsa else f"en {p.acopio}" if p.acopio else "vendidas"
        datos["parecida"] = {"armada": p.armada, "silobolsa_id": str(p.silobolsa_id) if p.silobolsa_id else None,
                             "kg": a_texto(p.kg)}
        return Revision(falta="repetida", opciones=[("otra", "Es otra"), ("misma", "Es la misma")],
                        error=f"Ya hay {_kg_t(p.kg)} de {datos['cultivo_nombre'].lower()} {donde}, del {formatear_fecha(p.fecha)}.")

    @staticmethod
    def _abiertas(conn, datos: dict) -> tuple[list, list]:
        """Las silobolsas con ese grano a las que puede ir la cosecha, y las que no, porque son de otra campaña."""
        anio = conn.execute("select campana_anio from ciclo where id = %s", (datos["ciclo_id"],)).fetchone()[0]
        todas = op.listar_granos(conn, UUID(datos["cultivo_id"])).silobolsas
        return [b for b in todas if not b.es_de_otra(anio)], [(b, op.de_otra_campana(b, anio)) for b in todas if b.es_de_otra(anio)]

    def _llena(self, conn, datos: dict, error: str) -> Revision:
        datos.update(silobolsa_id=None, silobolsa_dicha=None, silobolsa_nueva=False, nombre=None, nombre_propuesto=False)
        return self._cual(datos, self._abiertas(conn, datos)[0], error)

    @staticmethod
    def _falta_fecha(datos: dict) -> Revision | None:
        if datos.get("fecha") is not None:
            return None
        return Revision(falta="fecha", error=f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None)

    @staticmethod
    def _resolver_lote(conn, datos: dict) -> Revision | None:
        campos = listar_campos(conn)                                            # sin campos archivados (RF-01)
        lotes = [(l, c.nombre) for c in campos for l in c.lotes]
        todos = [{"id": str(l.id), "nombre": Labor._nombre_lote(l.nombre, c, lotes)} for l, c in lotes]

        def preguntar(opciones: list[dict], error: str | None = None) -> Revision:
            datos["opciones_lote"] = opciones if len(opciones) <= MAX_OPCIONES else None
            return Revision(falta="lote", error=error)

        if datos.get("lote_id"):
            lote = next((o for o in todos if o["id"] == datos["lote_id"]), None)
            if lote:
                datos.update(lote_nombre=lote["nombre"], lote_campo=next(c for l, c in lotes if str(l.id) == lote["id"]))
                return None
            datos.update(lote_id=None, lote_nombre=None, lote_dicho=None, campo_dicho=None)
            return preguntar(todos, "Ese lote ya no está disponible.")
        if datos.get("opciones_lote"):
            return Revision(falta="lote")
        lote, campo = datos.get("lote_dicho"), datos.get("campo_dicho")
        if not lote and not campo:
            return preguntar(todos)
        if lote:
            encontrados = Labor._buscar_lote(lotes, lote, campo) or Labor._lotes_del_campo(lotes, lote, campo)
        else:
            encontrados = (Labor._lote_dicho_como_campo(lotes, [c.nombre for c in campos], campo)
                           or Labor._lotes_del_campo(lotes, campo, None))
        if len(encontrados) == 1:
            datos["lote_id"] = str(encontrados[0].id)
            return Cosecha._resolver_lote(conn, datos)
        ids = {str(l.id) for l in encontrados}
        if ids:
            return preguntar([o for o in todos if o["id"] in ids][:MAX_OPCIONES])
        dicho = f"el lote «{lote}»" + (f" de {campo}" if campo else "") if lote else f"el campo «{campo}»"
        return preguntar(todos, f"No encontré {dicho}.")

    @staticmethod
    def _resolver_ciclo(conn, datos: dict) -> Revision | None:
        """La cosecha va al ciclo sembrado del lote. Sin la siembra cargada no hay a qué sumarle los kilos."""
        grano = None
        if datos.get("cultivo_dicho"):
            grano = buscar_grano(conn, datos["cultivo_dicho"])
            if grano is None:
                return Revision(falta="cultivo", error=f"No conozco el grano «{datos['cultivo_dicho']}».")
        try:
            ciclo = op.ciclo_para_cosechar(conn, UUID(datos["lote_id"]), _fecha(datos), grano.id if grano else None)
        except ErrorValidacion as e:
            nombre = datos["lote_nombre"]
            if e.codigo == "cultivo_distinto":
                return Revision(falta="cultivo", error=f"{nombre} no tiene {grano.nombre.lower()}. {e}")
            return Revision(falta="bloqueo", error=f"{nombre} no tiene la siembra cargada, y sin eso no puedo sacar el rinde. "
                                                   "Cancelá esta, cargá la siembra y mandame la cosecha de nuevo.")
        datos.update(ciclo_id=str(ciclo.id), cultivo_id=str(ciclo.cultivo_id), cultivo_nombre=ciclo.cultivo, ha=a_texto(ciclo.ha))
        return None

    @staticmethod
    def _resolver_cantidad(conn, datos: dict) -> Revision | None:
        partes = datos.get("partes")
        total = del_borrador(datos.get("toneladas"))
        if partes:
            faltan, suma = Cosecha._repartir(partes, total)
            if faltan:
                return Revision(falta="reparto")
            if total is not None and total != suma:
                return Revision(falta="reparto", error=f"Las partes suman {_t(suma)} y dijiste {_t(total)}.")
            total = suma
        if total is None:
            return Revision(falta="toneladas")
        ha = Decimal(datos["ha"] or 0)
        if ha and total * 1000 / ha > RINDE_IMPOSIBLE:
            error = f"{_t(total)} en {fmt_numero(ha)} ha es demasiado."
            if partes and not all(p.get("fraccion") is not None or p.get("resto") for p in partes):
                return Revision(falta="reparto", error=error)
            return Revision(falta="kilos" if total >= 1000 else "toneladas", error=error)     # con otro total, se reparte de nuevo
        return None

    @staticmethod
    def _repartir(partes: list[dict], total: Decimal | None) -> tuple[list[dict], Decimal]:
        """Los kilos de cada parte. Los de «la mitad» y «el resto» salen cada vez del total, que se puede corregir. Devuelve las
        que quedan sin saber y lo que suman las otras."""
        if total is not None:
            for p in partes:
                if p.get("fraccion") is not None or p.pop("resto", False):
                    p["toneladas"] = None
        Cosecha._pasar_fracciones(partes, total)
        faltan = [p for p in partes if p["toneladas"] is None]
        suma = sum((Decimal(p["toneladas"]) for p in partes if p["toneladas"] is not None), Decimal(0))
        if len(faltan) == 1 and total is not None and total > suma:             # «100 toneladas: 60 a la bolsa y el resto…»
            faltan[0].update(toneladas=a_texto(total - suma), resto=True)
            return [], total
        return faltan, suma

    @staticmethod
    def repartir_total(cargas: list[dict], extraido: dict) -> list[dict] | None:
        """«Eran 200 en total», cuando la cosecha ya se separó en una carga por lugar: lo que le toca a cada una. None si no se
        puede saber, porque se habían dicho los kilos de todas."""
        total = del_borrador(a_toneladas(extraido.get("cantidad"), extraido.get("unidad")))
        partes = [{k: d[k] for k in ("toneladas", "fraccion", "resto") if k in d} for d in cargas]
        faltan, suma = Cosecha._repartir(partes, total)
        if total is None or faltan or suma != total:
            return None
        return [{**extraido, "cantidad": Decimal(p["toneladas"]), "unidad": "t", "del_total": True} for p in partes]

    @staticmethod
    def _pasar_fracciones(partes: list[dict], total: Decimal | None) -> None:
        """«La mitad a una bolsa y la mitad a otra»: los kilos de cada una salen del total. La última se lleva lo que falta para
        que la suma dé justo."""
        con = [p for p in partes if p.get("fraccion") is not None and p["toneladas"] is None]
        if total is None or not con:
            return
        for p in con:
            p["toneladas"] = a_texto((total * Decimal(p["fraccion"])).quantize(Decimal("0.001")).normalize())
        suma = sum((Decimal(p["fraccion"]) for p in partes if p.get("fraccion") is not None), Decimal(0))
        if len(con) == len(partes) and abs(suma - 1) < Decimal("0.02"):        # tres tercios dichos como 0,33
            con[-1]["toneladas"] = a_texto((total - sum((Decimal(p["toneladas"]) for p in con[:-1]), Decimal(0))).normalize())

    def _resolver_silobolsa(self, conn, datos: dict) -> Revision | tuple[str | None, list[str]]:
        """A qué silobolsa va: una que ya está o una nueva. Devuelve el aviso de lo que cambió, si ya se había mostrado, y los
        que no frenan la carga."""
        abiertas, de_otra = self._abiertas(conn, datos)
        if datos.get("armada") and not datos.get("silobolsa_id"):               # se corrige una que se armó con esta cosecha
            sigue = next((b for b in abiertas if normalizar(b.nombre) == normalizar(datos["nombre"])), None)
            if sigue:
                datos.update(silobolsa_id=str(sigue.id), silobolsa_nueva=False)
        if datos.get("silobolsa_id"):
            bolsa = next((b for b in abiertas if str(b.id) == datos["silobolsa_id"]), None)
            if bolsa:
                datos.update(nombre=bolsa.nombre, nombre_propuesto=False, comparte=False, vacia=None)
                datos.pop("vacia_mostrada", None)
                return None, []
            error = next((por_que for b, por_que in de_otra if str(b.id) == datos["silobolsa_id"]), "Esa silobolsa ya no está.")
            datos.update(silobolsa_id=None, silobolsa_dicha=None)
            return self._cual(datos, abiertas, error)
        if datos.get("silobolsa_dicha") and _LA_MISMA.fullmatch(normalizar(datos["silobolsa_dicha"])):
            if antes := datos.get("bolsa_antes"):                               # «60 a la Casa-02 y 30 a la misma»
                datos["silobolsa_dicha"] = None
                if antes["cultivo_id"] != datos["cultivo_id"]:
                    return self._cual(datos, abiertas, f"La {con_rotulo(antes['nombre'])} es para otro grano.")
                if antes["silobolsa_id"]:
                    datos["silobolsa_id"] = antes["silobolsa_id"]
                    return self._resolver_silobolsa(conn, datos)
                datos.update(nombre=antes["nombre"], nombre_propuesto=False, silobolsa_nueva=True)
                return self._resolver_nueva(conn, datos, abiertas)
            ultima = op.ultima_silobolsa(conn, UUID(datos["ciclo_id"]))
            suya = [b for b in abiertas if b.id == ultima] or (abiertas if len(abiertas) == 1 else [])
            datos["silobolsa_dicha"] = None
            if suya:
                datos["silobolsa_id"] = str(suya[0].id)
                return self._resolver_silobolsa(conn, datos)
        if datos.get("silobolsa_dicha") and not datos.get("silobolsa_nueva"):
            dichas = [abiertas[k] for k in _buscar_bolsa(datos["silobolsa_dicha"], [b.nombre for b in abiertas])]
            if len(dichas) == 1:
                datos["silobolsa_id"] = str(dichas[0].id)
                return self._resolver_silobolsa(conn, datos)
            otras = [de_otra[k][1] for k in _buscar_bolsa(datos["silobolsa_dicha"], [b.nombre for b, _ in de_otra])]
            if not dichas and otras:
                datos["silobolsa_dicha"] = None
                return self._cual(datos, abiertas, otras[0])
            if dichas or not _nombre_nuevo(datos["silobolsa_dicha"]):
                error = None if dichas else f"No encontré la silobolsa «{datos['silobolsa_dicha']}» con {datos['cultivo_nombre'].lower()}."
                datos["silobolsa_dicha"] = None
                return self._cual(datos, dichas or abiertas, error)
            datos["silobolsa_nueva"] = True
        if not datos.get("silobolsa_nueva"):
            if abiertas:
                return self._cual(datos, abiertas)
            datos["silobolsa_nueva"] = True
        return self._resolver_nueva(conn, datos, abiertas)

    def _resolver_nueva(self, conn, datos: dict, abiertas: list) -> Revision | tuple[str | None, list[str]]:
        cambio, nombre = None, datos.get("nombre")
        otros = {normalizar(o) for o in datos.get("otros_nombres") or []}
        if nombre is None and datos.get("silobolsa_dicha"):
            nombre = _nombre_nuevo(datos["silobolsa_dicha"])
            datos.update(nombre=nombre, nombre_propuesto=False)
        propuesto = nombre is None or datos.get("nombre_propuesto")
        ocupado = nombre is not None and (hay_silobolsa(conn, nombre) or propuesto and normalizar(nombre) in otros)
        if ocupado and not propuesto:
            datos.update(nombre=None, silobolsa_dicha=None, silobolsa_nueva=False)
            return self._cual(datos, abiertas, f"Ya hay una silobolsa que se llama «{nombre}».")
        if nombre is None or ocupado:
            campo = None if datos.get("en_la_casa") else datos.get("lote_campo")
            nuevo = op.nombre_para_cosecha(conn, campo, tuple(datos.get("otros_nombres") or ()))
            cambio = f"Mientras tanto se cargó otra {nombre}: esta pasa a ser {nuevo}." if ocupado else None
            datos.update(nombre=nuevo, nombre_propuesto=True)
        if normalizar(datos["nombre"]) in {normalizar(o) for o in datos.get("nombres_antes") or []}:
            datos.update(vacia=None, comparte=True)                             # la arma otra carga del mismo mensaje
            return cambio, []
        datos["comparte"] = False
        vacia = Silobolsa._resolver_vacia(conn, datos)
        if isinstance(vacia, Revision):
            return vacia
        stock, cambio_vacia = vacia
        avisos = []
        if stock is not None and stock < 0:
            avisos.append(f"Ojo: el stock de {datos['vacia']['nombre']} queda en {fmt_numero(stock)}. Revisalo.")
        elif stock is None and not datos.get("sin_vacia"):
            avisos += aviso_sin_vacias(conn, datos)
        return " ".join(c for c in (cambio, cambio_vacia) if c) or None, avisos

    @staticmethod
    def _cual(datos: dict, bolsas: list, error: str | None = None) -> Revision:
        datos["opciones_silobolsa"] = [{"id": None, "nombre": UNA_NUEVA}] + [
            {"id": str(b.id), "nombre": f"{b.nombre} ({_kg_t(b.kg)})", "lugar": b.nombre} for b in reversed(bolsas[-(MAX_OPCIONES - 1):])]
        return Revision(falta="silobolsa", error=error)

    def _como_queda(self, conn, datos: dict) -> list[str]:
        """Con la carga ya hecha en el punto de guardado: cuánto queda en la bolsa y cuánto lleva el lote."""
        antes = del_borrador(datos.get("kg_antes")) or Decimal(0)
        en_el_mensaje = del_borrador(datos.get("kg_en_bolsa")) or Decimal(0)
        kg, _ = op.rindes(conn, [UUID(datos["ciclo_id"])])[UUID(datos["ciclo_id"])]
        kg, ha = kg + antes, Decimal(datos["ha"] or 0)
        lineas = []
        if datos["destino"] == "silobolsa" and datos.get("silobolsa_id"):
            en_bolsa = op.existencias(conn).en(silobolsa_id=UUID(datos["silobolsa_id"]))
            if en_el_mensaje > 0 and en_bolsa + en_el_mensaje > op.SILOBOLSA_MAXIMO_KG:
                raise ErrorValidacion(f"Con todo esto, a la {con_rotulo(datos['nombre'])} le entrarían "
                                      f"{_kg_t(en_bolsa + en_el_mensaje)}. ¿No será otra?", "silobolsa", codigo="silobolsa_llena")
            if datos.get("unir"):
                ya = (datos.get("parecida") or {}).get("kg")
                lineas.append(f"Esa silobolsa ya tenía {_kg_t(Decimal(ya))}: son estas, no se suman de nuevo." if ya else
                              "Son las que la silobolsa ya tenía: no se suman de nuevo.")
            lineas.append(f"La silobolsa queda con {_kg_t(en_bolsa + en_el_mensaje)}.")
        elif datos["destino"] == "silobolsa" and Decimal(datos["toneladas"]) * 1000 + en_el_mensaje > op.SILOBOLSA_MAXIMO_KG:
            raise ErrorValidacion("Son más de 500 toneladas para una sola silobolsa. ¿No será otra?", "silobolsa",
                                  codigo="silobolsa_llena")
        if datos.get("humedad"):
            lineas.append(f"Humedad: {fmt_numero(datos['humedad'], 1)}%.")
        if datos.get("vacia") and datos["destino"] == "silobolsa" and not datos.get("silobolsa_id"):
            lineas += [f"Descuenta 1 vacía del stock: {datos['vacia']['nombre']}.", datos["gasto_mostrado"]]
        if ha:
            rinde = (kg / ha).quantize(Decimal(1), ROUND_HALF_UP)
            lineas.append(f"El lote lleva {_kg_t(kg)}: {fmt_numero(rinde)} kg/ha en {fmt_numero(ha)} ha.")
        return lineas

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        if falta == "fecha":
            texto = "¿Qué día se cosechó? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif falta == "lote":
            texto = _lista("¿De qué lote salió?", datos.get("opciones_lote"), " Decime el lote y el campo.")
        elif falta == "cultivo":
            texto = "¿Qué grano se cosechó, y en qué lote?"
        elif falta == "toneladas":
            texto = "¿Cuántas toneladas salieron?"
        elif falta == "kilos":
            texto = f"¿Son {fmt_numero(datos['toneladas'])} kilos ({_t(a_toneladas(del_borrador(datos['toneladas']), 'kg'))})?"
        elif falta == "reparto":
            texto = "¿Cuántas toneladas fueron a cada lugar?"
        elif falta == "destino":
            texto = f"¿A dónde fueron las {_t(datos['toneladas'])} de {datos['cultivo_nombre'].lower()}?"
        elif falta == "silobolsa":
            texto = _lista("¿A qué silobolsa?", datos.get("opciones_silobolsa"), " Decime cuál o «una nueva».")
        elif falta == "acopio":
            texto = _lista("¿A qué acopio? Elegí uno o decime el nombre." if datos.get("opciones_acopio") else
                           "¿A qué acopio? Decime el nombre.", datos.get("opciones_acopio"))
        elif falta == "precio":
            texto = PREGUNTA_PRECIO
        elif falta == "vacia":
            return Silobolsa().pregunta(datos, revision)
        elif falta == "repetida":
            texto = f"¿Las {_t(datos['toneladas'])} de ahora son las mismas o es otra?"
        else:
            texto = "" if revision.error else "Corregí el dato o cancelá la carga."
        return f"{revision.error} {texto}".strip() if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"Cosecha: {self._que(datos)}."] + nota_fecha(datos)
        return "\n".join(lineas + revision.detalle + revision.avisos + [LA_CARGO])

    def resumen(self, datos: dict) -> str:
        return self._que(datos)

    @staticmethod
    def _que(datos: dict) -> str:
        partes = datos.get("partes")
        t = datos.get("toneladas")
        lote = datos.get("lote_nombre") or datos.get("lote_dicho") or "lote sin definir"
        grano = (datos.get("cultivo_nombre") or datos.get("cultivo_dicho") or "grano").lower()
        fecha = formatear_fecha(_fecha(datos)) if datos.get("fecha") else "fecha sin definir"
        a = ""
        if not partes and datos.get("destino") == "silobolsa" and datos.get("nombre"):
            nueva = not datos.get("silobolsa_id") and not datos.get("comparte")
            a = f", a la {con_rotulo(datos['nombre'])}" + (" (nueva)" if nueva else "")
        elif not partes and datos.get("destino") == "acopio" and datos.get("acopio_nombre"):
            a = f", a {datos['acopio_nombre']}" + ("" if datos.get("acopio_id") else " (acopio nuevo)")
        elif not partes and datos.get("destino") == "vendido":
            a = ", vendidas" + (f" a {datos['comprador']}" if datos.get("comprador") else " directo del lote")
        return f"{_t(t) if t else '? t'} de {grano} de {lote} el {fecha}{a}"

    @staticmethod
    def sumar_las_de_antes(datos: dict, antes: list[dict], salidas: list[dict]) -> None:
        """Las cargas anteriores del mismo mensaje, que todavía no se hicieron: las silobolsas que arman las otras cosechas, los
        kilos que suman al lote y a la silobolsa de esta, y los que sacan las salidas."""
        def kg(otras: list[dict]) -> Decimal:
            return sum((Decimal(o["toneladas"]) * 1000 for o in otras if o.get("toneladas")), Decimal(0))

        def misma_bolsa(o: dict) -> bool:
            if datos.get("silobolsa_id") or o.get("silobolsa_id"):
                return o.get("silobolsa_id") == datos.get("silobolsa_id")
            return bool(o.get("nombre") and datos.get("nombre")) and normalizar(o["nombre"]) == normalizar(datos["nombre"])

        en_bolsa = kg([o for o in antes if o.get("destino") == "silobolsa" and misma_bolsa(o)])
        en_bolsa -= kg([o for o in salidas if datos.get("silobolsa_id")
                        and (o.get("origen") or {}).get("silobolsa_id") == datos["silobolsa_id"]])
        bolsas = [o for o in antes if o.get("destino") == "silobolsa" and o.get("nombre")]
        datos["bolsa_antes"] = {k: bolsas[-1].get(k) for k in ("silobolsa_id", "nombre", "cultivo_id")} if bolsas else None
        datos.update(nombres_antes=[o["nombre"] for o in antes if o.get("nombre") and not o.get("silobolsa_id")],
                     kg_antes=a_texto(kg([o for o in antes if datos.get("ciclo_id") and o.get("ciclo_id") == datos["ciclo_id"]])),
                     kg_en_bolsa=a_texto(en_bolsa))

    def separar(self, datos: dict) -> list[dict] | None:
        partes = datos.get("partes")
        return [{**datos, **p, "partes": None} for p in partes] if partes else None

    def _preparar(self, conn, datos: dict, hoy: date, *, en_serio: bool = False) -> op.DatosCosecha:
        destino, acopio, silobolsa, nombre = datos["destino"], _uuid(datos.get("acopio_id")), None, None
        if destino == "acopio" and acopio is None:
            acopio = op.acopio_por_nombre(conn, datos["acopio_nombre"])
            if en_serio:
                datos["acopio_id"] = str(acopio)
        if destino == "silobolsa":
            silobolsa, nombre = _uuid(datos.get("silobolsa_id")), datos.get("nombre")
            if silobolsa is None and (datos.get("comparte") or datos.get("armada")) and en_serio:
                fila = conn.execute("select id from silobolsa where establecimiento_id = app.establecimiento_id() and "
                                    "anulada_en is null and app.normalizar(nombre) = app.normalizar(%s)", (nombre,)).fetchone()
                silobolsa = fila[0] if fila else None
                if fila and datos.get("armada"):
                    datos["silobolsa_id"] = str(silobolsa)      # la corregida sigue en la suya: no es una nueva
        vacia = None
        if silobolsa is None and datos.get("vacia"):
            vacia = _uuid(datos["vacia"].get("producto_id"))
            if vacia is None and en_serio:       # se compró en este mismo mensaje, y esa compra ya se cargó
                compradas = los_mismos(conn, "silobolsa", datos["vacia"]["nombre"])
                if not compradas:
                    raise ErrorValidacion("No encontré la silobolsa vacía que se compró.", "vacia")
                vacia = compradas[0][0]
                datos["vacia"] = {**datos["vacia"], "producto_id": str(vacia)}      # para corregirla después
        return op.preparar_cosecha(
            hoy=hoy, fecha=_fecha(datos), ciclo_id=_uuid(datos["ciclo_id"]), toneladas=datos["toneladas"],
            destino=_DESTINO_OP[destino], silobolsa_id=silobolsa, nombre_nueva=nombre,
            lote_silobolsa_id=None if datos.get("en_la_casa") else _uuid(datos["lote_id"]), acopio_id=acopio,
            condicion=datos.get("condicion"), comprador=datos.get("comprador"), humedad=datos.get("humedad"), vacia_id=vacia,
            unir=bool(datos.get("unir")), **(_precio_para_cargar(conn, datos) if destino == "vendido" else {}))

    @staticmethod
    def al_corregir(conn, registro_id: UUID, datos: dict, anterior: dict) -> None:
        if datos.get("destino") == anterior.get("destino") == "vendido":
            _conservar_precio(conn, op.movimiento_de_cosecha(conn, registro_id), datos, anterior)
        lugar = op.empezar_correccion(conn, registro_id)
        datos["lugar_corregido"] = lugar and {"id": str(lugar.id), "nombre": lugar.nombre, "faltaba": a_texto(lugar.faltaba),
                                              "cultivo_id": str(lugar.cultivo_id), "silobolsa": lugar.es_silobolsa}
        if lugar and datos.get("armada") and datos.get("silobolsa_id") == str(lugar.id):
            datos["silobolsa_id"] = None         # si al anular se va, se arma de nuevo con el mismo nombre

    @staticmethod
    def alcanza(conn, datos: dict) -> list[str]:
        """Si corrige una cosecha y de ese lugar ya salió grano, con lo corregido ya cargado. De una silobolsa tiene que alcanzar;
        de un acopio se avisa, y la base lo marca para revisar (RN-32)."""
        lugar = datos.get("lugar_corregido")
        if not lugar:
            return []
        id_, cultivo, hay = UUID(lugar["id"]), UUID(lugar["cultivo_id"]), op.existencias(conn)
        donde = {"silobolsa_id": id_} if lugar["silobolsa"] else {"acopio_id": id_, "cultivo_id": cultivo}
        if hay.faltante(**donde) <= Decimal(lugar["faltaba"]):
            return []
        if not lugar["silobolsa"]:
            return [f"Ojo: de {lugar['nombre']} ya salió más de lo que entra con este cambio. Queda en {_kg_t(hay.en(**donde))}. "
                    "Revisalo."]
        salidas = [f"{_kg_t(s.kg)} ({_COMO_SALIO[s.tipo]} del {formatear_fecha(s.fecha)})" for s in op.salidas_de_silobolsa(conn, id_)]
        raise ErrorValidacion(f"De la {con_rotulo(lugar['nombre'])} ya salieron {_y(salidas)}, y con ese cambio no alcanza. "
                              "Si lo que está mal es esa salida, corregila primero.", "lugar_corregido")

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        id_ = op.cargar_cosecha(conn, self._preparar(conn, datos, hoy, en_serio=True))
        if not datos.get("en_partes"):
            self.alcanza(conn, datos)
        if datos["destino"] == "silobolsa" and not datos.get("silobolsa_id"):
            datos["armada"] = True
        return id_

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_cosecha(conn, registro_id, motivo)


class SalidaGrano:
    """Lo que sale del grano guardado: un envío a un acopio, una venta, un alquiler que se paga con grano, un consumo o una
    pérdida, o una silobolsa que quedó vacía."""
    tabla = "movimiento_grano"
    campos_si_no = frozenset()

    _POR_TIPO = {   # tipo de carga: (tipo del movimiento, nombre, título, rótulo, ejemplo para corregir)
        "envio": ("envio", "el envío", "envío de grano", "Envío", "«fueron 28 toneladas» o «salió de la Casa-02»"),
        "venta": ("venta", "la venta", "venta de grano", "Venta", "«fueron 28 toneladas» o «a 340 dólares»"),
        "alquiler_grano": ("alquiler", "el pago del alquiler", "alquiler pagado con grano", "Alquiler",
                           "«fueron 20 toneladas» o «es del campo Sánchez»"),
        "ajuste_grano": ("ajuste", "la salida", "consumo o pérdida de grano", "Salida sin venta",
                         "«fueron 3 toneladas» o «salió de la Casa-02»"),
        "silobolsa_vacia": ("vaciado", "la silobolsa vacía", "silobolsa vacía", "Silobolsa vacía", "«era la Casa-02» o «fue ayer»"),
    }

    def __init__(self, tipo: str):
        self.tipo = tipo
        self.movimiento, self.nombre, self.titulo, self.rotulo, self.ejemplo_correccion = self._POR_TIPO[tipo]

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        camiones = extraido.get("camiones")
        return {**_fecha_dicha(extraido.get("fecha_dicha"), referencia),
                "silobolsa_dicha": _limpio(extraido.get("silobolsa")), "acopio_dicho": _limpio(extraido.get("acopio")),
                "origen": None, "opciones_origen": None, "cultivo_dicho": _limpio(extraido.get("grano")),
                "toneladas": a_toneladas(extraido.get("cantidad"), extraido.get("unidad")), "fraccion": _fraccion(extraido),
                "todo": extraido.get("todo") is True,
                "destino_dicho": _limpio(extraido.get("acopio_destino")), "acopio_id": None, "acopio_nombre": None,
                "opciones_acopio": None, "camiones": camiones if isinstance(camiones, int) and camiones > 0 else None,
                "campo_dicho": _limpio(extraido.get("campo")), "campo_id": None, "campo_nombre": None, "opciones_campo": None,
                "humedad": a_texto(extraido.get("humedad")), "carta_porte": _limpio(extraido.get("carta_porte")),
                "patente": _limpio(extraido.get("patente")), "motivo": MOTIVOS.get(extraido.get("motivo")),
                "precio_no_va": self._precio_no_va(extraido), **_venta(extraido)}

    def _precio_no_va(self, extraido: dict) -> bool:
        return self.tipo != "venta" and _precio_t(extraido) is not None

    @staticmethod
    def ya_cargada(datos: dict) -> dict:
        """Los datos de una ya cargada, para corregirla: «la mitad» y «todo» eran de lo que había ese día."""
        return {**datos, "todo": False, "fraccion": None} if datos.get("toneladas") is not None else datos

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        n = {**datos, **(_corregir_venta(datos, extraido, normalizar(texto)) if self.tipo == "venta" else {})}
        if extraido.get("fecha_dicha"):
            n.update(_fecha_dicha(extraido["fecha_dicha"], referencia))
        bolsa, acopio = _limpio(extraido.get("silobolsa")), _limpio(extraido.get("acopio"))
        if bolsa or acopio:
            n.update(silobolsa_dicha=bolsa, acopio_dicho=None if bolsa else acopio, origen=None, opciones_origen=None)
        if _limpio(extraido.get("grano")):
            n.update(cultivo_dicho=_limpio(extraido["grano"]), origen=None, opciones_origen=None)
        t = a_toneladas(extraido.get("cantidad"), extraido.get("unidad"))
        if _fraccion(extraido):
            n.update(toneladas=None, todo=False, fraccion=_fraccion(extraido))
        elif t is not None:
            n.update(toneladas=t, todo=False, fraccion=None)
        elif extraido.get("todo") is True:
            n.update(toneladas=None, todo=True, fraccion=None)
        if _limpio(extraido.get("acopio_destino")):
            n.update(destino_dicho=_limpio(extraido["acopio_destino"]), acopio_id=None, acopio_nombre=None, opciones_acopio=None)
        if _limpio(extraido.get("campo")):
            n.update(campo_dicho=_limpio(extraido["campo"]), campo_id=None, campo_nombre=None, opciones_campo=None)
        if isinstance(extraido.get("camiones"), int) and extraido["camiones"] > 0:
            n["camiones"] = extraido["camiones"]
        if extraido.get("humedad") is not None:
            n["humedad"] = a_texto(extraido["humedad"])
        n.update({c: _limpio(extraido[c]) for c in ("carta_porte", "patente") if _limpio(extraido.get(c))})
        n["motivo"] = MOTIVOS.get(extraido.get("motivo")) or n.get("motivo")
        claves = ("fecha", "silobolsa_dicha", "acopio_dicho", "cultivo_dicho", "toneladas", "todo", "fraccion", "destino_dicho", "campo_dicho",
                  "camiones", "precio", "tipo_cambio", "condicion", "comprador", "humedad", "carta_porte", "patente", "motivo")
        cambios = [{"campo": c, "antes": datos.get(c), "despues": n.get(c)} for c in claves if n.get(c) != datos.get(c)]
        n["precio_no_va"] = self._precio_no_va(extraido)
        if n["precio_no_va"]:                    # no cambia nada, pero hay que contestarlo cada vez que lo dicen
            cambios.append({"campo": "precio_no_va", "antes": None, "despues": _precio_t(extraido)})
        return n, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        if campo == "fecha":
            fecha = _fecha_dicha(texto.strip(), referencia) if texto.strip() else {}
            return {**datos, **fecha} if fecha.get("fecha") else None
        if campo == "origen":
            o = _elegir(texto, datos.get("opciones_origen"))
            return {**datos, "origen": {k: v for k, v in o.items() if k != "nombre"}, "opciones_origen": None} if o else None
        if campo == "toneladas":
            if _TODO.fullmatch(normalizar(texto)):
                return {**datos, "toneladas": None, "todo": True, "fraccion": None}
            if _LA_MITAD.fullmatch(normalizar(texto)):
                return {**datos, "toneladas": None, "todo": False, "fraccion": "0.5"}
            t = _toneladas_dichas(texto)
            return {**datos, "toneladas": t, "todo": False, "fraccion": None} if t is not None else None
        if campo == "destino":
            n = Cosecha().respuesta_directa({**datos, "acopio_dicho": datos.get("destino_dicho")}, "acopio", texto, referencia)
            if n is None:
                return None
            return {**datos, "acopio_id": n["acopio_id"], "acopio_nuevo": n.get("acopio_nuevo"), "opciones_acopio": None,
                    "destino_dicho": datos.get("destino_dicho") if n["acopio_id"] else n["acopio_dicho"]}
        if campo == "campo":
            o = _elegir(texto, datos.get("opciones_campo"))
            return {**datos, "campo_id": o["id"], "opciones_campo": None} if o else None
        if campo == "precio":
            n = _respuesta_precio(texto)
            return {**datos, **n} if n else None
        return None

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        falta = Cosecha._falta_fecha(datos) or self._resolver_origen(conn, datos)
        if falta:
            return falta
        o = datos["origen"]
        hay = op.existencias(conn).en(silobolsa_id=_uuid(o["silobolsa_id"]), acopio_id=_uuid(o["acopio_id"]),
                                      cultivo_id=UUID(o["cultivo_id"]))
        if self.tipo != "silobolsa_vacia":
            if datos.get("todo") or datos.get("fraccion"):
                if hay <= 0:
                    datos.update(todo=False, fraccion=None)
                    return Revision(falta="toneladas", error=f"En {o['lugar']} no queda nada anotado.")
                datos["toneladas"] = self._de_lo_que_hay(datos, hay)
            if datos.get("toneladas") is None:
                return Revision(falta="toneladas")
        falta = {"envio": lambda: _resolver_acopio(conn, datos, "destino_dicho", "destino"),
                 "venta": lambda: _falta_precio(conn, datos),
                 "alquiler_grano": lambda: self._resolver_campo(conn, datos)}.get(self.tipo, lambda: None)()
        if falta:
            return falta
        try:
            with conn.transaction(force_rollback=True):
                id_ = op.cargar_salida(conn, self._preparar(conn, datos, hoy))
                detalle = _detalle_venta(datos, op.obtener_movimiento(conn, id_)) if self.tipo == "venta" else []
                repetida = op.carta_de_porte_repetida(conn, id_)
        except ErrorValidacion as e:
            return _error(e, {"fecha": "fecha", "toneladas": "toneladas", "precio": "precio", "tipo_cambio": "precio",
                              "desde": "origen"})
        no_va = ([f"El precio no va en {_NO_ES_VENTA[self.tipo]}: no lo anoto. Cuando lo vendas, decime cuánto y a qué precio."]
                 if datos.get("precio_no_va") else [])
        if self.tipo == "silobolsa_vacia":
            sobra = (f"En los papeles quedaban {_kg_t(hay)}: salen del stock." if hay > 0 else
                     f"Salieron {_kg_t(-hay)} más de lo que se había cargado." if hay < 0 else "En los papeles también estaba vacía.")
            return Revision(detalle=[sobra, "El rinde de los lotes no cambia."], avisos=no_va)
        queda = hay - Decimal(datos["toneladas"]) * 1000
        if self.tipo == "venta" and datos.get("humedad"):
            detalle.append(f"Humedad: {fmt_numero(datos['humedad'], 1)}%.")
        if o["silobolsa_id"] and self.tipo in ("envio", "venta"):
            detalle += [f"{que}: {datos[c]}." for c, que in (("carta_porte", "Carta de porte"), ("patente", "Patente")) if datos.get(c)]
        detalle.append(f"En {o['lugar']} quedan {_kg_t(queda)}." if queda >= 0 else f"En {o['lugar']} había {_kg_t(hay)}.")
        avisos = [f"Ojo: sale más de lo que hay anotado. Queda en {_kg_t(queda)}. Revisalo."] if queda < 0 else []   # RN-32
        if repetida:                             # RN-08
            avisos.append("Ojo: ya hay otra carga con esa carta de porte. Revisá que no sea la misma.")
        return Revision(avisos=avisos + no_va, detalle=detalle)

    @staticmethod
    def _de_lo_que_hay(datos: dict, hay: Decimal) -> str:
        """Las toneladas de «todo» o de «la mitad». Una fracción es de lo que había antes de las otras salidas del mismo mensaje: «la
        mitad la vendí y la otra mitad al acopio» son dos mitades iguales. Si entre todas es todo, la última saca lo que queda."""
        fraccion = Decimal(datos.get("fraccion") or 1)
        claves = ("cultivo_id", "lugar")
        antes = [s for s in datos.get("salidas_antes") or [] if all(s["origen"][k] == datos["origen"][k] for k in claves)
                 and bool(s["origen"]["silobolsa_id"]) == bool(datos["origen"]["silobolsa_id"])]
        entre_todas = fraccion + sum((Decimal(s["fraccion"] or 0) for s in antes), Decimal(0))
        if fraccion == 1 or all(s["fraccion"] for s in antes) and abs(entre_todas - 1) < Decimal("0.02"):
            return a_texto(hay / 1000)
        habia = hay / 1000 + sum((Decimal(s["toneladas"]) for s in antes), Decimal(0))
        return a_texto((habia * fraccion).quantize(Decimal("0.001")).normalize())

    @staticmethod
    def mirar_las_de_antes(datos: dict, antes: list[dict]) -> None:
        """Las salidas anteriores del mismo mensaje, que todavía no se hicieron."""
        datos["salidas_antes"] = [{k: o.get(k) for k in ("origen", "toneladas", "fraccion")} for o in antes
                                  if o.get("origen") and o.get("toneladas")]

    def _resolver_origen(self, conn, datos: dict) -> Revision | None:
        """De qué silobolsa o de qué acopio sale. Si hay un solo lugar posible, es ese, y la confirmación lo muestra."""
        grano = buscar_grano(conn, datos["cultivo_dicho"]) if datos.get("cultivo_dicho") else None
        granos = op.listar_granos(conn, grano.id if grano else None)
        lugares = [{"silobolsa_id": str(b.id), "acopio_id": None, "cultivo_id": str(b.cultivo_id), "cultivo": b.cultivo,
                    "lugar": b.nombre, "nombre": f"{b.nombre} ({b.cultivo.lower()}, {_kg_t(b.kg)})"} for b in granos.silobolsas]
        if self.tipo in ("venta", "alquiler_grano", "ajuste_grano"):
            lugares += [{"silobolsa_id": None, "acopio_id": str(a.acopio_id), "cultivo_id": str(a.cultivo_id), "cultivo": a.cultivo,
                         "lugar": a.acopio, "nombre": f"{a.acopio} ({a.cultivo.lower()}, {_kg_t(a.kg)})"} for a in granos.acopios]
        actual = datos.get("origen")
        if actual:
            clave = ("silobolsa_id", "acopio_id", "cultivo_id")
            if any(all(l[k] == actual[k] for k in clave) for l in lugares):
                return None
            # La que arma otra carga del mismo mensaje no tiene id hasta que se guarda: es la que se llama igual.
            igual = [l for l in lugares if bool(l["silobolsa_id"]) == bool(actual["silobolsa_id"])
                     and l["cultivo_id"] == actual["cultivo_id"] and normalizar(l["lugar"]) == normalizar(actual["lugar"])]
            datos["origen"] = {k: v for k, v in igual[0].items() if k != "nombre"} if len(igual) == 1 else None
            if datos["origen"]:
                return None
        if not lugares:
            que = f"{grano.nombre.lower()} guardado" if grano else "grano guardado"
            return Revision(falta="bloqueo", error=f"No tengo {que} para sacar. Cargá primero la cosecha y después esto.")
        posibles, error = lugares, None
        if datos.get("silobolsa_dicha"):
            ids = {str(granos.silobolsas[k].id)
                   for k in _buscar_bolsa(datos["silobolsa_dicha"], [b.nombre for b in granos.silobolsas])}
            posibles, error = [l for l in lugares if l["silobolsa_id"] in ids], f"No encontré la silobolsa «{datos['silobolsa_dicha']}»."
        elif datos.get("acopio_dicho"):
            acopios = [l for l in lugares if l["acopio_id"]]
            k = {l["acopio_id"] for l in acopios if normalizar(datos["acopio_dicho"]) in normalizar(l["lugar"])
                 or normalizar(l["lugar"]) in normalizar(datos["acopio_dicho"])}
            posibles, error = [l for l in acopios if l["acopio_id"] in k], f"No tengo grano anotado en «{datos['acopio_dicho']}»."
        if len(posibles) == 1:
            datos.update(origen={k: v for k, v in posibles[0].items() if k != "nombre"}, opciones_origen=None)
            return None
        datos.update(opciones_origen=(posibles or lugares)[:MAX_OPCIONES], silobolsa_dicha=None, acopio_dicho=None)
        return Revision(falta="origen", error=None if posibles else error)

    @staticmethod
    def _resolver_campo(conn, datos: dict) -> Revision | None:
        campos = [{"id": str(c.id), "nombre": c.nombre} for c in listar_campos(conn)]
        if datos.get("campo_id"):
            actual = next((c for c in campos if c["id"] == datos["campo_id"]), None)
            if actual:
                datos["campo_nombre"] = actual["nombre"]
                return None
            datos["campo_id"] = None
        error = None
        if datos.get("campo_dicho"):
            k = elegido_por_nombre(op.lugar_del_nombre(datos["campo_dicho"]), [op.lugar_del_nombre(c["nombre"]) for c in campos])
            if k is not None:
                datos.update(campo_id=campos[k]["id"], campo_nombre=campos[k]["nombre"], opciones_campo=None)
                return None
            error = f"No encontré el campo «{datos['campo_dicho']}»."
        datos["opciones_campo"] = campos[:MAX_OPCIONES]
        return Revision(falta="campo", error=error)

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        if falta == "fecha":
            texto = "¿Qué día fue? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif falta == "origen":
            texto = _lista("¿Qué silobolsa quedó vacía?" if self.tipo == "silobolsa_vacia" else "¿De dónde salió el grano?",
                           datos.get("opciones_origen"))
        elif falta == "toneladas":
            texto = "¿Cuántas toneladas salieron? Si fue todo, decime «todo»."
        elif falta == "destino":
            texto = _lista("¿A qué acopio? Elegí uno o decime el nombre." if datos.get("opciones_acopio") else
                           "¿A qué acopio? Decime el nombre.", datos.get("opciones_acopio"))
        elif falta == "campo":
            texto = _lista("¿El alquiler de qué campo?", datos.get("opciones_campo"))
        elif falta == "precio":
            texto = PREGUNTA_PRECIO
        else:
            texto = "" if revision.error else "Corregí el dato o cancelá la carga."
        return f"{revision.error} {texto}".strip() if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"{self.rotulo}: {self._que(datos)}."] + nota_fecha(datos)
        return "\n".join(lineas + revision.detalle + revision.avisos + [LA_CARGO])

    def resumen(self, datos: dict) -> str:
        return self._que(datos)

    def _que(self, datos: dict) -> str:
        o = datos.get("origen") or {}
        de = o.get("lugar") or datos.get("silobolsa_dicha") or datos.get("acopio_dicho") or "lugar sin definir"
        grano = (o.get("cultivo") or datos.get("cultivo_dicho") or "grano").lower()
        fecha = formatear_fecha(_fecha(datos)) if datos.get("fecha") else "fecha sin definir"
        if self.tipo == "silobolsa_vacia":
            return f"{de}, de {grano}, el {fecha}"
        texto = f"{_t(datos['toneladas']) if datos.get('toneladas') else '? t'} de {grano} de {de}"
        if self.tipo == "envio" and datos.get("acopio_nombre"):
            texto += f" a {datos['acopio_nombre']}" + ("" if datos.get("acopio_id") else " (acopio nuevo)")
            texto += f", en {datos['camiones']} camiones" if (datos.get("camiones") or 0) > 1 else ""
        elif self.tipo == "venta" and datos.get("comprador"):
            texto += f", a {datos['comprador']}"
        elif self.tipo == "alquiler_grano" and datos.get("campo_nombre"):
            texto += f", por el alquiler de {datos['campo_nombre']}"
        elif self.tipo == "ajuste_grano" and datos.get("motivo"):
            texto += f", por {datos['motivo'].lower()}"
        return f"{texto}, el {fecha}"

    def _preparar(self, conn, datos: dict, hoy: date, *, en_serio: bool = False) -> op.DatosSalida:
        o, acopio = datos["origen"], _uuid(datos.get("acopio_id"))
        if self.tipo == "envio" and acopio is None:
            acopio = op.acopio_por_nombre(conn, datos["acopio_nombre"])
            if en_serio:
                datos["acopio_id"] = str(acopio)
        return op.preparar_salida(
            hoy=hoy, tipo=self.movimiento, fecha=_fecha(datos), toneladas=datos.get("toneladas"),
            silobolsa_id=_uuid(o["silobolsa_id"]), acopio_id=_uuid(o["acopio_id"]), cultivo_id=_uuid(o["cultivo_id"]),
            acopio_destino_id=acopio, condicion=datos.get("condicion"), comprador=datos.get("comprador"),
            campo_id=_uuid(datos.get("campo_id")), camiones=datos.get("camiones"), humedad=datos.get("humedad"),
            camion=op.preparar_camion(datos.get("patente"), datos.get("carta_porte")), motivo=datos.get("motivo"),
            **(_precio_para_cargar(conn, datos) if self.tipo == "venta" else {}))

    def al_corregir(self, conn, registro_id: UUID, datos: dict, anterior: dict) -> None:
        if self.tipo == "venta":
            _conservar_precio(conn, registro_id, datos, anterior)

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        falta = self._resolver_origen(conn, datos)       # puede ser de una silobolsa que se acaba de armar en este mensaje
        if falta:
            raise ErrorValidacion(falta.error or "No encontré de dónde sale el grano.", "desde")
        return op.cargar_salida(conn, self._preparar(conn, datos, hoy, en_serio=True))

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_salida(conn, registro_id, motivo)
