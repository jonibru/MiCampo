"""Silobolsas por el bot (RN-33, RF-43; RB-05, RB-07, RB-08, RB-25; decisiones D2 y D9 del 23/12/2026).

"Armamos una silobolsa en el lote 5 con 120 toneladas de girasol, humedad 10,5." Las reglas son las del panel
(preparar_silobolsa y cargar_silobolsa); acá se arma el borrador y se pregunta lo que falta: dónde está, qué grano
tiene y cuánto. La variedad, la humedad y el lote del que salió el grano se anotan si se dicen; no se preguntan.

- Dónde está: un lote o la casa. «En la casa» es la casa aunque haya un campo que se llame así; «el lote molino de la
  casa» es un lote.
- El nombre: el que se diga; si no, "Silobolsa N", con el primer número libre. Si ese número se ocupa antes del "Sí",
  se muestra la carga de nuevo con el que sigue: nunca se guarda con un nombre distinto del que se confirmó (RB-07).
- La cantidad va en toneladas; también se entiende en kilos o en quintales. Más de 500 t en una sola bolsa casi
  seguro son kilos: se pregunta (decisión del 23/12/2026).
- El lote del grano (D9): si la bolsa está en un lote, se propone ese y la confirmación lo muestra. En la casa no se
  pregunta. «Es de varios lotes» lo deja sin anotar.
- La vacía (28/12/2026, RF-19): armarla descuenta una del stock y suma su costo al gasto del establecimiento.
  Se cuentan también las compras del mensaje. Con más de una clase se pregunta. Si no hay ninguna o si el uso ya se
  cargó o la bolsa es ajena, se avisa que no se descuenta.
- «Dos silobolsas de 120 toneladas» se separan en una carga por bolsa, y se confirman juntas.

Datos del borrador (números como texto, ids como texto):
    {"fecha", "fecha_dicha", "nombre", "nombre_propuesto": bool (lo puso el sistema), "otros_nombres": [str] (los de las
     otras silobolsas del mismo mensaje; lo pone el worker), "cuantas": int | None (hasta que se separan),
     "en_la_casa": bool, "lote_dicho", "campo_dicho", "lote_id", "lote_nombre",
     "opciones_lugar": [{"id": str | None (la casa), "nombre"}] | None,
     "cultivo_dicho", "cultivo_id", "cultivo_nombre", "variedad", "toneladas" (de cada bolsa), "humedad",
     "origen_dicho", "origen_campo_dicho", "sin_origen": bool, "origen_id", "origen_nombre",
     "vacia": {"producto_id": str | None (se compra en el mismo mensaje y todavía no existe), "nombre"} | None,
     "vacia_mostrada": la última que se mostró, "sin_vacia": bool (dijo que ninguna), "opciones_vacia": [como "vacia"] | None,
     "vacias_compradas": [{"producto_id", "nombre", "cantidad"}] y "vacias_antes": [como "vacia"] (las compras de
     silobolsas y las otras armadas del mismo mensaje; los pone el worker)}
    Una corrección de una bolsa anterior al 28/12 recupera la vacía vinculada al armado.
"""
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas.comun import (a_decimal, a_texto, del_borrador, elegido, elegido_por_nombre, fmt_numero, fmt_plata, numero_suelto,
                                      si_o_no)
from micampo.bot.cargas.labor import Labor
from micampo.bot.textos import LA_CARGO, normalizar
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.productos import los_mismos
from micampo.operaciones.silobolsas import (TONELADAS_MAXIMO, anular_silobolsa, armo_otra_hoy, cargar_silobolsa, con_rotulo,
                                            hay_silobolsa, nombre_sugerido, obtener_silobolsa, preparar_silobolsa,
                                            silobolsas_vacias)
from micampo.operaciones.usos import cuanto
from micampo.operaciones.valores import Cultivo, listar_cultivos

EN_LA_CASA = "En la casa"
NINGUNA = "Ninguna, no descontar"
MAX_LOTES_EN_LISTA = 10
MAX_JUNTAS = 20
_A_TONELADAS = {"t": Decimal(1), "kg": Decimal("0.001"), "qq": Decimal("0.1")}
_CASA = re.compile(r"(?:(?:en|a|la|las|el|los|de|del)\s+)*(?:casas?|casco)")
_NUMERO_DE_BOLSA = re.compile(r"(?:(?:la|el|es|silo|bolsa|silobolsa|bolson|numero|nro|n)\s+)*0*(\d{1,4})")
_SIN_NOMBRE = {"silobolsa", "silo bolsa", "la silobolsa", "bolsa", "la bolsa", "bolson", "una silobolsa"}
_SON_KILOS = re.compile(r"(?:(?:si|son|eran|es|en) )*(?:kilos?|kg)")
_CANTIDAD = r"\b(?:son|eran|fueron|tiene|tienen|unas|unos|de|toneladas?|tons?|tn|t|kilos?|kg|quintales?|qq|cada una)\b"
_KILOS = re.compile(r"\b(?:kilos?|kg)\b")
_QUINTALES = re.compile(r"\b(?:quintales?|qq)\b")
_HUMEDAD = r"\b(?:humedad|de|tiene|con|por|ciento|porciento|es|era)\b"
_NO_SE = re.compile(r"(?:no (?:lo |la )?se|ni idea|no tiene(?: nombre| humedad)?|sin (?:nombre|humedad|variedad)|cualquiera)")
_SACAR = r"\b(?:sin|sac\w*|borr\w*|quit\w*) (?:la |el )?"
_CAMPO_DEL_ERROR = {"fecha": "fecha", "nombre": "nombre", "toneladas": "toneladas", "humedad": "humedad",
                    "variedad": "variedad", "cultivo_id": "cultivo", "lote_id": "lugar"}
# Lo que se calcula en cada revisión: el precio o el stock pueden cambiar sin que la persona corrija nada (RN-10).
CALCULADOS = frozenset({"otros_nombres", "opciones_vacia", "vacias_compradas", "vacias_antes", "vacia_mostrada",
                        "gasto_mostrado", "stock_negativo", "precio_vacia_usd", "nombres_antes", "kg_antes",
                        "kg_en_bolsa", "parecida", "repetida", "lugar_corregido", "vacias_avisadas",
                        "en_partes", "resto", "bolsa_antes", "salidas_antes", "precio_no_va"})
_CORREGIBLES = ("fecha", "nombre", "cuantas", "en_la_casa", "lote_dicho", "campo_dicho", "cultivo_dicho", "toneladas",
                "variedad", "humedad", "origen_dicho", "origen_campo_dicho", "sin_origen", "sin_vacia")


def _limpio(valor) -> str | None:
    return " ".join(valor.split()) or None if isinstance(valor, str) else None


def es_la_casa(texto: str | None) -> bool:
    return bool(_CASA.fullmatch(normalizar(texto or "")))


def nombre_dicho(texto: str | None) -> str | None:
    """«la 3», «silo bolsa número 3» y «3» son la Silobolsa 3; un nombre propio («la del fondo») va como se dijo."""
    limpio = _limpio(texto)
    if not limpio or normalizar(limpio) in _SIN_NOMBRE:
        return None
    numero = _NUMERO_DE_BOLSA.fullmatch(normalizar(limpio))
    if numero:
        return f"Silobolsa {int(numero.group(1))}"
    return limpio[0].upper() + limpio[1:]


def a_toneladas(cantidad, unidad: str | None) -> str | None:
    n = a_decimal(cantidad)
    return None if n is None or unidad == "parte" else a_texto((n * _A_TONELADAS.get(unidad or "t", Decimal(1))).normalize())


def aviso_sin_vacias(conn: psycopg.Connection, datos: dict) -> list[str]:
    """Una vez por día. Se decide al revisarla por primera vez, para que la confirmación no cambie sola."""
    if datos.get("vacias_avisadas") is None:
        datos["vacias_avisadas"] = bool(datos.get("nombres_antes")) or armo_otra_hoy(conn)
    return [] if datos["vacias_avisadas"] else ["No hay silobolsas vacías cargadas. No se descuenta stock ni se suma gasto."]


def buscar_grano(conn: psycopg.Connection, dicho: str) -> Cultivo | None:
    """El cultivo que se nombra, si es uno solo: «girasol alto oleico» y «sorgo granífero» también valen."""
    cultivos, texto = listar_cultivos(conn), normalizar(dicho)
    posibles = [c for c in cultivos if normalizar(c.nombre) == texto] or [
        c for c in cultivos if normalizar(c.nombre) in texto.split()]
    return posibles[0] if len(posibles) == 1 else None


def _cuantas(valor) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor > 1 else None


def _fecha(datos: dict) -> date | None:
    return date.fromisoformat(datos["fecha"]) if datos.get("fecha") else None


def _uuid(valor) -> UUID | None:
    return UUID(valor) if valor else None


class Silobolsa:
    tipo = "silobolsa"
    tabla = "silobolsa"
    nombre = "la silobolsa"
    titulo = "silobolsa"
    ejemplo_correccion = "«son 110 toneladas», «está en la casa» o «la humedad es 11»"
    campos_si_no = frozenset({"kilos"})

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        cuantas = _cuantas(extraido.get("cuantas"))
        return {"fecha": fecha.isoformat() if fecha else None, "fecha_dicha": fecha_dicha,
                "nombre": nombre_dicho(extraido.get("nombre")), "nombre_propuesto": False, "cuantas": cuantas,
                "en_la_casa": extraido.get("en_la_casa") is True and not _limpio(extraido.get("lote")),
                "lote_dicho": _limpio(extraido.get("lote")), "campo_dicho": _limpio(extraido.get("campo")),
                "lote_id": None, "lote_nombre": None, "opciones_lugar": None,
                "cultivo_dicho": _limpio(extraido.get("grano")), "cultivo_id": None, "cultivo_nombre": None,
                "variedad": _limpio(extraido.get("variedad")), "toneladas": self._por_bolsa(extraido, cuantas),
                "humedad": a_texto(extraido.get("humedad")),
                "origen_dicho": _limpio(extraido.get("lote_origen")),
                "origen_campo_dicho": _limpio(extraido.get("campo_origen")),
                "sin_origen": extraido.get("sin_lote_origen") is True, "origen_id": None, "origen_nombre": None,
                "vacia": None, "sin_vacia": extraido.get("stock_vacia") == "no_descontar", "opciones_vacia": None}

    @staticmethod
    def _por_bolsa(extraido: dict, cuantas: int | None) -> str | None:
        """Las toneladas de cada bolsa. «200 toneladas en dos silobolsas» son 100 en cada una: se ve al confirmar."""
        t = del_borrador(a_toneladas(extraido.get("cantidad"), extraido.get("unidad")))
        if t is not None and cuantas and extraido.get("cantidad_es_total") is True:
            t = (t / cuantas).quantize(Decimal("0.001")).normalize()
        return None if t is None else format(t, "f")

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        n, dicho = dict(datos), normalizar(texto)
        if extraido.get("stock_vacia") == "no_descontar":
            n.update(vacia=None, sin_vacia=True, opciones_vacia=None)
        elif extraido.get("stock_vacia") == "descontar":
            n.update(sin_vacia=False)
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            n.update(fecha_dicha=extraido["fecha_dicha"], fecha=fecha.isoformat() if fecha else None)
        nombre = nombre_dicho(extraido.get("nombre"))
        if nombre and nombre != datos.get("nombre"):
            n.update(nombre=nombre, nombre_propuesto=False)
        if _cuantas(extraido.get("cuantas")):
            n["cuantas"] = extraido["cuantas"]
        lote, del_campo = _limpio(extraido.get("lote")), _limpio(extraido.get("campo"))
        if (lote or del_campo) and (lote, del_campo) != (datos.get("lote_dicho"), datos.get("campo_dicho")):
            # «El del campo Norte», con los lotes de una lista: sigue siendo el lote que ya había dicho.
            lote = lote or (datos.get("lote_dicho") if campo == "lugar" else None)
            n.update(self._en_un_lote(lote, del_campo))
        elif extraido.get("en_la_casa") is True and not lote:
            n.update(self._en_la_casa())
        grano = _limpio(extraido.get("grano"))
        if grano and grano != datos.get("cultivo_dicho"):
            n.update(cultivo_dicho=grano, cultivo_id=None, cultivo_nombre=None)
        if extraido.get("cantidad") is not None:
            n["toneladas"] = self._por_bolsa(extraido, n.get("cuantas"))
        for clave in ("variedad", "humedad"):
            valor = _limpio(extraido.get(clave)) if clave == "variedad" else a_texto(extraido.get(clave))
            if re.search(_SACAR + clave, dicho):
                n[clave] = None
            elif valor is not None:
                n[clave] = valor
        origen = _limpio(extraido.get("lote_origen"))
        if extraido.get("sin_lote_origen") is True:
            n.update(origen_dicho=None, origen_campo_dicho=None, sin_origen=True)
        elif origen:
            n.update(origen_dicho=origen, origen_campo_dicho=_limpio(extraido.get("campo_origen")), sin_origen=False)
        return n, [{"campo": c, "antes": datos.get(c), "despues": n.get(c)} for c in _CORREGIBLES
                   if n.get(c) != datos.get(c)]

    @staticmethod
    def _en_la_casa() -> dict:
        return {"en_la_casa": True, "lote_dicho": None, "campo_dicho": None, "lote_id": None, "lote_nombre": None,
                "opciones_lugar": None}

    @staticmethod
    def _en_un_lote(lote: str | None, campo: str | None) -> dict:
        return {"en_la_casa": False, "lote_dicho": lote, "campo_dicho": campo, "lote_id": None, "lote_nombre": None,
                "opciones_lugar": None}

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        dicho = normalizar(texto)
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**datos, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        if campo == "lugar":
            if es_la_casa(texto):
                return {**datos, **self._en_la_casa()}
            opciones = datos.get("opciones_lugar") or []
            k = elegido(texto, len(opciones))
            if k is None:
                k = elegido_por_nombre(texto, [o["nombre"] for o in opciones])
            if k is None:
                return None
            if opciones[k]["id"] is None:
                return {**datos, **self._en_la_casa()}
            return {**datos, "en_la_casa": False, "lote_id": opciones[k]["id"], "lote_nombre": None,
                    "opciones_lugar": None}
        if campo == "cultivo" and 0 < len(dicho.split()) <= 3 and "?" not in texto:
            return {**datos, "cultivo_dicho": texto.strip(), "cultivo_id": None, "cultivo_nombre": None}
        if campo == "toneladas":
            n = numero_suelto(texto, _CANTIDAD)
            unidad = "kg" if _KILOS.search(dicho) else "qq" if _QUINTALES.search(dicho) else "t"
            return {**datos, "toneladas": a_toneladas(n, unidad)} if n is not None else None
        if campo == "kilos":
            son_kilos = si_o_no(texto)
            if son_kilos is None:
                return self.respuesta_directa(datos, "toneladas", texto, referencia) or (
                    {**datos, "toneladas": self._en_kilos(datos)} if _SON_KILOS.fullmatch(dicho) else None)
            return {**datos, "toneladas": self._en_kilos(datos) if son_kilos else None}
        if campo == "humedad":
            if _NO_SE.fullmatch(dicho):
                return {**datos, "humedad": None}
            n = numero_suelto(texto.replace("%", " "), _HUMEDAD)
            return {**datos, "humedad": a_texto(n)} if n is not None else None
        if campo == "cuantas":
            n = numero_suelto(texto, r"\b(?:son|eran|fueron|silobolsas?|bolsas?)\b")
            return {**datos, "cuantas": int(n)} if n is not None and n == int(n) and n > 0 else None
        if campo == "variedad" and dicho:
            return {**datos, "variedad": None if _NO_SE.fullmatch(dicho) else texto.strip()}
        if campo == "vacia":
            opciones = datos.get("opciones_vacia") or []
            nombres = [o["nombre"] for o in opciones] + [NINGUNA]
            k = elegido(texto, len(nombres))
            if k is None and re.match(r"ningun[oa]?\b", dicho):
                k = len(opciones)
            if k is None:
                k = elegido_por_nombre(texto, nombres)
            if k is None:
                return None
            ninguna = k == len(opciones)
            return {**datos, "vacia": None if ninguna else opciones[k], "sin_vacia": ninguna, "opciones_vacia": None}
        if campo == "nombre" and dicho and len(dicho.split()) <= 6:
            if _NO_SE.fullmatch(dicho):
                return {**datos, "nombre": None, "nombre_propuesto": False}
            return {**datos, "nombre": nombre_dicho(texto), "nombre_propuesto": False}
        return None

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        campos = listar_campos(conn)                                            # sin campos archivados (RF-01)
        lotes = [(l, c.nombre) for c in campos for l in c.lotes]
        falta = (self._fecha_y_cuantas(datos) or self._resolver_lugar(datos, [c.nombre for c in campos], lotes)
                 or self._resolver_cultivo(conn, datos) or self._resolver_cantidad(datos))
        if falta:
            return falta
        cambio = self._resolver_nombre(conn, datos)
        if isinstance(cambio, Revision):
            return cambio
        vacia = self._resolver_vacia(conn, datos)
        if isinstance(vacia, Revision):
            return vacia
        stock, cambio_vacia = vacia
        avisos = self._resolver_origen(datos, lotes)
        try:
            # Lo que pasaría al guardar, sin guardar: se carga en un punto de guardado y se deshace.
            preparado = self._preparar(conn, datos, hoy)
            with conn.transaction(force_rollback=True):
                cargar_silobolsa(conn, preparado)
        except ErrorValidacion as e:
            return Revision(falta=_CAMPO_DEL_ERROR.get(e.campo, "bloqueo"), error=str(e))
        detalle = [f"{rotulo}: {valor}." for rotulo, valor in (
            ("Variedad", datos.get("variedad")),
            ("Humedad", f"{fmt_numero(preparado.humedad_pct, 1)}%" if preparado.humedad_pct is not None else None),
            ("Grano del lote", datos.get("origen_nombre"))) if valor]
        cambio = " ".join(c for c in (cambio, cambio_vacia) if c) or None
        if stock is not None:
            nombre = datos["vacia"]["nombre"]
            detalle.append(f"Descuenta 1 vacía del stock: {nombre}.")
            detalle.append(datos["gasto_mostrado"])
            if stock < 0:                        # RN-32: se permite, se avisa
                avisos.append(f"Ojo: el stock de {nombre} queda en {cuanto(stock, 'unidad')}. Revisalo.")
        elif datos.get("sin_vacia"):
            detalle.append("No se descuenta del stock ni se suma otro gasto.")
        else:
            avisos += aviso_sin_vacias(conn, datos)
        return Revision(avisos=avisos, detalle=detalle, cambio=cambio)

    @staticmethod
    def _fecha_y_cuantas(datos: dict) -> Revision | None:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if (datos.get("cuantas") or 0) > MAX_JUNTAS:
            return Revision(falta="cuantas", error=f"Puedo cargar hasta {MAX_JUNTAS} silobolsas juntas.")
        return None

    def _resolver_lugar(self, datos: dict, campos: list[str], lotes: list) -> Revision | None:
        if datos.get("en_la_casa"):
            return None
        todos = [{"id": str(l.id), "nombre": Labor._nombre_lote(l.nombre, c, lotes)} for l, c in lotes]
        if datos.get("lote_id"):
            lote = next((o for o in todos if o["id"] == datos["lote_id"]), None)
            if lote:
                datos["lote_nombre"] = lote["nombre"]
                return None
            datos.update(self._en_un_lote(None, None))                          # se archivó o borró mientras tanto
            datos["opciones_lugar"] = self._con_la_casa(todos)
            return Revision(falta="lugar", error="Ese lote ya no está disponible.")
        if datos.get("opciones_lugar"):
            return Revision(falta="lugar")
        lote, campo = datos.get("lote_dicho"), datos.get("campo_dicho")
        if not lote and not campo:
            datos["opciones_lugar"] = self._con_la_casa(todos)
            return Revision(falta="lugar")
        if es_la_casa(campo) and not lote:
            datos.update(self._en_la_casa())
            return None
        if lote:
            encontrados = Labor._buscar_lote(lotes, lote, campo)
            if not encontrados and es_la_casa(lote):
                datos.update(self._en_la_casa())
                return None
            encontrados = encontrados or Labor._lotes_del_campo(lotes, lote, campo)
        else:
            encontrados = Labor._lote_dicho_como_campo(lotes, campos, campo) or Labor._lotes_del_campo(lotes, campo, None)
        if len(encontrados) == 1:
            datos["lote_id"] = str(encontrados[0].id)
            return self._resolver_lugar(datos, campos, lotes)
        ids = {str(l.id) for l in encontrados}
        if ids:
            datos["opciones_lugar"] = [o for o in todos if o["id"] in ids][:MAX_LOTES_EN_LISTA]
            return Revision(falta="lugar")
        datos["opciones_lugar"] = self._con_la_casa(todos)
        dicho = f"el lote «{lote}»" + (f" de {campo}" if campo else "") if lote else f"el campo «{campo}»"
        return Revision(falta="lugar", error=f"No encontré {dicho}.")

    @staticmethod
    def _con_la_casa(todos: list[dict]) -> list[dict] | None:
        """La casa y todos los lotes, si entran en una lista."""
        return [{"id": None, "nombre": EN_LA_CASA}, *todos] if len(todos) <= MAX_LOTES_EN_LISTA else None

    @staticmethod
    def _resolver_cultivo(conn, datos: dict) -> Revision | None:
        if datos.get("cultivo_id"):
            return None
        if not datos.get("cultivo_dicho"):
            return Revision(falta="cultivo")
        cultivo = buscar_grano(conn, datos["cultivo_dicho"])
        if cultivo is None:
            hay = ", ".join(c.nombre.lower() for c in listar_cultivos(conn))
            return Revision(falta="cultivo", error=f"No conozco el grano «{datos['cultivo_dicho']}». Puede ser {hay}.")
        datos["cultivo_id"], datos["cultivo_nombre"] = str(cultivo.id), cultivo.nombre
        return None

    @staticmethod
    def _resolver_cantidad(datos: dict) -> Revision | None:
        t = del_borrador(datos.get("toneladas"))
        if t is None:
            return Revision(falta="toneladas")
        if t <= TONELADAS_MAXIMO:
            return None                          # lo demás (que sea más que cero) lo revisa la operación
        error = f"{fmt_numero(t)} toneladas es mucho para una sola silobolsa."
        return Revision(falta="kilos" if t >= 1000 else "toneladas", error=error)

    @staticmethod
    def _resolver_nombre(conn, datos: dict) -> str | Revision | None:
        """El nombre dicho, si está libre; si no se dijo, el que sigue. Si cambió uno que ya se había propuesto,
        devuelve el aviso: lo que se confirmó ya no vale tal cual."""
        otros = datos.get("otros_nombres") or []
        nombre = datos.get("nombre")
        ocupado = nombre is not None and (hay_silobolsa(conn, nombre)
                                          or normalizar(nombre) in {normalizar(o) for o in otros})
        if ocupado and not datos.get("nombre_propuesto"):
            return Revision(falta="nombre", error=f"Ya hay una silobolsa que se llama «{nombre}».")
        if nombre is None or ocupado:
            datos.update(nombre=nombre_sugerido(conn, tuple(otros)), nombre_propuesto=True)
        return f"Mientras tanto se cargó otra {nombre}: esta pasa a ser {datos['nombre']}." if ocupado else None

    @staticmethod
    def _resolver_vacia(conn, datos: dict) -> Revision | tuple[Decimal | None, str | None]:
        """Qué silobolsa vacía se descuenta: con cuántas queda el stock (None si no se descuenta ninguna) y, si no es la que
        se había mostrado, el aviso: el "Sí" era por otra cosa (RB-07)."""
        if datos.get("sin_vacia"):
            return None, None
        hay = {str(v.id): v for v in silobolsas_vacias(conn)}
        precios = {i: v.precio_usd for i, v in hay.items()}
        compradas = []                           # (la vacía, cuántas), de las compras de este mensaje
        for c in datos.get("vacias_compradas") or []:
            iguales = [] if c["producto_id"] else [str(p[0]) for p in los_mismos(conn, "silobolsa", c["nombre"])]
            id_ = c["producto_id"] or (iguales[0] if iguales else None)
            nombre = hay[id_].nombre if id_ in hay else c["nombre"]
            compradas.append(({"producto_id": id_, "nombre": nombre}, Decimal(c["cantidad"])))
            precios[id_ or nombre] = c.get("precio_usd")
        posibles = [{"producto_id": i, "nombre": v.nombre} for i, v in hay.items()]
        posibles += [v for n, (v, _) in enumerate(compradas) if v not in posibles and v not in [x for x, _ in compradas[:n]]]
        if datos.get("vacia") not in posibles:
            if len(posibles) > 1:
                datos.update(vacia=None, opciones_vacia=posibles[:MAX_LOTES_EN_LISTA - 1])
                return Revision(falta="vacia")
            datos.update(vacia=posibles[0] if posibles else None, opciones_vacia=None)
        vacia, cambio = datos["vacia"], None
        if datos.get("vacia_mostrada") != vacia:
            cambio = "Mientras tanto cambiaron las silobolsas vacías que hay en stock."
        datos["vacia_mostrada"] = vacia
        if vacia is None:
            return None, cambio
        gasto = "Suma al gasto del establecimiento."
        if ve_costos(conn):
            precio = precios[vacia["producto_id"] or vacia["nombre"]]
            gasto = (f"Gasto del establecimiento: {fmt_plata(precio, 'USD')}." if precio is not None
                     else "Sin precio. El importe queda pendiente en los gastos del establecimiento.")
        if datos.get("gasto_mostrado", gasto) != gasto:
            cambio = "Mientras tanto cambió el gasto de la silobolsa vacía."
        datos["gasto_mostrado"] = gasto
        stock = hay[vacia["producto_id"]].stock if vacia["producto_id"] in hay else Decimal(0)
        stock += sum((n for v, n in compradas if v == vacia), Decimal(0))
        saldo = stock - 1 - sum(1 for v in datos.get("vacias_antes") or [] if v == vacia)
        if saldo < 0 and datos.get("stock_negativo") is False:
            cambio = "Mientras tanto cambió el stock de silobolsas vacías."
        datos["stock_negativo"] = saldo < 0
        return saldo, cambio

    @staticmethod
    def _resolver_origen(datos: dict, lotes: list) -> list[str]:
        """D9. El que se dijo; si no, el lote donde está la bolsa. No frena la carga: si no se encuentra, se avisa."""
        datos.update(origen_id=None, origen_nombre=None)
        if datos.get("sin_origen"):
            return []
        dicho = datos.get("origen_dicho")
        if not dicho:
            datos.update(origen_id=datos.get("lote_id"), origen_nombre=datos.get("lote_nombre"))
            return []
        campo = datos.get("origen_campo_dicho")
        encontrados = Labor._buscar_lote(lotes, dicho, campo) or Labor._lotes_del_campo(lotes, dicho, campo)
        if len(encontrados) == 1:
            lote = encontrados[0]
            de = next(c for l, c in lotes if l.id == lote.id)
            datos.update(origen_id=str(lote.id), origen_nombre=Labor._nombre_lote(lote.nombre, de, lotes))
            return []
        que = f"hay más de un lote «{dicho}»" if encontrados else f"no encontré el lote «{dicho}»"
        return [f"Ojo: {que}, así que no anoté de qué lote salió el grano. Si lo sabés, decímelo con el campo."]

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        cada_una = " cada una" if datos.get("cuantas") else ""
        if falta == "fecha":
            texto = "¿Qué día se armó la silobolsa? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif falta == "cuantas":
            texto = "¿Cuántas silobolsas cargo?"
        elif falta == "lugar":
            que = "¿Dónde están las silobolsas?" if datos.get("cuantas") else "¿Dónde está la silobolsa?"
            opciones = datos.get("opciones_lugar")
            texto = (que + "\n" + "\n".join(f"{k}. {o['nombre']}" for k, o in enumerate(opciones, 1)) if opciones
                     else f"{que} Decime en qué lote o «en la casa».")
        elif falta == "cultivo":
            texto = "¿Qué grano tiene?"
        elif falta == "toneladas":
            texto = f"¿Cuántas toneladas tiene{cada_una}?"
        elif falta == "kilos":
            texto = f"¿Son {fmt_numero(datos['toneladas'])} kilos ({fmt_numero(self._en_kilos(datos), 3)} t)?"
        elif falta == "humedad":
            texto = "¿Qué humedad tiene? Si no la sabés, decime «no sé»."
        elif falta == "variedad":
            texto = "¿Qué variedad es? Si no la sabés, decime «no sé»."
        elif falta == "vacia":
            nombres = [o["nombre"] for o in datos.get("opciones_vacia") or []] + [NINGUNA]
            texto = "¿Qué silobolsa vacía se usó?\n" + "\n".join(f"{k}. {o}" for k, o in enumerate(nombres, 1))
        elif falta == "nombre":
            texto = "¿Cómo se llama esta? Si te da lo mismo, decime «cualquiera»."
        else:
            texto = "Corregí el dato o cancelá la carga."
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"{con_rotulo(datos['nombre'])}: {self._que_y_donde(datos)}."] + nota_fecha(datos)
        return "\n".join(lineas + revision.detalle + revision.avisos + [LA_CARGO])

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        return cargar_silobolsa(conn, self._preparar(conn, datos, hoy, comprada=True))

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        anular_silobolsa(conn, registro_id, motivo)

    @staticmethod
    def al_corregir(conn, registro_id: UUID, datos: dict) -> None:
        # El borrador viejo no conoce el uso agregado después. Recuperarlo antes de anular el original.
        if not datos.get("vacia") and not datos.get("sin_vacia"):
            anterior = obtener_silobolsa(conn, registro_id)
            if anterior.vacia_id:
                datos["vacia"] = {"producto_id": str(anterior.vacia_id), "nombre": anterior.vacia}

    def resumen(self, datos: dict) -> str:
        cuantas = datos.get("cuantas")
        nombre = f"{cuantas} silobolsas" if cuantas else con_rotulo(datos["nombre"]) if datos.get("nombre") else "Silobolsa"
        return f"{nombre}, {self._que_y_donde(datos)}"

    def separar(self, datos: dict) -> list[dict] | None:
        """«Dos silobolsas de 120 toneladas»: una carga por bolsa. El nombre dicho es el de la primera; las demás llevan
        el número que sigue."""
        cuantas = datos.get("cuantas")
        if not cuantas:
            return None
        return [{**datos, "cuantas": None, **({} if n == 0 else {"nombre": None, "nombre_propuesto": False})}
                for n in range(cuantas)]

    # ----------------------------------------------------------------------------------------------------------

    @staticmethod
    def _en_kilos(datos: dict) -> str:
        """Lo que se tomó como toneladas, leído como kilos."""
        return a_toneladas(del_borrador(datos["toneladas"]), "kg")

    @staticmethod
    def _que_y_donde(datos: dict) -> str:
        t = f"{fmt_numero(datos['toneladas'], 3)} t" if datos.get("toneladas") else "? t"
        grano = (datos.get("cultivo_nombre") or datos.get("cultivo_dicho") or "grano sin definir").lower()
        lote = datos.get("lote_nombre") or datos.get("lote_dicho")
        donde = "en la casa" if datos.get("en_la_casa") else f"en {lote}" if lote else "sin definir dónde"
        fecha = formatear_fecha(_fecha(datos)) if datos.get("fecha") else "fecha sin definir"
        return f"{t} de {grano} {donde} el {fecha}"

    @staticmethod
    def _preparar(conn, datos: dict, hoy: date, *, comprada: bool = False):
        """`comprada`: la compra del mismo mensaje ya se cargó, así que una vacía nueva ya tiene que estar."""
        vacia = datos.get("vacia") or {}
        vacia_id = _uuid(vacia.get("producto_id"))
        if vacia and vacia_id is None and comprada:
            vacia_id = los_mismos(conn, "silobolsa", vacia["nombre"])[0][0]
            datos["vacia"] = {**vacia, "producto_id": str(vacia_id)}       # para corregirla después
        return preparar_silobolsa(
            hoy=hoy, fecha=_fecha(datos), nombre=datos.get("nombre"), cultivo_id=_uuid(datos.get("cultivo_id")),
            toneladas=datos.get("toneladas"), lote_id=_uuid(datos.get("lote_id")), variedad=datos.get("variedad"),
            humedad=datos.get("humedad"), lote_origen_id=_uuid(datos.get("origen_id")),
            vacia_id=vacia_id)
