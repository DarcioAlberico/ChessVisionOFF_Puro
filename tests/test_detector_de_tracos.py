"""O detector de setas, retas e molduras (`detector_de_tracos.py`), sobre tabuleiros desenhados aqui.

Os recortes reais não entram no repositório, pelo direito autoral. Os desenhos guardam o que a medição de
2026-12-25 neles ensinou: a ponta encostada na peça, a dama de onde saem duas setas, o peão que imita uma
ponta, e a hachura que imita uma diagonal.
"""

from __future__ import annotations

import math
import unittest

import cv2
import numpy as np
from test_detector_de_marcas import CASA, PRETO, bolinha, estrela, peca_branca, peca_preta, tabuleiro

from chess_diagram_ocr import detector_de_tracos as dt
from chess_diagram_ocr import marcas_de_casa as mc


def px(ponto: tuple[float, float]) -> tuple[int, int]:
    return round(ponto[0] * CASA), round(ponto[1] * CASA)


def linha(imagem: np.ndarray, de: tuple[float, float], para: tuple[float, float]) -> None:
    cv2.line(imagem, px(de), px(para), PRETO, 8, cv2.LINE_AA)


def seta(imagem: np.ndarray, de: tuple[float, float], para: tuple[float, float]) -> None:
    n = math.hypot(para[0] - de[0], para[1] - de[1])
    ux, uy = (para[0] - de[0]) / n, (para[1] - de[1]) / n
    base = (para[0] - 0.45 * ux, para[1] - 0.45 * uy)
    linha(imagem, de, base)
    pontos = [px(para), px((base[0] - 0.24 * uy, base[1] + 0.24 * ux)), px((base[0] + 0.24 * uy, base[1] - 0.24 * ux))]
    cv2.fillPoly(imagem, [np.array(pontos, np.int32)], PRETO, cv2.LINE_AA)


def liso() -> np.ndarray:
    imagem = np.full((8 * CASA, 8 * CASA, 3), 235, np.uint8)
    for fila in range(8):
        for coluna in range(8):
            if (fila + coluna) % 2:
                imagem[fila * CASA : (fila + 1) * CASA, coluna * CASA : (coluna + 1) * CASA] = 150
    return imagem


class TracosTests(unittest.TestCase):
    def confere(self, imagem: np.ndarray, *esperados: mc.Traco) -> None:
        achados = list(dt.sugerir_tracos(imagem))
        self.assertEqual(len(achados), len(esperados), achados)
        for esperado in esperados:
            self.assertTrue(any(a.quase_igual(esperado) for a in achados), f"faltou {esperado} em {achados}")

    def test_a_seta_sai_com_o_sentido(self) -> None:
        for nome, fundo in (("liso", liso), ("hachurado", tabuleiro)):
            for de, para in (((4.5, 6.0), (4.5, 2.0)), ((1.0, 3.5), (6.0, 3.5)), ((6.0, 1.0), (2.0, 5.0)), ((2.0, 2.0), (6.0, 6.0))):
                with self.subTest(fundo=nome, de=de, para=para):
                    imagem = fundo()
                    seta(imagem, de, para)
                    self.confere(imagem, mc.Traco(mc.SETA, de, para))

    def test_da_peca_saem_duas_setas_e_nao_uma(self) -> None:
        imagem = liso()
        peca_preta(imagem, "e4")
        seta(imagem, (4.0, 4.5), (1.5, 4.5))
        seta(imagem, (5.0, 4.5), (7.5, 4.5))
        self.confere(imagem, mc.Traco(mc.SETA, (4.0, 4.5), (1.5, 4.5)), mc.Traco(mc.SETA, (5.0, 4.5), (7.5, 4.5)))

    def test_a_reta_cheia_e_a_tracejada(self) -> None:
        cheia = tabuleiro()
        linha(cheia, (2.5, 0.5), (2.5, 7.5))
        self.confere(cheia, mc.Traco(mc.RETA, (2.5, 0.5), (2.5, 7.5)))
        tracejada = tabuleiro()
        for passo in range(28):
            linha(tracejada, (2.5, 0.5 + passo / 4), (2.5, 0.6 + passo / 4))
        self.confere(tracejada, mc.Traco(mc.RETA, (2.5, 0.5), (2.5, 7.5)))

    def test_a_reta_na_divisa_das_casas(self) -> None:
        imagem = tabuleiro()
        linha(imagem, (0.0, 4.0), (8.0, 4.0))
        self.confere(imagem, mc.Traco(mc.RETA, (0.0, 4.0), (8.0, 4.0)))

    def test_a_moldura_e_uma_so_e_nao_quatro_retas(self) -> None:
        for de, para in (((2.0, 1.0), (5.0, 6.0)), ((3.0, 0.0), (8.0, 5.0))):
            with self.subTest(de=de):
                imagem = tabuleiro()
                cv2.rectangle(imagem, px(de), px(para), PRETO, 6)
                self.confere(imagem, mc.Traco(mc.MOLDURA, de, para))

    def test_diagrama_sem_traco_nao_sugere_nada(self) -> None:
        for nome, fundo in (("liso", liso), ("hachurado", tabuleiro)):
            with self.subTest(nome):
                imagem = fundo()
                self.assertEqual(dt.sugerir_tracos(imagem), ())
                for casa in ("e8", "d7", "e7", "f7", "e6", "b2"):
                    peca_preta(imagem, casa)
                for casa in ("e1", "d2", "e2", "g3"):
                    peca_branca(imagem, casa)
                estrela(imagem, "c5")
                bolinha(imagem, "c4", cheia=False)
                self.assertEqual(dt.sugerir_tracos(imagem), ())


class QuaseIgualTests(unittest.TestCase):
    def test_a_reta_nao_tem_sentido_e_a_seta_tem(self) -> None:
        for tipo, esperado in ((mc.RETA, True), (mc.SETA, False)):
            ida, volta = mc.Traco(tipo, (0.5, 0.5), (4.5, 0.5)), mc.Traco(tipo, (4.0, 0.5), (0.5, 0.5))
            self.assertEqual(ida.quase_igual(volta), esperado)

    def test_outro_tipo_ou_longe_nao_e_o_mesmo(self) -> None:
        reta = mc.Traco(mc.RETA, (0.5, 0.5), (4.5, 0.5))
        self.assertFalse(reta.quase_igual(mc.Traco(mc.SETA, (0.5, 0.5), (4.5, 0.5))))
        self.assertFalse(reta.quase_igual(mc.Traco(mc.RETA, (0.5, 0.5), (6.5, 0.5))))


if __name__ == "__main__":
    unittest.main()
