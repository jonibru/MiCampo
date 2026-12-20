"""Activar el WhatsApp de una cuenta nueva mandándole al bot el código del panel (RF-23, RB-15, RNF-16)."""
import uuid

import pytest
from bot.test_audios_bot import AlmacenFalso
from db.helpers import crear_establecimiento, nuevo_telefono
from micampo.bot import textos
from micampo.bot.worker import Worker
from micampo.db import transaccion
from micampo.operaciones.cuenta import nuevo_codigo_telefono

V = textos.VERIFICACION


def pedir_codigo(pool, usuario):
    with transaccion(pool, usuario, origen="panel") as conn:
        return nuevo_codigo_telefono(conn)[0]


def sin_activar(admin, nombre):
    e = crear_establecimiento(admin, nombre)
    e["tel"] = admin.execute("update usuario set telefono_por_verificar = true where id = %s "
                             "returning telefono_whatsapp", (e["dueno"],)).fetchone()[0]
    return e


@pytest.fixture
def nueva(admin, pool):
    """Un dueño que creó su cuenta y todavía no activó el WhatsApp, con un código vigente."""
    e = sin_activar(admin, "Cuenta nueva")
    return {**e, "codigo": pedir_codigo(pool, e["dueno"])}


def otro_codigo(codigo):
    return f"{(int(codigo) + 1) % 10**6:06d}"


def mandar(worker, enviar, canal, tel, texto=None, **kw):
    m = enviar(tel, texto, **kw)
    worker.procesar_todo()
    return m, canal.ultimo().texto


def por_verificar(admin, usuario):
    return admin.execute("select telefono_por_verificar from usuario where id = %s", (usuario,)).fetchone()[0]


def intentos(admin, usuario):
    return admin.execute("select codigo_intentos from usuario where id = %s", (usuario,)).fetchone()[0]


def lluvias(admin, est):
    return admin.execute("select count(*) from lluvia where establecimiento_id = %s", (est,)).fetchone()[0]


@pytest.mark.parametrize("forma", ["{c}", "  {c} ", "{a} {b}", "{a}-{b}", "Hola, mi código es {c}."])
def test_el_codigo_activa_el_telefono_sin_llamar_al_modelo(worker, canal, modelo, admin, enviar, nueva, forma):
    c = nueva["codigo"]
    m, respuesta = mandar(worker, enviar, canal, nueva["tel"], forma.format(c=c, a=c[:3], b=c[3:]))
    assert respuesta == V["verificado"] and modelo.llamadas == []
    assert admin.execute("select telefono_por_verificar, telefono_verificado_en is not null, codigo_verificacion_hash "
                         "from usuario where id = %s", (nueva["dueno"],)).fetchone() == (False, True, None)
    assert admin.execute("select estado, error from mensaje_bot where id = %s", (m,)).fetchone() == ("ejecutado", None)

    # Desde el próximo mensaje carga como cualquiera.
    mandar(worker, enviar, canal, nueva["tel"], "ayer llovieron 20 mm")
    mandar(worker, enviar, canal, nueva["tel"], "si")
    assert lluvias(admin, nueva["est"]) == 1


def test_hasta_activarlo_no_carga_ni_llama_al_modelo(worker, canal, modelo, admin, enviar, nueva):
    m, respuesta = mandar(worker, enviar, canal, nueva["tel"], "ayer llovieron 20 mm")
    assert respuesta == V["falta"] and modelo.llamadas == []
    # El mensaje no queda a nombre de la cuenta: si el teléfono es ajeno, quien la creó no lee lo que escribe.
    assert admin.execute("select estado, usuario_id, establecimiento_id from mensaje_bot where id = %s",
                         (m,)).fetchone() == ("rechazado", None, None)
    assert lluvias(admin, nueva["est"]) == 0 and intentos(admin, nueva["dueno"]) == 0


def test_hasta_activarlo_no_baja_audios(pool, canal, modelo, reloj, admin, enviar, nueva):
    bajados = []
    canal.descargar_media = lambda media_id: bajados.append(media_id)
    almacen = AlmacenFalso()
    worker = Worker(pool, canal, modelo, reloj, almacen)
    _, respuesta = mandar(worker, enviar, canal, nueva["tel"], tipo="audio", media_id="m-1")
    assert respuesta == V["falta"] and bajados == [] and almacen.guardados == {}


def test_desde_otro_telefono_el_codigo_no_sirve(worker, canal, admin, enviar, nueva):
    """RB-15: un número desconocido con el código correcto sigue siendo desconocido, y no gasta intentos."""
    _, respuesta = mandar(worker, enviar, canal, nuevo_telefono(), nueva["codigo"])
    assert respuesta == textos.NO_REGISTRADO
    assert por_verificar(admin, nueva["dueno"]) and intentos(admin, nueva["dueno"]) == 0


def test_a_los_cinco_intentos_ese_codigo_ya_no_sirve(worker, canal, pool, admin, enviar, nueva):
    malo = otro_codigo(nueva["codigo"])
    respuestas = [mandar(worker, enviar, canal, nueva["tel"], malo)[1] for _ in range(5)]
    assert respuestas == [V["incorrecto"]] * 4 + [V["bloqueado"]]
    assert mandar(worker, enviar, canal, nueva["tel"], nueva["codigo"])[1] == V["bloqueado"]
    assert por_verificar(admin, nueva["dueno"])
    nuevo = pedir_codigo(pool, nueva["dueno"])
    assert mandar(worker, enviar, canal, nueva["tel"], nuevo)[1] == V["verificado"]


def test_codigo_vencido(worker, canal, admin, enviar, nueva):
    admin.execute("update usuario set codigo_vencimiento = now() where id = %s", (nueva["dueno"],))
    assert mandar(worker, enviar, canal, nueva["tel"], nueva["codigo"])[1] == V["vencido"]
    assert por_verificar(admin, nueva["dueno"])


def test_un_codigo_nuevo_reemplaza_al_anterior(worker, canal, pool, admin, enviar, nueva):
    nuevo = pedir_codigo(pool, nueva["dueno"])
    if nuevo != nueva["codigo"]:
        assert mandar(worker, enviar, canal, nueva["tel"], nueva["codigo"])[1] == V["incorrecto"]
    assert mandar(worker, enviar, canal, nueva["tel"], nuevo)[1] == V["verificado"]


def test_el_codigo_de_una_cuenta_no_activa_otra(worker, canal, pool, admin, enviar, nueva):
    """RNF-16: cada código vale solo para su cuenta."""
    otra = sin_activar(admin, "Otra nueva")
    while pedir_codigo(pool, otra["dueno"]) == nueva["codigo"]:
        pass
    assert mandar(worker, enviar, canal, otra["tel"], nueva["codigo"])[1] == V["incorrecto"]
    assert por_verificar(admin, otra["dueno"]) and por_verificar(admin, nueva["dueno"])


def test_el_mismo_mensaje_dos_veces_no_suma_dos_intentos(worker, admin, enviar, nueva):
    """RB-02: Meta puede repetir el webhook."""
    id_canal = f"wamid.{uuid.uuid4().hex}"
    for _ in range(2):
        enviar(nueva["tel"], otro_codigo(nueva["codigo"]), id_canal=id_canal)
        worker.procesar_todo()
    assert intentos(admin, nueva["dueno"]) == 1


def test_los_usuarios_de_antes_siguen_igual(worker, canal, modelo, admin, enviar):
    """Los que ya existían y los encargados invitados tienen telefono_verificado_en vacío y cargan sin activar nada."""
    est = crear_establecimiento(admin, "De antes")
    for usuario in (est["dueno"], est["encargado"]):
        tel, verificado = admin.execute("select telefono_whatsapp, telefono_verificado_en from usuario where id = %s",
                                        (usuario,)).fetchone()
        assert verificado is None
        mandar(worker, enviar, canal, tel, "ayer llovieron 20 mm")
        mandar(worker, enviar, canal, tel, "si")
    assert lluvias(admin, est["est"]) == 2
