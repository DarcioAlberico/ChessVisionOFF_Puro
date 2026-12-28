"""O `t` em cruz, de haste reta, lido `f`, `✝` ou `+`: `haf`, `da✝a` (`text/t_reto.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np
from glifo_sintetico import _linha

from chess_diagram_ocr.text import t_reto
from chess_diagram_ocr.text.boxes import Caixa

LEXICO = frozenset({"hat", "mit", "data", "auf", "tief", "schach", "life", "lite"})
XH = 20.0


def _pinta(cinza: np.ndarray, c: Caixa, forma: str) -> None:
    """`t` é a cruz, `f` a cruz com o gancho, `q` a cruz com o alto borrado, `p` a de pé curvo, `l` só a haste, e o resto um bloco."""
    if forma not in "tfqlp":
        cinza[c.y1 : c.y2, c.x1 : c.x2] = 0
        return
    meio = (c.x1 + c.x2) // 2
    cinza[c.y1 : c.y2, meio - 1 : meio + 1] = 0
    if forma != "l":
        cinza[c.y1 + 7 : c.y1 + 10, c.x1 : c.x2] = 0
    if forma == "f":
        cinza[c.y1 : c.y1 + 4, meio : c.x2] = 0
    elif forma == "p":
        cinza[c.y2 - 4 : c.y2, meio : c.x2] = 0
    elif forma == "q":
        cinza[c.y1 : c.y1 + 5, meio + 1 : c.x2] = 165


def _ler(palavras: str, formas: str, *, altura: int = 26, largura: int = 12) -> str:
    """`formas` diz, letra a letra, o que está impresso; `.` é uma letra qualquer. Espaço separa palavras."""
    itens = [(c, *((largura, altura) if f in "tfqlp" else (18, 20)), f) for c, f in zip(palavras, formas, strict=True)]
    letras = [i for i in itens if i[0] != " "]
    chars, caixas = _linha([i[:3] for i in letras])
    x, n = 10, 0
    for char, larg, _altura, _forma in itens:  # `_linha` só sabe de um vão
        if char == " ":
            x += 11
            continue
        caixas[n] = Caixa(x, caixas[n].y1, x + larg, caixas[n].y2)
        x, n = x + larg + 3, n + 1
    cinza = np.full((160, 1200), 255, np.uint8)
    for caixa, item in zip(caixas, letras, strict=True):
        _pinta(cinza, caixa, item[3])
    return "".join(c for c, _ in t_reto.corrigir([(c, 0.6) for c in chars], caixas, cinza, LEXICO, xh=XH))


class TRetoTests(unittest.TestCase):
    def test_a_cruz_e_um_t(self) -> None:
        for lido in ("haf", "ha✝", "ha+"):
            self.assertEqual(_ler(lido, "..t"), "hat")
        self.assertEqual(_ler("xefa", "..t."), "xeta", "fora do dicionário também")

    def test_o_gancho_e_um_f(self) -> None:
        self.assertEqual(_ler("haf", "..f"), "haf", "`hat` existe, e não é o que está impresso")

    def test_a_palavra_que_o_f_ja_fazia(self) -> None:
        self.assertEqual(_ler("auf", "..t"), "auf")
        self.assertEqual(_ler("life", "..q."), "life", "`lite` também existe")
        self.assertEqual(_ler("life", "..t."), "lite", "a imagem não deixa dúvida")

    def test_o_lance_fica(self) -> None:
        self.assertEqual(_ler("Tf3", ".t."), "Tf3")
        self.assertEqual(_ler("Tf", ".t"), "Tf")
        self.assertEqual(_ler("Dc6✝", "...t"), "Dc6✝")

    def test_o_xeque_no_fim_da_palavra(self) -> None:
        self.assertEqual(_ler("schach✝", "......t"), "schach✝")
        self.assertEqual(_ler("xe✝a", "..t."), "xeta")

    def test_o_alto_borrado_pede_outro_na_linha(self) -> None:
        self.assertEqual(_ler("xefa", "..q."), "xefa")
        self.assertEqual(_ler("haf", "..q"), "hat", "a palavra existe")
        self.assertEqual(_ler("xefa haf", "..q. ..t"), "xetahat")
        self.assertEqual(_ler("xefa hat", "..q. ..t"), "xetahat", "o `t` já lido também conta")
        self.assertEqual(_ler("xefa hat", "..q. ..p"), "xefahat", "o de pé curvo não conta")

    def test_a_haste_sem_barra(self) -> None:
        self.assertEqual(_ler("haf", "..l"), "haf")

    def test_a_caixa_vazia_e_a_lisa(self) -> None:
        self.assertEqual(t_reto.alto_e_pe(np.zeros((0, 0), np.uint8)), (1.0, 1.0))
        self.assertEqual(t_reto.alto_e_pe(np.full((20, 10), 90, np.uint8)), (1.0, 1.0))

    def test_fora_do_tamanho(self) -> None:
        self.assertEqual(_ler("haf", "..t", altura=36), "haf")
        self.assertEqual(_ler("haf", "..t", largura=24), "haf")

    def test_desligado(self) -> None:
        with mock.patch.object(t_reto, "LIGADO", False):
            self.assertEqual(_ler("haf", "..t"), "haf")


if __name__ == "__main__":
    unittest.main()
