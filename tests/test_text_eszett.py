"""O `ß`, que o modelo não tem: `daB`, `läBt`, `Wei0`, `weif3en` (`text/eszett.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

from glifo_sintetico import _linha

from chess_diagram_ocr.text import eszett

LEXICO = frozenset({"dass", "weiss", "weissen", "lasst", "grosse", "grobe", "vorstoss", "muss", "reisst", "tass", "dessa", "black", "gass"})


def _ler(pedacos: list[str], *, altura: int = 28, lexico: frozenset[str] = LEXICO) -> str:
    """Uma caixa por pedaço: letra de x com 20, e `altura` para o que não é minúscula ou é o candidato."""
    altos = {"B", "f3", "0", "3", "6", "8"}
    chars, caixas = _linha([(c, 18, altura if c in altos else 20) for c in pedacos])
    return "".join(c for c, _ in eszett.corrigir([(c, 0.6) for c in chars], caixas, lexico, xh=20.0))


class EszettTests(unittest.TestCase):
    def test_o_b_no_meio_e_no_fim(self) -> None:
        for lido, certo in (("daB", "daß"), ("läBt", "läßt"), ("WeiB.", "Weiß.")):
            self.assertEqual(_ler(list(lido)), certo)

    def test_a_palavra_que_a_lista_nao_tem(self) -> None:
        self.assertEqual(_ler(list("gröBere")), "größere")

    def test_grobe_existe_e_nao_segura_o_b(self) -> None:
        self.assertEqual(_ler(list("groBe")), "große")

    def test_o_b_que_e_maiuscula(self) -> None:
        self.assertEqual(_ler(list("theBlack")), "theBlack", "faltou o espaço")
        for lido in ("theBe3", "theBxc3", "moveBe7", "deBb7+", "diagramaB", "diagramaB."):
            self.assertEqual(_ler(list(lido)), lido)
        for lido, certo in (("daBe4", "daße4"), ("VorstoB-", "Vorstoß-"), ("VustoBe4", "Vustoße4")):
            self.assertEqual(_ler(list(lido), lexico=LEXICO | {"vorsto"}), certo)
        self.assertEqual(_ler(list("McBride")), "McBride")
        self.assertEqual(_ler(list("LIBRO")), "LIBRO")
        self.assertEqual(_ler(list("Bauer")), "Bauer")

    def test_o_digito_e_o_f3(self) -> None:
        self.assertEqual(_ler(list("Wei0")), "Weiß")
        self.assertEqual(_ler(list("wei3en")), "weißen")
        self.assertEqual(_ler(["w", "e", "i", "f3", "e", "n"]), "weißen")
        self.assertEqual(_ler(list("blo0")), "blo0", "a palavra não existe")

    def test_o_lance_fica(self) -> None:
        for lance in ("Ta8", "da3", "De6a"):
            self.assertEqual(_ler(list(lance)), lance)
        self.assertEqual(_ler(["T", "a", "f3"]), "Taf3")

    def test_o_oito_baixo_e_um_s(self) -> None:
        self.assertEqual(_ler(list("rei8t"), altura=20), "rei8t")
        self.assertEqual(_ler(list("rei8t")), "reißt")

    def test_letra_comum_nao_entra(self) -> None:
        self.assertEqual(_ler(list("gab")), "gab")

    def test_desligado(self) -> None:
        with mock.patch.object(eszett, "LIGADO", False):
            self.assertEqual(_ler(list("daB")), "daB")


if __name__ == "__main__":
    unittest.main()
