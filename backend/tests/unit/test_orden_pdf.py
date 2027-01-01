"""El PDF de la orden del plaguero (pantalla 2c): una hoja A4 con todo, observaciones y firma."""
import io
import logging
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal as D
from uuid import uuid4

import pytest
from micampo.api import preparar_registros
from micampo.fechas import ZONA
from micampo.operaciones.orden_pdf import generar_pdf, nombre_archivo
from micampo.operaciones.ordenes import InsumoDeOrden, OrdenCargada
from pypdf import PdfReader


def insumo(nombre, dosis, unidad="l"):
    return InsumoDeOrden(uuid4(), nombre, unidad, D(dosis))


EJEMPLO = OrdenCargada(
    id=uuid4(), numero=1, fecha=date(2026, 12, 22), establecimiento="Viento Norte", lote_id=uuid4(), lote="Las 80",
    campo="Belgrano", ha=D(80), equipo="mosquito", tanque_l=D(3000), caldo_l_ha=D(100), labor_id=None, labor_fecha=None,
    origen="panel", creado_por=uuid4(), creado_por_nombre="Dueño", creado_en=datetime(2026, 12, 22, 9, 0, tzinfo=ZONA),
    puede_anular=True, tachadas_ha=None, insumos=[insumo("Glifosato 66%", "2.5"), insumo("Sulfentrazone 50%", 1), insumo("Aceite metilado", 1)])


def test_armar_el_pdf_no_llena_los_registros(caplog):
    """fontTools anotaba unas 34 líneas por cada PDF: más de la cuarta parte de los registros del 23/12/2026."""
    caplog.set_level(logging.INFO)
    anterior = logging.getLogger("fontTools").level
    try:
        preparar_registros()
        generar_pdf(EJEMPLO)
    finally:
        logging.getLogger("fontTools").setLevel(anterior)
    assert [r.name for r in caplog.records if r.name.startswith("fontTools")] == []


def leer(orden):
    lector = PdfReader(io.BytesIO(generar_pdf(orden)))
    return lector, " ".join(" ".join(p.extract_text() for p in lector.pages).split())


def test_el_ejemplo_del_diseno_en_una_hoja_a4():
    lector, texto = leer(EJEMPLO)
    assert len(lector.pages) == 1
    assert [round(float(x)) for x in lector.pages[0].mediabox[2:]] == [595, 842]
    for esperado in ("Orden de pulverización", "Viento Norte", "Orden 001", "22/12/2026", "Belgrano", "Las 80", "80 ha",
                     "Mosquito", "3.000 l", "100 l/ha", "2 tachadas de 30 ha y 1 de 20 ha",
                     "Glifosato 66% 2,5 l 75 l 50 l 200 l", "Sulfentrazone 50% 1 l 30 l 20 l 80 l",
                     "Aceite metilado 1 l 30 l 20 l 80 l", "Agua 95,5 l 2.865 l 1.910 l 7.640 l", "Tachada 3",
                     "Observaciones", "Fecha y hora de aplicación", "Viento y temperatura", "Firma del aplicador"):
        assert esperado in texto, esperado
    assert "propio" not in texto


@pytest.mark.parametrize("ha, renglon, columna", [("60", "Glifosato 66% 2,5 l 75 l 150 l", "Tachadas 1 y 2 (cada una)"),
                                                  ("20", "Glifosato 66% 2,5 l 50 l 50 l", "Tachada 1")])
def test_sin_llenas_o_sin_ultima_no_va_esa_columna(ha, renglon, columna):
    _, texto = leer(replace(EJEMPLO, ha=D(ha)))
    assert renglon in texto and columna in texto and "Tachada 3" not in texto


def test_entra_en_una_hoja_con_doce_productos_y_nombres_largos():
    largo = "Glifosato sal potásica 66,2% con coadyuvante de alta carga, formulación nueva™ para lotes con rama negra"
    lector, texto = leer(replace(
        EJEMPLO, establecimiento="Establecimiento agropecuario " * 4, campo="Campo de los hermanos del fondo " * 3,
        lote="Lote que está atrás del monte grande " * 3,
        insumos=[insumo(f"{n} {largo}", "0.0375", "kg" if n % 2 else "l") for n in range(1, 13)]))
    assert len(lector.pages) == 1
    assert all(f"{n} Glifosato" in texto for n in range(1, 13)) and "Firma del aplicador" in texto


def test_un_nombre_con_simbolos_raros_no_lo_rompe():
    _, texto = leer(replace(EJEMPLO, insumos=[insumo("Roundup® Ultra™ −β 🌱", 1)]))
    assert "Roundup® Ultra™" in texto


def test_la_misma_orden_da_siempre_el_mismo_archivo():
    assert generar_pdf(EJEMPLO) == generar_pdf(EJEMPLO)
    assert nombre_archivo(EJEMPLO) == "Orden 001.pdf"


def test_con_las_tachadas_dichas_hay_una_columna_por_medida():
    lector, texto = leer(replace(EJEMPLO, ha=D(130), caldo_l_ha=None, tachadas_ha=[D(50), D(50), D(20), D(6), D(4)]))
    assert len(lector.pages) == 1
    for esperado in ("2 tachadas de 50 ha, 1 de 20 ha, 1 de 6 ha y 1 de 4 ha", "3.000 l", "60 l/ha", "Tachada 5: 4 ha",
                     "Glifosato 66% 2,5 l 125 l 50 l 15 l 10 l 325 l"):
        assert esperado in texto, esperado


def test_sin_tanque_ni_caldo_dice_que_se_complete_con_agua():
    _, texto = leer(replace(EJEMPLO, ha=D(110), tanque_l=None, caldo_l_ha=None, tachadas_ha=[D(55), D(55)]))
    assert "Agua: hasta completar cada tachada" in texto and "Sin indicar" in texto
    assert "Glifosato 66% 2,5 l 137,5 l 275 l" in texto and "Firma del aplicador" in texto


def test_lo_que_va_por_tachada_lo_dice_con_sus_bolsas():
    sulfato = InsumoDeOrden(uuid4(), "Sulfato de amonio", "kg", D("0.4545"), D(25), "bolsa", D(25))
    _, texto = leer(replace(EJEMPLO, ha=D(110), tachadas_ha=[D(55), D(55)], caldo_l_ha=None, insumos=[insumo("Glifosato", 2), sulfato]))
    assert "Dosis por ha" not in texto
    assert "2 l/ha" in texto and "25 kg/tachada" in texto and "25 kg (1 bolsa)" in texto and "50 kg" in texto
