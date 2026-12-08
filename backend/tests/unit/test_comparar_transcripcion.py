"""Herramienta de comparación de transcriptores: la cuenta de errores y la corrida, sin llamar a ningún servicio."""
import pytest

from herramientas import comparar_transcripcion as ct


def test_normalizar_ignora_mayusculas_tildes_y_signos():
    assert ct.normalizar("¡Llovió 40 mm, AYER!") == ["llovio", "40", "mm", "ayer"]


def test_normalizar_iguala_la_coma_y_el_punto_decimal():
    assert ct.normalizar("2,5 litros") == ct.normalizar("2.5 litros") == ["2.5", "litros"]


def test_normalizar_no_pega_un_numero_con_la_palabra_que_sigue():
    assert ct.normalizar("40, ayer") == ["40", "ayer"]


@pytest.mark.parametrize("hipotesis, esperado", [
    ("pulverice el lote 3 con glifosato", 0.0),       # igual, sin tilde
    ("pulverice el lote 8 con glifosato", 1 / 6),     # una palabra cambiada
    ("pulverice lote 3 con glifosato", 1 / 6),        # una que falta
    ("pulverice el lote 3 con glifosato hoy", 1 / 6),  # una que sobra
    ("", 1.0),
])
def test_tasa_de_error(hipotesis, esperado):
    assert ct.tasa_de_error("Pulvericé el lote 3 con glifosato", hipotesis) == pytest.approx(esperado)


def test_tasa_de_error_con_referencia_vacia():
    assert ct.tasa_de_error("", "") == 0.0
    assert ct.tasa_de_error("", "algo") == 1.0


def test_palabras_clave_cuenta_dichas_acertadas_e_inventadas():
    claves = ["La Represa", "glifosato", "atrazina"]
    dichas, acertadas, inventadas = ct.palabras_clave(
        "sembré La Represa y le puse glifosato", "sembre la represa y le puse glifosfato atrazina", claves)
    assert (dichas, acertadas, inventadas) == (2, 1, 1)


def test_palabras_clave_busca_la_frase_entera_no_palabras_sueltas():
    assert ct.palabras_clave("la represa", "represa la", ["La Represa"]) == (1, 0, 0)


def test_formulario_repite_los_campos_de_lista_y_manda_el_archivo():
    cuerpo, tipo = ct._formulario([("keywords[]", "a"), ("keywords[]", "b")], ("x.ogg", b"AUDIO", "audio/ogg"))
    assert tipo.startswith("multipart/form-data; boundary=")
    assert cuerpo.count(b'name="keywords[]"') == 2
    assert b'filename="x.ogg"' in cuerpo and b"AUDIO" in cuerpo


def test_un_opus_de_whatsapp_se_manda_como_ogg(tmp_path):
    ruta = tmp_path / "01.opus"
    ruta.write_bytes(b"OggS")
    nombre, datos, tipo = ct._archivo(ruta)
    assert (nombre, datos, tipo) == ("01.ogg", b"OggS", "audio/ogg")


@pytest.fixture
def carpeta(tmp_path):
    (tmp_path / "01.ogg").write_bytes(b"a")
    (tmp_path / "01.txt").write_text("llovieron 40 mm en La Represa\n", encoding="utf-8")
    (tmp_path / "02.ogg").write_bytes(b"b")                        # sin referencia: se avisa y se saltea
    (tmp_path / "palabras_clave.txt").write_text("# lotes\nLa Represa\n\nglifosato\n", encoding="utf-8")
    return tmp_path


def test_leer_claves_saltea_vacias_y_comentarios(carpeta):
    assert ct.leer_claves(carpeta) == ["La Represa", "glifosato"]


def test_corrida_con_servicios_falsos(carpeta, monkeypatch, capsys):
    recibidas = {}

    def bueno(ruta, claves):
        recibidas["claves"] = claves
        return "Llovieron 40 mm en la represa."

    def malo(ruta, claves):
        raise RuntimeError("HTTP 401: clave inválida")

    monkeypatch.setattr(ct, "SERVICIOS", {"bueno": bueno, "malo": malo})
    resultados = ct.correr(carpeta, usar_claves=True)

    assert "02.ogg no tiene 02.txt" in capsys.readouterr().err
    assert recibidas["claves"] == ["La Represa", "glifosato"]
    bien, mal = resultados
    assert (bien.servicio, bien.error_wer, bien.claves_dichas, bien.claves_acertadas) == ("bueno", 0.0, 1, 1)
    assert mal.error_wer is None and "401" in mal.fallo

    tabla = ct.resumen(resultados)
    assert "bueno" in tabla and "1/1" in tabla

    ct.guardar(resultados, carpeta / "r.csv")
    assert "HTTP 401" in (carpeta / "r.csv").read_text(encoding="utf-8")


def test_sin_palabras_clave_no_se_las_pasa_pero_igual_las_cuenta(carpeta, monkeypatch):
    recibidas = {}

    def servicio(ruta, claves):
        recibidas["claves"] = claves
        return "llovieron 40 mm en la represa"

    monkeypatch.setattr(ct, "SERVICIOS", {"s": servicio})
    (resultado,) = ct.correr(carpeta, usar_claves=False)
    assert recibidas["claves"] == []
    assert resultado.claves_acertadas == 1


def test_main_sin_claves_de_api_no_llama_a_nada(carpeta, monkeypatch, capsys):
    monkeypatch.setattr("micampo.config.cargar_env_local", lambda: None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert ct.main([str(carpeta)]) == 2
    assert "OPENAI_API_KEY" in capsys.readouterr().err
