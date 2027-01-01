"""Alta de la cuenta con código de invitación y verificación del teléfono (RF-23, RNF-04, RNF-19).

Supabase Auth y nuestra base no comparten transacción. El orden hace que nada quede a medias:

1. Se abre la transacción y la base gasta el código y crea usuario y establecimiento (app.abrir_alta). Acá saltan el
   código inválido y el email o el teléfono repetidos: todavía no se tocó Auth.
2. Con la transacción abierta se crea la cuenta de Auth, con un id elegido acá.
3. Se une al usuario (app.vincular_alta) y se confirma.

Si falla 2 o 3, la transacción se revierte (el código sigue sirviendo) y se borra la cuenta de Auth. Si el servidor se
apaga justo en el medio, la cuenta suelta se reconoce y se borra cuando la persona reintenta (app.cuenta_huerfana).
"""
import hashlib
import logging
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

import psycopg
from psycopg_pool import ConnectionPool

from micampo.cuentas_auth import ClaveRechazada, Cuentas, EmailEnUso
from micampo.db import transaccion
from micampo.operaciones import ErrorValidacion, texto_opcional
from micampo.operaciones.comun import texto

log = logging.getLogger(__name__)

# La versión del texto de frontend/src/terminos.ts. Si cambia el texto, cambian las dos (lo controla un test).
TERMINOS_VERSION = "2026-12-19"
# Sin 0/O, 1/I/L ni U/V: se dictan y se copian a mano.
ALFABETO = "23456789ABCDEFGHJKMNPQRSTWXYZ"
LARGO_CODIGO = 12
LARGO_NOMBRE = 80

CODIGO_INVALIDO = "Ese código no sirve: está mal escrito, ya se usó o venció. Revisalo o pedinos otro."
# No dicen de quién es el dato ni confirman que haya otra cuenta.
TELEFONO_NO_DISPONIBLE = "No podemos usar ese teléfono. Revisá el número o escribinos."
EMAIL_NO_DISPONIBLE = "No podemos usar ese email. Revisalo o escribinos."
CLAVE_FACIL = "Esa contraseña es fácil de adivinar. Probá con otra."

_EMAIL = re.compile(
    r'[^@\s,;<>".]+(?:\.[^@\s,;<>".]+)*@'
    r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}'
)


@dataclass(frozen=True)
class DatosAlta:
    codigo_hash: str
    nombre: str
    email: str
    telefono: str
    establecimiento: str
    clave: str = field(repr=False)


# Códigos ----------------------------------------------------------------------------------------------------------

def nuevo_codigo_invitacion() -> str:
    """XXXX-XXXX-XXXX al azar: unos 58 bits, imposible de adivinar por la API."""
    crudo = "".join(secrets.choice(ALFABETO) for _ in range(LARGO_CODIGO))
    return "-".join(crudo[i:i + 4] for i in range(0, LARGO_CODIGO, 4))


def hash_invitacion(codigo: str) -> str:
    """Sin guiones ni espacios y en mayúsculas: da igual cómo lo escriba la persona."""
    limpio = re.sub(r"[^0-9A-Z]", "", codigo.upper())
    return hashlib.sha256(limpio.encode()).hexdigest()


# Validación -------------------------------------------------------------------------------------------------------

def normalizar_telefono(valor) -> str:
    """El número como lo informa WhatsApp. Los celulares de Argentina van +54 9 + área + número, sin 0 ni 15; se
    aceptan escritos de cualquiera de las formas usuales. De otro país, con + y el código."""
    crudo = texto(valor, "telefono", "el teléfono")
    digitos = re.sub(r"[^0-9]", "", crudo)
    if not re.fullmatch(r"\+?[0-9\s().-]+", crudo) or not digitos:
        raise ErrorValidacion("El teléfono tiene que tener solo números.", "telefono")
    internacional = crudo.startswith("+") or digitos.startswith("00")
    digitos = digitos.removeprefix("00") if digitos.startswith("00") else digitos
    if internacional and not digitos.startswith("54"):
        if 8 <= len(digitos) <= 15 and digitos[0] != "0":
            return "+" + digitos
        raise ErrorValidacion("Ese teléfono no parece completo.", "telefono")
    if digitos.startswith("54") and (internacional or len(digitos) > 11):
        digitos = digitos[2:]
        if len(digitos) > 10:
            digitos = digitos.removeprefix("9")
    digitos = digitos.removeprefix("0")
    if len(digitos) == 12:                          # área + 15 + número: el área es 11 o tiene 3 o 4 cifras
        # Con más de una lectura posible no se adivina.
        areas = (2,) if digitos.startswith("11") else (3, 4)
        posibles = {digitos[:n] + digitos[n + 2:] for n in areas if digitos[n:n + 2] == "15"}
        if len(posibles) == 1:
            digitos = posibles.pop()
    if len(digitos) != 10:
        raise ErrorValidacion("Escribí el número con el código de área, sin 0 ni 15. Por ejemplo: 3735 123456.",
                              "telefono")
    return "+549" + digitos


def _nombre(valor, campo: str, nombre: str) -> str:
    limpio = texto(valor, campo, nombre)
    if len(limpio) > LARGO_NOMBRE:
        raise ErrorValidacion(f"{nombre[:1].upper()}{nombre[1:]} es demasiado largo.", campo)
    if campo == "nombre" and not any(c.isalpha() for c in limpio):
        raise ErrorValidacion("Escribí tu nombre con letras.", campo)
    if campo == "establecimiento" and not any(c.isalpha() or c in "0123456789" for c in limpio):
        raise ErrorValidacion("Incluí letras o números.", campo)
    return limpio


def validar_alta(datos: dict) -> DatosAlta:
    codigo = texto(datos.get("codigo"), "codigo", "el código de invitación")
    if not re.fullmatch(f"[{ALFABETO}]{{{LARGO_CODIGO}}}", re.sub(r"[\s-]", "", codigo).upper()):
        raise ErrorValidacion(CODIGO_INVALIDO, "codigo")
    establecimiento = _nombre(datos.get("establecimiento"), "establecimiento", "el nombre del establecimiento")
    nombre = _nombre(datos.get("nombre"), "nombre", "el nombre")
    telefono = normalizar_telefono(datos.get("telefono"))
    email = texto(datos.get("email"), "email", "el email").lower()
    if len(email) > 254 or not _EMAIL.fullmatch(email):
        raise ErrorValidacion("Ese email no parece completo.", "email")
    clave = datos.get("clave")
    if not isinstance(clave, str) or not texto_opcional(clave, "clave"):
        raise ErrorValidacion("Falta la contraseña.", "clave")
    if len(clave) < 8:
        raise ErrorValidacion("La contraseña tiene que tener 8 caracteres o más.", "clave")
    if len(clave.encode("utf-8", "replace")) > 72:            # lo máximo que usa Supabase Auth (bcrypt)
        raise ErrorValidacion("La contraseña es demasiado larga.", "clave")
    if datos.get("terminos_version") != TERMINOS_VERSION:     # leyó otro texto: no vale como aceptación de este
        raise ErrorValidacion("Los términos cambiaron. Cerrá y volvé a abrir la pantalla.", "terminos_version")
    return DatosAlta(hash_invitacion(codigo), nombre, email, telefono, establecimiento, clave)


# Alta -------------------------------------------------------------------------------------------------------------

def crear_cuenta(pool: ConnectionPool, cuentas: Cuentas, d: DatosAlta) -> UUID:
    """Crea la cuenta completa o nada. Devuelve el id del usuario."""
    auth_id = uuid4()
    en_auth = False
    try:
        with transaccion(pool, origen="panel") as conn:
            usuario = _abrir(conn, d)
            huerfana = conn.execute("select app.cuenta_huerfana(%s)", (d.email,)).fetchone()[0]
            if huerfana is not None:
                # El usuario nuevo ya tiene tomado este email en la base: no hay otra alta en curso que la esté usando.
                cuentas.borrar(huerfana)
            en_auth = True
            cuentas.crear(auth_id, d.email, d.clave)
            conn.execute("select app.vincular_alta(%s)", (auth_id,))
        return usuario
    except EmailEnUso:
        raise ErrorValidacion(EMAIL_NO_DISPONIBLE, "email") from None
    except ClaveRechazada:
        raise ErrorValidacion(CLAVE_FACIL, "clave") from None
    except Exception:
        if en_auth and _quedo_confirmada(pool, auth_id):
            return usuario                  # se cortó la respuesta del commit, pero el alta entró
        if en_auth:
            _borrar_cuenta(cuentas, auth_id)
        raise


def _abrir(conn: psycopg.Connection, d: DatosAlta) -> UUID:
    try:
        return conn.execute("select app.abrir_alta(%s, %s, %s, %s, %s, %s)",
                            (d.codigo_hash, d.nombre, d.email, d.telefono, d.establecimiento,
                             TERMINOS_VERSION)).fetchone()[0]
    except psycopg.errors.InvalidParameterValue as e:
        if e.diag.message_hint == "invitacion":
            raise ErrorValidacion(CODIGO_INVALIDO, "codigo") from None
        raise
    except psycopg.errors.UniqueViolation as e:
        if e.diag.constraint_name == "usuario_email_uk":
            raise ErrorValidacion(EMAIL_NO_DISPONIBLE, "email") from None
        raise ErrorValidacion(TELEFONO_NO_DISPONIBLE, "telefono") from None


def _quedo_confirmada(pool: ConnectionPool, auth_id: UUID) -> bool:
    """Si se cortó la conexión al confirmar, ¿entró igual? Si la base no responde, el error sigue y la cuenta no se
    borra: borrar la de un alta confirmada dejaría a la persona afuera, y una suelta se limpia en el próximo intento."""
    try:
        with transaccion(pool) as conn:
            return conn.execute("select app.usuario_por_auth(%s)", (auth_id,)).fetchone()[0] is not None
    except psycopg.Error as e:
        log.error("alta: no se pudo saber si quedó confirmada (%s)", type(e).__name__)
        raise


def _borrar_cuenta(cuentas: Cuentas, auth_id: UUID) -> None:
    try:
        cuentas.borrar(auth_id)
    except Exception as e:  # noqa: BLE001 - se limpia en el próximo intento con ese email
        log.error("alta: quedó una cuenta de Auth suelta, %s (%s)", auth_id, type(e).__name__)


# Teléfono ---------------------------------------------------------------------------------------------------------

def nuevo_codigo_telefono(conn: psycopg.Connection) -> tuple[str, datetime]:
    """Un código nuevo para el usuario de la sesión, que reemplaza al anterior. En la base queda su hash."""
    codigo = f"{secrets.randbelow(10**6):06d}"
    vence = conn.execute("select app.nuevo_codigo_telefono(%s)", (codigo,)).fetchone()[0]
    if vence is None:
        raise ErrorValidacion("Tu WhatsApp ya está activado.")
    return codigo, vence
