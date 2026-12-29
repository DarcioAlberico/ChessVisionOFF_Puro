"""O `z` lido `2`: `schwar2e`, `2um`, `Nim2o` (`text/z_dois.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np
from glifo_sintetico import _linha

from chess_diagram_ocr.text import z_dois

LEXICO = frozenset({"nimzo", "besetzen", "herdz"})
I2C = {0: "2", 1: "z", 2: "Z", 3: "a"}


def _ler(texto: str, *, altura: int = 20, largura: int = 18, z: float = 0.2, lexico: frozenset[str] = LEXICO) -> str:
    """Uma caixa por letra, a letra de x com 20; `altura`, `largura` e a probabilidade `z` são as do `2`."""
    chars, caixas = _linha([(c, largura if c == "2" else 18, altura if c == "2" else 20) for c in texto])
    probs = np.tile(np.array([[0.9 - z, z, 0.0, 0.1]], dtype=np.float32), (len(chars), 1))
    return "".join(c for c, _ in z_dois.corrigir([(c, 0.7) for c in chars], probs, caixas, I2C, lexico, xh=20.0))


class ZDoisTests(unittest.TestCase):
    def test_o_z_baixo_na_palavra(self) -> None:
        for lido, certo in (("schwar2e", "schwarze"), ("2um", "zum"), ("b2w.", "bzw."), ("Schwar2", "Schwarz"), ("2weife1hoft", "zweife1hoft")):
            self.assertEqual(_ler(lido), certo)

    def test_o_algarismo_alto(self) -> None:
        self.assertEqual(_ler("schwar2e", altura=28), "schwar2e")
        self.assertEqual(_ler("2nd", altura=28), "2nd")

    def test_o_algarismo_baixo_em_que_o_modelo_nao_hesita(self) -> None:
        self.assertEqual(_ler("Te2", z=0.005), "Te2")
        self.assertEqual(_ler("2nd", z=0.005), "2nd")

    def test_o_lance_e_o_numero(self) -> None:
        for texto in ("Lb2", "a2xb3", "2a4", "2-a4", "a2", "12", "2.", "2A"):
            self.assertEqual(_ler(texto), texto)

    def test_a_coluna_no_fim_pede_o_dicionario(self) -> None:
        self.assertEqual(_ler("herd2"), "herdz")
        self.assertEqual(_ler("herd2", lexico=frozenset()), "herd2")

    def test_o_z_alto_so_com_o_dicionario(self) -> None:
        self.assertEqual(_ler("Nim2o", altura=27, z=0.0), "Nimzo")
        self.assertEqual(_ler("beset2en", altura=27, z=0.0), "besetzen")
        self.assertEqual(_ler("Nim2o", altura=36, z=0.0), "Nim2o", "alto demais")

    def test_a_mancha_estreita(self) -> None:
        self.assertEqual(_ler("schwar2e", largura=8), "schwar2e")

    def test_desligado(self) -> None:
        with mock.patch.object(z_dois, "LIGADO", False):
            self.assertEqual(_ler("schwar2e"), "schwar2e")


if __name__ == "__main__":
    unittest.main()
