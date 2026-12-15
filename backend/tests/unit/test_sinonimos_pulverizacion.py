"""El bot entiende aplicación, fumigación y pulverización como la misma labor (decisión del 16/12/2026).

La labor se sigue llamando «Pulverización con mosquito/dron/avión»; solo cambia lo que el bot entiende. Quien
interpreta es el modelo, así que cada prompt que reconoce la labor tiene que nombrar los sinónimos, en verbo y en
sustantivo («fumigamos», «la fumigación»).
"""
import pytest

from micampo.bot import prompts

SINONIMOS = ("aplicación", "fumigación", "pulverización", "aplicamos", "fumigamos", "pulverizamos")
PROMPTS = {"clasificador": prompts.CLASIFICADOR, "extractor de labores": prompts.EXTRACTORES["labor"][0],
           "selector de consultas": prompts.SELECTOR_CONSULTA}


@pytest.mark.parametrize("nombre", PROMPTS)
def test_cada_prompt_nombra_los_sinonimos(nombre):
    texto = PROMPTS[nombre].lower()
    faltan = [s for s in SINONIMOS if s not in texto]
    assert not faltan, f"{nombre}: faltan {faltan}"
