"""Deja en Docker la imagen de Postgres de los tests antes de correrlos en CI (.github/workflows/pruebas.yml).

public.ecr.aws corta las descargas anónimas ("Data limit exceeded") y la corrida fallaba. Se usa, en orden: la copia
guardada en la caché de GitHub Actions y, si no hay, la descarga por el mismo digest desde varios registros.

Uso: python tests/preparar_imagen.py <archivo.tar de la caché>  |  --clave
"""
import os
import pathlib
import subprocess
import sys
import time

from base_prueba import DIGEST, ORIGENES, hay_imagen, imagen_disponible

VUELTAS = 3
ESPERA = 15  # segundos, multiplicados por el número de vuelta


def _docker(*args):
    # Sin capturar la salida: queda en el log de la corrida. El tope corta una descarga colgada.
    subprocess.run(["docker", *args], check=True, timeout=600)


def _intentar(*args):
    try:
        _docker(*args)
        return True
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        print(f"Falló `docker {' '.join(args)}`: {error}", flush=True)
        return False


def _cargar(archivo):
    if not archivo.exists() or not _intentar("load", "-i", str(archivo)):
        return False
    if any(hay_imagen(referencia) for referencia in (DIGEST, *ORIGENES)):
        return True
    print("::warning::La imagen de la caché quedó sin referencia por digest (¿cambió el almacén de Docker?).")
    return False


def _descargar():
    for vuelta in range(1, VUELTAS + 1):
        for origen in ORIGENES:
            if _intentar("pull", "--quiet", origen):
                return origen
        if vuelta < VUELTAS:
            time.sleep(ESPERA * vuelta)
    raise SystemExit(f"No se pudo bajar la imagen {DIGEST} de ningún registro.")


def preparar(archivo):
    archivo = pathlib.Path(archivo)
    # En una compu propia la imagen queda en Docker entre corridas: no hace falta ni copia ni caché.
    propia = os.environ.get("RUNNER_ENVIRONMENT") == "self-hosted"
    if propia and any(hay_imagen(referencia) for referencia in (DIGEST, *ORIGENES)):
        return imagen_disponible()
    if _cargar(archivo):
        referencia = imagen_disponible()
        print(f"Imagen tomada de la caché, sin descargar. Los tests van a correr {referencia}")
        return referencia
    origen = _descargar()
    if propia:
        return origen
    print(f"Imagen bajada. Los tests van a correr {imagen_disponible()}")
    if not _intentar("save", "-o", str(archivo), origen):
        archivo.unlink(missing_ok=True)
        print("::warning::No se pudo guardar la imagen para la caché.")
    return origen


def main(argumentos):
    if argumentos == ["--clave"]:
        print(f"digest={DIGEST.removeprefix('sha256:')}")
    else:
        preparar(*argumentos)


if __name__ == "__main__":
    main(sys.argv[1:])
