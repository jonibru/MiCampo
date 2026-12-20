"""Reglas que toda tabla debe cumplir. Si alguien agrega una tabla sin protegerla, estos tests fallan."""
from helpers import filas

TABLAS_PUBLIC = "select c.oid, c.relname from pg_class c where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace"
TABLAS_GLOBALES = {"cultivo", "catalogo_producto", "tipo_cambio", "tipo_labor", "interruptor_bot", "error_sistema",
                    "invitacion"}  # sin establecimiento_id: solo lectura para el backend


def test_todas_las_tablas_tienen_rls_forzado(admin):
    for _, nombre, habilitado, forzado in filas(
        admin,
        "select c.oid, c.relname, c.relrowsecurity, c.relforcerowsecurity from pg_class c "
        "where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace",
    ):
        assert habilitado and forzado, f"{nombre}: falta ENABLE/FORCE ROW LEVEL SECURITY"


def test_anon_y_authenticated_no_tienen_acceso(admin):
    for oid, nombre in filas(admin, TABLAS_PUBLIC):
        for rol in ("anon", "authenticated"):
            for privilegio in ("select", "insert", "update", "delete", "truncate", "references", "trigger"):
                ok = admin.execute("select has_table_privilege(%s, %s, %s)", (rol, oid, privilegio)).fetchone()[0]
                assert not ok, f"{rol} tiene {privilegio} sobre {nombre}"


def test_anon_y_authenticated_no_llegan_al_esquema_app(admin):
    for rol in ("anon", "authenticated"):
        assert not admin.execute("select has_schema_privilege(%s, 'app', 'usage')", (rol,)).fetchone()[0]


def test_el_backend_solo_borra_las_listas_del_establecimiento(admin):
    borrables = {"campo", "lote", "acopio", "camion"}  # listas del establecimiento: se borran si no están en uso (RN-07)
    for oid, nombre in filas(admin, TABLAS_PUBLIC):
        puede = admin.execute("select has_table_privilege('micampo_app', %s, 'delete')", (oid,)).fetchone()[0]
        assert puede == (nombre in borrables), f"{nombre}: permiso DELETE inesperado ({puede})"


def test_el_backend_no_puede_truncar_ni_alterar(admin):
    for oid, nombre in filas(admin, TABLAS_PUBLIC):
        assert not admin.execute("select has_table_privilege('micampo_app', %s, 'truncate')", (oid,)).fetchone()[0], nombre
    assert not admin.execute("select has_schema_privilege('micampo_app', 'public', 'create')").fetchone()[0]


def test_el_rol_del_backend_no_saltea_rls(admin):
    super_, bypass = filas(admin, "select rolsuper, rolbypassrls from pg_roles where rolname = 'micampo_app'")[0]
    assert not super_ and not bypass


AUDITAR = ("select count(*) filter (where t.tgnargs = 0), count(*) filter (where t.tgnargs > 0) "
           "from pg_trigger t join pg_proc p on p.oid = t.tgfoid "
           "where t.tgrelid = ('public.' || %s)::regclass and p.proname = 'auditar' and not t.tgisinternal")


def test_toda_tabla_de_un_establecimiento_tiene_auditoria(admin):
    """Con app.auditar() sin argumentos: el modo 'global' deja la fila sin establecimiento y el dueño no la vería."""
    for _, nombre in filas(admin, TABLAS_PUBLIC):
        if nombre in TABLAS_GLOBALES | {"auditoria"}:
            continue
        normal, global_ = admin.execute(AUDITAR, (nombre,)).fetchone()
        assert (normal, global_) == (1, 0), f"{nombre}: falta el trigger de auditoría o audita en modo 'global'"


def test_toda_tabla_global_tiene_auditoria_global(admin):
    for nombre in TABLAS_GLOBALES:
        normal, global_ = admin.execute(AUDITAR, (nombre,)).fetchone()
        assert (normal, global_) == (0, 1), f"{nombre}: falta app.auditar('global')"


CHECKS_DE_COLUMNA = """
    select c.relname, a.attname, t.typname,
           array(select pg_get_constraintdef(k.oid) from pg_constraint k
                 where k.conrelid = c.oid and k.contype = 'c' and k.conkey = array[a.attnum]::int2[])
    from pg_class c
    join pg_attribute a on a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped
    cross join lateral (  -- el tipo base: un dominio sobre numeric también puede guardar NaN
      with recursive tipo as (
        select p.oid, p.typtype, p.typbasetype, p.typname from pg_type p where p.oid = a.atttypid
        union all
        select p.oid, p.typtype, p.typbasetype, p.typname from tipo join pg_type p on p.oid = tipo.typbasetype
        where tipo.typtype = 'd')
      select typname from tipo where typtype <> 'd') t
    where c.relkind = 'r' and c.relnamespace = 'public'::regnamespace
"""

# Lo que cuenta como blanco en el control de "algún carácter visible": además de [:space:], los espacios Unicode y
# los de ancho cero. Un check con solo [^[:space:]] deja pasar un nombre de un único U+200B.
CLASE_VISIBLE = r"[^[:space:]\u00a0\u1680\u2000-\u200d\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]"


def test_ninguna_columna_numerica_acepta_nan_ni_infinito(admin):
    """'NaN' > 0 es verdadero en PostgreSQL: pasa cualquier check y vuelve NaN toda suma. Usar app.rechazar_no_finitos."""
    for tabla, columna, tipo, checks in filas(admin, CHECKS_DE_COLUMNA + " and t.typname = 'numeric'"):
        assert any("'NaN'" in c and "'Infinity'" in c for c in checks), f"{tabla}.{columna}: falta el check contra NaN"


def test_ninguna_fecha_acepta_infinito(admin):
    """'infinity' pasa los checks de fecha (extract da nulo) y no cae en ningún mes. Usar app.rechazar_no_finitos."""
    for tabla, columna, tipo, checks in filas(
            admin, CHECKS_DE_COLUMNA + " and t.typname in ('date', 'timestamp', 'timestamptz')"):
        assert any("isfinite" in c for c in checks), f"{tabla}.{columna} ({tipo}): falta el check isfinite"


def test_todo_texto_controlado_con_btrim_tambien_exige_un_caracter_visible(admin):
    """El control viejo length(btrim(x)) > 0 acepta tabulaciones y saltos de línea: cada columna que lo use necesita
    además el check de carácter visible (CLASE_VISIBLE)."""
    for tabla, columna in filas(admin, """
            select c.conrelid::regclass::text, a.attname
            from pg_constraint c
            join pg_attribute a on a.attrelid = c.conrelid and a.attnum = any(c.conkey)
            where c.contype = 'c' and c.connamespace = 'public'::regnamespace
              and pg_get_constraintdef(c.oid) ~* ('btrim\\(\\s*(coalesce\\()?' || a.attname)
              and not exists (select 1 from pg_constraint k
                              where k.conrelid = c.conrelid and k.contype = 'c' and a.attnum = any(k.conkey)
                                and strpos(pg_get_constraintdef(k.oid), %s) > 0)""", CLASE_VISIBLE):
        raise AssertionError(f"{tabla}.{columna}: el control con btrim no frena un texto de solo blancos")


def test_todo_nombre_tiene_algun_caracter_visible(admin):
    """Un nombre de solo tabulaciones o saltos de línea pasa length(btrim(nombre)) > 0."""
    for tabla, columna, tipo, checks in filas(admin, CHECKS_DE_COLUMNA + " and a.attname = 'nombre'"):
        assert any(CLASE_VISIBLE in c for c in checks), f"{tabla}.nombre: falta el check de carácter visible"


def test_las_referencias_entre_tablas_de_un_establecimiento_son_compuestas(admin):
    """Una fila de un establecimiento nunca puede apuntar a una de otro (clave foránea con establecimiento_id)."""
    for hijo, padre, columnas in filas(
        admin,
        """
        select c.conrelid::regclass::text, c.confrelid::regclass::text,
               array(select a.attname::text from unnest(c.conkey) k
                     join pg_attribute a on a.attrelid = c.conrelid and a.attnum = k)
        from pg_constraint c
        where c.contype = 'f' and c.connamespace = 'public'::regnamespace
          and exists (select 1 from pg_attribute where attrelid = c.conrelid
                      and attname = 'establecimiento_id' and not attisdropped)
          and exists (select 1 from pg_attribute where attrelid = c.confrelid
                      and attname = 'establecimiento_id' and not attisdropped)
        """,
    ):
        assert "establecimiento_id" in columnas, f"{hijo} -> {padre}: la clave foránea debe incluir establecimiento_id"


def test_los_importes_no_son_de_coma_flotante(admin):
    for tabla, columna, tipo in filas(
        admin,
        "select table_name, column_name, data_type from information_schema.columns "
        "where table_schema = 'public' and data_type in ('real', 'double precision', 'money')",
    ):
        raise AssertionError(f"{tabla}.{columna} usa {tipo}: usar NUMERIC")


def test_el_backend_no_ejecuta_funciones_internas(admin):
    """Las funciones de mantenimiento (proteger tablas, auditar) no las puede llamar el backend."""
    for funcion in ("app.proteger_tabla(regclass, boolean, boolean)", "app.auditar()", "app.ciclo_reabrir_solo_dueno()",
                    "app.rechazar_no_finitos(regclass)"):
        assert not admin.execute("select has_function_privilege('micampo_app', %s, 'execute')", (funcion,)).fetchone()[0], funcion


def test_las_vistas_respetan_el_rls_de_quien_consulta(admin):
    """Una vista sin security_invoker leería con los permisos de su dueño y saltearía el RLS."""
    for nombre, opciones in filas(
        admin, "select relname, coalesce(reloptions, '{}') from pg_class where relkind = 'v' and relnamespace = 'public'::regnamespace"
    ):
        assert "security_invoker=true" in opciones, f"{nombre}: falta security_invoker"


def test_anon_y_authenticated_no_ven_las_vistas(admin):
    for (oid,) in filas(admin, "select oid from pg_class where relkind = 'v' and relnamespace = 'public'::regnamespace"):
        for rol in ("anon", "authenticated"):
            assert not admin.execute("select has_table_privilege(%s, %s, 'select')", (rol, oid)).fetchone()[0]


def test_toda_tabla_de_cargas_aplica_las_reglas_de_carga(admin):
    for (tabla,) in filas(
        admin,
        "select table_name from information_schema.columns where table_schema = 'public' and column_name = 'anulada_en'",
    ):
        hay = admin.execute(
            "select count(*) from pg_trigger t join pg_proc p on p.oid = t.tgfoid "
            "where t.tgrelid = ('public.' || %s)::regclass and p.proname = 'reglas_carga'", (tabla,)
        ).fetchone()[0]
        assert hay == 1, f"{tabla}: falta el trigger app.reglas_carga"
