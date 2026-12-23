"""Controla que Northflank quede con el último merge a main y, si no lo armó solo, se lo pide.

Lo corre .github/workflows/publicar-backend.yml en cada push a main. Hace falta porque el 23/12/2026 un merge no llegó a
Northflank, que siguió con la versión anterior sin avisar, y el panel nuevo se rompía contra el backend viejo.

Qué versión corre lo dice /salud. Variables: COMMIT, BACKEND_URL, NORTHFLANK_SERVICIO (la dirección del servicio en la
API de Northflank) y NORTHFLANK_TOKEN. Sin el token solo controla: si Northflank arma solo, alcanza. Usa solo la
biblioteca estándar, así la acción no instala nada.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable

CADA = 10                 # segundos entre una mirada y otra
ESPERA_SOLO = 120         # lo que se le da para armar solo: un armado tarda poco más de un minuto
ESPERA_TOTAL = 10 * 60    # desde ahí, hasta darlo por fallado. Todo junto, menos que timeout-minutes de la acción


class NoPublicado(Exception):
    pass


def publicar(commit: str, *, version: Callable[[], str | None], punta: Callable[[], str], ahora: Callable[[], float],
             esperar: Callable[[float], None], armados: Callable[[], list[str]] | None,
             armar: Callable[[str], None] | None) -> str:
    """Devuelve qué pasó, o NoPublicado si el commit no llegó. version: el commit que corre. punta: el último de main.
    armados: los commits que Northflank ya armó o está armando. armar: le pide uno. Las dos nulas si no hay token."""
    def llega(segundos: int) -> bool:
        limite = ahora() + segundos
        while version() != commit:
            if ahora() >= limite:
                return False
            esperar(CADA)
        return True

    corto = commit[:7]
    if llega(ESPERA_SOLO):
        return f"Northflank publicó solo el commit {corto}."
    pedido, motivo = False, "Fijate en Northflank si el armado falló."
    try:
        ultimo = punta()
        if ultimo != commit:                      # una corrida vieja que se volvió a correr
            return f"No hay nada que publicar: main ya está en {ultimo[:7]}, posterior a {corto}."
        if armar is None or armados is None:
            motivo = "Falta el secret NORTHFLANK_TOKEN para pedírselo desde acá."
        elif commit not in armados():
            print(f"Northflank no armó solo el commit {corto}: se lo pido.", flush=True)
            armar(commit)
            pedido = True
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        motivo = _motivo(e)
        print(f"::warning::{motivo} Sigo esperando, por si lo publica solo.", flush=True)
    if llega(ESPERA_TOTAL):
        return f"El commit {corto} quedó publicado en Northflank{', armado a pedido' if pedido else ''}."
    corre = version()
    detalle = f"sigue corriendo {corre[:7]}" if corre else "el backend no dice qué versión corre"
    raise NoPublicado(f"El commit {corto} no quedó publicado: {detalle}. {motivo}")


def _motivo(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return f"Northflank rechazó el pedido ({e.code}): el secret NORTHFLANK_TOKEN venció o no tiene permiso."
        return f"Northflank contestó {e.code}."
    return f"No se le pudo pedir a Northflank ({type(e).__name__})."


def punta_de_main() -> str:
    r = subprocess.run(["git", "ls-remote", "origin", "refs/heads/main"], capture_output=True, text=True, check=True,
                       timeout=30)
    return r.stdout.split()[0]


def _pedir(url: str, token: str | None = None, cuerpo: dict | None = None) -> dict:
    cabeceras = {"User-Agent": "github-actions", "Content-Type": "application/json"}
    if token:
        cabeceras["Authorization"] = f"Bearer {token}"
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=datos, headers=cabeceras), timeout=10) as r:
        return json.load(r)


def main() -> int:
    commit, servicio = os.environ["COMMIT"], os.environ["NORTHFLANK_SERVICIO"]
    salud = os.environ["BACKEND_URL"].rstrip("/") + "/salud"
    token = os.environ.get("NORTHFLANK_TOKEN", "").strip() or None

    def version() -> str | None:
        try:
            return _pedir(salud).get("version")
        except urllib.error.HTTPError as e:       # 503: sin base, pero dice igual qué versión corre
            try:
                return json.load(e).get("version")
            except (ValueError, AttributeError):
                return None
        except (OSError, ValueError):             # reiniciándose o sin red: se vuelve a mirar
            return None

    def armados() -> list[str]:
        return [a.get("sha") for a in _pedir(f"{servicio}/build", token)["data"]["builds"]]

    def armar(sha: str) -> None:
        _pedir(f"{servicio}/build", token, {"sha": sha})

    try:
        print(publicar(commit, version=version, punta=punta_de_main, ahora=time.monotonic, esperar=time.sleep,
                       armados=armados if token else None, armar=armar if token else None))
        return 0
    except NoPublicado as e:
        print(f"::error::{e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
