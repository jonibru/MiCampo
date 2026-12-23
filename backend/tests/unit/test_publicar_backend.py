"""Después de cada merge a main, Northflank tiene que quedar con ese commit (herramientas/publicar_backend.py)."""
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from herramientas import publicar_backend
from herramientas.publicar_backend import NoPublicado, publicar

COMMIT = "7b340798d4affd6330959e8b6413393b2149682e"
VIEJO = "142111399bf74eebd51dbefb59ed9b06394f90a2"


class Northflank:
    """Un hosting de mentira con su propio reloj: publica solo a los `solo` segundos, o `tarda` segundos después de
    pedirle el armado."""

    def __init__(self, solo=None, tarda=70, armados=(), falla=False, punta=COMMIT, demora=0):
        self.reloj, self.solo, self.tarda, self.falla = 0, solo, tarda, falla
        self.lista, self.pedidos, self.pedido_en = list(armados), [], None
        self.punta, self.demora = punta, demora           # demora: lo que tarda /salud en contestar

    def version(self):
        self.reloj += self.demora
        listo = (self.solo is not None and self.reloj >= self.solo) or (
            self.pedido_en is not None and not self.falla and self.reloj >= self.pedido_en + self.tarda)
        return COMMIT if listo else VIEJO

    def armados(self):
        return self.lista

    def armar(self, commit):
        self.pedidos.append(commit)
        self.pedido_en = self.reloj

    def esperar(self, segundos):
        self.reloj += segundos

    def publicar(self, con_token=True):
        return publicar(COMMIT, version=self.version, punta=lambda: self.punta, ahora=lambda: self.reloj,
                        esperar=self.esperar, armados=self.armados if con_token else None,
                        armar=self.armar if con_token else None)


def test_si_northflank_publico_solo_no_se_pide_nada():
    n = Northflank(solo=70)
    n.publicar()
    assert n.pedidos == []


def test_si_no_armo_solo_se_le_pide_ese_commit_y_se_espera():
    n = Northflank()
    n.publicar()
    assert n.pedidos == [COMMIT]
    assert n.version() == COMMIT


def test_si_ya_esta_armando_ese_commit_no_se_pide_otra_vez():
    n = Northflank(solo=300, armados=[VIEJO, COMMIT])
    n.publicar()
    assert n.pedidos == []


def test_si_no_queda_publicado_falla_y_lo_dice():
    n = Northflank(falla=True)
    with pytest.raises(NoPublicado, match="7b34079.*sigue.*1421113"):
        n.publicar()
    assert n.pedidos == [COMMIT]                  # no insiste: un armado que falla no se repite solo


def test_sin_token_igual_controla_y_dice_que_falta():
    n = Northflank()
    with pytest.raises(NoPublicado, match="NORTHFLANK_TOKEN"):
        n.publicar(con_token=False)
    Northflank(solo=200).publicar(con_token=False)          # si publica solo, no hace falta el token


def test_si_main_ya_avanzo_no_se_vuelve_a_un_commit_anterior():
    """Al tocar "Re-run" en una corrida vieja: pedir su commit dejaría en producción algo anterior."""
    n = Northflank(punta="f" * 40)
    assert "main ya está en fffffff" in n.publicar()
    assert n.pedidos == []
    assert "main ya está en fffffff" in Northflank(punta="f" * 40).publicar(con_token=False)


def test_con_el_backend_colgado_termina_antes_que_el_limite_de_la_accion():
    """GitHub corta a los 15 minutos (timeout-minutes): si llega antes, se pierde el mensaje que dice qué pasó."""
    n = Northflank(falla=True, demora=10)
    with pytest.raises(NoPublicado):
        n.publicar()
    assert n.reloj < 14 * 60


def test_si_la_api_de_northflank_falla_se_sigue_esperando(capsys):
    """Un corte de la API no quiere decir que Northflank no vaya a publicar solo."""
    n = Northflank(solo=300)
    n.armados = lambda: (_ for _ in ()).throw(OSError("sin red"))
    assert "quedó publicado" in n.publicar()
    assert "::warning::" in capsys.readouterr().out


def test_una_respuesta_que_no_dice_la_version_cuenta_como_no_publicado():
    """El backend anterior a este cambio, o uno que se está reiniciando."""
    n = Northflank()
    n.version = lambda: None
    with pytest.raises(NoPublicado, match="no dice qué versión"):
        n.publicar()


# Los pedidos de verdad, contra un servidor local con la forma de /salud y de la API de Northflank.

@pytest.fixture
def servidor(monkeypatch):
    estado = {"version": VIEJO, "armados": [VIEJO], "pedidos": [], "rechaza": 0, "salud": 200}

    class Manejador(BaseHTTPRequestHandler):
        def _responder(self, codigo, cuerpo):
            self.send_response(codigo)
            self.end_headers()
            self.wfile.write(json.dumps(cuerpo).encode())

        def do_GET(self):
            if self.path == "/salud":
                return self._responder(estado["salud"], {"ok": estado["salud"] == 200, "version": estado["version"]})
            if estado["rechaza"] or self.headers["Authorization"] != "Bearer secreto":
                return self._responder(estado["rechaza"] or 401, {})
            return self._responder(200, {"data": {"builds": [{"sha": s} for s in estado["armados"]]}})

        def do_POST(self):
            cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            estado["pedidos"].append((self.path, self.headers["Authorization"], cuerpo))
            estado["version"] = cuerpo["sha"]
            self._responder(200, {"data": {"id": "x"}})

        def log_message(self, *_a):
            pass

    http = HTTPServer(("127.0.0.1", 0), Manejador)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{http.server_port}"
    reloj = [0.0]
    monkeypatch.setattr(publicar_backend.time, "sleep", lambda s: reloj.__setitem__(0, reloj[0] + s))
    monkeypatch.setattr(publicar_backend.time, "monotonic", lambda: reloj[0])
    monkeypatch.setattr(publicar_backend, "punta_de_main", lambda: COMMIT)
    for clave, valor in {"COMMIT": COMMIT, "BACKEND_URL": base, "NORTHFLANK_SERVICIO": f"{base}/servicio",
                         "NORTHFLANK_TOKEN": "secreto"}.items():
        monkeypatch.setenv(clave, valor)
    yield estado
    http.shutdown()


def test_la_accion_pide_el_armado_a_northflank(servidor, capsys):
    assert publicar_backend.main() == 0
    assert servidor["pedidos"] == [("/servicio/build", "Bearer secreto", {"sha": COMMIT})]
    assert "quedó publicado" in capsys.readouterr().out


def test_si_northflank_rechaza_el_token_la_accion_falla_y_no_lo_muestra(servidor, capsys):
    servidor["rechaza"] = 401
    assert publicar_backend.main() == 1
    salida = capsys.readouterr().out
    assert "::error::" in salida and "NORTHFLANK_TOKEN venció o no tiene permiso" in salida
    assert "secreto" not in salida


def test_si_northflank_esta_caido_no_le_echa_la_culpa_al_token(servidor, capsys):
    servidor["rechaza"] = 500
    assert publicar_backend.main() == 1
    salida = capsys.readouterr().out
    assert "Northflank contestó 500" in salida and "NORTHFLANK_TOKEN" not in salida


def test_con_la_base_caida_igual_se_sabe_que_version_corre(servidor, monkeypatch, capsys):
    """/salud contesta 503 pero dice el commit."""
    servidor["salud"], servidor["armados"] = 503, [COMMIT]
    assert publicar_backend.main() == 1
    assert "sigue corriendo 1421113" in capsys.readouterr().out


def test_la_punta_de_main_sale_del_repo(monkeypatch):
    monkeypatch.setattr(publicar_backend.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=f"{COMMIT}\trefs/heads/main\n"))
    assert publicar_backend.punta_de_main() == COMMIT
