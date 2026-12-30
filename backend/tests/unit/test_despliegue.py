"""El despliegue declara todo lo que el servicio necesita para arrancar (RNF-21).

Producción es Northflank en São Paulo, que se configura en su web con las variables de `backend/variables-nube.txt`;
Render (`render.yaml`) queda como respaldo. Si se agrega una variable obligatoria en `Config` y no se suma a los dos,
el servicio no arranca: estos tests lo frenan antes.
"""
import pathlib
import re

import pytest

from micampo.config import Config

RAIZ = pathlib.Path(__file__).resolve().parents[3]
BACKEND = RAIZ / "backend"


def _claves_render() -> set[str]:
    return set(re.findall(r"^\s*-\s*key:\s*(\S+)\s*$", (RAIZ / "render.yaml").read_text(encoding="utf-8"), re.M))


def _variables_nube() -> dict[str, str]:
    texto = (BACKEND / "variables-nube.txt").read_text(encoding="utf-8")
    return dict(re.findall(r"^([A-Z0-9_]+)=(.*)$", texto, re.M))


def _variables_de_config() -> tuple[set[str], set[str]]:
    fuente = (BACKEND / "micampo" / "config.py").read_text(encoding="utf-8")
    requeridas = set(re.findall(r'requerida\("([A-Z0-9_]+)"\)', fuente))
    opcionales = set(re.findall(r'os\.environ\.get\("([A-Z0-9_]+)"', fuente))
    return requeridas, opcionales


def test_render_declara_todas_las_variables_obligatorias():
    requeridas, _ = _variables_de_config()
    assert requeridas, "no se encontraron variables obligatorias en config.py"
    assert requeridas <= _claves_render(), f"faltan en render.yaml: {sorted(requeridas - _claves_render())}"


def test_render_no_declara_variables_que_el_servicio_no_lee():
    requeridas, opcionales = _variables_de_config()
    sobran = _claves_render() - requeridas - opcionales
    assert not sobran, f"render.yaml declara variables que el servicio no usa: {sorted(sobran)}"


def test_render_no_vuelve_a_prender_el_worker_solo():
    """Con un valor escrito, cada sincronización del blueprint lo repondría: Render volvería a tener el worker prendido
    junto con el de Northflank."""
    texto = (RAIZ / "render.yaml").read_text(encoding="utf-8")
    assert re.search(r"-\s*key:\s*BOT_WORKER\s*\n\s*sync:\s*false", texto)


def test_render_no_lleva_claves_escritas():
    """Los secretos se cargan en el panel de Render (sync: false), nunca con valor en el repo."""
    texto = (RAIZ / "render.yaml").read_text(encoding="utf-8")
    con_valor = set(re.findall(r"-\s*key:\s*(\S+)\s*\n\s*value:", texto))
    secretos = {"DATABASE_URL", "WHATSAPP_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "ANTHROPIC_API_KEY",
                "SUPABASE_JWT_SECRET", "BOT_AUDIOS_PASSWORD", "SUPABASE_SECRET_KEY", "WEATHERAPI_KEY"}
    assert not (con_valor & secretos)


def test_la_imagen_no_lleva_el_env_local():
    ignorados = (BACKEND / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ".env" in ignorados and ".env.*" in ignorados


def test_la_imagen_corre_un_solo_proceso_con_el_puerto_del_entorno():
    """Un solo proceso: el worker del bot vive adentro y dos procesos serían dos workers."""
    dockerfile = (BACKEND / "Dockerfile").read_text(encoding="utf-8")
    assert "micampo.api:crear_app_desde_entorno" in dockerfile
    assert "--workers 1" in dockerfile
    assert "${PORT}" in dockerfile


def test_la_lista_de_la_nube_tiene_todas_las_variables_obligatorias():
    requeridas, _ = _variables_de_config()
    faltan = requeridas - set(_variables_nube())
    assert not faltan, f"faltan en backend/variables-nube.txt: {sorted(faltan)}"


def test_la_nube_y_render_piden_las_mismas_variables():
    """Lo que está en uno y falta en el otro se pierde callado al mudar (así faltaron los audios, RB-03). PORT lo pone
    Render solo."""
    assert set(_variables_nube()) - {"PORT"} == _claves_render()


def test_la_lista_de_la_nube_no_lleva_claves_escritas():
    """El repo es público: con valor, solo lo que no es secreto. El worker va apagado: se prende en el corte."""
    con_valor = {k: v for k, v in _variables_nube().items() if v.strip()}
    assert con_valor == {"PORT": "8000", "WHATSAPP_API_VERSION": "v23.0", "BOT_WORKER": "0",
                         "PANEL_ORIGENES": "https://micampo-panel.pages.dev"}


def test_la_plantilla_local_tiene_las_mismas_variables_y_ninguna_clave():
    plantilla = dict(re.findall(r"^([A-Z0-9_]+)=(.*)$", (BACKEND / ".env.example").read_text(encoding="utf-8"), re.M))
    assert set(plantilla) == set(_variables_nube())
    assert {k for k, v in plantilla.items() if v.strip()} == {"PORT", "WHATSAPP_API_VERSION", "BOT_WORKER", "PANEL_ORIGENES"}


@pytest.fixture
def entorno(monkeypatch):
    for clave in ("DATABASE_URL", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET",
                  "WHATSAPP_VERIFY_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(clave, "x")
    for clave in ("NF_DEPLOYMENT_SHA", "RENDER_GIT_COMMIT"):
        monkeypatch.delenv(clave, raising=False)
    return monkeypatch


@pytest.mark.parametrize("variable", ["NF_DEPLOYMENT_SHA", "RENDER_GIT_COMMIT"])
def test_la_version_sale_de_lo_que_ponen_northflank_o_render(entorno, variable):
    """Las ponen solos: no hay nada que cargar a mano."""
    entorno.setenv(variable, "7b340798d4affd6330959e8b6413393b2149682e")
    assert Config.desde_entorno().version == "7b340798d4affd6330959e8b6413393b2149682e"


def test_sin_hosting_la_version_queda_nula(entorno):
    assert Config.desde_entorno().version is None


def test_la_app_publicada_recibe_la_version():
    fuente = (BACKEND / "micampo" / "api.py").read_text(encoding="utf-8")
    assert "version=config.version" in fuente


def test_cada_merge_a_main_controla_que_se_publico():
    """El 23/12/2026 un merge a main no llegó a Northflank y nadie se enteró hasta que el panel se rompió."""
    accion = (RAIZ / ".github" / "workflows" / "publicar-backend.yml").read_text(encoding="utf-8")
    assert re.search(r"push:\s*\n\s*branches: \[main\]", accion)
    assert "python3 -m herramientas.publicar_backend" in accion
    assert "secrets.NORTHFLANK_TOKEN" in accion
