"""O `8` e o `9` que descem da linha dentro da palavra: `Krie8e`, `imp9rtant` (`text/algarismo_descido.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np

from chess_diagram_ocr.text import algarismo_descido
from chess_diagram_ocr.text.boxes import Caixa

LEXICO = frozenset({"kriege", "important", "gone", "strategical", "logical", "tag", "a", "ergebenden", "sagt"})
I2C = {0: "8", 1: "9", 2: "f8", 3: "g", 4: "o", 5: "e"}
BASE, XH = 60, 20
LEITURAS = "chess_diagram_ocr.text.figurina_em_palavra.leituras_da_caixa"


def _ler(
    texto: list[str] | str,
    *,
    desce: int = 9,
    largura: int = 20,
    certeza: float = 0.6,
    pedacos: tuple[tuple[float, str], ...] = (),
    g: float = 0.0,
    o: float = 0.0,
    lexico: frozenset[str] = LEXICO,
) -> str:
    """Os algarismos `8`, `9` e `f8` descem `desce` px (altura-de-x: 20) e têm `largura`; as outras letras assentam."""
    caixas, probs, x = [], [], 10
    for char in texto:
        algarismo = char in ("8", "9", "f8")
        largo = largura if algarismo else 18
        caixas.append(Caixa(x, BASE - 20, x + largo, BASE + (desce if algarismo else 0)))
        probs.append([certeza, 0.0, 0.0, g, o, 0.0])
        x += largo + 3
    lidos = [(c, certeza if c in ("8", "9", "f8") else 0.9) for c in texto]
    with mock.patch(LEITURAS, return_value=list(pedacos)):
        saida = algarismo_descido.corrigir(
            lidos, np.array(probs), caixas, I2C, np.zeros((90, 600), dtype=np.uint8), lexico, lambda _c: [], xh=float(XH)
        )
    return "".join(c for c, _ in saida)


class AlgarismoDescidoTests(unittest.TestCase):
    def test_o_g_sozinho(self) -> None:
        self.assertEqual(_ler("Krie8e", g=0.02), "Kriege", "o dicionário basta")
        self.assertEqual(_ler("cbolo8is", g=0.12), "cbologis", "sem palavra, o modelo tem de ver o `g`")
        self.assertEqual(_ler("cbolo8is", g=0.08), "cbolo8is")

    def test_a_letra_com_a_perna_do_vizinho(self) -> None:
        self.assertEqual(_ler("imp9rtant", pedacos=((0.5, "o"),)), "important")
        self.assertEqual(_ler("gu9bo", pedacos=((0.87, "o"),)), "guobo")
        self.assertEqual(_ler("gu9bo", pedacos=((0.8, "o"),)), "gu9bo")
        self.assertEqual(_ler("nati9n", o=0.32), "nation")
        self.assertEqual(_ler("nati9n", o=0.28), "nati9n")

    def test_a_caixa_de_duas_letras(self) -> None:
        self.assertEqual(_ler("strate9cal", largura=28, pedacos=((0.9, "gi"),)), "strategical")
        self.assertEqual(_ler("1o9cal", largura=28), "1ogical", "sem pedaços, o par que dá palavra, com o `l` lido `1`")
        self.assertEqual(_ler(["e", "f8", *"ebenden"], largura=30), "ergebenden")
        self.assertEqual(_ler("S9t", largura=28, lexico=frozenset({"sagt"})), "S9t", "curta demais")
        self.assertEqual(_ler("Krie8e", largura=28, g=0.5), "Krie8e", "larga: não é um `g` só")

    def test_o_algarismo_que_assenta_na_linha(self) -> None:
        self.assertEqual(_ler("Krie8e", desce=5, g=0.3), "Krie8e")
        self.assertEqual(_ler("Krie8e", desce=6, g=0.3), "Kriege")

    def test_o_modelo_que_nao_hesita(self) -> None:
        self.assertEqual(_ler("g9ne", certeza=0.96, pedacos=((0.9, "o"),)), "g9ne")

    def test_o_lance_e_o_algarismo_sozinho(self) -> None:
        for texto in ("Sg8", "Kg8-h8", "Kh7—g8", "(8.", "9.", "16.Lg8", "♔g8,"):
            self.assertEqual(_ler(texto, g=0.5, o=0.5, pedacos=((0.99, "a"),)), texto)
        self.assertEqual(_ler(["T", "f8"], largura=40, pedacos=((0.9, "ag"),)), "Tf8", "`Tag` e `Tf8` são iguais aqui")

    def test_sem_lexico(self) -> None:
        self.assertEqual(_ler("Krie8e", g=0.3, lexico=frozenset()), "Kriege")

    def test_desligado(self) -> None:
        with mock.patch.object(algarismo_descido, "LIGADO", False):
            self.assertEqual(_ler("Krie8e", g=0.3), "Krie8e")


if __name__ == "__main__":
    unittest.main()
