"""Formato de WhatsApp de las respuestas (pedido del 15/12/2026): negritas y unos pocos emojis (pedido del 21/12/2026)."""
import io
import json

import pytest

from micampo.bot.canal import Opcion
from micampo.bot.formato import formatear
from micampo.bot.whatsapp import CanalWhatsApp

CONFIRMACION = (
    "Labor: Pulverización con mosquito en Lote 1, 50 ha, el miércoles 2/12/2026.\n"
    "- Glifosato 48%: 2 l/ha.\n"
    "Ciclo: en preparación, sin cultivo.\n"
    "Costo: US$ 900 (US$ 18 por ha): servicio US$ 500 (valor de referencia) + insumos US$ 400.\n"
    "Ojo: el stock de Glifosato 48% queda en -100 l.\n"
    "¿La cargo?")


def emojis(texto: str) -> int:
    return sum(texto.count(e) for e in ("✅", "⚠️", "🚜", "🌧️", "🛒", "⛽", "🌳", "💰", "📦", "👤", "📋", "🗓️", "👉", "🌱", "💦", "🌿"))


def test_la_confirmacion_de_una_carga():
    assert formatear(CONFIRMACION) == (
        "💦 *Labor:* Pulverización con mosquito en Lote 1, 50 ha, el miércoles 2/12/2026.\n\n"
        "- Glifosato 48%: 2 l/ha.\n\n"
        "*Ciclo:* en preparación, sin cultivo.\n"
        "💰 *Costo:* US$ 900 (US$ 18 por ha): servicio US$ 500 (valor de referencia) + insumos US$ 400.\n\n"
        "⚠️ *Ojo:* el stock de Glifosato 48% queda en -100 l.\n\n"
        "👉 *¿La cargo?*")


def test_lo_cargado():
    assert formatear("Listo, cargué la labor: Pulverización con mosquito en Lote 1, 50 ha.") == \
        "✅ Listo, cargué la labor: Pulverización con mosquito en Lote 1, 50 ha. 💦"
    assert formatear("Listo, anulé el gasoil: 100 litros.") == "✅ Listo, anulé el gasoil: 100 litros. ⛽"
    assert formatear("Listo, no la cargué.") == "✅ Listo, no la cargué."


@pytest.mark.parametrize("texto, esperado", [
    ("Gasto del establecimiento en la campaña 2026/27 (del 1/5/2026 al 30/4/2027): US$ 3.900.\n- Soja: US$ 2.800",
     "💰 Gastos del establecimiento\nCampaña 2026/27 🗓️ (del 1/5/2026 al 30/4/2027)\n---\n*US$ 3.900*\n---\n\n- Soja: US$ 2.800"),
    ("Lotes en preparación: 2, 147 ha.\n- Lote frente (Campo Casa): en preparación, 77 ha",
     "📋 *Lotes en preparación:* 2, 147 ha.\n\n- Lote frente (Campo Casa): en preparación, 77 ha"),
    ("Pulverización con mosquito del 3/12/2026 en el Lote frente (Campo Casa): la cargó Encargado desde el panel, "
     "el 3/12 a las 10:30.",
     "👤 *Pulverización con mosquito del 3/12/2026 en el Lote frente (Campo Casa):* la cargó Encargado desde el "
     "panel, el 3/12 a las 10:30."),
    ("En Lote 5 este mes (del 1/12 al 3/12):\n- 2/12/2026: Siembra, 80 ha.",
     "📋 *En Lote 5 este mes 🗓️ (del 1/12 al 3/12):*\n\n- 2/12/2026: Siembra, 80 ha."),
    ("Tus productos: 2.\n- Glifosato: -140 l", "📦 *Tus productos:* 2.\n\n- Glifosato: -140 l"),
    ("En el establecimiento esta semana (del 30/11 al 3/12):\n- 2/12/2026, Lote 3 (La Loma): Pulverización",
     "📋 *En el establecimiento esta semana 🗓️ (del 30/11 al 3/12):*\n\n- 2/12/2026, Lote 3 (La Loma): Pulverización"),
])
def test_el_titulo_de_una_consulta_lleva_su_emoji_y_va_en_negrita(texto, esperado):
    assert formatear(texto) == esperado


@pytest.mark.parametrize("texto", [
    "No hay lluvias cargadas este mes (del 1/12 al 3/12).",
    "No te entendí. ¿Me lo repetís?",
    "¿En qué lote? Decime el nombre.",
    "",
])
def test_lo_negativo_y_las_preguntas_van_sin_emoji(texto):
    assert formatear(texto) == texto


@pytest.mark.parametrize("que, emoji", [
    ("Siembra de Soja", "🌱"), ("Resiembra de Soja", "🌱"), ("Pulverización selectiva", "💦"), ("Fertilización", "🌿"),
    ("Disco desencontrado", "🚜")])
def test_cada_labor_con_su_emoji(que, emoji):
    """Cuenta qué se hizo, no el nombre del lote."""
    assert formatear(f"Labor: {que} en Lote Siembra, 50 ha.").startswith(f"{emoji} *Labor:*")


def test_como_mucho_dos_emojis_de_mas():
    texto = formatear("Gasto en el Lote 1, este mes (del 1/12 al 3/12): US$ 2.300.\n- Soja: US$ 1\nPor labor:\n- Siembra: US$ 1\n"
                      "Total: US$ 2\n- Y 3 más en el panel.\nOjo: una cosa.")
    assert emojis(texto) == 4 and "🗓️ (del" in texto and "🚜 Por labor:" in texto and "👉" not in texto
    texto = formatear("Gasoil este año (del 1/1 al 3/12): 100 l en 7 cargas:\n- 3/12: 10 l\nY 2 más en el panel.\n"
                      "Precio anotado: US$ 10, no suma a los costos.")
    assert emojis(texto) == 3
    # La pregunta y la plata nunca se quedan sin marca en una confirmación.
    texto = formatear("Compra: 2 productos.\nPrecio: $ 1.\nTotal: $ 2.\nOjo: algo.\n¿La cargo?")
    assert texto.count("💰") == 1 and texto.endswith("👉 *¿La cargo?*") and emojis(texto) == 4


def test_un_solo_aviso():
    texto = formatear("Gasto en el Lote 1: US$ 2.300.\nOjo: una cosa.\nOjo: otra cosa.")
    assert emojis(texto) == 2 and texto.count("*Ojo:*") == 2


def test_no_se_formatea_dos_veces():
    una = formatear(CONFIRMACION)
    assert formatear(una) == una


def test_los_rotulos_solo_al_principio_del_renglon():
    texto = formatear("Gasto en el Lote 1: US$ 2.300.\n- Siembra: Costo: algo")
    assert texto.endswith("- Siembra: Costo: algo")


class _Respuesta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_el_canal_de_whatsapp_manda_el_texto_con_formato(monkeypatch):
    cuerpos = []
    monkeypatch.setattr("urllib.request.urlopen",
                        lambda pedido, timeout=None: cuerpos.append(json.loads(pedido.data)) or _Respuesta(b"{}"))
    canal = CanalWhatsApp("T", "123")
    canal.enviar_texto("+5493735533546", "Listo, cargué la lluvia.")
    canal.enviar_opciones("+5493735533546", CONFIRMACION, [Opcion("si", "Sí")])
    assert cuerpos[0]["text"]["body"] == "✅ Listo, cargué la lluvia. 🌧️"
    assert cuerpos[1]["interactive"]["body"]["text"] == formatear(CONFIRMACION)


GRUPO = ("Entendí 2 cargas. Revisalas:\n\n"
         "1. Lluvia: 15 mm el miércoles 2/12/2026.\n\n"
         "2. Labor: Pulverización con mosquito en Lote 1, 50 ha, el miércoles 2/12/2026.\n"
         "- Glifosato 48%: 2 l/ha.\n"
         "Ojo: el stock de Glifosato 48% queda en -100 l.\n\n"
         "¿Las cargo? Sí carga las 2. Si alguna está mal, decime cuál. Cancelar no carga ninguna.")


def test_varias_cargas_juntas_cada_una_con_su_formato():
    """17/12/2026: número en negrita y el formato de cada carga; título y pregunta en negrita."""
    assert formatear(GRUPO) == (
        "*Entendí 2 cargas. Revisalas:*\n\n"
        "*1.* 🌧️ *Lluvia:* 15 mm el miércoles 2/12/2026.\n\n"
        "*2.* 💦 *Labor:* Pulverización con mosquito en Lote 1, 50 ha, el miércoles 2/12/2026.\n"
        "- Glifosato 48%: 2 l/ha.\n"
        "⚠️ *Ojo:* el stock de Glifosato 48% queda en -100 l.\n\n"
        "👉 *¿Las cargo?* *Sí* carga las 2. Si alguna está mal, decime cuál. *Cancelar* no carga ninguna.")


def test_las_notas_van_aparte_justo_antes_de_la_pregunta():
    r = formatear("Labor: Siembra de Soja en Lote 1, 100 ha, el miércoles 2/12/2026.\n- DM 46i20: 2 bolsas/ha.\n"
                  "Costo: US$ 45 por ha.\nNotas: a 52 cm entre surcos.\n¿La cargo? Si algo está mal, decime qué cambia.")
    bloques = r.split("\n\n")
    assert "Notas:" in bloques[-2] and "\n" not in bloques[-2] and "¿La cargo?" in bloques[-1]
    assert r.index("DM 46i20") < r.index("Costo") < r.index("Notas")


def test_una_lista_numerada_comun_solo_se_separa_de_la_pregunta():
    assert formatear("«glifosato»: ¿cuál?\n1. Glifosato 66%\n2. Glifosato 69%") == \
        "«glifosato»: ¿cuál?\n\n1. Glifosato 66%\n2. Glifosato 69%"


def test_un_texto_largo_con_botones_no_se_corta(monkeypatch):
    """WhatsApp corta el cuerpo de los botones en 1024: lo que sobra va antes, como texto, por párrafos."""
    cuerpos = []
    monkeypatch.setattr("urllib.request.urlopen",
                        lambda pedido, timeout=None: cuerpos.append(json.loads(pedido.data)) or _Respuesta(b"{}"))
    largo = "\n\n".join(f"{k}. Lluvia: {k} mm el miércoles 2/12/2026." + " x" * 60 for k in range(1, 9))
    texto = "Entendí 8 cargas. Revisalas:\n\n" + largo + "\n\n¿Las cargo? Sí carga las 8."
    CanalWhatsApp("T", "123").enviar_opciones("+5493735533546", texto, [Opcion("si", "Sí")])
    assert len(cuerpos) > 1
    assert all(c["type"] == "text" for c in cuerpos[:-1])
    ultimo = cuerpos[-1]["interactive"]["body"]["text"]
    assert len(ultimo) <= 1024 and ultimo.endswith("*Sí* carga las 8.")
    enviado = "\n\n".join([c["text"]["body"] for c in cuerpos[:-1]] + [ultimo])
    assert enviado == formatear(texto)


def test_las_cargas_de_gasoil_dicen_cual_fue():
    """Comprado, traído o las dos cosas (23/12/2026): el rótulo en negrita, el surtidor y el saldo aparte."""
    for rotulo in ("Compra de gasoil", "Gasoil que trajeron", "Gasoil comprado y traído"):
        assert formatear(f"{rotulo}: 100 litros el jueves 3/12/2026.\nTe quedan 50 l a favor.\n¿La cargo?") == (
            f"⛽ *{rotulo}:* 100 litros el jueves 3/12/2026.\n\nTe quedan 50 l a favor.\n\n👉 *¿La cargo?*")
    assert formatear("Tenés 50 l de gasoil a favor: compraste 100 l y te trajeron 50 l.").startswith(
        "⛽ *Tenés 50 l de gasoil a favor:* compraste")
