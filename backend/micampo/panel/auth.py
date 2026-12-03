"""Verificación del token de Supabase Auth que manda el panel (RNF-16).

Supabase firma los tokens de acceso con una clave asimétrica (ES256 o RS256, publicada en su JWKS) o, en proyectos
viejos, con un secreto compartido (HS256). Se aceptan los dos, cada uno solo con sus algoritmos, para que un token
no pueda elegir cómo se lo verifica. Se exige vencimiento, audiencia "authenticated" y, si se conoce, el emisor.
"""
import logging
from uuid import UUID

import jwt

log = logging.getLogger(__name__)

ASIMETRICOS = ["ES256", "RS256"]


class AuthNoDisponible(Exception):
    """No se pudo consultar el JWKS de Supabase: es una falla del servicio, no de la sesión."""


class VerificadorTokens:
    def __init__(self, supabase_url: str | None = None, secreto_hs256: str | None = None,
                 clave_publica=None, emisor: str | None = None):
        """supabase_url: la del proyecto (de ahí salen el JWKS y el emisor). clave_publica: para tests, en lugar del
        JWKS."""
        base = supabase_url.rstrip("/") if supabase_url else None
        self.emisor = emisor or (base + "/auth/v1" if base else None)
        self.secreto = secreto_hs256 or None
        self.clave_publica = clave_publica
        self.jwks = jwt.PyJWKClient(base + "/auth/v1/.well-known/jwks.json", cache_keys=True, timeout=5) if base else None
        if not (self.secreto or self.clave_publica or self.jwks):
            log.warning("sin SUPABASE_URL ni SUPABASE_JWT_SECRET: el panel no va a poder entrar")

    def auth_user_id(self, token: str | None) -> UUID | None:
        """El id de la cuenta de Supabase Auth, o None si el token no sirve (sin explicar por qué a quien llama).
        Si el JWKS no responde, AuthNoDisponible."""
        if not token:
            return None
        try:
            alg = jwt.get_unverified_header(token).get("alg")
            if alg == "HS256" and self.secreto:
                clave, algoritmos = self.secreto, ["HS256"]
            elif alg in ASIMETRICOS and self.clave_publica is not None:
                clave, algoritmos = self.clave_publica, ASIMETRICOS
            elif alg in ASIMETRICOS and self.jwks is not None:
                clave, algoritmos = self.jwks.get_signing_key_from_jwt(token).key, ASIMETRICOS
            else:
                return None
            datos = jwt.decode(
                token, clave, algorithms=algoritmos, audience="authenticated", issuer=self.emisor,
                options={"require": ["exp", "sub", "aud"], "verify_iss": self.emisor is not None},
                leeway=10,
            )
            return UUID(datos["sub"])
        except jwt.PyJWKClientConnectionError:
            log.exception("el JWKS de Supabase no responde")
            raise AuthNoDisponible() from None
        except (jwt.PyJWTError, ValueError, TypeError, KeyError):
            return None
