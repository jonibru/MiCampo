"""El destino se decide antes de arrancar Docker o abrir una conexión."""
from unittest.mock import Mock

import pytest
from psycopg.conninfo import conninfo_to_dict

import base_prueba as bp


@pytest.mark.parametrize("variable, valor", [
    ("TEST_ADMIN_URL", "postgresql://postgres:clave@remoto.example/postgres"),
    ("TEST_ADMIN_URL", "postgresql://postgres:clave@127.0.0.1:54322/postgres"),
    ("TEST_ADMIN_URL", "host=localhost hostaddr=192.0.2.1"),
    ("TEST_ADMIN_URL", "postgresql://localhost,remoto.example/postgres"),
    ("TEST_ADMIN_URL", "service=remoto"),
    ("PGSERVICE", "remoto"),
    ("PGHOSTADDR", "192.0.2.1"),
])
def test_no_acepta_conexiones_ajenas(monkeypatch, variable, valor):
    monkeypatch.setenv(variable, valor)
    conectar, docker = Mock(), Mock()
    monkeypatch.setattr(bp.psycopg, "connect", conectar)
    monkeypatch.setattr(bp, "_docker", docker)
    with pytest.raises(ValueError, match=variable) as error:
        with bp.cluster_descartable():
            pytest.fail("No debe aceptar el destino")
    assert "clave" not in str(error.value)
    conectar.assert_not_called()
    docker.assert_not_called()


@pytest.mark.parametrize("destino", ["0.0.0.0:32100", "localhost:5432", "127.0.0.1:0", "127.0.0.1:65536",
                                      "127.0.0.1:32100\n192.0.2.1:32100", "127.0.0.1:123,456"])
def test_rechaza_puertos_invalidos_y_limpia_el_contenedor(monkeypatch, destino):
    docker = Mock(side_effect=["contenedor", destino, ""])
    monkeypatch.setattr(bp, "_docker", docker)
    conectar = Mock()
    monkeypatch.setattr(bp.psycopg, "connect", conectar)
    with pytest.raises(ValueError):
        with bp.cluster_descartable():
            pytest.fail("No debe conectar")
    conectar.assert_not_called()
    docker.assert_called_with("rm", "-f", "contenedor")


def test_fija_la_ip_y_el_puerto_para_ambos_roles():
    base = bp.Base(32100, "micampo_test_ejemplo")
    for url in (bp.conninfo(base), bp.conninfo_app(base)):
        datos = conninfo_to_dict(url)
        assert datos["host"] == datos["hostaddr"] == "127.0.0.1"
        assert datos["port"] == "32100"
        assert datos["dbname"] == base.nombre
