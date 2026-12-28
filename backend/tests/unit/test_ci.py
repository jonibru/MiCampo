"""Qué tests corre GitHub Actions según lo que cambió, y quién puede usar una compu propia (docs/ejecutor-propio.md)."""
import io
import pathlib
import re
import sys

import pytest

from herramientas import filtro_runner, que_correr

RAIZ = pathlib.Path(__file__).resolve().parents[3]
AMBOS, BACKEND, FRONTEND, NINGUNO = (True, True), (True, False), (False, True), (False, False)


@pytest.mark.parametrize("rutas, esperado", [
    (["backend/micampo/api.py"], BACKEND),
    (["supabase/migrations/x.sql"], BACKEND),
    (["supabase/catalogo/catalogo_base.csv"], BACKEND),
    (["render.yaml"], BACKEND),
    (["frontend/src/App.tsx"], FRONTEND),
    (["frontend/src/terminos.ts"], AMBOS),
    (["backend/tests/unit/casos_margen.json"], AMBOS),
    (["backend/tests/unit/casos_tachadas.json"], AMBOS),
    (["docs/api-panel.md", "README.md", "DESIGN.md", ".github/pull_request_template.md"], NINGUNO),
    (["docs/diseno.md", "frontend/src/App.tsx"], FRONTEND),
    (["backend/micampo/api.py", "frontend/src/App.tsx"], AMBOS),
    ([".github/workflows/pruebas.yml"], AMBOS),
    (["algo-nuevo.toml"], AMBOS),
    ([], AMBOS),
])
def test_que_tests_corren_segun_lo_que_cambio(rutas, esperado):
    assert que_correr.que_correr(rutas) == esperado


def test_la_salida_es_la_que_lee_el_workflow(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"frontend/src/a.ts\0docs/b.md\0"), encoding="utf-8"))
    que_correr.main()
    assert capsys.readouterr().out == "backend=false\nfrontend=true\n"


def test_todo_lo_que_el_panel_lee_del_backend_dispara_el_panel():
    leidos = [ruta for archivo in (RAIZ / "frontend" / "tests").glob("*.ts*")
              for ruta in re.findall(r'"\.\./\.\./([^"]+)"', archivo.read_text(encoding="utf-8"))]
    assert leidos, "no se encontraron archivos compartidos: revisar este test"
    for ruta in leidos:
        assert que_correr.que_correr([ruta])[1], ruta


def test_todo_lo_que_el_backend_lee_del_panel_o_de_docs_dispara_el_backend():
    propio = pathlib.Path(__file__)
    for archivo in [a for a in (RAIZ / "backend" / "tests").rglob("*.py") if a != propio]:
        for carpeta, resto in re.findall(r'/\s*"(frontend|docs)"((?:\s*/\s*"[^"]+")*)', archivo.read_text(encoding="utf-8")):
            ruta = "/".join([carpeta, *re.findall(r'"([^"]+)"', resto)])
            assert que_correr.que_correr([ruta])[0], f"{archivo.name} lee {ruta}"


# --- La compu propia -------------------------------------------------------------------------------------------

REPO = "jonibru/MiCampo"


def _evento(privado=True, origen=None):
    evento = {"repository": {"private": privado}}
    if origen is not None:
        evento["pull_request"] = {"head": {"repo": {"full_name": origen}}}
    return evento


@pytest.mark.parametrize("repo, evento, permitido", [
    (REPO, _evento(origen=REPO), True),
    (REPO, _evento(), True),
    (REPO, _evento(privado=False, origen=REPO), False),
    (REPO, _evento(origen="otra/MiCampo"), False),
    (REPO, {"repository": {"private": True}, "pull_request": {"head": {"repo": None}}}, False),
    ("otra/cosa", _evento(), False),
    (REPO, {}, False),
])
def test_la_compu_propia_solo_acepta_el_repo_privado_y_sin_forks(repo, evento, permitido):
    assert filtro_runner.permitido(repo, evento) is permitido


def test_la_compu_propia_rechaza_si_no_puede_leer_el_evento(monkeypatch, tmp_path):
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(tmp_path / "no-existe.json"))
    assert filtro_runner.main() == 1


def test_todos_los_jobs_de_pruebas_salen_de_la_variable_con_el_mismo_resguardo():
    flujo = (RAIZ / ".github" / "workflows" / "pruebas.yml").read_text(encoding="utf-8")
    elegidos = re.findall(r"^    runs-on: (.+)$", flujo, re.M)
    assert len(elegidos) == 3 and len(set(elegidos)) == 1
    for parte in ("vars.CI_RUNNER", "github.event.repository.private",
                  "github.event.pull_request.head.repo.full_name == github.repository", "|| 'ubuntu-latest'"):
        assert parte in elegidos[0]
