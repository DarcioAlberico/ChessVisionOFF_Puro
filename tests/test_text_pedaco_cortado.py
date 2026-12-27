"""O pedaço cortado com a altura da caixa inteira: `Sdiwarz`, `dodi`, `SChwan` (`text/pedaco_cortado.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np

from chess_diagram_ocr.text import pedaco_cortado
from chess_diagram_ocr.text.boxes import Caixa

LEXICO = frozenset({"noch", "radio", "schwarz"})
BASE = 60


def _ler(texto: str, *, pingo: bool = False, ponte: bool = True, alta: bool = False, vao: int = 0) -> str:
    """A letra de x tem 20 e toda caixa tem 28 de altura; `d` seguido de arco encosta nele, com `vao` entre os dois.

    A tinta do arco e a da maiúscula do meio vão até 20, salvo com `alta`. `pingo` põe o do `i`, e sem `ponte` o arco só
    encosta na haste pelo pé.
    """
    binaria = np.zeros((80, 400), dtype=np.uint8)
    caixas, x = [], 10
    for k, char in enumerate(texto):
        arco = k > 0 and texto[k - 1] == "d" and char in "i1l"
        x += (vao if arco else 4) if k else 0
        largura = 10 if arco else 16
        baixa = (arco or (k > 0 and char.isupper())) and not alta
        binaria[BASE - (20 if baixa else 28) : BASE, x : x + largura] = 255
        if arco and pingo:
            binaria[BASE - 28 : BASE - 24, x + 3 : x + 7] = 255
        if arco and not ponte:
            binaria[BASE - 28 : BASE - 6, x : x + 2] = 0
        caixas.append(Caixa(x, BASE - 28, x + largura, BASE))
        x += largura
    return "".join(c for c, _ in pedaco_cortado.corrigir([(c, 0.7) for c in texto], caixas, binaria, LEXICO, xh=20.0))


class PedacoCortadoTests(unittest.TestCase):
    def test_o_ch_ligado(self) -> None:
        for lido, certo in (("Sdiwarz", "Schwarz"), ("dodi", "doch"), ("Sd1waf", "Schwaf"), ("ähnlidi", "ähnlich"), ("gefährlidl", "gefährlich")):
            self.assertEqual(_ler(lido), certo)

    def test_o_i_tem_pingo_e_o_l_tem_haste(self) -> None:
        self.assertEqual(_ler("dies", pingo=True), "dies")
        self.assertEqual(_ler("badly", alta=True), "badly")

    def test_o_pingo_perdido(self) -> None:
        """O `i` sem pingo toca o `d` só pelo pé, ou nem toca; e a palavra que já existe fica."""
        self.assertEqual(_ler("dies", ponte=False), "dies")
        self.assertEqual(_ler("dies", vao=3), "dies")
        self.assertEqual(_ler("radio"), "radio")

    def test_o_lance(self) -> None:
        for texto in ("Td1", "d1", "Tad1"):
            self.assertEqual(_ler(texto), texto)

    def test_a_maiuscula_que_so_tem_altura_na_caixa(self) -> None:
        for lido, certo in (("SChwan", "Schwan"), ("8Chwan", "8chwan"), ("frOis", "frois"), ("EntWicklung", "Entwicklung")):
            self.assertEqual(_ler(lido), certo)

    def test_a_maiuscula_de_verdade(self) -> None:
        self.assertEqual(_ler("SChwan", alta=True), "SChwan")
        self.assertEqual(_ler("SKa"), "SKa", "o `K` baixo não é um `k`")

    def test_desligado(self) -> None:
        with mock.patch.object(pedaco_cortado, "LIGADO", False):
            self.assertEqual(_ler("dodi"), "dodi")


if __name__ == "__main__":
    unittest.main()
