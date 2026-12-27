"""Importación del catálogo base desde el CSV de la planilla (RN-30, RF-36)."""
import pathlib
from decimal import Decimal
import uuid

import pytest
from helpers import uno
from micampo.catalogo import CatalogoInvalido, importar, leer_csv

COLUMNAS = ("codigo,nombre,nombre_visible,alias,categoria,unidad,formulacion,principio_activo,concentracion_pct,"
            "cultivo_id,cultivo_nombre,variedad,kg_por_bolsa,semillas_por_bolsa,modelo,precio_referencia_usd,activo")
OPCIONALES = ",tipo_repuesto,rodado"


def fila(codigo, nombre, categoria="herbicida", unidad="l", *, alias="", formulacion="líquido", principio="",
         conc="", cultivo="", variedad="", kg="", semillas="", modelo="", precio="1", activo="TRUE",
         tipo="", rodado=""):
    """Una fila con el formato de la planilla; nombre_visible y cultivo_nombre van con basura, porque se ignoran."""
    celdas = [codigo, nombre, "se ignora", alias, categoria, unidad, formulacion, principio, conc, cultivo,
              "se ignora", variedad, kg, semillas, modelo, precio, activo, tipo, rodado]
    return ",".join(f'"{c}"' for c in map(str, celdas)) + "\n"


@pytest.fixture
def csv_tmp(tmp_path):
    def escribir(cuerpo: str, encabezado: str = COLUMNAS + OPCIONALES, separador: str = ","):
        ruta = tmp_path / f"catalogo_{uuid.uuid4().hex[:6]}.csv"
        texto = encabezado + "\n" + cuerpo
        if separador != ",":
            texto = texto.replace('","', f'"{separador}"').replace(",", separador)
        ruta.write_text(texto, encoding="utf-8-sig")
        return leer_csv(ruta)
    return escribir


@pytest.fixture
def admin_tx(admin):
    """Cada test trabaja dentro de una transacción que se revierte, sin dejar rastro en el catálogo."""
    admin.autocommit = False
    admin.execute("delete from catalogo_producto where not exists "
                  "(select 1 from producto p where p.catalogo_id = catalogo_producto.id)")
    admin.execute("savepoint inicio")
    yield admin
    admin.rollback()
    admin.autocommit = True


def test_carga_productos_de_cada_tipo(admin_tx, csv_tmp):
    filas = csv_tmp(
        fila(1101, "Glifosato", alias="Power Plus ; glifo 66 ;  glifo 66 ", principio="Glifosato", conc="66", precio="5.30")
        + fila(1102, "Glifosato", "herbicida", "kg", formulacion="sólido", conc="79", precio="7,10")
        + fila(6101, "Soja DM 60i62", "semilla", "bolsa", formulacion="", cultivo="1", variedad="DM 60i62", kg="40", precio="29")
        + fila(6102, "Maíz Nidera 7921", "semilla", "bolsa", formulacion="", cultivo="2", kg="22", semillas="80000", precio="170")
        + fila(7101, "Cubierta trasera", "repuesto", "unidad", formulacion="", modelo="Firestone", tipo="cubierta", rodado="18.4-38", precio="900")
        + fila(5101, "Urea", "fertilizante", "kg", formulacion="sólido", alias="46-0-0", precio="0.615")
    )
    res = importar(admin_tx, filas, aplicar=True)
    assert len(res.agregados) == 6
    assert "1101 Glifosato 66%" in res.agregados
    assert uno(admin_tx, "select alias from catalogo_producto where codigo = 1101") == ["Power Plus", "glifo 66"]
    assert uno(admin_tx, "select precio_referencia_usd from catalogo_producto where codigo = 1102") == Decimal("7.1")
    assert uno(admin_tx, "select formulacion from catalogo_producto where codigo = 1102") == "solido"
    assert uno(admin_tx, "select c.nombre from catalogo_producto p join cultivo c on c.id = p.cultivo_id where p.codigo = 6101") == "Soja"
    assert uno(admin_tx, "select semillas_por_bolsa from catalogo_producto where codigo = 6102") == 80000
    assert uno(admin_tx, "select rodado from catalogo_producto where codigo = 7101") == "18.4-38"


def test_volver_a_importar_actualiza_por_codigo_sin_duplicar(admin_tx, csv_tmp):
    importar(admin_tx, csv_tmp(fila(1201, "Cletodin", conc="24") + fila(1202, "Haloxifop", conc="54")), aplicar=True)
    # Se corrige el nombre (el código sigue igual) y se da de baja el otro destildando "activo".
    res = importar(admin_tx, csv_tmp(fila(1201, "Cletodim", conc="24", precio="6.5")
                                     + fila(1202, "Haloxifop", conc="54", activo="FALSE")), aplicar=True)
    assert sorted(res.actualizados) == ["1201 Cletodim 24%", "1202 Haloxifop 54%"]
    assert uno(admin_tx, "select count(*) from catalogo_producto where codigo = 1201") == 1
    assert uno(admin_tx, "select nombre from catalogo_producto where codigo = 1201") == "Cletodim"
    assert uno(admin_tx, "select activo from catalogo_producto where codigo = 1202") is False
    res = importar(admin_tx, csv_tmp(fila(1201, "Cletodim", conc="24", precio="6.5")
                                     + fila(1202, "Haloxifop", conc="54", activo="FALSE")), aplicar=True)
    assert len(res.sin_cambios) == 2 and not res.actualizados


def test_lo_que_falta_en_la_lista_se_informa_pero_no_se_toca(admin_tx, csv_tmp):
    importar(admin_tx, csv_tmp(fila(1301, "Atrazina", "herbicida", "kg", formulacion="sólido", conc="90")
                               + fila(1302, "Dicamba", conc="57.8")), aplicar=True)
    res = importar(admin_tx, csv_tmp(fila(1301, "Atrazina", "herbicida", "kg", formulacion="sólido", conc="90")), aplicar=True)
    assert res.fuera_de_la_lista == ["1302 Dicamba"]
    assert uno(admin_tx, "select activo from catalogo_producto where codigo = 1302") is True


def test_sin_aplicar_no_cambia_nada(admin_tx, csv_tmp):
    res = importar(admin_tx, csv_tmp(fila(1401, "Solo mirar")), aplicar=False)
    assert res.agregados == ["1401 Solo mirar"]
    assert uno(admin_tx, "select count(*) from catalogo_producto where codigo = 1401") == 0


def test_una_fila_mala_no_carga_ninguna_y_avisa_todos_los_errores(admin_tx, csv_tmp):
    filas = csv_tmp(
        fila(1501, "Bueno")                                                               # línea 2
        + fila(1502, "Malo 1", "herbicid")                                                # 3
        + fila(2503, "Malo 2", "herbicida")                                               # 4: código de insecticida
        + fila(6504, "Malo 3", "semilla", "bolsa", formulacion="", cultivo="1")           # 5: sin kg
        + fila(7505, "Malo 4", "repuesto", "unidad", formulacion="", tipo="filtro")       # 6: sin modelo
        + fila(1506, "Malo 5", precio="abc")                                              # 7
        + fila(1501, "Repetido")                                                          # 8: código repetido
        + fila(1508, "Bueno")                                                             # 9: identidad repetida
        + fila(6509, "Malo 6", "semilla", "bolsa", formulacion="", cultivo="99", kg="40") # 10
        + fila(1510, "Malo 7", formulacion="gel")                                         # 11
        + fila(1511, "Malo 8", conc="150")                                                # 12
        + fila(1512, "Malo 9", kg="40")                                                   # 13
    )
    with pytest.raises(CatalogoInvalido) as e:
        importar(admin_tx, filas, aplicar=True)
    texto = "\n".join(e.value.errores)
    for esperado in ("línea 3: categoría", "línea 4: el código 2503 no corresponde a herbicida",
                     "línea 5: una semilla necesita kg_por_bolsa", "línea 6: un repuesto necesita modelo",
                     "línea 7: precio_referencia_usd no es un número", "línea 8: el código 1501 está repetido",
                     "línea 9: 'Bueno' está repetido", "línea 10: cultivo '99' desconocido",
                     "línea 11: formulación 'gel' inválida", "línea 12: la concentración",
                     "línea 13: cultivo, variedad, kg_por_bolsa y semillas_por_bolsa son solo para semillas"):
        assert esperado in texto, esperado
    assert uno(admin_tx, "select count(*) from catalogo_producto where codigo between 1501 and 1599") == 0


def test_dos_concentraciones_o_formulaciones_son_productos_distintos(admin_tx, csv_tmp):
    res = importar(admin_tx, csv_tmp(fila(1601, "Imazetapir", conc="10.6")
                                     + fila(1602, "Imazetapir", "herbicida", "kg", formulacion="sólido")
                                     + fila(1603, "Imazetapir", "herbicida", "l")), aplicar=True)
    assert len(res.agregados) == 3


def test_ignora_las_filas_vacias_que_exporta_la_planilla(admin_tx, csv_tmp):
    vacia = ",".join(['""'] * 16) + ',"FALSE","",""\n'
    res = importar(admin_tx, csv_tmp(fila(1701, "Con datos") + vacia + vacia), aplicar=True)
    assert res.agregados == ["1701 Con datos"]


def test_acepta_el_csv_con_punto_y_coma(admin_tx, csv_tmp):
    res = importar(admin_tx, csv_tmp(fila(1801, "Desde Excel"), separador=";"), aplicar=True)
    assert res.agregados == ["1801 Desde Excel"]


def test_las_columnas_de_repuestos_son_opcionales(admin_tx, csv_tmp):
    res = importar(admin_tx, csv_tmp(fila(1901, "Sin columnas de repuesto").rsplit(",", 2)[0] + "\n",
                                     encabezado=COLUMNAS), aplicar=True)
    assert res.agregados == ["1901 Sin columnas de repuesto"]


def test_faltan_columnas(admin_tx, csv_tmp):
    with pytest.raises(CatalogoInvalido, match="faltan columnas"):
        importar(admin_tx, csv_tmp('"1","X","herbicida","l"\n', encabezado="codigo,nombre,categoria,unidad"), aplicar=True)


def test_el_archivo_del_repo_es_valido(admin_tx):
    ruta = pathlib.Path(__file__).resolve().parents[3] / "supabase" / "catalogo" / "catalogo_base.csv"
    importar(admin_tx, leer_csv(ruta), aplicar=False)


def test_precios_con_separador_de_miles(admin_tx, csv_tmp):
    filas = csv_tmp(fila(7201, "Cubierta grande", "repuesto", "unidad", formulacion="", modelo="M1", tipo="cubierta",
                         rodado="20.8-42", precio="1.234,56")
                    + fila(7202, "Cubierta chica", "repuesto", "unidad", formulacion="", modelo="M2", tipo="cubierta",
                           rodado="14.9-24", precio="1,234.50")
                    + fila(1203, "Barato", precio="0,615"))
    importar(admin_tx, filas, aplicar=True)
    assert uno(admin_tx, "select precio_referencia_usd from catalogo_producto where codigo = 7201") == Decimal("1234.56")
    assert uno(admin_tx, "select precio_referencia_usd from catalogo_producto where codigo = 7202") == Decimal("1234.50")
    assert uno(admin_tx, "select precio_referencia_usd from catalogo_producto where codigo = 1203") == Decimal("0.615")


def test_reimportar_con_otro_precio_no_cambia_los_productos_ya_agregados(admin_tx, csv_tmp):
    """RN-30: el precio del catálogo es solo el valor inicial de la copia del establecimiento."""
    from helpers import crear_establecimiento
    importar(admin_tx, csv_tmp(fila(1204, "Precio fijo", precio="10")), aplicar=True)
    m = crear_establecimiento(admin_tx, "Reimportar")
    admin_tx.execute("select app.fijar_contexto(%s, %s, 'panel')", (m["dueno"], m["est"]))
    prod = uno(admin_tx, "select app.producto_desde_catalogo(id) from catalogo_producto where codigo = 1204")
    importar(admin_tx, csv_tmp(fila(1204, "Precio fijo", precio="99")), aplicar=True)
    assert uno(admin_tx, "select precio_promedio_usd from producto where id = %s", prod) == Decimal("10")
    assert uno(admin_tx, "select precio_referencia_usd from catalogo_producto where codigo = 1204") == Decimal("99")


def test_silobolsas_y_otros_por_unidad(admin_tx, csv_tmp):
    """26/12/2026: las silobolsas son el 9 y van por unidad; «otro» admite también unidades (RN-14)."""
    filas = csv_tmp(fila(9101, "Silobolsa 9x75", "silobolsa", "unidad", formulacion="", precio="150")
                    + fila(8101, "Poste", "otro", "unidad", formulacion="")
                    + fila(8102, "Arena", "otro", "kg", formulacion=""))
    assert len(importar(admin_tx, filas, aplicar=True).agregados) == 3
    assert uno(admin_tx, "select categoria from catalogo_producto where codigo = 9101") == "silobolsa"
    with pytest.raises(CatalogoInvalido) as e:
        importar(admin_tx, csv_tmp(fila(9102, "En kilos", "silobolsa", "kg", formulacion="")
                                   + fila(1103, "Por unidad", "herbicida", "unidad")), aplicar=True)
    assert "los repuestos y las silobolsas van en 'unidad'" in str(e.value)
    assert "en 'unidad' van solo los repuestos, las silobolsas y los otros" in str(e.value)
