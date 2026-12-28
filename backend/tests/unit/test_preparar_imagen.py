"""La imagen de Postgres de los tests: siempre por el mismo digest, desde la caché de CI o con reintento."""
import subprocess
from unittest.mock import Mock

import pytest

import base_prueba as bp
import preparar_imagen as pi


class DockerFalso:
    """Simula `docker pull/load/save/image inspect` con las referencias que quedan en el equipo."""

    def __init__(self, fallan=(), referencias_al_cargar=(bp.DIGEST,)):
        self.locales, self.llamadas, self.fallan = set(), [], list(fallan)
        self.referencias_al_cargar = referencias_al_cargar

    def __call__(self, args, **_opciones):
        args = list(args)
        assert args[0] == "docker"
        orden, ultimo = args[1], args[-1]
        if orden == "image":
            return subprocess.CompletedProcess(args, 0 if ultimo in self.locales else 1)
        self.llamadas.append(args[1:])
        if orden == "save":  # escribe antes de fallar, como cuando se llena el disco a mitad de camino
            with open(args[args.index("-o") + 1], "w", encoding="utf-8") as archivo:
                archivo.write("imagen")
        if orden in self.fallan:
            self.fallan.remove(orden)  # cada entrada de `fallan` es una falla sola
            raise subprocess.CalledProcessError(1, args)
        if orden == "pull":
            self.locales.add(ultimo)
        elif orden == "load":
            self.locales.update(self.referencias_al_cargar)
        return subprocess.CompletedProcess(args, 0)

    def pedidos(self, orden):
        return [llamada[-1] for llamada in self.llamadas if llamada[0] == orden]


@pytest.fixture
def docker(monkeypatch):
    def armar(**opciones):
        falso = DockerFalso(**opciones)
        monkeypatch.setattr(subprocess, "run", falso)
        return falso
    monkeypatch.setattr(pi.time, "sleep", Mock())
    return armar


def test_todos_los_origenes_usan_el_mismo_digest():
    assert len(bp.ORIGENES) == 3
    assert bp.IMAGEN in bp.ORIGENES
    for referencia in bp.ORIGENES:
        assert referencia.endswith(f"supabase/postgres@{bp.DIGEST}")


def test_sin_imagen_local_se_usa_la_referencia_de_siempre(docker):
    docker()
    assert bp.imagen_disponible() == bp.IMAGEN


def test_sin_docker_instalado_no_rompe_las_pruebas_unitarias(monkeypatch):
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=FileNotFoundError))
    assert bp.imagen_disponible() == bp.IMAGEN


@pytest.mark.parametrize("referencia", [bp.DIGEST, *bp.ORIGENES])
def test_usa_la_imagen_que_ya_esta_en_el_equipo(docker, referencia):
    docker().locales.add(referencia)
    assert bp.imagen_disponible() == referencia


def test_el_contenedor_corre_la_imagen_disponible(monkeypatch):
    monkeypatch.setattr(bp, "imagen_disponible", lambda: bp.DIGEST)
    arrancar = Mock(side_effect=["contenedor", "puerto inválido", ""])
    monkeypatch.setattr(bp, "_docker", arrancar)
    with pytest.raises(ValueError):
        with bp.cluster_descartable():
            pytest.fail("No debe conectar")
    assert bp.DIGEST in arrancar.call_args_list[0].args


def test_con_cache_no_baja_nada(docker, tmp_path):
    falso, archivo = docker(), tmp_path / "imagen.tar"
    archivo.write_text("imagen", encoding="utf-8")
    assert pi.preparar(archivo) == bp.DIGEST
    assert falso.pedidos("load") == [str(archivo)]
    assert falso.pedidos("pull") == [] and falso.pedidos("save") == []


def test_sin_cache_baja_por_digest_y_la_guarda(docker, tmp_path):
    falso, archivo = docker(), tmp_path / "imagen.tar"
    assert pi.preparar(archivo) == bp.ORIGENES[0]
    assert falso.pedidos("pull") == [bp.ORIGENES[0]]
    assert falso.pedidos("save") == [bp.ORIGENES[0]]
    assert archivo.exists()


def test_si_un_registro_falla_prueba_el_siguiente(docker, tmp_path):
    falso = docker(fallan=["pull"])
    assert pi.preparar(tmp_path / "imagen.tar") == bp.ORIGENES[1]
    assert falso.pedidos("pull") == list(bp.ORIGENES[:2])


def test_reintenta_una_vuelta_entera_antes_de_rendirse(docker, tmp_path):
    falso = docker(fallan=["pull"] * len(bp.ORIGENES))
    assert pi.preparar(tmp_path / "imagen.tar") == bp.ORIGENES[0]
    assert len(falso.pedidos("pull")) == len(bp.ORIGENES) + 1
    pi.time.sleep.assert_called_once()


def test_si_no_baja_de_ningun_lado_falla(docker, tmp_path):
    falso = docker(fallan=["pull"] * 100)
    with pytest.raises(SystemExit, match=bp.DIGEST):
        pi.preparar(tmp_path / "imagen.tar")
    assert falso.pedidos("pull") == list(bp.ORIGENES) * pi.VUELTAS
    assert falso.pedidos("save") == []


def test_una_cache_rota_no_frena_la_descarga(docker, tmp_path):
    falso, archivo = docker(fallan=["load"]), tmp_path / "imagen.tar"
    archivo.write_text("basura", encoding="utf-8")
    assert pi.preparar(archivo) == bp.ORIGENES[0]
    assert falso.pedidos("pull") == [bp.ORIGENES[0]]


def test_si_la_cache_no_deja_referencia_por_digest_avisa_y_baja(docker, tmp_path, capsys):
    """El almacén clásico de Docker pierde el digest al cargar: no se corre una imagen sin identificar."""
    falso, archivo = docker(referencias_al_cargar=()), tmp_path / "imagen.tar"
    archivo.write_text("imagen", encoding="utf-8")
    assert pi.preparar(archivo) == bp.ORIGENES[0]
    assert falso.pedidos("pull") == [bp.ORIGENES[0]]
    assert "::warning::" in capsys.readouterr().out


def test_si_no_puede_guardar_no_deja_un_archivo_a_medias(docker, tmp_path, capsys):
    docker(fallan=["save"])
    archivo = tmp_path / "imagen.tar"
    assert pi.preparar(archivo) == bp.ORIGENES[0]
    assert not archivo.exists()
    assert "::warning::" in capsys.readouterr().out


def test_la_clave_de_la_cache_sale_del_digest(capsys):
    pi.main(["--clave"])
    assert capsys.readouterr().out == f"digest={bp.DIGEST.removeprefix('sha256:')}\n"


@pytest.mark.parametrize("ya_esta", [True, False])
def test_en_una_compu_propia_no_guarda_copia_ni_vuelve_a_bajar(docker, tmp_path, monkeypatch, ya_esta):
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "self-hosted")
    falso, archivo = docker(), tmp_path / "imagen.tar"
    if ya_esta:
        falso.locales.add(bp.ORIGENES[0])
    assert pi.preparar(archivo) == bp.ORIGENES[0]
    assert falso.pedidos("pull") == ([] if ya_esta else [bp.ORIGENES[0]])
    assert falso.pedidos("save") == [] and not archivo.exists()
