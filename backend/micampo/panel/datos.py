"""Lectura de los datos que manda el panel (docs/api-panel.md, "Reglas comunes").

Los números NUMERIC viajan como texto (nunca como número de JSON); las fechas como AAAA-MM-DD; los ids como UUID.
"""
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones.iva import Iva
from micampo.operaciones.ubicacion import Ubicacion, preparar_ubicacion

_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def objeto(cuerpo, opcional: bool = False) -> dict:
    if cuerpo is None and opcional:
        return {}
    if not isinstance(cuerpo, dict):
        raise ErrorValidacion("El pedido no es válido.")
    return cuerpo


def fecha(valor, campo: str) -> date:
    if not isinstance(valor, str) or not _FECHA.match(valor):
        raise ErrorValidacion("La fecha tiene que ser AAAA-MM-DD.", campo)
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise ErrorValidacion("Esa fecha no existe.", campo) from None


def fecha_requerida(datos: dict, campo: str = "fecha") -> date:
    if datos.get(campo) is None:
        raise ErrorValidacion("Falta la fecha.", campo)
    return fecha(datos[campo], campo)


def uuid_de(valor: str) -> UUID:
    """Un id de la ruta: si no es un UUID, es que no existe (404)."""
    try:
        return UUID(valor)
    except (ValueError, TypeError, AttributeError):
        raise NoExiste("No existe.") from None


def referencia(valor, campo: str, no_existe: str) -> UUID | None:
    """Un id dentro del cuerpo (por ejemplo lote_id): si no es un UUID, el dato no es válido (422)."""
    if valor is None:
        return None
    if not isinstance(valor, str):
        raise ErrorValidacion(no_existe, campo)
    try:
        return UUID(valor)
    except ValueError:
        raise ErrorValidacion(no_existe, campo) from None


def lista_de_ids(valor, campo: str, no_existe: str) -> list[UUID] | None:
    """Una lista de ids del cuerpo; None si no vino."""
    if valor is None:
        return None
    if not isinstance(valor, list) or any(v is None for v in valor):
        raise ErrorValidacion("El pedido no es válido.", campo)
    return [referencia(v, campo, no_existe) for v in valor]


def numero_texto(valor, campo: str, nombre: str):
    """Un NUMERIC del cuerpo: texto o nada. Como número de JSON se rechaza, para no pasar por coma flotante.
    `nombre` con artículo ("las ha", "el valor"). Devuelve el texto tal cual; la operación lo valida."""
    if valor is None or isinstance(valor, str):
        return valor
    plural = nombre.startswith(("las ", "los "))
    raise ErrorValidacion(f"{nombre[:1].upper()}{nombre[1:]} tiene{'n' if plural else ''} que ir como texto, "
                          "por ejemplo \"12.5\".", campo)


def numero_json(valor: Decimal | None) -> str | None:
    """Un NUMERIC para la respuesta: texto con punto decimal y sin ceros de más ("120", "85.5")."""
    return None if valor is None else f"{valor.normalize():f}"


def leer_ubicacion(valor) -> Ubicacion | None:
    """Ubicación opcional en el cuerpo. Null la saca."""
    if valor is None:
        return None
    if not isinstance(valor, dict):
        raise ErrorValidacion("El pedido no es válido.", "ubicacion")
    return preparar_ubicacion(*(numero_texto(valor.get(que), "ubicacion", f"la {que}") for que in ("latitud", "longitud")))


def ubicacion_json(punto: Ubicacion | None) -> dict | None:
    return {"latitud": numero_json(punto.latitud), "longitud": numero_json(punto.longitud)} if punto else None


def texto_o_nada(valor, campo: str, nombre: str) -> str | None:
    if valor is not None and not isinstance(valor, str):
        raise ErrorValidacion(f"{nombre[:1].upper()}{nombre[1:]} tiene que ser un texto.", campo)
    return valor


def booleano(valor, campo: str) -> bool:
    if valor is None:
        return False
    if not isinstance(valor, bool):
        raise ErrorValidacion("Tiene que ser sí o no.", campo)
    return valor


def _suma(a: Decimal | None, b: Decimal | None) -> str | None:
    return None if a is None or b is None else str(a + b)


def iva_json(iva: Iva, **costos: Decimal | None) -> dict:
    """El IVA de una respuesta: una línea por alícuota. Con `usd` y `ars`, el costo sin IVA, también el total con IVA: solo en
    las compras. En el gasto de un lote va aparte y no se suma."""
    r = {"lineas": [{"alicuota": f"{x.alicuota.normalize():f}", "base_usd": _texto(x.base_usd), "iva_usd": _texto(x.iva_usd),
                     "base_ars": _texto(x.base_ars), "iva_ars": _texto(x.iva_ars)} for x in iva.lineas],
         "iva_usd": _texto(iva.sumar("iva_usd"))}
    for moneda, costo in costos.items():
        r[f"costo_{moneda}"] = _texto(costo)
        r[f"total_{moneda}"] = _suma(costo, iva.sumar(f"iva_{moneda}"))
    return r


def _texto(valor: Decimal | None) -> str | None:
    return None if valor is None else str(valor)
