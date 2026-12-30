"""Qué se le pide al modelo por adelantado, según las palabras del mensaje (micampo.bot.adelanto)."""
import pytest
from micampo.bot.adelanto import adivinar


@pytest.mark.parametrize("texto, tipo", [
    ("Ayer sembramos soja en el lote 3", "labor"),
    ("Fumigué el lote del fondo con glifosato, 2 litros por hectárea", "labor"),
    ("Hoy pasamos el disco en 40 hectáreas", "labor"),
    ("Aplicamos el glifosato que compramos la semana pasada", "labor"),      # habla de una labor, no de la compra
    ("Compré 200 litros de glifosato a 4 dólares", "compra"),
    ("Llovieron 23 milímetros anoche", "lluvia"),
    ("Cayeron 15 mm en la casa", "lluvia"),
    ("Compré 5000 litros de gasoil", "combustible"),                         # el gasoil no es una compra de insumos
    ("Armamos una silobolsa de maíz en el lote 2, 180 toneladas", "silobolsa"),
    ("Armame la orden de pulverización para Las 80 con el mosquito", "orden"),  # nombra una labor, pero es la orden
    ("Cosechamos soja en el lote 3", "cosecha"),
    ("Le entregué 20 toneladas a Sánchez por el alquiler", "alquiler_grano"),
    ("Se vació la Casa-01", "silobolsa_vacia"),
    ("Vendimos 60 toneladas de la Casa-01", "venta"),                         # nombra la bolsa, pero es la venta
    ("Mandamos 30 toneladas de la silobolsa 2 a la Unión Agrícola", "envio"),
    ("Sacamos 3 toneladas de la Casa-01 para los animales", "ajuste_grano"),
    ("¿Cuánto llovió este mes?", "consulta"),
    ("cuánto glifosato queda", "consulta"),
    ("Qué labores se hicieron en el lote 3", "consulta"),
    ("Mostrame las compras de octubre", "consulta"),
    ("va a llover mañana", "consulta"),                                       # un audio, sin signos
    ("quiero fumigar, va a llover mañana", "consulta"),
])
def test_adivina_el_tipo_por_las_palabras(texto, tipo):
    assert adivinar(texto) == tipo


@pytest.mark.parametrize("texto", [
    "Hola, buen día",
    "¿Qué puedo cargar?",                               # la ayuda se contesta sin una segunda llamada
    "¿Cómo cargo una lluvia?",
    "Ayuda",
    "Me equivoqué, la fumigación fue con dron",         # corregir algo ya cargado es otra llamada
    "Cargaste dos veces la siembra, borrá la otra",
    "Cancelame esta orden, por favor.",                 # nombra la orden, pero no pide una nueva (audio del 23/12/2026)
    "Suspendé la orden 3",
    "Eliminá la última siembra",
    "La orden de Las 80 ya está hecha, fueron 75 ha",
    "Hecho",
    "Mandame el PDF de la orden 3",
    "",
])
def test_si_no_hay_segunda_llamada_o_no_se_sabe_no_adivina(texto):
    assert adivinar(texto) is None


def test_todo_lo_que_adivina_lo_sabe_cargar_el_bot():
    from micampo.bot.adelanto import PALABRAS
    from micampo.bot.worker import TIPOS
    assert {tipo for tipo, _ in PALABRAS if tipo} - {"consulta"} == set(TIPOS)
