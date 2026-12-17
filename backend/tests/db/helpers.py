"""Funciones auxiliares de los tests de base de datos."""
import secrets
from decimal import Decimal

import pytest


def nuevo_telefono() -> str:
    # 10 dígitos parejos (15 en total, el máximo de la base): con los primeros dígitos de un uuid casi siempre
    # empezaban con 1, 2 o 3 y, con miles de usuarios por corrida, se repetía alguno.
    return f"+54911{secrets.randbelow(10**10):010d}"


def crear_establecimiento(admin, nombre="Establecimiento de prueba"):
    """Crea un establecimiento con un dueño y un encargado. Devuelve sus ids."""
    est = admin.execute("insert into establecimiento (nombre) values (%s) returning id", (nombre,)).fetchone()[0]
    dueno = admin.execute(
        "insert into usuario (nombre, telefono_whatsapp) values ('Dueño', %s) returning id", (nuevo_telefono(),)
    ).fetchone()[0]
    encargado = admin.execute(
        "insert into usuario (nombre, telefono_whatsapp) values ('Encargado', %s) returning id", (nuevo_telefono(),)
    ).fetchone()[0]
    admin.execute(
        "insert into membresia (usuario_id, establecimiento_id, rol) values (%s,%s,'dueno'), (%s,%s,'encargado')",
        (dueno, est, encargado, est),
    )
    campo = admin.execute(
        "insert into campo (establecimiento_id, nombre) values (%s, 'Campo') returning id", (est,)
    ).fetchone()[0]
    lote = admin.execute(
        "insert into lote (establecimiento_id, campo_id, nombre, ha_limpias, ha_monte) values (%s,%s,'Lote 1',100,20) returning id",
        (est, campo),
    ).fetchone()[0]
    return {"est": est, "dueno": dueno, "encargado": encargado, "campo": campo, "lote": lote}


def ctx(conn, usuario, est, origen="panel", mensaje=None):
    """Fija el contexto de la transacción actual, como hace el backend al abrir cada transacción."""
    conn.execute(
        "select app.fijar_contexto(%s::uuid, %s::uuid, %s, %s::uuid)", (usuario, est, origen, mensaje)
    )


def falla(conn, excepcion, sql, *params):
    """Verifica que una sentencia falle sin romper la transacción del test."""
    with pytest.raises(excepcion):
        with conn.transaction():
            conn.execute(sql, params)


def filas(conn, sql, *params):
    return conn.execute(sql, params).fetchall()


def uno(conn, sql, *params):
    return conn.execute(sql, params).fetchone()[0]


DIGITO_CATEGORIA = {"herbicida": 1, "insecticida": 2, "fungicida": 3, "coadyuvante": 4,
                    "fertilizante": 5, "semilla": 6, "repuesto": 7, "otro": 8}


def codigo_libre(admin, categoria: str) -> int:
    """Próximo código libre del catálogo para una categoría (el primer dígito indica la categoría)."""
    base = DIGITO_CATEGORIA[categoria] * 1000
    return admin.execute(
        "select coalesce(max(codigo), %s) + 1 from catalogo_producto where codigo between %s and %s",
        (base, base + 1, base + 999),
    ).fetchone()[0]


def labor_vieja_con_temporales(admin, e, ciclo_id, ha=20, personas=3, dias=2, pago_dia=30000, tipo_cambio=1000,
                               fecha="2026-12-01", tipo="carpida", descripcion=None, lote=None):
    """Una carpida (u "otra") con temporales en pesos, como se cargaban antes del 17/12/2026. Hoy la base ya no deja
    cargarla: se arma como administrador, sin triggers, con el costo que había calculado la base (RN-10)."""
    pago_usd = round(Decimal(pago_dia) / Decimal(tipo_cambio), 4)
    costo = round(personas * Decimal(dias) * pago_usd, 2)
    admin.execute("set session_replication_role = replica")
    try:
        labor = admin.execute(
            "insert into labor (establecimiento_id, lote_id, ciclo_id, tipo_labor_id, fecha, ha, descripcion, moneda, "
            "tipo_cambio, tipo_cambio_fuente, costo_servicio_usd, costo_total_usd, costo_total_ha_usd, "
            "costo_incompleto, creado_por, origen) values (%s, %s, %s, (select id from tipo_labor where codigo = %s), "
            "%s, %s, %s, 'ARS', %s, 'automatico', %s, %s, %s, false, %s, 'bot') returning id",
            (e["est"], lote or e["lote"], ciclo_id, tipo, fecha, ha, descripcion, tipo_cambio, costo, costo,
             round(costo / Decimal(ha), 2), e["dueno"])).fetchone()[0]
        admin.execute("insert into carpida (establecimiento_id, labor_id, personas, dias, pago_dia, pago_dia_usd) "
                      "values (%s, %s, %s, %s, %s, %s)", (e["est"], labor, personas, dias, pago_dia, pago_usd))
    finally:
        admin.execute("set session_replication_role = origin")
    return labor
