"""As letras coladas que saíam figurina dentro de palavra: `s♔warz`, `au♔`, `♔ith`."""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from unittest import mock

import numpy as np

from chess_diagram_ocr.text import figurina_em_palavra as figurina
from chess_diagram_ocr.text.boxes import Caixa

XH = 20
BASE = 60
LEXICO = frozenset({"auch", "audi", "schwarz", "with"})

Lida = list[tuple[str, float]]


def _pagina(*manchas: tuple[int, int, int]) -> np.ndarray:
    """`(x1, x2, altura)`, todas pousadas em `BASE`, e coladas por uma linha no pé."""
    binaria = np.zeros((80, 200), np.uint8)
    for x1, x2, altura in manchas:
        binaria[BASE - altura : BASE, x1:x2] = 255
    binaria[BASE - 2 : BASE, min(m[0] for m in manchas) : max(m[1] for m in manchas)] = 255
    return binaria


class _Leitor:
    """Responde pelo trecho horizontal do pedaço, com 2 px de folga; o que não conhece sai `♔`."""

    def __init__(self, respostas: dict[tuple[int, int], Lida]) -> None:
        self.respostas = respostas
        self.chamadas = 0

    def __call__(self, caixas: Sequence[Caixa]) -> list[Lida]:
        self.chamadas += 1
        return [
            next((r for (a, b), r in self.respostas.items() if abs(c.x1 - a) <= 2 and abs(c.x2 - b) <= 2), [("♔", 0.9)])
            for c in caixas
        ]


class ChColadoTests(unittest.TestCase):
    """O `ch` do *Euwe/Kramer*: `c` de 0,5 altura-de-x e `h` de haste alta e perna baixa. O vale mais fundo é o do `h`."""

    # c: 40-50; h: haste 54-60, perna 68-74
    BINARIA = _pagina((40, 50, 20), (54, 60, 28), (68, 74, 20))
    CAIXA = Caixa(40, BASE - 28, 74, BASE)
    CH = {(40, 51): [("(", 1.0)], (52, 74): [("h", 0.8)], (40, 63): [("d", 0.99)], (64, 74): [("i", 0.6)]}

    def _linha(self, palavra: str, conf: float = 0.7) -> tuple[list[tuple[str, float]], list[Caixa]]:
        k = palavra.index("♔")
        caixas = [Caixa(self.CAIXA.x1 - 15 * (k - j), BASE - XH, self.CAIXA.x1 - 15 * (k - j) + 12, BASE) for j in range(k)]
        depois = len(palavra) - k - 1
        caixas += [self.CAIXA, *(Caixa(77 + 15 * j, BASE - XH, 89 + 15 * j, BASE) for j in range(depois))]
        return [(c, conf if c == "♔" else 0.99) for c in palavra], caixas

    def _ler(self, palavra: str, conf: float = 0.7, leitor: _Leitor | None = None) -> str:
        lidos, caixas = self._linha(palavra, conf)
        saida = figurina.corrigir(lidos, caixas, self.BINARIA, LEXICO, leitor or _Leitor(self.CH), xh=XH)
        self.assertEqual(len(caixas), len(saida))
        return "".join(c for c, _ in saida)

    def test_o_ch_volta(self) -> None:
        self.assertEqual("auch", self._ler("au♔"))
        self.assertEqual("schwarz", self._ler("s♔warz"))

    def test_o_defeito_volta_com_a_chave_desligada(self) -> None:
        with mock.patch.object(figurina, "LIGADO", False):
            self.assertEqual("au♔", self._ler("au♔"))

    def test_a_perna_do_h_sem_pingo_nao_e_i(self) -> None:
        # Sem a prova do pingo, `audi` existe no léxico e ganharia de `au♔`.
        so_di = {k: v for k, v in self.CH.items() if v[0][0] in "di"}
        self.assertEqual("au♔", self._ler("au♔", leitor=_Leitor(so_di)))

    def test_a_figurina_certa_nem_e_relida(self) -> None:
        leitor = _Leitor(self.CH)
        self.assertEqual("au♔", self._ler("au♔", conf=0.99, leitor=leitor))
        self.assertEqual(0, leitor.chamadas)

    def test_o_lance_de_figurina_insegura_fica(self) -> None:
        for lance in ("♔e7", "♔xf5", "♔ed7"):
            with self.subTest(lance):
                self.assertEqual(lance, self._ler(lance))

    def test_fora_do_lexico_so_a_leitura_segura(self) -> None:
        self.assertEqual("moglichkeit", self._ler("mogli♔keit"))
        insegura = {**self.CH, (52, 74): [("h", 0.5)]}
        self.assertEqual("mogli♔keit", self._ler("mogli♔keit", leitor=_Leitor(insegura)))


class WComVazioTests(unittest.TestCase):
    """`wi` partido guarda a altura do pingo: o `w` é relido justo à tinta, e só por haver vazio."""

    LEITOR = {(40, 70): [("W", 0.7)]}

    def _ler(self, topo: int) -> str:
        binaria = np.zeros((80, 200), np.uint8)
        binaria[BASE - XH : BASE, 40:70] = 255
        caixas = [Caixa(40, topo, 70, BASE), *(Caixa(72 + 15 * j, BASE - XH, 84 + 15 * j, BASE) for j in range(3))]
        lidos = [("♔", 0.6), ("i", 0.9), ("t", 0.9), ("h", 0.9)]
        return "".join(c for c, _ in figurina.corrigir(lidos, caixas, binaria, LEXICO, _Leitor(self.LEITOR), xh=XH))

    def test_o_w_sai_minusculo(self) -> None:
        self.assertEqual("with", self._ler(BASE - 30))

    def test_a_caixa_ja_justa_nao_se_rele(self) -> None:
        self.assertEqual("♔ith", self._ler(BASE - XH))


class ValesTests(unittest.TestCase):
    def test_todos_os_vales_e_nao_so_o_mais_fundo(self) -> None:
        achados = figurina.vales(ChColadoTests.BINARIA, ChColadoTests.CAIXA, minimo=4)
        self.assertEqual(2, len(achados))
        self.assertTrue(50 <= achados[0] < 54 and 60 <= achados[1] < 68, achados)

    def test_mancha_uniforme_nao_tem_vale(self) -> None:
        self.assertEqual([], figurina.vales(np.full((80, 200), 255, np.uint8), ChColadoTests.CAIXA, minimo=4))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
