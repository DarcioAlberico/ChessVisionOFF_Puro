"""S-773: o recorte da linha não leva a letra da margem nem o pedaço das linhas vizinhas."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np

from chess_diagram_ocr.text import leitor, vizinhas
from chess_diagram_ocr.text.boxes import Caixa


def _linha(y: int, *, n: int = 20, x0: int = 200) -> list[Caixa]:
    return [Caixa(x0 + 22 * k, y, x0 + 22 * k + 16, y + 24) for k in range(n)]


def _deitada(y: int, *, x: int = 60) -> Caixa:
    """A letra do nome impresso de lado: o dobro da altura do texto, longe dele."""
    return Caixa(x, y - 8, x + 40, y + 44)


class LetraDeMargemTests(unittest.TestCase):
    def test_a_letra_que_se_repete_na_margem_sai(self) -> None:
        linhas = [_linha(100 + 60 * k) for k in range(4)]
        com = [[_deitada(100 + 60 * k), *linha] for k, linha in enumerate(linhas)]
        self.assertEqual(vizinhas.sem_letra_de_margem(com), linhas)

    def test_a_da_direita_tambem_sai(self) -> None:
        linhas = [_linha(100 + 60 * k) for k in range(4)]
        com = [[*linha, _deitada(100 + 60 * k, x=800)] for k, linha in enumerate(linhas)]
        self.assertEqual(vizinhas.sem_letra_de_margem(com), linhas)

    def test_o_numero_de_capitulo_aparece_uma_vez_e_fica(self) -> None:
        linhas = [[_deitada(100), *_linha(100)], *(_linha(160 + 60 * k) for k in range(5))]
        self.assertEqual(vizinhas.sem_letra_de_margem(linhas), linhas)

    def test_a_letra_da_altura_do_texto_fica(self) -> None:
        """A letra de uma lista, `a) ... b) ...`, está longe e se repete, e não estica a caixa."""
        linhas = [[Caixa(60, 100 + 60 * k, 76, 124 + 60 * k), *_linha(100 + 60 * k)] for k in range(5)]
        self.assertEqual(vizinhas.sem_letra_de_margem(linhas), linhas)

    def test_a_ordem_de_leitura_nao_muda(self) -> None:
        linhas = [[*_linha(100 + 60 * k)[::-1], _deitada(100 + 60 * k)] for k in range(3)]
        self.assertEqual(vizinhas.sem_letra_de_margem(linhas), [_linha(100 + 60 * k)[::-1] for k in range(3)])

    def test_a_constante_desliga(self) -> None:
        linhas = [[_deitada(100 + 60 * k), *_linha(100 + 60 * k)] for k in range(4)]
        with mock.patch.object(vizinhas, "LIMPAR_VIZINHAS", False):
            self.assertEqual(vizinhas.sem_letra_de_margem(linhas), linhas)


class LimparTests(unittest.TestCase):
    def setUp(self) -> None:
        self.papel = 220
        self.folha = np.full((80, 300), self.papel, dtype=np.uint8)
        self.letras = [Caixa(20 + 30 * k, 30, 38 + 30 * k, 54) for k in range(8)]
        for c in self.letras:
            self.folha[c.y1 : c.y2, c.x1 : c.x2] = 20

    def test_o_pedaco_da_vizinha_vira_papel(self) -> None:
        self.folha[0:6, 40:120] = 20
        self.folha[74:80, 40:120] = 20
        limpo = vizinhas.limpar(self.folha, self.letras, origem=(0, 0))
        self.assertTrue((limpo[:10] == self.papel).all())
        self.assertTrue((limpo[70:] == self.papel).all())
        self.assertTrue((limpo[30:54] == self.folha[30:54]).all())

    def test_a_marca_que_o_glifo_nao_viu_fica(self) -> None:
        self.folha[50:60, 270:276] = 20
        self.assertIs(vizinhas.limpar(self.folha, self.letras, origem=(0, 0)), self.folha)

    def test_a_letra_da_linha_que_toca_a_borda_fica(self) -> None:
        recorte = self.folha[30:54]
        self.assertIs(vizinhas.limpar(recorte, self.letras, origem=(0, 30)), recorte)

    def test_a_letra_que_o_glifo_perdeu_nao_e_vizinha(self) -> None:
        """O `p` sem caixa, com a perna na borda do recorte: `provoking` saía `rovokin`."""
        recorte = self.folha[:62].copy()
        recorte[30:62, 262:276] = 20
        self.assertIs(vizinhas.limpar(recorte, self.letras, origem=(0, 0)), recorte)

    def test_colorido_e_a_origem_do_recorte(self) -> None:
        self.folha[10:16, 40:120] = 20
        cor = np.repeat(self.folha[10:, 10:, None], 3, axis=2)
        limpo = vizinhas.limpar(cor, self.letras, origem=(10, 10))
        self.assertTrue((limpo[:8] == self.papel).all())
        self.assertTrue((limpo[20:44] == cor[20:44]).all())

    def test_sem_as_letras_nada_muda(self) -> None:
        self.assertIs(vizinhas.limpar(self.folha, (), origem=(0, 0)), self.folha)

    def test_o_recorte_do_leitor_passa_pela_limpeza(self) -> None:
        self.folha[20:29, 40:120] = 20
        caixa = Caixa(20, 26, 248, 54)
        sujo = leitor._recorte_de_linha(self.folha, caixa, 1.0)
        limpo = leitor._recorte_de_linha(self.folha, caixa, 1.0, self.letras)
        self.assertEqual(sujo.shape, limpo.shape)
        self.assertTrue((sujo[:4] == 20).any())
        self.assertFalse((limpo[:4] == 20).any())


if __name__ == "__main__":
    unittest.main()
