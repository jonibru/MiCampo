"""El despliegue declara todo lo que el servicio necesita para arrancar (RNF-21).

Si se agrega una variable obligatoria en `Config` y no se suma a `render.yaml`, el servicio no arranca en Render:
este test lo frena antes.
"""
import pathlib
import re

RAIZ = pathlib.Path(__file__).resolve().parents[3]
BACKEND = RAIZ / "backend"


def _claves_render() -> set[str]:
    return set(re.findall(r"^\s*-\s*key:\s*(\S+)\s*$", (RAIZ / "render.yaml").read_text(encoding="utf-8"), re.M))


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


def test_render_no_lleva_claves_escritas():
    """Los secretos se cargan en el panel de Render (sync: false), nunca con valor en el repo."""
    texto = (RAIZ / "render.yaml").read_text(encoding="utf-8")
    con_valor = set(re.findall(r"-\s*key:\s*(\S+)\s*\n\s*value:", texto))
    secretos = {"DATABASE_URL", "WHATSAPP_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "ANTHROPIC_API_KEY",
                "SUPABASE_JWT_SECRET", "BOT_AUDIOS_PASSWORD", "SUPABASE_SECRET_KEY"}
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

