"""S-730: traço vertical contra ponto, pela geometria da caixa.

Decisão com caixas sintéticas, que roda no CI sem modelo nem livro. Cada família tem o caso que reproduz o
defeito com a constante desligada: teste que passa com o conserto revertido não guarda nada.
"""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np
from glifo_sintetico import DE_X, I2C, _lidos, _linha, _matriz, _texto

from chess_diagram_ocr.text import traco_vertical
from chess_diagram_ocr.text.boxes import Caixa


class TracoVerticalTests(unittest.TestCase):
    """S-730: `will` saía `wi..`, e `I` saía `.`."""

    def _ler(self, desenho: list[tuple[str, int, int]], lexico: frozenset[str] = frozenset()) -> str:
        chars, caixas = _linha(desenho)
        return _texto(traco_vertical.corrigir(_lidos(chars), _matriz(chars), caixas, I2C, lexico, escala=28.0))

    def test_o_traco_alto_lido_como_ponto_e_letra(self) -> None:
        self.assertEqual(self._ler([*DE_X, ("w", 15, 20), ("i", 3, 27), (".", 3, 27), (".", 3, 27)]), "aenwill")

    def test_o_defeito_volta_com_a_constante_desligada(self) -> None:
        with mock.patch.object(traco_vertical, "LIGADO", False):
            self.assertEqual(self._ler([*DE_X, ("w", 15, 20), ("i", 3, 27), (".", 3, 27), (".", 3, 27)]), "aenwi..")

    def test_o_traco_lido_como_travessao_tambem_e_letra(self) -> None:
        """Onde o `.` não vence, vence o `—`, e o `l` cai para o sexto lugar. O rank não decide."""
        self.assertEqual(self._ler([*DE_X, ("—", 3, 27), ("o", 12, 20)]), "aenlo")

    def test_o_ponto_de_verdade_fica(self) -> None:
        self.assertEqual(self._ler([*DE_X, ("t", 8, 25), (".", 4, 4)]), "aent.")

    def test_a_marca_alta_mas_larga_nao_e_traco(self) -> None:
        """A proporção é a segunda condição: sem ela, uma caixa alta qualquer lida como `-` viraria `l`."""
        self.assertEqual(self._ler([*DE_X, ("-", 20, 27), ("o", 12, 20)]), "aen-o")

    def test_sozinho_e_o_pronome(self) -> None:
        chars, caixas = _linha(DE_X)
        ultimo = caixas[-1]
        chars = [*chars, ".", "w", "e"]
        caixas = [*caixas, Caixa(ultimo.x2 + 30, 73, ultimo.x2 + 33, 100), Caixa(ultimo.x2 + 60, 80, ultimo.x2 + 72, 100),
                  Caixa(ultimo.x2 + 75, 80, ultimo.x2 + 87, 100)]
        lidos = traco_vertical.corrigir(_lidos(chars), _matriz(chars), caixas, I2C, frozenset(), escala=28.0)
        self.assertEqual(lidos[3][0], "I")

    def test_no_numero_e_um(self) -> None:
        """`11.`, a família também custa na notação."""
        self.assertEqual(self._ler([*DE_X, ("1", 8, 27), (".", 3, 27)]), "aen11")

    def test_no_fim_do_lance_e_um(self) -> None:
        chars, caixas = _linha([("a", 12, 20), ("e", 12, 20)], vao=40)
        extra_chars, extra = _linha([("R", 14, 27), ("f", 8, 27), (".", 3, 27)], x=caixas[-1].x2 + 40)
        lidos = traco_vertical.corrigir(_lidos(chars + extra_chars), _matriz(chars + extra_chars), caixas + extra, I2C, frozenset())
        self.assertEqual(_texto(lidos), "aeRf1")

    def test_o_i_sem_pingo(self) -> None:
        """Em scan o pingo se perde: `fixed` saía `f.xed`, e `flxed` não é palavra."""
        lido = self._ler([("f", 8, 27), (".", 3, 27), ("x", 12, 20), ("e", 12, 20), ("d", 12, 27)], frozenset({"fixed"}))
        self.assertEqual(lido, "fixed")

    def test_no_comeco_o_lexico_separa_l_de_i(self) -> None:
        lexico = frozenset({"look", "informant"})
        self.assertEqual(self._ler([(".", 3, 27), ("o", 12, 20), ("o", 12, 20), ("k", 12, 27), *DE_X], lexico)[0], "l")
        self.assertEqual(self._ler([(".", 3, 27), ("n", 12, 20)], frozenset())[0], "I", "`In`, na lista das curtas")

    def test_o_l_lido_no_comeco_so_vira_i_se_a_palavra_for_outra(self) -> None:
        self.assertEqual(self._ler([("l", 3, 27), ("f", 8, 27), *DE_X[:0]])[:2], "If")
        self.assertEqual(self._ler([("l", 3, 27), ("i", 3, 27), ("k", 12, 27), ("e", 12, 20)], frozenset({"like"}))[:4], "like")

    def test_a_barra_baixa_que_desce_e_virgula(self) -> None:
        """`entanto,` saía `entantol`, e a classe `,` nem aparece entre as oito primeiras do modelo."""
        chars, caixas = _linha(DE_X)
        chars = [*chars, "/"]
        caixas = [*caixas, Caixa(caixas[-1].x2 + 2, 94, caixas[-1].x2 + 6, 106)]
        lidos = traco_vertical.corrigir(_lidos(chars), _matriz(chars), caixas, I2C, frozenset(), escala=28.0)
        self.assertEqual(lidos[-1][0], ",")
        self.assertAlmostEqual(lidos[-1][1], 1e-5, msg="a confiança é a da classe escolhida")

    def test_a_barra_alta_fica(self) -> None:
        self.assertEqual(self._ler([*DE_X, ("/", 8, 28)]), "aen/")

    def test_a_barra_pequena_no_alto_fica(self) -> None:
        """Fração impressa pequena: meia altura de letra, mas não desce abaixo da base."""
        chars, caixas = _linha(DE_X)
        chars = [*chars, "/"]
        caixas = [*caixas, Caixa(caixas[-1].x2 + 2, 78, caixas[-1].x2 + 6, 90)]
        lidos = traco_vertical.corrigir(_lidos(chars), _matriz(chars), caixas, I2C, frozenset(), escala=28.0)
        self.assertEqual(lidos[-1][0], "/")


class ElesColadosTests(unittest.TestCase):
    """O `ll` colado pelo pé, que o modelo lê `u`: `wiu`, `foUowing`. Medidas do *Excelling*: 21 x 31 px, altura-de-x 20."""

    XH = 20.0

    def _ler(
        self, char: str, *, altura: int = 31, pe: tuple[int, int] = (0, 21), esquerda: int | None = None,
        pingo: bool = False, antes: str = "i", vao: int = 2,
    ) -> str:
        """Duas hastes de `altura` ligadas no pé pelo trecho `pe`; `esquerda` encurta a primeira."""
        x, base = 40, 60
        binaria = np.zeros((80, 100), np.uint8)
        binaria[base - (esquerda or altura) : base, x + 3 : x + 7] = 255
        binaria[base - altura : base, x + 14 : x + 18] = 255
        binaria[base - 3 : base, x + pe[0] : x + pe[1]] = 255
        if pingo:
            binaria[base - altura + 5 : base - altura + 9, x + 14 : x + 18] = 0
        caixas = [Caixa(x - vao - 8, base - 20, x - vao, base), Caixa(x, base - altura, x + 21, base)]
        lidos = traco_vertical.eles_colados([(antes, 0.9), (char, 0.9)], caixas, binaria, xh=self.XH)
        return lidos[1][0]

    def test_o_u_da_altura_da_haste_e_ll(self) -> None:
        for char in "uUH":
            with self.subTest(char):
                self.assertEqual("ll", self._ler(char))

    def test_o_defeito_volta_com_a_chave_desligada(self) -> None:
        with mock.patch.object(traco_vertical, "ELES_COLADOS", False):
            self.assertEqual("u", self._ler("u"))

    def test_o_u_da_altura_de_x_fica(self) -> None:
        self.assertEqual("u", self._ler("u", altura=20))
        self.assertEqual("u", self._ler("u", altura=24))

    def test_o_u_maiusculo_de_pe_curvo_fica(self) -> None:
        self.assertEqual("U", self._ler("U", pe=(3, 18)))

    def test_a_metade_baixa_nao_e_l(self) -> None:
        self.assertEqual("U", self._ler("U", esquerda=23))

    def test_a_metade_com_pingo_e_i(self) -> None:
        self.assertEqual("li", self._ler("u", pingo=True))

    def test_o_h_so_depois_de_minuscula_da_mesma_palavra(self) -> None:
        self.assertEqual("H", self._ler("H", antes="W"))
        self.assertEqual("H", self._ler("H", vao=12))


class UmEmPalavraTests(unittest.TestCase):
    """O `1` dentro de palavra de prosa é `l`, também na palavra que o dicionário não conhece."""

    LEXICO = frozenset({"play", "well", "diagram", "with", "puli", "kalender", "ender", "also", "tung", "ehrung"})

    def _ler(self, palavra: list[str], altura_do_um: int = 27) -> str:
        chars, caixas = _linha([(c, 8, altura_do_um if c == "1" else 20) for c in palavra])
        return _texto(traco_vertical.um_em_palavra(_lidos(chars), caixas, self.LEXICO, xh=20.0))

    def test_no_meio_da_palavra_e_l(self) -> None:
        for lido, certo in (("p1ay", "play"), ("mog1idikeit", "moglidikeit"), ("we11", "well"), ("pul1", "pull"), ("wel1-oi1ed", "well-oiled")):
            with self.subTest(lido):
                self.assertEqual(self._ler(list(lido)), certo)

    def test_depois_da_ligadura(self) -> None:
        self.assertEqual(self._ler(["fi", "1", "e"]), "file")

    def test_so_o_i_faz_palavra(self) -> None:
        self.assertEqual(self._ler(list("w1th")), "with")

    def test_o_algarismo_de_verdade_fica(self) -> None:
        for lido in ("Rad1", "Rxf1", "bxa1", "Rfd1ch", "bxa1D", "1st", "1er", "1ste", "diagram1", "a1xa7", "♖axd1", "QKt1", "a1xb1", "f1le1", "b1lc1", "ab11"):
            with self.subTest(lido):
                self.assertEqual(self._ler(list(lido)), lido)

    def test_o_lance_colado_a_palavra(self) -> None:
        for lido, certo in (("Rd1and", "Rd1and"), ("Rfe1the", "Rfe1the"), ("bxa1and", "bxa1and"), ("Tab1as", "Tablas"), ("Be1ehrung", "Belehrung"), ("Ka1ender", "Kalender"), ("a1so", "also"), ("Ha1tung", "Haltung"), ("Feh1em", "Fehlem")):
            with self.subTest(lido):
                self.assertEqual(self._ler(list(lido)), certo)

    def test_a_marca_baixa_nao_e_haste(self) -> None:
        """A serifa solta do `s` é lida `1` e não tem altura de `l`."""
        self.assertEqual(self._ler(list("s1hould"), altura_do_um=19), "s1hould")

    def test_o_defeito_volta_com_a_constante_desligada(self) -> None:
        with mock.patch.object(traco_vertical, "UM_EM_PALAVRA", False):
            self.assertEqual(self._ler(list("p1ay")), "p1ay")


class LimiaresDoTracoTests(unittest.TestCase):
    """Cada limiar preso dos dois lados, em caixa de verdade: altura-de-x 20, das letras `aen`."""

    def _ler(self, char: str, largura: int, altura: int) -> str:
        chars, caixas = _linha([*DE_X, (char, largura, altura), ("o", 12, 20)])
        return traco_vertical.corrigir(_lidos(chars), _matriz(chars), caixas, I2C, frozenset(), escala=28.0)[3][0]

    def test_toda_marca_alta_e_traco(self) -> None:
        for char in ".,'`-–—_":
            self.assertEqual(self._ler(char, 3, 27), "l", char)

    def test_toda_coluna_no_fim_do_lance(self) -> None:
        for coluna in "abcdefgh":
            chars, caixas = _linha([("R", 14, 27), (coluna, 8, 27), (".", 3, 27)])
            lidos = traco_vertical.corrigir(_lidos(chars), _matriz(chars), caixas, I2C, frozenset(), escala=28.0)
            self.assertEqual(lidos[-1][0], "1", coluna)

    def test_a_altura(self) -> None:
        self.assertEqual(self._ler(".", 3, 21), "l", "1,05: o traço mais baixo medido é 1,03")
        self.assertEqual(self._ler(".", 2, 12), ".", "0,60: entre o ponto e o traço, fica como está")

    def test_a_proporcao(self) -> None:
        self.assertEqual(self._ler("-", 8, 27), "l", "0,30")
        self.assertEqual(self._ler("-", 12, 27), "-", "0,44: acima do traço medido, e não é traço")

    def _ultima(self, char: str, y1: int, y2: int) -> str:
        chars, caixas = _linha(DE_X)
        chars, caixas = [*chars, char], [*caixas, Caixa(caixas[-1].x2 + 2, y1, caixas[-1].x2 + 6, y2)]
        return traco_vertical.corrigir(_lidos(chars), _matriz(chars), caixas, I2C, frozenset(), escala=28.0)[-1][0]

    def test_todo_traco_baixo_que_desce_e_virgula(self) -> None:
        for char in "/l1I|":
            self.assertEqual(self._ultima(char, 94, 106), ",", char)

    def test_a_altura_da_virgula(self) -> None:
        self.assertEqual(self._ultima("/", 89, 107), "/", "0,90 de altura: é barra de verdade, mesmo descendo")

    def test_a_descida_da_virgula(self) -> None:
        self.assertEqual(self._ultima("/", 91, 103), "/", "só 0,25 da caixa abaixo da base")
        self.assertEqual(self._ultima("/", 88, 100), "/", "nada abaixo da base")
        self.assertEqual(self._ultima("/", 95, 105), ",", "0,50")


if __name__ == "__main__":
    unittest.main()
