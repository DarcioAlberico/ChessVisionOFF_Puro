"""O par colado que sai casa do tabuleiro: `dif8er` por `dieser`, `Schwaf2` por `Schwarz` (`text/casa_baixa.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np

from chess_diagram_ocr.text import casa_baixa
from chess_diagram_ocr.text.boxes import Caixa

LEXICO = frozenset({"dieser", "dinser", "schwarz", "des", "das", "versuchen", "loses"})
BASE, XH = 60, 20

Lida = list[tuple[str, float]]


def _ler(
    texto: list[str],
    esquerda: Lida,
    direita: Lida,
    *,
    altura: int = 20,
    largura: int = 32,
    desce: int = 0,
    certeza: float = 0.3,
    lexico: frozenset[str] = LEXICO,
) -> str:
    """As casas de `texto` têm `altura` e `largura` (altura-de-x: 20), e toda metade delas se lê como dado."""
    caixas, x = [], 10
    binaria = np.zeros((90, 700), dtype=np.uint8)
    for char in texto:
        casa = len(char) == 2
        largo, alto, pe = (largura, altura, BASE + desce) if casa else (18, 20, BASE)
        caixas.append(Caixa(x, pe - alto, x + largo, pe))
        binaria[pe - alto : pe, x : x + largo] = 255
        x += largo + 3
    lidos = [(c, certeza if len(c) == 2 else 0.9) for c in texto]

    def ler_pedacos(metades: list[Caixa]) -> list[Lida]:
        return [esquerda if k % 2 == 0 else direita for k in range(len(metades))]

    saida = casa_baixa.corrigir(lidos, caixas, binaria, lexico, ler_pedacos, xh=float(XH))
    return "".join(c for c, _ in saida)


def _palavra(antes: str, casa: str, depois: str = "") -> list[str]:
    return [*antes, casa, *depois]


class CasaBaixaTests(unittest.TestCase):
    def test_o_par_que_da_palavra(self) -> None:
        self.assertEqual(_ler(_palavra("ve", "f8", "uchen"), [("n", 0.5), ("r", 0.02)], [("s", 0.9)]), "versuchen")
        self.assertEqual(_ler(_palavra("Schwa", "f2"), [("r", 0.9)], [("z", 0.9)]), "Schwarz")

    def test_sem_par_a_letra_que_se_viu_decide(self) -> None:
        """`dieser` e `Dinser` existem, e a metade direita não se lê: o `e` da esquerda escolhe."""
        self.assertEqual(_ler(_palavra("di", "f8", "er"), [("e", 0.3)], [("l", 0.4)]), "dieser")
        self.assertEqual(_ler(_palavra("di", "f8", "er"), [("n", 0.3)], [("l", 0.4)]), "dinser")

    def test_sem_palavra_vale_a_certeza(self) -> None:
        self.assertEqual(_ler(_palavra("xyz", "f8"), [("r", 0.12)], [("s", 0.9)]), "xyzrs")
        self.assertEqual(_ler(_palavra("xyz", "f8"), [("r", 0.08)], [("s", 0.9)]), "xyzf8")
        self.assertEqual(_ler(_palavra("u", "f8"), [("n", 0.4)], [("s", 0.9)]), "uns")
        self.assertEqual(_ler(_palavra("u", "f8"), [("n", 0.3)], [("s", 0.9)]), "uf8", "poucas letras em volta")
        self.assertEqual(_ler(_palavra("lose", "f8"), [("r", 0.4)], [("s", 0.9)], lexico=frozenset({"losees"})), "losers", "leu bem")
        self.assertEqual(_ler(_palavra("xyz", "f8"), [("q", 0.9)], [("x", 0.9)]), "xyzf8", "par que não está na lista")

    def test_o_lance(self) -> None:
        for texto in (["K", "f8"], ["K", "f8", "-", "f8"], ["d", "e4", ":", ","], ["♗", "x", "f7", "+"], ["h", "f6"], ["c", "2", "-", "c4"], ["s", "f6"], ["s", "h2", ","], ["s", "f8", ","]):
            self.assertEqual(_ler(texto, [("e", 0.9)], [("s", 0.9)], lexico=LEXICO | {"ses"}), "".join(texto))
        self.assertEqual(_ler(["f8"], [("e", 0.9)], [("s", 0.9)]), "f8", "sozinha")

    def test_a_palavra_com_forma_de_lance(self) -> None:
        self.assertEqual(_ler(["d", "f8"], [("e", 0.2)], [("s", 0.9)]), "des")
        self.assertEqual(_ler(["d", "h3"], [("a", 0.2)], [("s", 0.9)]), "das")
        self.assertEqual(_ler(["d", "f8"], [("e", 0.9)], [("s", 0.9)], certeza=0.6), "df8", "o modelo não hesita")
        self.assertEqual(_ler(["c", "f8"], [("r", 0.9)], [("z", 0.9)]), "cf8", "não é palavra")

    def test_a_casa_de_verdade_e_mais_alta(self) -> None:
        texto = _palavra("ve", "f8", "uchen")
        self.assertEqual(_ler(texto, [("r", 0.9)], [("s", 0.9)], altura=25), "vef8uchen")
        self.assertEqual(_ler(texto, [("r", 0.9)], [("s", 0.9)], altura=24), "versuchen")
        self.assertEqual(_ler(texto, [("r", 0.9)], [("s", 0.9)], altura=16), "vef8uchen", "baixa demais")

    def test_fora_da_linha(self) -> None:
        self.assertEqual(_ler(_palavra("ve", "f8", "uchen"), [("r", 0.9)], [("s", 0.9)], desce=4), "vef8uchen")

    def test_a_largura(self) -> None:
        self.assertEqual(_ler(_palavra("ve", "f8", "uchen"), [("r", 0.9)], [("s", 0.9)], largura=52), "vef8uchen")

    def test_sem_lexico(self) -> None:
        self.assertEqual(_ler(_palavra("ve", "f8", "uchen"), [("r", 0.9)], [("s", 0.9)], lexico=frozenset()), "versuchen")

    def test_desligado(self) -> None:
        with mock.patch.object(casa_baixa, "LIGADO", False):
            self.assertEqual(_ler(_palavra("ve", "f8", "uchen"), [("r", 0.9)], [("s", 0.9)]), "vef8uchen")


if __name__ == "__main__":
    unittest.main()
