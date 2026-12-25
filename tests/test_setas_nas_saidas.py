"""As setas e as casas marcadas da sala de estudo no que ela exporta: SVG, PNG, EPUB, DOCX e a folha.

O defeito era o silêncio: o `[%cal]` estava no PGN e na tela, e o livro saía com o tabuleiro limpo.
"""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
import zipfile

import chess
import chess.svg
from ambiente_de_teste import pasta_temporaria
from PIL import ImageColor

from chess_diagram_ocr import diagrama_png, diagrama_svg, docx_saida, epub, estudo_paragrafos
from chess_diagram_ocr.estudo import Estudo, PosicaoDeEstudo
from chess_diagram_ocr.ui.desenho_do_tabuleiro import PONTA_DA_SETA, contorno_da_seta
from chess_diagram_ocr.ui.impressao_do_estudo import blocos_do_estudo

VAZIO = "8/8/8/8/8/8/8/8"
SETAS: tuple[diagrama_svg.Seta, ...] = ((chess.A1, chess.A4, "red"), (chess.D4, chess.D4, "green"))


def _estudo() -> Estudo:
    estudo = Estudo.de_posicao(PosicaoDeEstudo(placement=chess.STARTING_BOARD_FEN, vez="w", lance=1))
    estudo.raiz.set_arrows([chess.svg.Arrow(chess.G1, chess.F3, color="blue")])
    lance = estudo.jogo.add_variation(chess.Move.from_uci("e2e4"))
    lance.comment = "o centro [%D]"
    lance.set_arrows([chess.svg.Arrow(chess.E4, chess.E4, color="yellow")])
    lance.add_variation(chess.Move.from_uci("e7e5")).set_arrows([chess.svg.Arrow(chess.D2, chess.D4)])
    return estudo


class GeometriaTests(unittest.TestCase):
    def test_a_haste_para_antes_da_ponta(self) -> None:
        seta = contorno_da_seta((0.0, 0.0), (100.0, 0.0), 10.0)
        assert seta is not None
        self.assertAlmostEqual(seta.fim[0], 100.0 - 10.0 * PONTA_DA_SETA)
        self.assertEqual(seta.ponta[0], (100.0, 0.0))
        self.assertAlmostEqual(seta.ponta[1][1], -seta.ponta[2][1])

    def test_o_mesmo_ponto_nao_e_seta(self) -> None:
        self.assertIsNone(contorno_da_seta((5.0, 5.0), (5.0, 5.0), 10.0))


class SvgTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ns = {"s": diagrama_svg.SVG_NS}

    def test_a_seta_vai_do_centro_da_origem_e_vira_com_o_tabuleiro(self) -> None:
        for virado, coluna, linha in ((False, 0, 7), (True, 7, 0)):
            raiz = ET.fromstring(diagrama_svg.svg_da_posicao(VAZIO, setas=SETAS, virado=virado))
            haste = raiz.find("s:g[@class='seta']/s:line", self.ns)
            assert haste is not None
            esperado = [diagrama_svg.MARGEM + (n + 0.5) * diagrama_svg.CASA for n in (coluna, linha)]
            self.assertEqual([float(haste.get("x1", "")), float(haste.get("y1", ""))], esperado)
            self.assertEqual(haste.get("stroke"), diagrama_svg.cor_da_seta("red"))
            self.assertEqual(len(raiz.findall("s:circle[@class='casa-marcada']", self.ns)), 1)

    def test_sem_setas_o_desenho_nao_muda(self) -> None:
        texto = diagrama_svg.svg_da_posicao(chess.STARTING_FEN)
        self.assertNotIn("seta", texto)
        self.assertNotIn("casa-marcada", texto)

    def test_a_descricao_diz_o_que_foi_apontado(self) -> None:
        frase = diagrama_svg.descricao_da_posicao(VAZIO, setas=SETAS)
        self.assertIn("Setas: a1-a4", frase)
        self.assertIn("Casas marcadas: d4", frase)
        self.assertNotIn("Setas", diagrama_svg.descricao_da_posicao(VAZIO))


class PngTests(unittest.TestCase):
    def test_a_seta_pinta_o_caminho_e_o_anel_deixa_o_meio_livre(self) -> None:
        casa, margem = diagrama_png.CASA_PX, diagrama_png.MARGEM_PX

        def centro(coluna: int, linha: int) -> tuple[int, int]:
            return margem + coluna * casa + casa // 2, margem + linha * casa + casa // 2

        for virado in (False, True):
            limpo = diagrama_png.imagem_da_posicao(VAZIO + " w - - 0 1", virado=virado)
            com = diagrama_png.imagem_da_posicao(VAZIO + " w - - 0 1", virado=virado, setas=SETAS)
            a2 = centro(7, 1) if virado else centro(0, 6)
            d4 = centro(4, 3) if virado else centro(3, 4)
            self.assertEqual(com.getpixel(a2), ImageColor.getrgb(diagrama_svg.cor_da_seta("red")))
            self.assertEqual(com.getpixel(d4), limpo.getpixel(d4))
            borda = (d4[0], d4[1] - casa // 2 + 2)
            self.assertNotEqual(com.getpixel(borda), limpo.getpixel(borda))


class EstudoTests(unittest.TestCase):
    def test_cada_diagrama_leva_as_setas_do_seu_lance(self) -> None:
        diagramas = [p for p in estudo_paragrafos.paragrafos(_estudo()) if p.tipo == estudo_paragrafos.DIAGRAMA]
        self.assertEqual(
            [d.setas for d in diagramas], [((chess.G1, chess.F3, "blue"),), ((chess.E4, chess.E4, "yellow"),)]
        )

    def test_a_folha_impressa_recebe_as_mesmas(self) -> None:
        self.assertEqual([len(b.setas) for b in blocos_do_estudo(_estudo()) if b.fen], [1, 1])

    def test_o_epub_e_o_docx_as_desenham(self) -> None:
        pasta = pasta_temporaria(self)
        for nome, exportar in (("e.epub", epub.exportar_estudo_epub), ("e.docx", docx_saida.exportar_estudo_docx)):
            with self.subTest(nome):
                exportar(_estudo(), pasta / nome)
                with zipfile.ZipFile(pasta / nome) as pacote:
                    svgs = [pacote.read(n).decode("utf-8") for n in sorted(pacote.namelist()) if n.endswith(".svg")]
                self.assertEqual(len(svgs), 2)
                self.assertIn('data-de="g1" data-para="f3"', svgs[0])
                self.assertIn('class="casa-marcada"', svgs[1])


if __name__ == "__main__":
    unittest.main()
