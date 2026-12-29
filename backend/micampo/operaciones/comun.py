"""Piezas comunes de las operaciones: números, textos, errores de la base y qué puede ver cada rol.

Las reglas de negocio que ya hace la base (ciclos, costos, stock, permisos) no se repiten acá: se llama a la base y
su mensaje se pasa a la persona tal cual. Acá solo se revisa la forma de los datos antes de mandarlos.
"""
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional


def numero(valor, campo: str, nombre: str, *, positivo: bool = True, cero: bool = False,
           maximo: Decimal | None = None) -> Decimal:
    """Un número de una carga (texto con coma o punto, o número). Finito; positivo salvo que se acepte el cero.

    `nombre` con su artículo ("el precio", "las ha"): los mensajes concuerdan en número."""
    plural = nombre.startswith(("las ", "los "))
    n_ = "n" if plural else ""
    Nombre = nombre[:1].upper() + nombre[1:]
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ErrorValidacion(f"Falta{n_} {nombre}.", campo)
    if isinstance(valor, bool):
        raise ErrorValidacion(f"{Nombre} tiene{n_} que ser un número.", campo)
    try:
        n = Decimal(str(valor).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise ErrorValidacion(f"{Nombre} tiene{n_} que ser un número.", campo) from None
    if not n.is_finite():
        raise ErrorValidacion(f"{Nombre} tiene{n_} que ser un número.", campo)
    if positivo and n < 0:
        raise ErrorValidacion(f"{Nombre} no puede{n_} ser negativ{'a' if nombre.startswith('la') else 'o'}"
                              f"{'s' if plural else ''}.", campo)
    if positivo and n == 0 and not cero:
        raise ErrorValidacion(f"{Nombre} tiene{n_} que ser más que cero.", campo)
    if maximo is not None and n > maximo:
        raise ErrorValidacion(f"{Nombre} {'son' if plural else 'es'} demasiado grande{'s' if plural else ''}.", campo)
    return n + 0                                 # "-0" queda 0


def numero_opcional(valor, campo: str, nombre: str, **kw) -> Decimal | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    return numero(valor, campo, nombre, **kw)


def texto(valor, campo: str, nombre: str) -> str:
    """Un texto obligatorio (nombre de campo, de lote, de producto): con algún carácter visible."""
    if valor is not None and not isinstance(valor, str):
        raise ErrorValidacion(f"{nombre.capitalize()} tiene que ser un texto.", campo)
    limpio = texto_opcional(valor, campo)
    if limpio is None:
        raise ErrorValidacion(f"Falta {nombre}.", campo)
    return limpio


def numero_legible(valor, decimales: int = 2) -> str:
    """Como se lee acá: punto de miles y coma decimal, sin ceros de más (5.000 · 12,5 · 0,75)."""
    n = Decimal(valor).quantize(Decimal(1).scaleb(-decimales), ROUND_HALF_UP)
    entero, _, dec = f"{n:f}".partition(".")
    signo, entero = ("-", entero[1:]) if entero.startswith("-") else ("", entero)
    entero = f"{int(entero):,}".replace(",", ".")
    dec = dec.rstrip("0")
    return signo + entero + ("," + dec if dec else "")


def _decimal_legible(m: re.Match) -> str:
    entero, decimales = m.group(1), m.group(2).rstrip("0")
    return entero + ("," + decimales if decimales else "")


def _primera_mayuscula(mensaje: str) -> str:
    """El mensaje de la base listo para mostrar: con mayúscula y los números como se escriben acá (120, 12,5)."""
    mensaje = re.sub(r"\b(\d+)\.(\d+)\b", _decimal_legible, (mensaje or "").strip())
    mensaje = mensaje.replace("ciclo de en preparación", "ciclo en preparación")   # app.nombre_ciclo sin cultivo
    return mensaje[:1].upper() + mensaje[1:] if mensaje else "No se pudo guardar."


@contextmanager
def errores_de_la_base(*, duplicado: str | None = None, en_uso: str | None = None, no_existe: str = "No existe.",
                       campo: str | None = None, campo_duplicado: str | None = "nombre") -> Iterator[None]:
    """Pasa los errores de las reglas de la base a errores de la operación, con el mensaje de la base.

    Las reglas propias de la base (triggers y funciones del esquema app) avisan con un mensaje en español pensado
    para la persona y, a veces, una marca fija (hint) que va en `codigo`. Una restricción de tabla violada
    (constraint) no tiene un mensaje para mostrar: se avisa genérico. Después de cualquiera de estos errores la
    transacción queda abortada y quien llama la descarta.
    """
    try:
        yield
    except psycopg.errors.NumericValueOutOfRange:
        # Un número que pasó la validación pero, ya calculado (por ejemplo pasado a dólares), no entra en la base.
        raise ErrorValidacion("Algún número es demasiado grande.", campo) from None
    except psycopg.errors.UniqueViolation:
        raise ErrorValidacion(duplicado or "Eso ya está cargado.", campo_duplicado if duplicado else None) from None
    except psycopg.errors.ForeignKeyViolation as e:
        # Al borrar: el registro está en uso (RN-07). Al cargar: lo referido no existe o es de otro establecimiento.
        if en_uso and "update or delete" in (e.diag.message_primary or ""):
            raise ErrorValidacion(en_uso, codigo="en_uso") from None
        raise NoExiste(no_existe, campo) from None
    except psycopg.errors.InsufficientPrivilege as e:
        mensaje = e.diag.message_primary or ""
        if "row-level security" in mensaje or "permission denied" in mensaje:
            raise SinPermiso("No tenés permiso para hacer eso.") from None
        raise SinPermiso(_primera_mayuscula(mensaje).rstrip(".") + ".") from None
    except (psycopg.errors.CheckViolation, psycopg.errors.InvalidParameterValue,
            psycopg.errors.RaiseException) as e:
        if e.diag.constraint_name:
            raise ErrorValidacion("Algún dato no es válido.") from None
        mensaje = e.diag.message_primary or ""
        if mensaje.endswith("no existe"):
            raise NoExiste(_primera_mayuscula(mensaje) + ".", campo) from None
        raise ErrorValidacion(_con_punto(_primera_mayuscula(mensaje)), campo, codigo=e.diag.message_hint) from None


def _con_punto(mensaje: str) -> str:
    """Punto final, salvo que el mensaje ya termine en una pregunta ("¿terminaste de cosechar?")."""
    return mensaje if mensaje.endswith(("?", "!", ".")) else mensaje + "."


def fecha_pasada(fecha: date, hoy: date, que: str) -> date:
    """Una carga no lleva fecha futura (decisión del 4/12/2026). `que`: "de la labor", "de cierre"."""
    if not isinstance(fecha, date):
        raise ErrorValidacion("Falta la fecha.", "fecha")
    if fecha > hoy:
        raise ErrorValidacion(f"La fecha {que} no puede ser futura.", "fecha")
    return fecha


def ve_costos(conn: psycopg.Connection) -> bool:
    """RB-18: el dueño ve todo; el encargado, los costos solo si el dueño se los habilitó."""
    return conn.execute("select app.visibilidad()").fetchone()[0] in ("costos", "todo")


def ve_todo(conn: psycopg.Connection) -> bool:
    """RB-18: además de los costos, los márgenes. El dueño siempre; el encargado, si el dueño se lo habilitó."""
    return conn.execute("select app.visibilidad()").fetchone()[0] == "todo"


# Claves de las respuestas del panel que son importes (RB-18): se omiten para quien no ve costos.
CLAVES_DE_IMPORTES = frozenset({"costos", "costo_real", "precio_unitario_usd", "costo_usd", "pago_dia", "precio_usd",
                                "precio_pendiente", "moneda", "tipo_cambio", "precio_litro", "importe_total",
                                "total_usd", "precio_litro_usd", "costo_ha", "costo", "precio_unitario",
                                "monto_ars", "original", "precio_promedio_usd", "referencia_anterior_usd",
                                "precio_de_referencia", "precio_t", "precio_promedio_t", "precio_referencia_t",
                                "margen", "iva", "precio_con_iva", "precios_con_iva",
                                "precio_dicho_t", "precio_tipo_cambio", "comprador", "condicion"})
# De esos, los que ve solo quien ve todo: el margen y, de una venta de grano, el precio, el comprador y la condición.
CLAVES_DE_MARGEN = frozenset({"precio_t", "precio_dicho_t", "precio_tipo_cambio", "precio_promedio_t", "precio_referencia_t", "margen",
                              "comprador", "condicion"})


def sin_importes(valor):
    """La misma respuesta sin ningún importe, en cualquier nivel (para un reintento con la clave contra duplicados,
    cuando quien reintenta ya no puede ver costos)."""
    if isinstance(valor, dict):
        return {k: sin_importes(v) for k, v in _sin_nombrar_al_comprador(valor).items() if k not in CLAVES_DE_IMPORTES}
    if isinstance(valor, list):
        return [sin_importes(v) for v in valor]
    return valor


def _sin_nombrar_al_comprador(carga: dict) -> dict:
    """La frase de una venta de grano termina con el comprador (granos.que_fue)."""
    comprador, frase = carga.get("comprador"), carga.get("que_fue")
    return {**carga, "que_fue": frase.removesuffix(f" a {comprador}")} if comprador and frase else carga


def lo_que_ve(conn: psycopg.Connection, valor):
    """Una respuesta ya guardada, con lo que quien la pide puede ver hoy (RB-18). Lo del margen va en null, como en una
    respuesta nueva."""
    if ve_todo(conn):
        return valor
    return _sin_margen(valor) if ve_costos(conn) else sin_importes(valor)


def _sin_margen(valor):
    if isinstance(valor, dict):
        return {k: None if k in CLAVES_DE_MARGEN else _sin_margen(v) for k, v in _sin_nombrar_al_comprador(valor).items()}
    if isinstance(valor, list):
        return [_sin_margen(v) for v in valor]
    return valor


def es_dueno(conn: psycopg.Connection) -> bool:
    return conn.execute("select app.es_dueno()").fetchone()[0]
