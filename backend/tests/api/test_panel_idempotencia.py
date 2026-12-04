"""Clave contra duplicados del panel (Idempotency-Key, 72 horas; decisión del equipo, 3/12/2026; RNF-01)."""
import threading
import uuid

import pytest
from test_panel_lluvias import cargar, cliente, con_cuenta, est, pool  # noqa: F401  (fixtures)


def lluvias_de(admin, est):
    return admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est["est"],)).fetchone()[0]


def con_clave(h, clave=None):
    return {**h, "Idempotency-Key": clave or str(uuid.uuid4())}


def test_un_reintento_con_la_misma_clave_no_carga_dos_veces(cliente, admin, est):
    """Se corta la señal después de guardar: el panel reintenta y recibe la misma lluvia."""
    h = con_clave(est["h_dueno"])
    primera = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "25"}, headers=h)
    segunda = cliente.post("/api/lluvias", json={"mm": "25", "fecha": "2026-12-01"}, headers=h)  # otro orden
    assert primera.status_code == segunda.status_code == 201
    assert segunda.json() == primera.json()
    assert lluvias_de(admin, est) == 1


def test_sin_clave_cada_pedido_carga(cliente, admin, est):
    for _ in range(2):
        cargar(cliente, est["h_dueno"], "2026-12-01", "5")
    assert lluvias_de(admin, est) == 2


def test_claves_distintas_cargan_dos_veces(cliente, admin, est):
    for _ in range(2):
        assert cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "5"},
                            headers=con_clave(est["h_dueno"])).status_code == 201
    assert lluvias_de(admin, est) == 2


def test_anular_dos_veces_con_la_misma_clave_da_204_las_dos(cliente, admin, est):
    lluvia = cargar(cliente, est["h_dueno"], "2026-12-01", "10")
    h = con_clave(est["h_dueno"])
    for _ in range(2):
        r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": "repetida"}, headers=h)
        assert (r.status_code, r.content) == (204, b"")
    # Con otra clave, ya anulada: 404 como siempre.
    r = cliente.post(f"/api/lluvias/{lluvia['id']}/anular", json={"motivo": "repetida"}, headers=con_clave(est["h_dueno"]))
    assert r.status_code == 404


@pytest.mark.parametrize("segundo", [
    ("/api/lluvias", {"fecha": "2026-12-01", "mm": "26"}),                       # otros datos
    ("/api/lluvias/00000000-0000-0000-0000-000000000000/anular", {}),           # otro pedido
])
def test_la_misma_clave_para_otra_cosa_es_un_error(cliente, admin, est, segundo):
    h = con_clave(est["h_dueno"])
    assert cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "25"}, headers=h).status_code == 201
    ruta, cuerpo = segundo
    r = cliente.post(ruta, json=cuerpo, headers=h)
    assert (r.status_code, r.json()["error"]) == (409, "clave_repetida")
    assert lluvias_de(admin, est) == 1


def test_un_error_de_validacion_no_gasta_la_clave(cliente, admin, est):
    h = con_clave(est["h_dueno"])
    assert cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "-1"}, headers=h).status_code == 422
    assert cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "1"}, headers=h).status_code == 201
    assert lluvias_de(admin, est) == 1


def test_cada_usuario_tiene_sus_claves(cliente, admin, est):
    """La misma clave de otra persona no devuelve la carga ajena: es otra carga."""
    clave = str(uuid.uuid4())
    a = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "7"}, headers=con_clave(est["h_dueno"], clave))
    b = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "7"},
                     headers=con_clave(est["h_encargado"], clave))
    assert a.json()["id"] != b.json()["id"]
    assert b.json()["creado_por"]["id"] == str(est["encargado"])
    assert lluvias_de(admin, est) == 2


def test_pasadas_72_horas_la_clave_vale_como_nueva(cliente, admin, est):
    clave = str(uuid.uuid4())
    h = con_clave(est["h_dueno"], clave)
    primera = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "3"}, headers=h).json()
    admin.execute("update clave_idempotencia set creado_en = now() - interval '71 hours 59 minutes' where clave = %s",
                  (clave,))
    assert cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "3"}, headers=h).json() == primera
    admin.execute("update clave_idempotencia set creado_en = now() - interval '72 hours 1 minute' where clave = %s",
                  (clave,))
    nueva = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "3"}, headers=h).json()
    assert nueva["id"] != primera["id"]
    assert lluvias_de(admin, est) == 2
    # Se reusó la fila: sigue habiendo una sola clave, ahora vigente y con la respuesta nueva.
    assert admin.execute("select count(*), max(respuesta->>'id') from clave_idempotencia where clave = %s",
                         (clave,)).fetchone() == (1, nueva["id"])


def test_dos_pedidos_iguales_a_la_vez_cargan_una_sola_vez(cliente, admin, est):
    h = con_clave(est["h_dueno"])
    respuestas = []

    def mandar():
        respuestas.append(cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "9"}, headers=h))

    hilos = [threading.Thread(target=mandar) for _ in range(6)]
    for t in hilos:
        t.start()
    for t in hilos:
        t.join()
    assert lluvias_de(admin, est) == 1
    ok = [r for r in respuestas if r.status_code == 201]
    assert ok and len({r.json()["id"] for r in ok}) == 1
    assert all(r.status_code == 201 or r.json()["error"] == "clave_en_curso" for r in respuestas)


@pytest.mark.parametrize("clave", ["", "con espacio", "x" * 201])
def test_una_clave_invalida(cliente, admin, est, clave):
    r = cliente.post("/api/lluvias", json={"fecha": "2026-12-01", "mm": "1"},
                     headers={**est["h_dueno"], "Idempotency-Key": clave})
    assert (r.status_code, r.json()["error"]) == (422, "validacion")
    assert lluvias_de(admin, est) == 0


def test_revisar_no_usa_la_clave(cliente, est):
    h = con_clave(est["h_dueno"])
    for mm in ("1", "2"):
        r = cliente.post("/api/lluvias/revisar", json={"fecha": "2026-12-01", "mm": mm}, headers=h)
        assert r.json()["mm"] == f"{mm}.0"


def test_sin_sesion_la_clave_no_se_mira(cliente):
    r = cliente.post("/api/lluvias", json={}, headers={"Idempotency-Key": "con espacio"})
    assert r.status_code == 401
