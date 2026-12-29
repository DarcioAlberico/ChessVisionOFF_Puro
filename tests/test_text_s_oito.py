"""O `s`, o `a` e o `S` lidos `8`: `8ich`, `h8t`, `8f3` (`text/s_oito.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np
from glifo_sintetico import _linha

from chess_diagram_ocr.text import s_oito

LEXICO = frozenset({"sind", "selon", "kommen"})
I2C = {0: "8", 1: "s", 2: "a", 3: "e", 4: "3"}


def _ler(texto: str, *, altura: int = 20, largura: int = 15, s: float = 0.0, a: float = 0.0, e: float = 0.0) -> str:
    """Uma caixa por letra, a letra de x com 20; `altura`, `largura` e as probabilidades são as do `8`."""
    chars, caixas = _linha([(c, largura if c == "8" else 18, altura if c == "8" else 20) for c in texto])
    probs = np.tile(np.array([[1.0 - s - a - e, s, a, e, 0.0]], dtype=np.float32), (len(chars), 1))
    lidos = [(c, 0.7) for c in chars]
    return "".join(c for c, _ in s_oito.corrigir(lidos, probs, caixas, I2C, LEXICO, xh=20.0))


class SOitoTests(unittest.TestCase):
    def test_o_s_baixo(self) -> None:
        for lido, certo in (("8ich", "sich"), ("er8te", "erste"), ("Kere8", "Keres"), ("éco88ais", "écossais"), ("1e8", "1es")):
            self.assertEqual(_ler(lido, s=0.2), certo)

    def test_o_a_baixo_e_largo(self) -> None:
        self.assertEqual(_ler("8uf", largura=20, a=0.12), "auf")
        self.assertEqual(_ler("G8mbit", largura=16, a=0.3), "Gambit")
        self.assertEqual(_ler("8ufx", largura=15, a=0.12), "sufx", "estreito, e o modelo mal vê o `a`")
        self.assertEqual(_ler("87-a6", largura=19, a=0.2), "a7-a6")

    def test_o_dicionario_escolhe_a_letra(self) -> None:
        self.assertEqual(_ler("h8t", s=0.02, a=0.08, e=0.02), "hat")
        self.assertEqual(_ler("s8lon", s=0.1, e=0.02), "selon")

    def test_sem_hesitar_so_a_palavra_conhecida(self) -> None:
        self.assertEqual(_ler("8ind"), "sind")
        self.assertEqual(_ler("8xyzw"), "8xyzw")
        self.assertEqual(_ler("8th", s=0.02), "8th")

    def test_o_algarismo_e_o_lance_de_estilo_antigo(self) -> None:
        for texto in ("Te8", "c8-g4", "18.", "8", "8.", "8c3", "Kh8,", "d8-d7", "8)"):
            self.assertEqual(_ler(texto), texto)
        self.assertEqual(_ler("Te8", s=0.2), "Te8", "a coluna antes, e `Tes` não é palavra")
        self.assertEqual(_ler("Tae8", s=0.2), "Tae8")
        for lance in ("Tf4xe8", "Lb5xe8", "Sd7-f8", "Thdxe8", "Tae1-e8", "19.Tf4xe8"):
            self.assertEqual(_ler(lance, s=0.2), lance)
        self.assertEqual(_ler("8c3", s=0.2), "8c3", "baixo, antes de uma casa")

    def test_o_s_maiusculo_abre_a_palavra(self) -> None:
        for lido, certo in (("8chwarz", "Schwarz"), ("8f3", "Sf3"), ("(8iehe", "(Siehe"), ("16.8f6", "16.Sf6")):
            self.assertEqual(_ler(lido, altura=30, largura=20, s=0.3), certo)

    def test_o_algarismo_alto(self) -> None:
        self.assertEqual(_ler("8f3", altura=28, s=0.03), "8f3")
        self.assertEqual(_ler("Te8", altura=28, s=0.3), "Te8")
        self.assertEqual(_ler("8.", altura=28, s=0.3), "8.")
        self.assertEqual(_ler("8chwarz", altura=38, s=0.3), "8chwarz", "alto demais")

    def test_desligado(self) -> None:
        with mock.patch.object(s_oito, "LIGADO", False):
            self.assertEqual(_ler("8ich", s=0.2), "8ich")


if __name__ == "__main__":
    unittest.main()
