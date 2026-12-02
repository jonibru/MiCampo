"""Casos borde del catálogo v2, la siembra en semillas/ha, las tablas del bot y el importador del catálogo.

Los tests marcados con xfail(strict=True) reproducen errores encontrados: no se arreglan acá.
RN-13, RN-14, RN-30, RF-36, RB-02, RB-15, RB-18, RB-22, RB-26, RNF-16.
"""
import threading
import uuid
from decimal import Decimal as D

import psycopg
import pytest
from conftest import PASSWORD_APP, _conninfo
from helpers import codigo_libre, crear_establecimiento, ctx, falla, filas, uno
from psycopg.rows import dict_row

from micampo.catalogo import CatalogoInvalido, importar, leer_csv


# Auxiliares ------------------------------------------------------------------------------------------

def telefono(admin, usuario):
    return uno(admin, "select telefono_whatsapp from usuario where id = %s", usuario)


def encolar(conn, tel, texto="Llovieron 20 mm", enviado="2026-12-01 10:00-03", id_canal=None):
    return filas(conn, "select * from app.encolar_mensaje('whatsapp', %s, %s, 'texto', %s, null, %s)",
                 id_canal or f"wamid.{uuid.uuid4().hex}", tel, texto, enviado)[0]


def limpiar_cola(admin):
    admin.execute("update mensaje_bot set estado = 'ejecutado' "
                  "where estado in ('recibido', 'procesando', 'esperando_confirmacion')")


def conexion_app(base):
    return psycopg.connect(_conninfo(base, "micampo_app", PASSWORD_APP))


def buscar(app, texto, categoria=None, limite=10):
    with app.cursor(row_factory=dict_row) as cur:
        return cur.execute("select * from app.buscar_productos(%s, %s, %s)", (texto, categoria, limite)).fetchall()


@pytest.fixture
def m(admin):
    return crear_establecimiento(admin, "Bordes A")


@pytest.fixture
def otro(admin):
    return crear_establecimiento(admin, "Bordes B")


@pytest.fixture
def sufijo():
    return uuid.uuid4().hex[:6]


def catalogo(admin, nombre, categoria, unidad, **extra):
    cols = ["codigo", "nombre", "categoria", "unidad", *extra]
    vals = [codigo_libre(admin, categoria), nombre, categoria, unidad, *extra.values()]
    return uno(admin, f"insert into catalogo_producto ({', '.join(cols)}) values ({', '.join(['%s'] * len(vals))}) "
                      "returning id", *vals)


def siembra(app, m, cultivo_codigo, ha):
    cultivo = uno(app, "select id from cultivo where codigo = %s", cultivo_codigo)
    return uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha, cultivo_id) "
                    "values (%s, %s, (select id from tipo_labor where codigo = 'siembra'), '2026-11-20', %s, %s) returning id",
               m["est"], m["lote"], ha, cultivo)


# =====================================================================================================
# Plata: siembra en semillas/ha (RN-13) y precios en la búsqueda (RB-18, RB-26)
# =====================================================================================================

@pytest.mark.parametrize("dosis, ha, semillas_bolsa, precio", [
    (70000, D("33.3"), 80000, D("170")),
    (72500, D("12.75"), 80000, D("212.5")),
    (55000, D("7.01"), 150000, D("189.99")),   # girasol
    (68000, D("0.5"), 80000, D("170")),
    (80000, D("99.99"), 80000, D("170")),
])
def test_semillas_por_ha_redondea_poco_y_el_costo_sale_de_las_bolsas_guardadas(app, admin, m, sufijo, dosis, ha, semillas_bolsa, precio):
    maiz = uno(admin, "select id from cultivo where codigo = 2")
    cat = catalogo(admin, f"Maíz B{sufijo}", "semilla", "bolsa", cultivo_id=maiz, kg_por_bolsa=22,
                   semillas_por_bolsa=semillas_bolsa, precio_referencia_usd=precio)
    try:
        ctx(app, m["dueno"], m["est"])
        sem = uno(app, "select app.producto_desde_catalogo(%s)", cat)
        s = siembra(app, m, 2, ha)
        i = uno(app, "insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, unidad) "
                     "values (%s, %s, %s, %s, 'semilla') returning id", m["est"], s, sem, dosis)
        cantidad, bolsas, costo = filas(app, "select cantidad, cantidad_producto, costo_usd from labor_insumo where id = %s", i)[0]
        exacto = D(dosis) * ha / semillas_bolsa
        assert cantidad == D(dosis) * ha
        assert abs(bolsas - exacto) <= D("0.0005")
        assert costo == round(bolsas * precio, 2)
        assert abs(costo - exacto * precio) <= D("0.0005") * precio + D("0.005")
    finally:
        app.rollback()
        admin.execute("delete from catalogo_producto where id = %s", (cat,))


def test_siembra_con_la_cantidad_total_en_semillas_calcula_la_dosis(app, admin, m, sufijo):
    maiz = uno(admin, "select id from cultivo where codigo = 2")
    cat = catalogo(admin, f"Maíz T{sufijo}", "semilla", "bolsa", cultivo_id=maiz, kg_por_bolsa=22,
                   semillas_por_bolsa=80000, precio_referencia_usd=170)
    try:
        ctx(app, m["dueno"], m["est"])
        sem = uno(app, "select app.producto_desde_catalogo(%s)", cat)
        s = siembra(app, m, 2, 40)
        i = uno(app, "insert into labor_insumo (establecimiento_id, labor_id, producto_id, cantidad, unidad) "
                     "values (%s, %s, %s, 2800000, 'semilla') returning id", m["est"], s, sem)
        assert filas(app, "select dosis_ha, cantidad_producto, costo_usd from labor_insumo where id = %s", i) == [
            (D("70000"), D("35"), D("5950"))]
    finally:
        app.rollback()
        admin.execute("delete from catalogo_producto where id = %s", (cat,))


def test_semillas_que_no_llegan_a_una_milesima_de_bolsa_se_rechazan(app, admin, m, sufijo):
    maiz = uno(admin, "select id from cultivo where codigo = 2")
    cat = catalogo(admin, f"Maíz C{sufijo}", "semilla", "bolsa", cultivo_id=maiz, kg_por_bolsa=22,
                   semillas_por_bolsa=80000, precio_referencia_usd=170)
    try:
        ctx(app, m["dueno"], m["est"])
        sem = uno(app, "select app.producto_desde_catalogo(%s)", cat)
        s = siembra(app, m, 2, 1)
        with pytest.raises(psycopg.errors.CheckViolation, match="demasiado chica"):
            with app.transaction():
                app.execute("insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, unidad) "
                            "values (%s, %s, %s, 10, 'semilla')", (m["est"], s, sem))
    finally:
        app.rollback()
        admin.execute("delete from catalogo_producto where id = %s", (cat,))


def test_la_unidad_semilla_no_vale_para_un_herbicida(app, m):
    ctx(app, m["dueno"], m["est"])
    p = uno(app, "insert into producto (establecimiento_id, nombre, categoria, unidad, precio_inicial_usd) "
                 "values (%s, 'Herb semilla', 'herbicida', 'l', 5) returning id", m["est"])
    l = uno(app, "insert into labor (establecimiento_id, lote_id, tipo_labor_id, fecha, ha) "
                 "values (%s, %s, (select id from tipo_labor where codigo = 'fertilizacion'), '2026-11-20', 10) returning id",
            m["est"], m["lote"])
    with pytest.raises(psycopg.errors.CheckViolation, match="se carga en l"):
        with app.transaction():
            app.execute("insert into labor_insumo (establecimiento_id, labor_id, producto_id, dosis_ha, unidad) "
                        "values (%s, %s, %s, 2, 'semilla')", (m["est"], l, p))


def test_el_encargado_con_costos_habilitados_ve_el_precio_de_sus_productos(app, admin, m, sufijo):
    cat = catalogo(admin, f"Atra{sufijo}", "herbicida", "l", concentracion_pct=90, formulacion="liquido",
                   precio_referencia_usd=D("4.25"))
    try:
        ctx(app, m["dueno"], m["est"])
        propio = uno(app, "select app.producto_desde_catalogo(%s)", cat)
        app.execute("update establecimiento set visibilidad_encargado = 'costos' where id = %s", (m["est"],))
        ctx(app, m["encargado"], m["est"])
        res = {r["producto_id"]: r["precio_usd"] for r in buscar(app, f"atra{sufijo}")}
        assert res[propio] == D("4.25")
    finally:
        app.rollback()
        admin.execute("delete from catalogo_producto where id = %s", (cat,))


def test_buscar_con_contexto_de_un_establecimiento_ajeno_no_muestra_sus_productos_ni_precios(app, admin, m, otro, sufijo):
    cat = catalogo(admin, f"Paraq{sufijo}", "herbicida", "l", concentracion_pct=D("27.6"), precio_referencia_usd=3)
    try:
        ctx(app, otro["dueno"], otro["est"])
        propio_b = uno(app, "insert into producto (establecimiento_id, nombre, categoria, unidad, precio_inicial_usd) "
                            "values (%s, %s, 'herbicida', 'l', 99) returning id", otro["est"], f"Paraq{sufijo} casero")
        # El dueño de A fija como contexto el establecimiento B, del que no es miembro.
        ctx(app, m["dueno"], otro["est"])
        res = buscar(app, f"paraq{sufijo}")
        assert propio_b not in {r["producto_id"] for r in res}
        assert all(r["precio_usd"] is None for r in res)
        # Un encargado dado de baja tampoco ve precios ni productos de su ex establecimiento.
        admin.execute("update membresia set activa = false where usuario_id = %s", (otro["encargado"],))
        ctx(app, otro["encargado"], otro["est"])
        res = buscar(app, f"paraq{sufijo}")
        assert propio_b not in {r["producto_id"] for r in res}
        assert all(r["precio_usd"] is None for r in res)
    finally:
        app.rollback()
        admin.execute("delete from catalogo_producto where id = %s", (cat,))


@pytest.mark.xfail(strict=True, reason="producto_desde_catalogo falla con UniqueViolation si el establecimiento ya tiene "
                                       "un producto propio con el mismo nombre, concentración y formulación")
def test_elegir_del_catalogo_un_producto_que_ya_existe_como_propio_no_rompe(app, admin, m, sufijo):
    cat = catalogo(admin, f"Clet{sufijo}", "herbicida", "l", concentracion_pct=24, formulacion="liquido",
                   precio_referencia_usd=D("6.5"))
    try:
        ctx(app, m["dueno"], m["est"])
        propio = uno(app, "insert into producto (establecimiento_id, nombre, categoria, unidad, concentracion_pct, formulacion, "
                          "precio_inicial_usd) values (%s, %s, 'herbicida', 'l', 24, 'liquido', 7) returning id",
                     m["est"], f"clet{sufijo}")
        # La búsqueda ofrece las dos opciones (la propia y la del catálogo) con el mismo nombre visible.
        assert {r["origen"] for r in buscar(app, f"Clet{sufijo}")} >= {"propio", "catalogo"}
        # Si la persona elige la del catálogo, se esperaba que use el producto que ya tiene (RN-14: es el mismo producto).
        with app.transaction():
            elegido = uno(app, "select app.producto_desde_catalogo(%s)", cat)
        assert elegido == propio
    finally:
        app.rollback()
        admin.execute("delete from catalogo_producto where id = %s", (cat,))


# =====================================================================================================
# Bot: aislamiento y permisos (RNF-16)
# =====================================================================================================

def test_el_backend_no_borra_ni_inserta_mensajes_ni_eventos(app, admin, m):
    mensaje = encolar(app, telefono(admin, m["dueno"]))[0]
    ctx(app, m["dueno"], m["est"])
    falla(app, psycopg.errors.InsufficientPrivilege, "delete from mensaje_bot where id = %s", mensaje)
    falla(app, psycopg.errors.InsufficientPrivilege, "delete from evento_bot where mensaje_id = %s", mensaje)
    falla(app, psycopg.errors.InsufficientPrivilege, "truncate mensaje_bot cascade")
    falla(app, psycopg.errors.InsufficientPrivilege,
          "insert into evento_bot (establecimiento_id, mensaje_id, paso) values (%s, %s, 'ejecutado')", m["est"], mensaje)


def test_el_backend_no_ejecuta_funciones_internas(app):
    for funcion in ["app.proteger_tabla(regclass, boolean, boolean)", "app.auditar()",
                    "app.labor_insumo_antes_de_insertar()"]:
        assert uno(app, "select has_function_privilege('micampo_app', %s::regprocedure, 'execute')", funcion) is False


@pytest.mark.xfail(strict=True, reason="actualizar_mensaje es security definer y no compara con el contexto: con el "
                                       "contexto de A se lee y se modifica un mensaje de B")
def test_con_contexto_de_un_establecimiento_no_se_actualiza_un_mensaje_de_otro(app, admin, m, otro):
    ajeno = encolar(app, telefono(admin, otro["dueno"]), texto="Compré 100 l de glifosato a 5 dólares")[0]
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.Error):
        with app.transaction():
            app.execute("select app.actualizar_mensaje(%s, 'cancelado')", (ajeno,))


@pytest.mark.xfail(strict=True, reason="registrar_evento es security definer y no compara con el contexto: con el "
                                       "contexto de A se agregan eventos a un mensaje de B")
def test_con_contexto_de_un_establecimiento_no_se_registran_eventos_en_un_mensaje_de_otro(app, admin, m, otro):
    ajeno = encolar(app, telefono(admin, otro["dueno"]))[0]
    ctx(app, m["dueno"], m["est"])
    with pytest.raises(psycopg.Error):
        with app.transaction():
            app.execute("select app.registrar_evento(%s, 'confirmado')", (ajeno,))


def test_los_eventos_de_un_mensaje_ajeno_o_de_un_desconocido_no_se_ven(app, admin, m, otro):
    ajeno = encolar(app, telefono(admin, otro["dueno"]))[0]
    desconocido = encolar(app, "+5491100009999")[0]
    app.execute("select app.registrar_evento(%s, 'error', '{\"motivo\": \"no registrado\"}')", (desconocido,))
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select count(*) from evento_bot where mensaje_id in (%s, %s)", ajeno, desconocido) == 0


# =====================================================================================================
# Bot: pérdida o duplicación (RB-02, RB-15, RB-22)
# =====================================================================================================

def test_membresia_dada_de_baja_identifica_a_la_persona_pero_sin_establecimiento(app, admin):
    e = crear_establecimiento(admin, "Baja de membresía")
    admin.execute("update membresia set activa = false where usuario_id = %s", (e["encargado"],))
    admin.execute("update usuario set ultimo_establecimiento_id = %s where id = %s", (e["est"], e["encargado"]))
    _, nuevo, usuario, est = encolar(app, telefono(admin, e["encargado"]))
    assert nuevo and usuario == e["encargado"] and est is None
    # Nadie lo ve desde el panel del establecimiento del que se fue.
    ctx(app, e["dueno"], e["est"])
    assert uno(app, "select count(*) from mensaje_bot where usuario_id = %s", e["encargado"]) == 0


def test_mismo_id_del_canal_con_otro_contenido_no_pisa_el_original(app, admin, m):
    tel = telefono(admin, m["dueno"])
    idc = f"wamid.pisar-{uuid.uuid4().hex}"
    primero = encolar(app, tel, "Llovieron 20 mm", id_canal=idc)
    segundo = encolar(app, "+5491100008888", "Llovieron 200 mm", id_canal=idc)
    assert segundo[1] is False and segundo[0] == primero[0] and segundo[2] == m["dueno"]
    ctx(app, m["dueno"], m["est"])
    assert uno(app, "select texto from mensaje_bot where id = %s", primero[0]) == "Llovieron 20 mm"


def test_el_mismo_mensaje_en_dos_webhooks_simultaneos_queda_una_vez(base_de_prueba, admin, m):
    tel = telefono(admin, m["dueno"])
    idc = f"wamid.simultaneo-{uuid.uuid4().hex}"
    resultado = {}
    with conexion_app(base_de_prueba) as c1, conexion_app(base_de_prueba) as c2:
        c2.execute("set statement_timeout = '10s'")
        primero = encolar(c1, tel, id_canal=idc)          # sin commit todavía

        def segundo():
            try:
                resultado["fila"] = encolar(c2, tel, id_canal=idc)
                c2.commit()
            except Exception as e:  # noqa: BLE001
                resultado["error"] = e

        hilo = threading.Thread(target=segundo)
        hilo.start()
        hilo.join(0.5)
        assert hilo.is_alive(), "el segundo webhook debería esperar al primero"
        c1.commit()
        hilo.join(10)
    assert "error" not in resultado, resultado.get("error")
    assert primero[1] is True and resultado["fila"][1] is False and resultado["fila"][0] == primero[0]
    assert uno(admin, "select count(*) from mensaje_bot where id_canal = %s", idc) == 1
    assert uno(admin, "select count(*) from evento_bot where mensaje_id = %s", primero[0]) == 1
    admin.execute("update mensaje_bot set estado = 'ejecutado' where id_canal = %s", (idc,))


@pytest.mark.xfail(strict=True, reason="tomar_mensaje con dos workers a la vez: el segundo no ve el 'procesando' sin "
                                       "confirmar del primero y toma otro mensaje de la misma persona (RB-22)")
def test_dos_workers_a_la_vez_no_toman_dos_mensajes_de_la_misma_persona(base_de_prueba, admin, m):
    limpiar_cola(admin)
    tel = telefono(admin, m["dueno"])
    primero = encolar(admin, tel, "primero", enviado="2026-12-01 09:00-03")[0]
    segundo = encolar(admin, tel, "segundo", enviado="2026-12-01 09:01-03")[0]
    try:
        with conexion_app(base_de_prueba) as w1, conexion_app(base_de_prueba) as w2:
            w2.execute("set lock_timeout = '5s'")
            assert filas(w1, "select id from app.tomar_mensaje()") == [(primero,)]   # w1 todavía no confirmó
            tomado_por_w2 = [r[0] for r in filas(w2, "select id from app.tomar_mensaje()")]
            w1.rollback()
            w2.rollback()
        assert segundo not in tomado_por_w2
    finally:
        admin.execute("update mensaje_bot set estado = 'ejecutado' where id in (%s, %s)", (primero, segundo))


def test_un_worker_que_se_cae_devuelve_el_mensaje_a_la_cola(base_de_prueba, admin, m):
    limpiar_cola(admin)
    mensaje = encolar(admin, telefono(admin, m["dueno"]), enviado="2026-12-01 08:00-03")[0]
    try:
        with conexion_app(base_de_prueba) as w1:
            assert filas(w1, "select id from app.tomar_mensaje()") == [(mensaje,)]
            w1.rollback()   # el worker se cae antes de confirmar
        assert uno(admin, "select estado from mensaje_bot where id = %s", mensaje) == "recibido"
    finally:
        admin.execute("update mensaje_bot set estado = 'ejecutado' where id = %s", (mensaje,))


# =====================================================================================================
# Importador del catálogo (RN-30, RF-36)
# =====================================================================================================

COLUMNAS = ["codigo", "nombre", "alias", "categoria", "unidad", "formulacion", "principio_activo", "concentracion_pct",
            "cultivo_id", "variedad", "kg_por_bolsa", "semillas_por_bolsa", "modelo", "precio_referencia_usd", "activo",
            "tipo_repuesto", "rodado"]


def fila(codigo, nombre, categoria="herbicida", unidad="l", **extra):
    valores = {"codigo": codigo, "nombre": nombre, "categoria": categoria, "unidad": unidad,
               "formulacion": "líquido" if categoria not in ("semilla", "repuesto") else "",
               "precio_referencia_usd": "1", "activo": "TRUE", **extra}
    return {c: str(valores.get(c, "")) for c in COLUMNAS}


def csv_de(tmp_path, *filas_, separador=","):
    """Escribe un CSV con todas las celdas entre comillas, como lo exporta la planilla."""
    lineas = [separador.join(COLUMNAS)]
    for f in filas_:
        lineas.append(separador.join('"' + f[c].replace('"', '""') + '"' for c in COLUMNAS))
    ruta = tmp_path / f"cat_{uuid.uuid4().hex[:6]}.csv"
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8-sig")
    return leer_csv(ruta)


@pytest.fixture
def admin_tx(admin):
    admin.autocommit = False
    admin.execute("delete from catalogo_producto where not exists "
                  "(select 1 from producto p where p.catalogo_id = catalogo_producto.id)")
    yield admin
    admin.rollback()
    admin.autocommit = True


def test_codigos_en_el_limite_de_cada_categoria(admin_tx, tmp_path):
    res = importar(admin_tx, csv_de(tmp_path,
                                    fila(1001, "Primero"), fila(1999, "Último"),
                                    fila(8001, "Otro primero", "otro", "l"), fila(8999, "Otro último", "otro", "l"),
                                    fila("01002", "Con cero adelante"), fila("1003.0", "Con punto cero")), aplicar=True)
    assert len(res.agregados) == 6
    assert uno(admin_tx, "select nombre from catalogo_producto where codigo = 1002") == "Con cero adelante"


@pytest.mark.parametrize("codigo, categoria, unidad", [
    (1000, "herbicida", "l"), (9001, "otro", "l"), (0, "herbicida", "l"),
    (-1101, "herbicida", "l"), ("1101.5", "herbicida", "l"), (2001, "herbicida", "l"), (10001, "herbicida", "l"),
    ("1.101", "herbicida", "l"), ("abc", "herbicida", "l"),
])
def test_codigos_fuera_de_rango_o_de_otra_categoria_se_rechazan(admin_tx, tmp_path, codigo, categoria, unidad):
    with pytest.raises(CatalogoInvalido):
        importar(admin_tx, csv_de(tmp_path, fila(codigo, "Malo", categoria, unidad)), aplicar=True)
    assert uno(admin_tx, "select count(*) from catalogo_producto") == 0


def test_una_fila_mala_no_deja_cargar_ninguna(admin_tx, tmp_path):
    with pytest.raises(CatalogoInvalido) as e:
        importar(admin_tx, csv_de(tmp_path, fila(1101, "Bueno"), fila(1102, "Malo", precio_referencia_usd="US$ 5"),
                                  fila(1103, "Otro malo", concentracion_pct="150")), aplicar=True)
    assert len(e.value.errores) == 2
    assert uno(admin_tx, "select count(*) from catalogo_producto") == 0


def test_filas_vacias_intercaladas_se_ignoran(admin_tx, tmp_path):
    vacia = {c: "" for c in COLUMNAS}
    solo_activo = {**vacia, "activo": "FALSE"}
    espacios = {**vacia, "codigo": "   ", "nombre": "  "}
    res = importar(admin_tx, csv_de(tmp_path, vacia, fila(1101, "Uno"), solo_activo, espacios, fila(1102, "Dos"), vacia),
                   aplicar=True)
    assert len(res.agregados) == 2


def test_decimales_con_coma_y_separador_punto_y_coma(admin_tx, tmp_path):
    res = importar(admin_tx, csv_de(tmp_path,
                                    fila(1101, "Paraquat", concentracion_pct="27,6", precio_referencia_usd="3,25"),
                                    fila(5101, "Urea", "fertilizante", "kg", formulacion="sólido", precio_referencia_usd="0,615"),
                                    separador=";"), aplicar=True)
    assert len(res.agregados) == 2
    assert filas(admin_tx, "select concentracion_pct, precio_referencia_usd from catalogo_producto where codigo = 1101") == [
        (D("27.6"), D("3.25"))]
    assert uno(admin_tx, "select precio_referencia_usd from catalogo_producto where codigo = 5101") == D("0.615")


def test_alias_con_espacios_mayusculas_tildes_y_repetidos(admin_tx, tmp_path):
    importar(admin_tx, csv_de(tmp_path, fila(1101, "Glifosato", alias=" ;Power  Plus ;; power plus; Glifó ; glifo ;  ;")),
             aplicar=True)
    assert uno(admin_tx, "select alias from catalogo_producto where codigo = 1101") == ["Power Plus", "Glifó"]


def test_alias_vacio_queda_como_lista_vacia(admin_tx, tmp_path):
    importar(admin_tx, csv_de(tmp_path, fila(1101, "Sin alias", alias=" ; ; ")), aplicar=True)
    assert uno(admin_tx, "select alias from catalogo_producto where codigo = 1101") == []


@pytest.mark.xfail(strict=True, reason="leer_csv parte el archivo con splitlines: una celda con varias líneas (Alt+Enter "
                                       "en la planilla) pierde el salto y pega las palabras ('Power PlusRoundup')")
def test_alias_en_varias_lineas_de_una_misma_celda_no_se_pegan(admin_tx, tmp_path):
    importar(admin_tx, csv_de(tmp_path, fila(1101, "Glifosato", alias="Power Plus\nRoundup")), aplicar=True)
    alias = uno(admin_tx, "select alias from catalogo_producto where codigo = 1101")
    assert "Power PlusRoundup" not in alias and ("Power Plus Roundup" in alias or alias == ["Power Plus", "Roundup"])


@pytest.mark.xfail(strict=True, reason="'1.234,56' (formato argentino) se lee como 1.23456: el precio queda mil veces menor")
def test_precio_con_separador_de_miles_argentino(admin_tx, tmp_path):
    try:
        importar(admin_tx, csv_de(tmp_path, fila(7101, "Cubierta", "repuesto", "unidad", tipo_repuesto="cubierta",
                                                 modelo="Firestone", rodado="18.4-38", precio_referencia_usd="1.234,56")),
                 aplicar=True)
    except CatalogoInvalido:
        return  # rechazarlo como ambiguo también es aceptable
    assert uno(admin_tx, "select precio_referencia_usd from catalogo_producto where codigo = 7101") == D("1234.56")


@pytest.mark.xfail(strict=True, reason="'80.000' o '80,000' semillas por bolsa se leen como 80: la siembra en semillas/ha "
                                       "descuenta mil veces más bolsas (RN-13)")
@pytest.mark.parametrize("valor", ["80.000", "80,000"])
def test_semillas_por_bolsa_con_separador_de_miles(admin_tx, tmp_path, valor):
    try:
        importar(admin_tx, csv_de(tmp_path, fila(6101, "Maíz DK", "semilla", "bolsa", cultivo_id="2", kg_por_bolsa="22",
                                                 semillas_por_bolsa=valor, precio_referencia_usd="170")), aplicar=True)
    except CatalogoInvalido:
        return
    assert uno(admin_tx, "select semillas_por_bolsa from catalogo_producto where codigo = 6101") == 80000


@pytest.mark.xfail(strict=True, reason="NaN rompe la validación con InvalidOperation e Infinity pasa la validación y "
                                       "falla recién en la base, en lugar de informarse como CatalogoInvalido")
@pytest.mark.parametrize("valor", ["NaN", "Infinity"])
def test_numeros_no_finitos_se_informan_como_error_del_catalogo(admin_tx, tmp_path, valor):
    with pytest.raises(CatalogoInvalido):
        importar(admin_tx, csv_de(tmp_path, fila(1101, "Raro", precio_referencia_usd=valor)), aplicar=True)


@pytest.mark.xfail(strict=True, reason="el importador no valida la escala: la base redondea (27.6555 → 27.656, kg 22.555 → "
                                       "22.56) y cada reimportación informa 'actualizado' aunque el CSV no cambió")
@pytest.mark.parametrize("columna, valor, categoria, unidad, extra", [
    ("concentracion_pct", "27.6555", "herbicida", "l", {}),
    ("kg_por_bolsa", "22.555", "semilla", "bolsa", {"cultivo_id": "2", "precio_referencia_usd": "170"}),
])
def test_reimportar_el_mismo_csv_con_muchos_decimales_no_cambia_nada(admin_tx, tmp_path, columna, valor, categoria, unidad, extra):
    codigo = 1101 if categoria == "herbicida" else 6101
    datos = fila(codigo, "Decimales", categoria, unidad, **{columna: valor, **extra})
    if categoria == "semilla":
        datos["kg_por_bolsa"] = valor
    importar(admin_tx, csv_de(tmp_path, datos), aplicar=True)
    res = importar(admin_tx, csv_de(tmp_path, datos), aplicar=True)
    assert res.actualizados == [] and len(res.sin_cambios) == 1


@pytest.mark.xfail(strict=True, reason="intercambiar los nombres de dos códigos en una misma importación choca con el "
                                       "índice único (no diferido) y la importación falla con UniqueViolation")
def test_corregir_dos_nombres_cruzados_en_una_misma_importacion(admin_tx, tmp_path):
    importar(admin_tx, csv_de(tmp_path, fila(1101, "Alfa"), fila(1102, "Beta")), aplicar=True)
    res = importar(admin_tx, csv_de(tmp_path, fila(1101, "Beta"), fila(1102, "Alfa")), aplicar=True)
    assert len(res.actualizados) == 2


def test_dos_filas_que_la_base_redondea_igual_no_cargan_nada(admin_tx, tmp_path):
    """27.6555 y 27.6556 pasan la validación pero en la base son el mismo producto: no debe quedar nada a medias."""
    with pytest.raises((CatalogoInvalido, psycopg.errors.UniqueViolation)):
        importar(admin_tx, csv_de(tmp_path, fila(1101, "Doble", concentracion_pct="27.6555"),
                                  fila(1102, "Doble", concentracion_pct="27.6556")), aplicar=True)
    admin_tx.rollback()
    assert uno(admin_tx, "select count(*) from catalogo_producto where nombre = 'Doble'") == 0
