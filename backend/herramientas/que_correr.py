"""Decide qué tests corre GitHub Actions según los archivos que cambiaron (.github/workflows/pruebas.yml).

Recibe las rutas por la entrada estándar, separadas por NUL, y escribe `backend=...` y `frontend=...`. Ante la duda
(un archivo que no conoce, o ninguno) corren los dos.
"""
import sys

# Los lee un test del otro lado: cambiarlos dispara los dos.
COMPARTIDOS = ("frontend/src/terminos.ts", "backend/tests/unit/casos_")
# Ningún test los lee. Si alguno empieza a hacerlo, tests/unit/test_ci.py tiene que fallar y hay que sacarlo de acá.
SIN_TESTS = ("docs/", ".github/ISSUE_TEMPLATE/", ".github/pull_request_template.md")


def _de(ruta):
    if ruta.startswith(COMPARTIDOS):
        return True, True
    if ruta.startswith(SIN_TESTS) or ("/" not in ruta and ruta.endswith(".md")):
        return False, False
    if ruta.startswith(("backend/", "supabase/")) or ruta == "render.yaml":
        return True, False
    if ruta.startswith("frontend/"):
        return False, True
    return True, True


def que_correr(rutas):
    partes = [_de(ruta) for ruta in rutas] or [(True, True)]
    return any(b for b, _ in partes), any(f for _, f in partes)


def main():
    rutas = [r for r in sys.stdin.buffer.read().decode("utf-8", "replace").split("\0") if r]
    backend, frontend = que_correr(rutas)
    print(f"backend={str(backend).lower()}\nfrontend={str(frontend).lower()}")


if __name__ == "__main__":
    main()
