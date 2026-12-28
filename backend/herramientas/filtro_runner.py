"""Filtro que corre en la compu propia antes de cada job (docs/ejecutor-propio.md).

Se copia a la compu y se engancha con ACTIONS_RUNNER_HOOK_JOB_STARTED: vive fuera del repo, así que un pull request
no lo puede cambiar. Solo deja pasar jobs de este repo mientras sea privado y que no vengan de un fork.
"""
import json
import os
import sys

REPO = "jonibru/MiCampo"


def permitido(repo, evento):
    try:
        if repo != REPO or evento["repository"]["private"] is not True:
            return False
        if "pull_request" in evento:
            return evento["pull_request"]["head"]["repo"]["full_name"] == REPO
        return True
    except (KeyError, TypeError):
        return False


def main():
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as archivo:
            evento = json.load(archivo)
        if permitido(os.environ.get("GITHUB_REPOSITORY"), evento):
            return 0
    except (OSError, KeyError, ValueError):
        pass
    print("::error::Esta compu solo corre jobs del repo privado, sin forks.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
