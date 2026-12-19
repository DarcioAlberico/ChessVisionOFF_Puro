"""S-733: a ligadura sem o `1` a mais.

Decisão com caixas sintéticas, que roda no CI sem modelo nem livro. Cada família tem o caso que reproduz o
defeito com a constante desligada: teste que passa com o conserto revertido não guarda nada.
"""

from __future__ import annotations

import unittest
from unittest import mock

from glifo_sintetico import _lidos, _linha, _texto

from chess_diagram_ocr.text import ligadura
from chess_diagram_ocr.text.boxes import Caixa


class LigaduraTests(unittest.TestCase):
    """S-733: `first` saía `fi1rst`, e `flee` saía `f1ee`."""

    def _ler(self, desenho: list[tuple[str, int, int]], vao: int = 2) -> tuple[str, int]:
        chars, caixas = _linha(desenho, vao=vao)
        novas, lidos = ligadura.corrigir(_lidos(chars), caixas)
        return (_texto(lidos), len(novas))

    def test_a_haste_solta_se_funde(self) -> None:
        self.assertEqual(self._ler([("fi", 12, 28), ("1", 9, 20), ("r", 8, 20), ("s", 9, 20), ("t", 8, 26)]), ("first", 4))

    def test_o_defeito_volta_com_a_constante_desligada(self) -> None:
        with mock.patch.object(ligadura, "LIGADO", False):
            self.assertEqual(self._ler([("fi", 12, 28), ("1", 9, 20), ("r", 8, 20)]), ("fi1r", 3))

    def test_o_l_de_file_nao_e_haste(self) -> None:
        """Vão de 1 px, dentro da `FOLGA` de meia haste: é `HASTES` que segura, e não a distância."""
        self.assertEqual(self._ler([("fi", 12, 28), ("l", 3, 27), ("e", 12, 20)], vao=1), ("file", 3))
        self.assertEqual(self._ler([("fi", 12, 28), ("I", 3, 27), ("e", 12, 20)], vao=1), ("fiIe", 3))

    def test_a_haste_longe_fica(self) -> None:
        self.assertEqual(self._ler([("fi", 12, 28), ("1", 9, 20)], vao=20), ("fi1", 2))

    def test_o_t_cortado_nao_conta_duas_vezes(self) -> None:
        """`This` saía `TThis`: o braço do `T` ficou no pedaço do `h`, que o modelo lê `Th` (2026-12-19)."""
        self.assertEqual(self._ler([("T", 22, 31), ("Th", 29, 30), ("i", 10, 30)], vao=0), ("Thi", 3))

    def test_o_t_separado_da_ligadura_fica(self) -> None:
        self.assertEqual(self._ler([("T", 22, 31), ("Th", 29, 30)], vao=6), ("TTh", 2))

    def test_f1_de_palavra_vira_fl(self) -> None:
        self.assertEqual(self._ler([("f1", 15, 28), ("e", 12, 20), ("e", 12, 20)]), ("flee", 3))

    def test_f1_no_fim_da_palavra_e_a_casa(self) -> None:
        """`on f1 and`: as duas minúsculas que fazem dele um `fl` têm de ser da mesma palavra."""
        letra = {"f1": ("f1", 15, 28)}
        chars: list[tuple[str, float]] = []
        caixas: list[Caixa] = []
        x = 0
        for palavra in (["o", "n"], ["f1"], ["a", "n", "d"]):
            for c in palavra:
                _c, largura, altura = letra.get(c, (c, 12, 20))
                chars.append((c, 0.9))
                caixas.append(Caixa(x, 40 - altura, x + largura, 40))
                x += largura + 2
            x += 14
        self.assertEqual(["o", "n", "f1", "a", "n", "d"], [c for c, _ in ligadura.corrigir(chars, caixas)[1]])

    def test_f1_de_lance_fica(self) -> None:
        self.assertEqual(self._ler([("R", 15, 28), ("f1", 15, 28)]), ("Rf1", 2))
        self.assertEqual(self._ler([("f1", 15, 28), ("-", 8, 3), ("e", 12, 20), ("1", 9, 28)]), ("f1-e1", 4))
        self.assertEqual(self._ler([("f1", 15, 28), ("e", 12, 20), ("2", 9, 28)]), ("f1e2", 3))


class LimiaresDaLigaduraTests(unittest.TestCase):
    def _ler(self, desenho: list[tuple[str, int, int]], vao: int = 2) -> str:
        chars, caixas = _linha(desenho, vao=vao)
        return _texto(ligadura.corrigir(_lidos(chars), caixas)[1])

    def test_a_folga_e_de_meia_haste(self) -> None:
        self.assertEqual(self._ler([("fi", 12, 28), ("1", 9, 20), ("r", 8, 20)], vao=4), "fir", "4 px, com a haste de 9")
        self.assertEqual(self._ler([("fi", 12, 28), ("1", 9, 20), ("r", 8, 20)], vao=5), "fi1r", "5 px")

    def test_as_duas_ligaduras_e_as_duas_hastes(self) -> None:
        self.assertEqual(self._ler([("ffi", 12, 28), ("1", 9, 20)]), "ffi")
        self.assertEqual(self._ler([("fi", 12, 28), ("|", 9, 20)]), "fi")

    def test_a_haste_antes_de_digito_fica(self) -> None:
        self.assertEqual(self._ler([("fi", 12, 28), ("1", 9, 20), ("2", 9, 28)]), "fi12")


if __name__ == "__main__":
    unittest.main()
