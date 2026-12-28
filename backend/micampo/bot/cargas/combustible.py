"""Cargas de gasoil por el bot (RF-45, RN-01, RN-16, RN-32; RB-07, RB-08, RB-18, RB-25).

"Compré 5000 litros de gasoil" y "hoy trajeron 2000 litros" son dos cosas (decisión del 23/12/2026): la compra suma a
favor y lo que traen se descuenta. Las reglas son las del panel (preparar_combustible y cargar_combustible); acá se
arma el borrador y se pregunta lo que falta.

Datos del borrador: {"movimiento", "fecha", "fecha_dicha", "litros", "precio_litro", "total", "moneda", "proveedor",
"iva": "incluido" | "aparte" | None} y, solo si el precio no se dijo por litro, "precio_mil_litros" (lo dicho por los mil litros:
"precio_litro" ya va dividido) o "precio_dudoso": true (por el tambor u otra cosa: no se adivina, se pregunta);
importes como texto, moneda "ARS", "USD" o None (pesos, como en el panel) y movimiento uno de TIPOS. Si no queda claro
si lo compró o se lo trajeron, se pregunta con botones: nunca se supone. Los borradores de antes no lo traen.

El precio es opcional (decisión del 21/12/2026) y va con la compra: por litro o el total, uno de los dos. Si no se dice,
no se pregunta ni se completa con el de otra carga. Es una nota: no suma a ningún costo, porque el precio de cada labor
ya incluye el gasoil (RN-11), y la confirmación lo aclara. Se toma con el IVA adentro, como en el surtidor, salvo que se diga
«más IVA» (pedido del 26/12/2026); la confirmación lo separa solo si el establecimiento tiene prendido el IVA.

Antes del Sí la carga se hace de verdad en un punto de guardado y se deshace, como la revisión de la labor: así un
error de la base (todavía no hay tipo de cambio) aparece antes de confirmar, quien ve costos ve el total en US$ y se
dice cuánto queda a favor. Si trajeron más de lo comprado se avisa y se carga igual (RN-32). Al encargado sin costos se
le repite solo lo que dijo, nunca lo calculado (RB-18; decisión del 6/12/2026); los litros a favor los ve igual.
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas.comun import a_decimal, a_texto, del_borrador, fmt_numero, fmt_plata, iva_dicho, lineas_iva, numero_suelto
from micampo.bot.textos import LA_CARGO, normalizar
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.combustible import (TIPOS, anular_combustible, cargar_combustible, obtener_combustible,
                                             preparar_combustible, saldo_combustible)
from micampo.operaciones.comun import ve_costos

_LITROS = r"\b(?:son|fueron|trajeron|cargaron|litros?|lts?|l|de|gasoil|gasoleo)\b"
_PRECIO = r"\b(?:a|el|la|por|litro|lt|l|pesos|peso|dolares|dolar|usd|us|son|fueron|total|de|en)\b"
_SIN_PRECIO = re.compile(r"\b(sin (el )?precio|(sac\w*|borr\w*|quit\w*) el precio)\b")
NOTA_PRECIO = "El precio queda como nota: no suma a los costos."
COMPRA_O_ENTREGA = "¿Los compraste o te los trajeron?"
PRECIO_EN_ENTREGA = "Me dijiste un precio, y el precio va con la compra."
PRECIO_DUDOSO = "No me quedó claro si el precio es por litro."
SIN_EL_PRECIO = "El precio se anota con la compra: acá no va."
BOTONES = [("compra", "Los compré"), ("entrega", "Me los trajeron"), ("compra_entregada", "Las dos cosas")]
_TITULO = {"compra": "Compra de gasoil", "entrega": "Gasoil que trajeron",
           "compra_entregada": "Gasoil comprado y traído"}
_CAMPO_DEL_ERROR = {"litros": "litros", "precio_litro": "precio", "importe_total": "precio", "fecha": "fecha"}

# «Los compré», «me los trajeron»: la respuesta a la pregunta, sin el modelo. Con un número, un «no» o un «todavía»
# («los compré pero no los trajeron») la lee el modelo.
_COMPRA = re.compile(r"\bcompr\w+")
_ENTREGA = re.compile(r"\b(?:traj\w+|traid\w+|lleg\w+|retir\w+|entreg\w+|descarg\w+)")
# Lo que ya trajeron de una compra, con otros litros: «compré 60.000 litros, me trajeron 15.000 nomás» (27/12/2026).
_TRAJERON_PARTE = re.compile(
    r"(?P<no>\bno\s+(?:(?:me|nos|los|lo)\s+)*)?\b(?:trajeron|trajo|llegaron|entregaron|descargaron)\s+"
    r"(?:(?:solo|solamente|ya|nada m[aá]s(?: que)?|nom[aá]s|unos|apenas)\s+)*(?P<n>\d[\d.,]*(?<=\d))(?![\d%/])(?P<mil>\s*mil\b)?"
    r"(?=[\s.,;]*(?:$|(?:litros?|lts?|l|de (?:los|esos|eso)|nom[aá]s|solo|solamente|nada m[aá]s|ayer|hoy|el|y)\b))",
    re.IGNORECASE)
_LAS_DOS = re.compile(r"\b(?:(?:las|los) dos(?! mil)|ambas|ambos)\b")
_DUDOSO = re.compile(r"\d|\b(?:no|todavia|falta\w*|pero|parte|mitad)\b")


def _moneda(valor) -> str | None:
    return valor if valor in ("ARS", "USD") else None


def _fecha(datos: dict) -> date | None:
    return date.fromisoformat(datos["fecha"]) if datos.get("fecha") else None


def _movimiento(valor) -> str | None:
    return valor if valor in TIPOS else None


def _movimiento_dicho(texto: str) -> str | None:
    t = normalizar(texto)
    if _LAS_DOS.search(t):
        return "compra_entregada"
    if _DUDOSO.search(t):
        return None
    compra, entrega = bool(_COMPRA.search(t)), bool(_ENTREGA.search(t))
    return "compra_entregada" if compra and entrega else "compra" if compra else "entrega" if entrega else None


def _con_precio(datos: dict, precio, total, por: str | None) -> dict:
    """El borrador con ese precio en lugar del que tenía. «1200 los mil litros» son 1,2 el litro."""
    nuevos = {k: v for k, v in datos.items() if k not in ("precio_mil_litros", "precio_dudoso")}
    nuevos.update(precio_litro=a_texto(precio), total=a_texto(total))
    if nuevos["precio_litro"] is not None and por == "mil_litros":
        nuevos.update(precio_mil_litros=nuevos["precio_litro"], precio_litro=a_texto(a_decimal(precio) / 1000))
    elif nuevos["precio_litro"] is not None and por == "otra":
        nuevos.update(precio_dudoso=True, precio_litro=None)
    return nuevos


def _por_cuanto(datos: dict, precio, por: str | None) -> str | None:
    """Por cuánto gasoil es un precio corregido sin aclararlo. Si venía por los mil litros, «no, a 1250» sigue siéndolo y
    «no, a 1,3» es por litro: el que quede cerca del de antes. Si no queda cerca de ninguno, se pregunta."""
    mil, nuevo = del_borrador(datos.get("precio_mil_litros")), a_decimal(precio)
    if por is not None or mil is None or nuevo is None:
        return por
    def cerca(de: Decimal) -> bool:
        return de / 10 < nuevo < de * 10
    return "mil_litros" if cerca(mil) else "litro" if cerca(mil / 1000) else "otra"


def _con_movimiento(datos: dict, movimiento: str) -> dict:
    """Lo que trajeron no lleva precio: si había uno, se saca y la confirmación lo dice."""
    con_precio = (datos.get("precio_litro") is not None or datos.get("total") is not None
                  or bool(datos.get("precio_dudoso")))
    nuevos = {**datos, "movimiento": movimiento}
    nuevos.pop("sin_el_precio", None)
    if movimiento == "entrega" and con_precio:
        nuevos = {**_con_precio(nuevos, None, None, None), "moneda": None, "sin_el_precio": True}
    return nuevos


@dataclass
class _Saldo:
    """Los litros a favor antes de la carga y lo que esta suma o resta."""
    antes: Decimal
    neto: Decimal


def _l(litros: Decimal) -> str:
    return f"{fmt_numero(abs(litros))} l"


def _linea_saldo(movimiento: str, saldo: _Saldo) -> str | None:
    """Cuánto queda a favor con esta carga, o el aviso si trajeron más de lo comprado (RN-32)."""
    antes, queda = saldo.antes, saldo.antes + saldo.neto
    if movimiento == "compra_entregada":
        return f"Seguís con {_l(queda)} a favor." if queda > 0 else None
    if movimiento == "compra":
        if queda > 0:
            return f"Con esta compra tenés {_l(queda)} a favor."
        if queda == 0:
            return "Con esta compra no te queda nada a favor: ya te la trajeron toda."
        return f"Ojo: aun con esta compra, trajeron {_l(queda)} de más. Fijate si falta cargar otra."
    if queda > 0:
        return f"Te quedan {_l(queda)} a favor."
    if queda == 0:
        return "No te queda nada a favor."
    if antes > 0:
        return f"Ojo: tenías {_l(antes)} a favor, son {_l(queda)} de más. Fijate si falta cargar una compra."
    if antes == 0:
        return "Ojo: no tenías gasoil a favor. Fijate si falta cargar una compra."
    return f"Ojo: con esto ya son {_l(queda)} que trajeron de más. Fijate si falta cargar una compra."


class Combustible:
    tipo = "combustible"
    tabla = "combustible"
    nombre = "el gasoil"
    titulo = "gasoil"
    ejemplo_correccion = "«fueron 4000 litros», «no, me los trajeron» o «fue ayer»"
    campos_si_no = frozenset()

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        datos = {"movimiento": _movimiento(extraido.get("movimiento")),
                 "fecha": fecha.isoformat() if fecha else None, "fecha_dicha": fecha_dicha,
                 "litros": a_texto(extraido.get("litros")), "moneda": _moneda(extraido.get("moneda")),
                 "proveedor": extraido.get("proveedor") or None, "iva": iva_dicho(extraido.get("iva"))}
        return _con_precio(datos, extraido.get("precio_litro"), extraido.get("total"), extraido.get("precio_por"))

    def entrega_aparte(self, datos: dict, texto: str) -> dict | None:
        """La entrega que se dijo junto con la compra y quedó afuera del borrador, como otra carga: se muestra y se
        confirma con la compra. Solo si son menos litros que los comprados; si no, no se adivina."""
        litros = del_borrador(datos.get("litros"))
        partes = list(_TRAJERON_PARTE.finditer(texto))
        if datos.get("movimiento") != "compra" or litros is None or len(partes) != 1 or partes[0]["no"]:
            return None
        trajeron = a_decimal(partes[0]["n"])
        if trajeron is not None and partes[0]["mil"]:
            trajeron *= 1000
        if trajeron is None or not 0 < trajeron < litros:
            return None
        return {"movimiento": "entrega", "fecha": datos["fecha"], "fecha_dicha": datos["fecha_dicha"],
                "litros": a_texto(trajeron), "moneda": None, "proveedor": datos.get("proveedor"), "iva": None,
                "precio_litro": None, "total": None}

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        nuevos = dict(datos)
        # «No, me los trajeron»: vale para lo que ya estaba; un precio dicho junto con eso se vuelve a preguntar.
        if _movimiento(extraido.get("movimiento")):
            nuevos = _con_movimiento(nuevos, extraido["movimiento"])
        if extraido.get("proveedor"):
            nuevos["proveedor"] = extraido["proveedor"]
        if extraido.get("litros") is not None:
            nuevos["litros"] = a_texto(extraido["litros"])
        # Un precio nuevo reemplaza al anterior, sea por litro o total. El modelo puede repetir el del borrador.
        por = _por_cuanto(datos, extraido.get("precio_litro"), extraido.get("precio_por"))
        dicho = _con_precio({}, extraido.get("precio_litro"), extraido.get("total"), por)
        precio, total = dicho["precio_litro"], dicho["total"]
        if dicho.get("precio_dudoso") or (precio is not None
                                          and del_borrador(precio) != del_borrador(datos.get("precio_litro"))):
            nuevos = _con_precio(nuevos, extraido["precio_litro"], None, por)
        elif precio is None and total is not None and del_borrador(total) != del_borrador(datos.get("total")):
            nuevos = _con_precio(nuevos, None, extraido["total"], None)
        if nuevos.get("precio_litro") is not None or nuevos.get("total") is not None or nuevos.get("precio_dudoso"):
            nuevos.pop("sin_el_precio", None)
        if _moneda(extraido.get("moneda")):
            nuevos["moneda"] = extraido["moneda"]
        if iva_dicho(extraido.get("iva")):
            nuevos["iva"] = extraido["iva"]
        if _SIN_PRECIO.search(normalizar(texto)):
            nuevos = {**_con_precio(nuevos, None, None, None), "moneda": None}
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            nuevos["fecha_dicha"] = extraido["fecha_dicha"]
            nuevos["fecha"] = fecha.isoformat() if fecha else None
        cambios = [{"campo": c, "antes": datos.get(c), "despues": nuevos.get(c)}
                   for c in ("movimiento", "fecha", "litros", "precio_litro", "total", "moneda", "proveedor", "iva")
                   if nuevos.get(c) != datos.get(c)]
        return nuevos, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**datos, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        if campo == "litros":
            n = numero_suelto(texto, _LITROS)
            return {**datos, "litros": a_texto(n)} if n is not None else None
        if campo == "movimiento":
            movimiento = _movimiento_dicho(texto)
            return _con_movimiento(datos, movimiento) if movimiento else None
        if campo == "precio" and _SIN_PRECIO.search(normalizar(texto)):
            return {**_con_precio(datos, None, None, None), "moneda": None}
        if campo == "precio":
            # "2050" o "a 2050 el litro" es por litro; "total 10.250.000" es el total. "dólares" o "US$", en dólares.
            n = numero_suelto(texto.replace("US$", " usd ").replace("u$s", " usd ").replace("$", " "), _PRECIO)
            if n is None:
                return None
            t = normalizar(texto)
            moneda = "USD" if re.search(r"\b(dolares|dolar|usd|us|u s)\b", t) or "US$" in texto else (
                "ARS" if re.search(r"\bpesos?\b", t) else datos.get("moneda"))
            total = re.search(r"\b(total|en total)\b", t) is not None
            return {**_con_precio(datos, None if total else n, n if total else None, None), "moneda": moneda}
        return None

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if datos.get("litros") is None:
            return Revision(falta="litros")
        movimiento = _movimiento(datos.get("movimiento"))
        if movimiento is None or (movimiento == "entrega" and (self._precio(datos) or datos.get("precio_dudoso"))):
            return Revision(falta="movimiento", error=PRECIO_EN_ENTREGA if movimiento else None, opciones=BOTONES)
        if datos.get("precio_dudoso"):
            return Revision(falta="precio", error=PRECIO_DUDOSO)
        try:
            preparado = self._preparar(datos, hoy)
            antes = saldo_combustible(conn).a_favor
            # Lo que pasaría al guardar, sin guardar: se carga en un punto de guardado y se deshace.
            resultado = []
            with conn.transaction() as punto:
                cargado = obtener_combustible(conn, cargar_combustible(conn, preparado))
                resultado.append(cargado)
                raise psycopg.Rollback(punto)
        except ErrorValidacion as e:
            return Revision(falta=_CAMPO_DEL_ERROR.get(e.campo, "precio"), error=str(e))
        cargado = resultado[0]
        detalle = []
        if cargado.iva is not None:
            linea = cargado.iva.lineas[0]
            detalle = [f"IVA: {'incluido en ese precio' if cargado.precio_con_iva else 'aparte, ese precio es sin IVA'}.",
                       *lineas_iva(cargado.iva, linea.base_usd, linea.base_ars)]
        elif cargado.total_usd is not None and ve_costos(conn):   # RB-18: lo calculado, solo para quien ve costos
            en_usd = f"US$ {fmt_numero(cargado.total_usd)}"
            if datos.get("precio_litro") is not None:
                total = fmt_plata(cargado.importe_total, cargado.moneda)
                detalle.append(f"Total: {total}" + (f" ({en_usd})." if cargado.moneda == "ARS" else "."))
            elif cargado.moneda == "ARS":
                detalle.append(f"En dólares: {en_usd}.")
        neto = {"compra": cargado.litros, "entrega": -cargado.litros}.get(movimiento, Decimal(0))
        return Revision(detalle=detalle, hecho=_Saldo(antes, neto))

    @staticmethod
    def acumular(revisiones: list[Revision]) -> None:
        """Varias cargas de gasoil en un mismo mensaje («compré 5000 y ya trajeron 2000»): cada una se revisó sin las
        otras, así que el saldo va una sola vez, en la última y con todas sumadas."""
        antes = revisiones[0].hecho.antes
        netos = [r.hecho.neto for r in revisiones]
        for r in revisiones[:-1]:
            r.hecho = None
        revisiones[-1].hecho = _Saldo(antes + sum(netos[:-1]), netos[-1])

    def pregunta(self, datos: dict, revision: Revision) -> str:
        if revision.falta == "fecha":
            texto = "¿Qué día fue la carga de gasoil? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif revision.falta == "litros":
            texto = "¿Cuántos litros de gasoil?"
        elif revision.falta == "movimiento":
            texto = COMPRA_O_ENTREGA
        else:
            texto = ("¿A cuánto el litro? Si tenés el total de la factura, decime «total» y el importe. "
                     "Va en pesos, salvo que digas dólares. Si no lo sabés, decime «sin precio».")
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        precio = self._precio(datos)
        lineas = [f"{_TITULO[datos['movimiento']]}: {self._cuanto(datos)}."] + nota_fecha(datos)
        lineas += [f"Proveedor: {datos['proveedor']}."] if datos.get("proveedor") else []
        lineas += [f"{precio}.", *revision.detalle, NOTA_PRECIO] if precio else []
        lineas += [SIN_EL_PRECIO] if datos.get("sin_el_precio") else []
        saldo = _linea_saldo(datos["movimiento"], revision.hecho) if revision.hecho else None
        lineas += [saldo] if saldo else []
        lineas += revision.avisos
        return "\n".join(lineas + [LA_CARGO])

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        return cargar_combustible(conn, self._preparar(datos, hoy))

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        anular_combustible(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        """«compra de 5.000 litros el jueves 3/12/2026», «trajeron 5.000 litros el…». Las cargas de antes del 23/12/2026
        no dicen cuál fue: solo los litros."""
        movimiento = _movimiento(datos.get("movimiento"))
        if movimiento is None:
            return self._cuanto(datos)
        if movimiento == "entrega":
            return f"trajeron {self._cuanto(datos)}"
        return "compra de " + (self._cuanto(datos, ", ya traídos,") if movimiento == "compra_entregada"
                               else self._cuanto(datos))

    # ----------------------------------------------------------------------------------------------------------

    @staticmethod
    def _cuanto(datos: dict, aclaracion: str = "") -> str:
        litros = f"{fmt_numero(datos['litros'])} litros" if datos.get("litros") else "? litros"
        fecha = formatear_fecha(_fecha(datos)) if datos.get("fecha") else "fecha sin definir"
        return f"{litros}{aclaracion} el {fecha}"

    def _preparar(self, datos: dict, hoy: date):
        return preparar_combustible(hoy=hoy, tipo=datos.get("movimiento"), fecha=_fecha(datos),
                                    litros=datos.get("litros"), precio_litro=datos.get("precio_litro"),
                                    total=datos.get("total"), moneda=datos.get("moneda"),
                                    proveedor=datos.get("proveedor"), con_iva=datos.get("iva") != "aparte")

    def _precio(self, datos: dict) -> str | None:
        """Lo que dijo la persona, en su moneda (también al encargado sin costos: es su dato)."""
        moneda = datos.get("moneda") or "ARS"
        if datos.get("precio_litro") is not None:
            dicho = datos.get("precio_mil_litros")
            return f"Precio: {fmt_plata(datos['precio_litro'], moneda)} el litro" + (
                f" ({fmt_plata(dicho, moneda)} los mil litros)" if dicho is not None else "")
        if datos.get("total") is not None:
            return f"Total de la factura: {fmt_plata(datos['total'], moneda)}"
        return None
