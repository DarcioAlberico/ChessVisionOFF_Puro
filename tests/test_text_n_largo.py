"""O `n` largo demais: `Schwan` por `Schwarz`, `un` por `um` (`text/n_largo.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np

from chess_diagram_ocr.text import n_largo
from chess_diagram_ocr.text.boxes import Caixa

LEXICO = frozenset({"schwan", "schwarz", "immer", "inner", "joueurs", "daraus", "damus", "komma", "kinn"})
BASE, XH = 60, 20
LEITURAS = "chess_diagram_ocr.text.figurina_em_palavra.leituras_da_caixa"


def _ler(
    texto: str, *, largo: int, leituras: tuple[tuple[float, str], ...] = (), largura: int = 34, hastes: int = 2, altura: int = 20, comum: int = 20
) -> str:
    """A letra `largo` de `texto` tem `largura` e `hastes` traços em pé (`-3` são três deitados); as outras, `comum`."""
    binaria = np.zeros((90, 600), dtype=np.uint8)
    caixas, x = [], 10
    for k, _ in enumerate(texto):
        w = largura if k == largo else comum
        for h in range(abs(hastes) if k == largo else 2):
            ini = x + h * (w - 10) // max(1, (abs(hastes) if k == largo else 2) - 1)
            for y in range(BASE - altura, BASE):
                desvio = min(6, max(0, BASE - y - 6)) if k == largo and hastes < 0 else 0
                binaria[y, ini + desvio : ini + desvio + 4] = 255
        caixas.append(Caixa(x, BASE - (altura if k == largo else 20), x + w, BASE))
        x += w + 3
    with mock.patch(LEITURAS, return_value=list(leituras)):
        lidos = n_largo.corrigir([(c, 0.7) for c in texto], caixas, binaria, LEXICO, lambda _c: [], xh=float(XH))
    return "".join(c for c, _ in lidos)


class NLargoTests(unittest.TestCase):
    def test_os_pedacos_e_o_dicionario(self) -> None:
        self.assertEqual(_ler("Schwan", largo=5, leituras=((0.31, "rz"),)), "Schwarz")

    def test_sem_corte_o_dicionario_escolhe(self) -> None:
        self.assertEqual(_ler("Schwan", largo=5), "Schwarz")
        self.assertEqual(_ler("Tuniba", largo=2), "Tuniba")

    def test_os_pedacos_certos_dispensam_o_dicionario(self) -> None:
        self.assertEqual(_ler("Tunierx", largo=2, leituras=((0.93, "rn"),)), "Turnierx")
        self.assertEqual(_ler("Tunierx", largo=2, leituras=((0.8, "rn"),)), "Tunierx")
        self.assertEqual(_ler("wutbnnt", largo=4, leituras=((0.5, "ra"),)), "wutbnnt")

    def test_as_tres_hastes_do_m(self) -> None:
        self.assertEqual(_ler("un", largo=1, hastes=3), "um")
        self.assertEqual(_ler("inner", largo=1, hastes=3), "imner")
        self.assertEqual(_ler("imner", largo=2, hastes=3, leituras=((0.22, "rn"),)), "immer")

    def test_o_m_deitado_so_com_o_dicionario(self) -> None:
        self.assertEqual(_ler("imner", largo=2, hastes=-3), "immer")
        self.assertEqual(_ler("ixner", largo=2, hastes=-3), "ixner")

    def test_o_par_provado_vem_antes_do_m(self) -> None:
        self.assertEqual(_ler("danus", largo=2, hastes=3, leituras=((0.4, "ra"),)), "daraus")

    def test_o_n_de_largura_comum_nem_se_corta(self) -> None:
        with mock.patch(LEITURAS) as leituras:
            binaria = np.zeros((90, 90), dtype=np.uint8)
            n_largo.corrigir([("n", 0.9)], [Caixa(10, 40, 34, 60)], binaria, LEXICO, lambda _c: [], xh=20.0)
        leituras.assert_not_called()

    def test_na_largura_duvidosa_so_a_palavra_que_nao_existe(self) -> None:
        self.assertEqual(_ler("joueun", largo=5, largura=28, leituras=((0.62, "rs"),)), "joueurs")
        self.assertEqual(_ler("Schwan", largo=5, largura=28, leituras=((0.62, "rz"),)), "Schwan")

    def test_a_letra_larga_do_livro_fica(self) -> None:
        self.assertEqual(_ler("nnnnSchwan", largo=9, comum=27, leituras=((0.9, "rz"),)), "nnnnSchwan")

    def test_a_linha_de_maiusculas_fica(self) -> None:
        self.assertEqual(_ler("LOn", largo=2, leituras=((0.94, "rr"),)), "LOn")

    def test_na_caixa_alta_nao_se_contam_hastes(self) -> None:
        self.assertEqual(_ler("un", largo=1, hastes=3, altura=30), "un")
        self.assertEqual(_ler("un", largo=1, hastes=3, altura=30, leituras=((0.95, "m"),)), "um")

    def test_a_reversao_desliga(self) -> None:
        with mock.patch.object(n_largo, "LIGADO", False):
            self.assertEqual(_ler("Schwan", largo=5, leituras=((0.9, "rz"),)), "Schwan")
