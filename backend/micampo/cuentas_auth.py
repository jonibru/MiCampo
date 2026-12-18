"""Cuentas de Supabase Auth para el alta (RF-23, RNF-19). El único lugar que usa la clave secreta de Supabase.

El registro público está cerrado en Supabase: solo el backend crea cuentas, después de validar el código de
invitación. Para eso hace falta la clave secreta, que saltea todas las reglas de acceso. Por eso (RNF-16):

- se usa solo acá, y solo para crear una cuenta o deshacer la que se acaba de crear;
- los datos de los establecimientos se siguen leyendo y escribiendo con el rol micampo_app, que no saltea RLS;
- nunca va en un error ni en un log, ni tampoco la contraseña ni el cuerpo de la respuesta de Auth.
"""
import json
import logging
import urllib.error
import urllib.request
from typing import Protocol
from uuid import UUID

log = logging.getLogger(__name__)

MARCA = {"micampo": "alta"}       # app_metadata: la reconoce app.cuenta_huerfana


class ErrorCuentas(Exception):
    """Auth no pudo: caído, sin red o una respuesta inesperada. Solo el estado HTTP, si lo hubo."""


class EmailEnUso(ErrorCuentas):
    pass


class ClaveRechazada(ErrorCuentas):
    """Auth no acepta la contraseña (corta, o de una lista de filtradas)."""


class Cuentas(Protocol):
    def crear(self, id_: UUID, email: str, clave: str) -> None:
        """Crea la cuenta con ese id. El id lo elige quien llama: así se puede borrar aunque se corte la respuesta."""
        ...

    def borrar(self, id_: UUID) -> None:
        """Borra la cuenta. Si no existe, no hace nada."""
        ...


class CuentasSupabase:
    def __init__(self, url: str, clave_secreta: str, timeout: float = 10.0):
        self._url = url.rstrip("/") + "/auth/v1/admin/users"
        self._clave = clave_secreta
        self._timeout = timeout

    def _pedir(self, metodo: str, url: str, cuerpo: dict | None = None) -> tuple[int, dict]:
        pedido = urllib.request.Request(url, method=metodo,
                                        data=json.dumps(cuerpo).encode() if cuerpo is not None else None,
                                        headers={"apikey": self._clave, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=self._timeout) as r:
                estado, crudo = r.status, r.read()
        except urllib.error.HTTPError as e:
            estado, crudo = e.code, e.read()
        except OSError as e:                       # sin red, tiempo agotado
            raise ErrorCuentas(f"Auth no responde ({type(e).__name__})") from None
        try:
            datos = json.loads(crudo)
        except ValueError:
            datos = {}
        return estado, datos if isinstance(datos, dict) else {}

    def crear(self, id_: UUID, email: str, clave: str) -> None:
        # email_confirm: por ahora el email no se confirma (decisión del 18/12/2026).
        estado, datos = self._pedir("POST", self._url, {"id": str(id_), "email": email, "password": clave,
                                                        "email_confirm": True, "app_metadata": MARCA})
        if estado in (200, 201):
            if datos.get("id") != str(id_):
                raise ErrorCuentas("Auth creó la cuenta con otro id")
            return
        codigo = datos.get("error_code")
        if codigo in ("email_exists", "user_already_exists"):
            raise EmailEnUso()
        if codigo == "weak_password":
            raise ClaveRechazada()
        raise ErrorCuentas(f"Auth no creó la cuenta (HTTP {estado})")

    def borrar(self, id_: UUID) -> None:
        estado, _ = self._pedir("DELETE", f"{self._url}/{id_}")
        if estado not in (200, 204, 404):
            raise ErrorCuentas(f"Auth no borró la cuenta (HTTP {estado})")
