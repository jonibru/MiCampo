"""Dos dueños en el mismo establecimiento (Juan y su hermano Pedro), cada uno desde su celular (RB-01, RB-10, RB-22,
RNF-16). Cada carga queda a nombre de quien la mandó y nadie pisa ni deshace lo del otro."""
import pytest
from db.helpers import crear_establecimiento, nuevo_telefono

LLUVIA_JUAN = "ayer llovieron 23 mm"
LLUVIA_PEDRO = "hoy llovieron 11 mm"


@pytest.fixture
def est(admin):
    datos = crear_establecimiento(admin, "La Estancia")
    admin.execute("update usuario set nombre = 'Juan Pérez' where id = %s", (datos["dueno"],))
    datos["tel_juan"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                      (datos["dueno"],)).fetchone()[0]
    datos["pedro"] = admin.execute("insert into usuario (nombre, telefono_whatsapp) values ('Pedro Pérez', %s) "
                                   "returning id", (nuevo_telefono(),)).fetchone()[0]
    admin.execute("insert into membresia (usuario_id, establecimiento_id, rol) values (%s, %s, 'dueno')",
                  (datos["pedro"], datos["est"]))
    datos["tel_pedro"] = admin.execute("select telefono_whatsapp from usuario where id = %s",
                                       (datos["pedro"],)).fetchone()[0]
    return datos


def hablar(worker, enviar, tel, *mensajes):
    for m in mensajes:
        enviar(tel, m)
        worker.procesar_todo()


def lluvias(admin, est):
    return admin.execute("select mm, creado_por, origen, anulada_en is not null from lluvia "
                         "where establecimiento_id = %s order by mm", (est["est"],)).fetchall()


def test_los_dos_cargan_en_la_misma_cuenta_y_cada_carga_queda_a_nombre_de_quien_la_mando(worker, admin, enviar, est):
    hablar(worker, enviar, est["tel_juan"], LLUVIA_JUAN, "Sí")
    hablar(worker, enviar, est["tel_pedro"], LLUVIA_PEDRO, "Sí")
    assert [(float(mm), por, origen, anulada) for mm, por, origen, anulada in lluvias(admin, est)] == [
        (11.0, est["pedro"], "bot", False), (23.0, est["dueno"], "bot", False)]


def test_los_borradores_de_cada_uno_son_independientes(worker, canal, admin, enviar, est):
    """Los dos esperan confirmación a la vez: el Sí de cada uno confirma su propia carga (RB-22)."""
    enviar(est["tel_juan"], LLUVIA_JUAN)
    enviar(est["tel_pedro"], LLUVIA_PEDRO)
    worker.procesar_todo()
    assert "23 mm" in canal.textos(est["tel_juan"])[-1] and "11 mm" in canal.textos(est["tel_pedro"])[-1]
    hablar(worker, enviar, est["tel_pedro"], "Sí")
    assert [(float(mm), por) for mm, por, _, _ in lluvias(admin, est)] == [(11.0, est["pedro"])]
    hablar(worker, enviar, est["tel_juan"], "Sí")
    assert [(float(mm), por) for mm, por, _, _ in lluvias(admin, est)] == [(11.0, est["pedro"]), (23.0, est["dueno"])]


def test_deshacer_anula_solo_lo_ultimo_de_quien_lo_pide(worker, admin, enviar, est):
    hablar(worker, enviar, est["tel_juan"], LLUVIA_JUAN, "Sí")
    hablar(worker, enviar, est["tel_pedro"], LLUVIA_PEDRO, "Sí")
    hablar(worker, enviar, est["tel_juan"], "deshacer", "Sí")          # Pedro cargó después, pero Juan deshace lo suyo
    assert [(float(mm), anulada) for mm, _, _, anulada in lluvias(admin, est)] == [(11.0, False), (23.0, True)]


def test_ambos_son_duenos_del_mismo_establecimiento(admin, est):
    filas = admin.execute("select u.nombre, m.rol, m.activa from membresia m join usuario u on u.id = m.usuario_id "
                          "where m.establecimiento_id = %s and m.rol = 'dueno' order by u.nombre",
                          (est["est"],)).fetchall()
    assert filas == [("Juan Pérez", "dueno", True), ("Pedro Pérez", "dueno", True)]
