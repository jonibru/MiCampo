"""Tareas que corren mientras el worker sigue con el mensaje (micampo.bot.paralelo)."""
import threading

import pytest
from micampo.bot.paralelo import Tarea


def test_corre_mientras_quien_la_pidio_sigue():
    seguir = threading.Event()
    tarea = Tarea("prueba", lambda: seguir.wait(timeout=5))
    seguir.set()                                    # si crearla esperara a que termine, no se llegaría acá a tiempo
    assert tarea.resultado() is True


def test_devuelve_lo_que_dio_la_funcion_con_sus_argumentos():
    tarea = Tarea("prueba", lambda a, b=0: a + b, 2, b=3)
    assert tarea.resultado() == 5 and tarea.resultado() == 5


def test_una_falla_aparece_recien_al_pedir_el_resultado():
    def falla():
        raise ValueError("se cayó")
    tarea = Tarea("prueba", falla)
    with pytest.raises(ValueError, match="se cayó"):
        tarea.resultado()


def test_no_impide_que_el_servicio_se_apague():
    soltar, hilos = threading.Event(), []

    def trabajo():
        hilos.append(threading.current_thread())
        soltar.wait(timeout=5)
    tarea = Tarea("prueba", trabajo)
    soltar.set()
    tarea.resultado()
    assert hilos[0].daemon and hilos[0].name == "prueba"
