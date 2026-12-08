"""Camiones guardados y los ajustes del pase final (decisiones del equipo del 2/12/2026).

* Camiones guardados (agregado al diseño): "lo mandé en el camión de Walter" completa solas las patentes del envío.
* Un camión por defecto en envíos y ventas desde el bolsón (RN-27).
* Textos opcionales (descripción, motivo, patentes, carta de porte): nulos o con algún carácter visible; "otro" lleva
  descripción.
* app.rechazar_no_finitos: nombres de check únicos aunque se recorten; un choque de nombres falla, no se calla.
"""
import psycopg
import pytest
from helpers import crear_establecimiento, ctx, falla, filas, uno


class _Deshacer(Exception):
    pass


@pytest.fixture(scope="module")
def g(admin):
    datos = {}
    for clave in ("A", "B"):
        e = crear_establecimiento(admin, f"Camiones {clave}")
        e["soja"] = uno(admin, "select id from cultivo where nombre = 'Soja'")
        e["acopio"] = uno(admin, "insert into acopio (establecimiento_id, nombre) values (%s, 'Acopio Norte') returning id",
                          e["est"])
        e["walter"] = uno(admin, "insert into camion (establecimiento_id, nombre, alias, patente_chasis, patente_acoplado) "
                                 "values (%s, 'Camión de Walter', '{\"el Scania\"}', 'ab 123 cd', 'AC-456-EF') returning id",
                          e["est"])
        datos[clave] = e
    return datos


def insertar(app, tabla, **valores):
    cols = list(valores)
    return uno(app, f"insert into {tabla} ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
               *valores.values())


def movimiento(app, e, clase="envio", **extra):
    base = {"envio": {"desde": "bolson", "hacia": "acopio", "acopio_id": e["acopio"]},
            "venta_bolson": {"tipo": "venta", "desde": "bolson", "hacia": "vendido", "precio_bruto_t_usd": 300},
            "venta_acopio": {"tipo": "venta", "desde": "acopio", "hacia": "vendido", "acopio_id": e["acopio"],
                             "precio_bruto_t_usd": 300},
            "ajuste": {"desde": "bolson"}}[clase]
    valores = {"establecimiento_id": e["est"], "cultivo_id": e["soja"], "fecha": "2027-04-20", "kg": 10000,
               "tipo": clase if clase in ("envio", "ajuste") else "venta", **base, **extra}
    return insertar(app, "movimiento_grano", **valores)


def patentes(app, id_):
    return filas(app, "select camion_id, patente_chasis, patente_acoplado from movimiento_grano where id = %s", id_)[0]


def rechaza(app, error, funcion, *args, **kwargs):
    with pytest.raises(error):
        with app.transaction():
            funcion(*args, **kwargs)


# Camiones guardados ------------------------------------------------------------------------------------

def test_el_camion_guarda_las_patentes_normalizadas(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    assert filas(app, "select nombre, alias, patente_chasis, patente_acoplado, activo from camion where id = %s",
                 a["walter"]) == [("Camión de Walter", ["el Scania"], "AB123CD", "AC456EF", True)]
    for i, (dicha, guardada) in enumerate((("abc 123", "ABC123"), ("AB-123-CD", "AB123CD"), (" ab.123.cd\t", "AB123CD"),
                                           ("ab 123​cd", "AB123CD"), ("ab–123–cd", "AB123CD"))):
        c = insertar(app, "camion", establecimiento_id=a["est"], nombre=f"Camión {i}", patente_chasis=dicha)
        assert uno(app, "select patente_chasis from camion where id = %s", c) == guardada, dicha
    # Al cambiarlas también se normalizan.
    app.execute("update camion set patente_acoplado = 'zz 999 zz' where id = %s", (a["walter"],))
    assert uno(app, "select patente_acoplado from camion where id = %s", a["walter"]) == "ZZ999ZZ"


@pytest.mark.parametrize("patente", ["", "  ", "\t\n", "-", " - . ", "​"])
def test_una_patente_de_solo_blancos_o_guiones_se_rechaza(app, g, patente):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, insertar, app, "camion", establecimiento_id=a["est"], nombre="Otro",
            patente_chasis=patente)
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, patente_acoplado=patente)


def test_un_camion_sin_patentes_se_puede_guardar(app, g):
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    c = insertar(app, "camion", establecimiento_id=a["est"], nombre="El de Juan")
    assert filas(app, "select patente_chasis, patente_acoplado from camion where id = %s", c) == [(None, None)]


@pytest.mark.parametrize("nombre", ["camión de walter", "CAMION DE WALTER", " Camión  de\tWalter ", "Camión de Walter "])
def test_el_nombre_del_camion_es_unico_normalizado(app, g, nombre):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    falla(app, psycopg.errors.UniqueViolation, "insert into camion (establecimiento_id, nombre) values (%s, %s)",
          a["est"], nombre)


@pytest.mark.parametrize("nombre", ["", "\t\n", "​"])
def test_el_nombre_del_camion_es_visible(app, g, nombre):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    falla(app, psycopg.errors.CheckViolation, "insert into camion (establecimiento_id, nombre) values (%s, %s)",
          a["est"], nombre)


def test_aislamiento_del_camion(app, g):
    a, b = g["A"], g["B"]
    ctx(app, b["dueno"], b["est"])
    assert uno(app, "select count(*) from camion where id = %s", a["walter"]) == 0
    assert app.execute("update camion set activo = false where id = %s", (a["walter"],)).rowcount == 0
    assert app.execute("delete from camion where id = %s", (a["walter"],)).rowcount == 0
    falla(app, psycopg.errors.InsufficientPrivilege, "insert into camion (establecimiento_id, nombre) values (%s, 'X')",
          a["est"])
    ctx(app, None, None)
    assert uno(app, "select count(*) from camion") == 0


def test_un_camion_de_otro_establecimiento_se_rechaza_sin_copiar_sus_patentes(app, g):
    a, b = g["A"], g["B"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.ForeignKeyViolation, movimiento, app, a, camion_id=b["walter"])


def test_las_patentes_se_completan_del_camion_y_quedan_fijas(app, g):
    """RN-10: si después cambia la patente del camión, el envío conserva la del momento."""
    a = g["A"]
    ctx(app, a["encargado"], a["est"])
    m = movimiento(app, a, camion_id=a["walter"])
    assert patentes(app, m) == (a["walter"], "AB123CD", "AC456EF")
    v = movimiento(app, a, "venta_bolson", camion_id=a["walter"], camiones=3)  # con varios camiones describe uno
    assert patentes(app, v) == (a["walter"], "AB123CD", "AC456EF")
    ctx(app, a["dueno"], a["est"])
    app.execute("update camion set patente_chasis = 'XX000XX' where id = %s", (a["walter"],))
    assert patentes(app, m) == (a["walter"], "AB123CD", "AC456EF")


def test_las_patentes_dichas_mandan(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    m = movimiento(app, a, camion_id=a["walter"], patente_chasis="zz 111 zz")
    assert patentes(app, m) == (a["walter"], "ZZ111ZZ", "AC456EF")
    m = movimiento(app, a, camion_id=a["walter"], patente_chasis="aa-111-aa", patente_acoplado="bb 222 bb")
    assert patentes(app, m) == (a["walter"], "AA111AA", "BB222BB")
    m = movimiento(app, a, patente_chasis="abc 123")  # sin camión guardado, normalizada igual
    assert patentes(app, m) == (None, "ABC123", None)


@pytest.mark.parametrize("clase, extra", [("ajuste", {}), ("venta_acopio", {}),
                                          ("ajuste", {"patente_acoplado": "AB123CD"})])
def test_camion_y_patentes_prohibidos_donde_no_hay_camiones(app, g, clase, extra):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    datos = {"camion_id": a["walter"]} if not extra else extra
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, clase, **datos)


def test_camion_prohibido_en_una_cosecha(admin, g):
    """Los movimientos de cosecha los genera el sistema (el backend no puede); igual, el check no deja camión en ellos."""
    a = g["A"]
    with pytest.raises(psycopg.errors.CheckViolation):
        with admin.transaction():
            admin.execute("insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, hacia, "
                          "cosecha_id, camion_id, creado_por, origen) values (%s, %s, '2027-04-20', 100, 'cosecha', "
                          "'bolson', gen_random_uuid(), %s, %s, 'panel')", (a["est"], a["soja"], a["walter"], a["dueno"]))


def test_un_camion_en_uso_no_se_borra_pero_se_da_de_baja(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    libre = insertar(app, "camion", establecimiento_id=a["est"], nombre="Sin uso")
    assert app.execute("delete from camion where id = %s", (libre,)).rowcount == 1
    m = movimiento(app, a, camion_id=a["walter"])
    app.execute("update movimiento_grano set anulada_en = now(), anulada_por = %s where id = %s", (a["dueno"], m))
    falla(app, psycopg.errors.ForeignKeyViolation, "delete from camion where id = %s", a["walter"])  # aun anulado
    app.execute("update camion set activo = false where id = %s", (a["walter"],))


def test_el_camion_queda_en_la_auditoria(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    c = insertar(app, "camion", establecimiento_id=a["est"], nombre="Auditado", patente_chasis="ab 1")
    assert filas(app, "select establecimiento_id, despues ->> 'patente_chasis' from auditoria where registro_id = %s",
                 c) == [(a["est"], "AB1")]


# Camión por defecto (RN-27) ------------------------------------------------------------------------------

@pytest.mark.parametrize("clase", ["envio", "venta_bolson"])
def test_un_camion_por_defecto_en_envios_y_ventas_desde_el_bolson(app, g, clase):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select camiones from movimiento_grano where id = %s", movimiento(app, a, clase)) == 1
    assert uno(app, "select camiones from movimiento_grano where id = %s", movimiento(app, a, clase, camiones=4)) == 4


@pytest.mark.parametrize("clase", ["ajuste", "venta_acopio"])
def test_sin_camiones_donde_no_corresponde(app, g, clase):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    assert uno(app, "select camiones from movimiento_grano where id = %s", movimiento(app, a, clase)) is None
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, clase, camiones=1)


# Textos opcionales: nulos o visibles; "otro" lleva descripción --------------------------------------------

@pytest.mark.parametrize("texto", ["", "   ", "\t\n", " ", "​"])
def test_los_textos_opcionales_no_son_vacios_ni_solo_blancos(app, g, texto):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, "ajuste", motivo=texto)
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, carta_porte=texto)
    rechaza(app, psycopg.errors.CheckViolation, movimiento, app, a, patente_chasis=texto)
    for tipo in ("otro", "viatico"):
        rechaza(app, psycopg.errors.CheckViolation, insertar, app, "costo_general", establecimiento_id=a["est"],
                mes="2026-11-01", tipo=tipo, monto=10, descripcion=texto)


def test_el_costo_otro_lleva_descripcion(app, g):
    a = g["A"]
    ctx(app, a["dueno"], a["est"])
    rechaza(app, psycopg.errors.CheckViolation, insertar, app, "costo_general", establecimiento_id=a["est"],
            mes="2026-11-01", tipo="otro", monto=10)
    falla(app, psycopg.errors.CheckViolation, "select app.cargar_costo_general('2026-11-01', 'otro', 10)")
    insertar(app, "costo_general", establecimiento_id=a["est"], mes="2026-11-01", tipo="otro", monto=10,
             descripcion="Arreglo del alambrado")
    insertar(app, "costo_general", establecimiento_id=a["est"], mes="2026-11-01", tipo="viatico", monto=10)  # opcional
    movimiento(app, a, "ajuste", motivo=None)
    movimiento(app, a, "ajuste", motivo="Consumo propio")


# Nombres de los checks de rechazar_no_finitos -------------------------------------------------------------

def test_dos_columnas_largas_reciben_checks_con_nombres_distintos(admin):
    larga = "z" * 30
    with pytest.raises(_Deshacer):
        with admin.transaction():
            admin.execute(f"create table public.{larga} (id uuid primary key, "
                          f"{'importe_muy_largo_' + 'a' * 30} numeric(10, 2), {'importe_muy_largo_' + 'b' * 30} numeric(10, 2))")
            admin.execute(f"select app.rechazar_no_finitos('public.{larga}')")
            admin.execute(f"select app.rechazar_no_finitos('public.{larga}')")  # dos veces no duplica ni falla
            nombres = [r[0] for r in filas(admin, "select conname from pg_constraint where conrelid = %s::regclass "
                                                  "and contype = 'c' order by conname", f"public.{larga}")]
            assert len(nombres) == 2 and len(set(nombres)) == 2 and all(len(n) <= 63 for n in nombres), nombres
            for valor in ("('NaN', null)", "(null, 'NaN')"):
                with pytest.raises(psycopg.errors.CheckViolation):
                    with admin.transaction():
                        admin.execute(f"insert into public.{larga} values (gen_random_uuid(), {valor[1:-1]})")
            raise _Deshacer


def test_un_choque_de_nombres_falla_en_vez_de_dejar_la_columna_sin_check(admin):
    with pytest.raises(_Deshacer):
        with admin.transaction():
            admin.execute("create table public.zz_choque (id uuid primary key, monto numeric(10, 2), otro integer, "
                          "constraint zz_choque_monto_finito check (otro > 0))")
            with pytest.raises(psycopg.errors.DuplicateObject, match="ya lo usa otra constraint"):
                with admin.transaction():
                    admin.execute("select app.rechazar_no_finitos('public.zz_choque')")
            raise _Deshacer
