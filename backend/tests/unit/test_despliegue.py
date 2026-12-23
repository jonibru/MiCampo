"""El despliegue declara todo lo que el servicio necesita para arrancar (RNF-21).

Producción es Fly.io en São Paulo (`backend/fly.toml` y `.github/workflows/desplegar.yml`); Render (`render.yaml`)
queda como respaldo. Si se agrega una variable obligatoria en `Config` y no se suma a los dos, el servicio no
arranca: estos tests lo frenan antes.
"""
import pathlib
import re
import tomllib

RAIZ = pathlib.Path(__file__).resolve().parents[3]
BACKEND = RAIZ / "backend"


def _claves_render() -> set[str]:
    return set(re.findall(r"^\s*-\s*key:\s*(\S+)\s*$", (RAIZ / "render.yaml").read_text(encoding="utf-8"), re.M))


def _texto_fly() -> str:
    return (BACKEND / "fly.toml").read_text(encoding="utf-8")


def _fly() -> dict:
    return tomllib.loads(_texto_fly())


def _secretos_fly() -> set[str]:
    """Los secretos no pueden ir en fly.toml: están anotados en comentarios `# secreto: NOMBRE`."""
    return set(re.findall(r"^# secreto: ([A-Z0-9_]+)", _texto_fly(), re.M))


def _workflow() -> str:
    return (RAIZ / ".github" / "workflows" / "desplegar.yml").read_text(encoding="utf-8")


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
    junto con el de Fly.io."""
    texto = (RAIZ / "render.yaml").read_text(encoding="utf-8")
    assert re.search(r"-\s*key:\s*BOT_WORKER\s*\n\s*sync:\s*false", texto)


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


def test_fly_declara_todas_las_variables_obligatorias():
    requeridas, _ = _variables_de_config()
    faltan = requeridas - _secretos_fly() - set(_fly()["env"])
    assert not faltan, f"faltan en backend/fly.toml: {sorted(faltan)}"


def test_fly_y_render_piden_las_mismas_variables():
    """Lo que está en uno y falta en el otro se pierde callado al mudar (así faltaron los audios, RB-03). PORT lo pone
    Render solo."""
    assert _secretos_fly() | set(_fly()["env"]) - {"PORT"} == _claves_render()


def test_fly_no_lleva_claves_escritas():
    """Con valor en el repo, solo lo que no es secreto."""
    assert set(_fly()["env"]) == {"PORT", "WHATSAPP_API_VERSION"}
    assert not _secretos_fly() & set(_fly()["env"])


def test_fly_tiene_el_worker_como_secreto():
    """El worker se prende y se apaga con `fly secrets set BOT_WORKER=...`, sin un commit: así se hace el corte y la
    vuelta atrás."""
    assert "BOT_WORKER" in _secretos_fly()


def test_fly_corre_en_san_pablo_sin_dormirse():
    fly = _fly()
    servicio = fly["http_service"]
    assert fly["primary_region"] == "gru"           # al lado de la base (Supabase sa-east-1)
    assert servicio["auto_stop_machines"] == "off"  # el worker del bot vive adentro
    assert servicio["min_machines_running"] == 1
    assert servicio["force_https"] is True
    assert fly["restart"] == [{"policy": "always"}]


def test_fly_reemplaza_la_maquina_en_vez_de_sumar_otra():
    """bluegreen y canary prenden la nueva antes de apagar la vieja: por un rato habría dos workers."""
    assert _fly()["deploy"]["strategy"] == "rolling"
    assert "flyctl deploy --local-only --ha=false" in _workflow()    # sin --ha=false, crea dos máquinas


def test_fly_usa_el_puerto_y_el_chequeo_del_servicio():
    fly = _fly()
    assert str(fly["http_service"]["internal_port"]) == fly["env"]["PORT"]
    assert [c["path"] for c in fly["http_service"]["checks"]] == ["/salud"]


def test_fly_despliega_solo_desde_main_y_solo_el_backend():
    w = _workflow()
    assert re.search(r"branches:\s*\[main\]", w)
    assert "pull_request" not in w                  # el repo es público: nadie despliega desde un PR
    assert '"backend/**"' in w and '"!backend/tests/**"' in w
    assert "secrets.FLY_API_TOKEN" in w
