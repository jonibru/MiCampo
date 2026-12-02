"""Controles de la última pasada (decisión del equipo del 2/12/2026).

* Una labor con un tipo de cambio dicho de 0, negativo o NaN da un error claro (RN-01), no "division by zero".
* Los textos obligatorios no pueden ser solo blancos (tabulaciones, saltos de línea): modelo de un repuesto,
  rodado de una cubierta, descripción de la labor "otra" e id del mensaje en el canal.
"""
from decimal import Decimal as D

import psycopg
import pytest
from helpers import codigo_libre, crear_establecimiento, ctx, uno


class _Deshacer(Exception):
    pass


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Controles")


def labor(app, m, codigo, **extra):
    cols = ["establecimiento_id", "lote_id", "tipo_labor_id", "fecha", "ha", *extra]
    vals = [m["est"], m["lote"], uno(app, "select id from tipo_labor where codigo = %s", codigo), "2026-11-20", 10,
            *extra.values()]
    return uno(app, f"insert into labor ({', '.join(cols)}) values ({', '.join(['%s'] * len(vals))}) returning id", *vals)


@pytest.mark.parametrize("tc", [0, -1000, D("NaN")])
def test_labor_con_tipo_de_cambio_invalido_da_un_error_claro(app, m, tc):
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="tipo de cambio tiene que ser mayor que cero"):
        with app.transaction():
            labor(app, m, "disco", contratado=True, moneda="ARS", tipo_cambio=tc, precio_ha_declarado=30000)
    with pytest.raises(psycopg.errors.CheckViolation, match="tipo de cambio tiene que ser mayor que cero"):
        with app.transaction():
            labor(app, m, "disco", contratado=True, moneda="ARS", tipo_cambio=tc, costo_declarado=300000)


def test_labor_con_tipo_de_cambio_valido_sigue_andando(app, m):
    ctx(app, m["dueno"], m["est"])
    lab = labor(app, m, "disco", contratado=True, moneda="ARS", tipo_cambio=1000, precio_ha_declarado=30000)
    assert uno(app, "select costo_servicio_usd from labor where id = %s", lab) == 300


@pytest.mark.parametrize("descripcion", ["\t", "\n\r ", None])
def test_la_labor_otra_lleva_una_descripcion_visible(app, m, descripcion):
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.errors.CheckViolation, match="descripción"):
        with app.transaction():
            labor(app, m, "otra", descripcion=descripcion, costo_declarado=100)
    labor(app, m, "otra", descripcion="Arreglo de alambrado", costo_declarado=100)


def repuesto(app, m, **extra):
    valores = {"establecimiento_id": m["est"], "nombre": "Filtro", "categoria": "repuesto", "unidad": "unidad",
               "tipo_repuesto": "filtro", "modelo": "PH-1", **extra}
    cols = list(valores)
    return uno(app, f"insert into producto ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
               *valores.values())


def test_el_modelo_y_el_rodado_de_un_repuesto_no_son_solo_blancos(app, m):
    ctx(app, m["dueno"], m["est"])
    for extra in ({"modelo": "\t"}, {"modelo": "\n "},
                  {"tipo_repuesto": "cubierta", "modelo": "R1", "rodado": "\t\n"}):
        with pytest.raises(psycopg.errors.CheckViolation):
            with app.transaction():
                repuesto(app, m, **extra)
    repuesto(app, m, tipo_repuesto="cubierta", modelo="R1", rodado="18.4-34")


@pytest.mark.parametrize("modelo", ["PH-1\t", " ph-1", "PH-​1", "\nPH-1\r\n", "Ph-1　"])
def test_un_repuesto_no_se_duplica_con_blancos_raros(app, m, modelo):
    """app.normalizar nueva y el índice de repuestos reconstruido (tabla mergeada)."""
    ctx(app, m["dueno"], m["est"])
    repuesto(app, m)
    with pytest.raises(psycopg.errors.UniqueViolation):
        with app.transaction():
            repuesto(app, m, modelo=modelo)


@pytest.mark.parametrize("texto", ["​", "‌‍", "⁠", "﻿", "​ 　"])
def test_los_blancos_de_ancho_cero_no_cuentan_como_visibles(app, m, texto):
    ctx(app, m["dueno"], m["est"])
    for funcion, extra in ((repuesto, {"modelo": texto}),
                           (labor, {"codigo": "otra", "descripcion": texto, "costo_declarado": 1})):
        with pytest.raises(psycopg.errors.CheckViolation):
            with app.transaction():
                if funcion is labor:
                    labor(app, m, extra.pop("codigo"), **extra)
                else:
                    funcion(app, m, **extra)
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            app.execute("insert into acopio (establecimiento_id, nombre) values (%s, %s)", (m["est"], texto))


def test_el_catalogo_tampoco_acepta_modelos_ni_rodados_en_blanco(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            sql = ("insert into catalogo_producto (codigo, nombre, categoria, unidad, tipo_repuesto, modelo, rodado) "
                   "values (%s, 'Cubierta', 'repuesto', 'unidad', %s, %s, %s)")
            for tipo, modelo, rodado in (("filtro", "\t", None), ("cubierta", "R1", "\n")):
                with pytest.raises(psycopg.errors.CheckViolation):
                    with admin.transaction():
                        admin.execute(sql, (codigo_libre(admin, "repuesto"), tipo, modelo, rodado))
            admin.execute(sql, (codigo_libre(admin, "repuesto"), "cubierta", "R1", "18.4-34"))
            raise _Deshacer


def test_el_id_del_mensaje_en_el_canal_no_es_solo_blancos(app):
    with pytest.raises(psycopg.errors.CheckViolation):
        with app.transaction():
            app.execute("select app.encolar_mensaje('whatsapp', %s, '+5491100000009', 'texto', 'hola', null, now())", ("\t\n",))
