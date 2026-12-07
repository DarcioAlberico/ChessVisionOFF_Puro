"""A régua impressa nos pixels do diagrama decide o ponto de vista (pendência da S-13).

O classificador de glifos real não vem no repositório, então o leitor destes testes é falso -- mas
não é roteirizado: cada rótulo é desenhado como uma **barra** cuja largura diz qual rótulo é, e o
leitor falso mede a largura do recorte que recebe. Assim o que está desenhado na imagem é o que
decide, e a geometria (achar o tabuleiro, a moldura, as fatias, a polaridade) é exercitada de
verdade. Um leitor que só devolvesse uma lista pronta passaria com a régua do lado errado.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import fitz
import numpy as np

from chess_diagram_ocr import coordenadas_na_imagem as modulo
from chess_diagram_ocr.coordenadas_na_imagem import (
    LIMIAR_DE_DECISAO,
    LeituraDasCoordenadas,
    coordenadas_da_imagem,
    impressao_do_leitor,
    ler_coordenadas,
    quadrado_do_tabuleiro,
)

CASA = 88
MOLDURA = 48
LADO = 8 * CASA + 2 * MOLDURA  # 800 px, o `LADO_ALVO_PX`: a região renderizada sai 1:1
ALTURA_DA_BARRA = 18


def _largura(j: int) -> int:
    return 4 + 4 * j


class LeitorDeBarras:
    """Lê a barra pela largura do recorte: a barra j é o rótulo j do alfabeto do eixo."""

    classes = tuple("12345678abcdefghx")

    def __init__(self) -> None:
        self.recortes: list[np.ndarray] = []

    def probabilidades(self, recortes: list[np.ndarray]) -> np.ndarray:
        probs = np.full((len(recortes), len(self.classes)), 1e-4)
        for linha, recorte in enumerate(recortes):
            self.recortes.append(recorte)
            j = int(np.clip(round((recorte.shape[1] - 2 - 4) / 4), 0, 7))
            # O mesmo j vale para fila e coluna; quem escolhe o alfabeto é quem chama.
            probs[linha, j] = 1.0
            probs[linha, 8 + j] = 1.0
        return probs / probs.sum(axis=1, keepdims=True)


def _diagrama(*, filas: str | None, colunas: str | None, moldura_escura: bool = True) -> np.ndarray:
    """Tabuleiro com moldura e régua de barras. `filas` de cima para baixo, `colunas` da esquerda."""
    fundo = 50 if moldura_escura else 255
    tinta = 230 if moldura_escura else 0
    img = np.full((LADO, LADO), fundo, np.uint8)
    for fila in range(8):
        for coluna in range(8):
            cor = 235 if (fila + coluna) % 2 == 0 else 150
            y, x = MOLDURA + fila * CASA, MOLDURA + coluna * CASA
            img[y : y + CASA, x : x + CASA] = cor
    if filas:
        for i, rotulo in enumerate(filas):
            w = _largura("12345678".index(rotulo))
            cy = MOLDURA + i * CASA + CASA // 2
            cx = MOLDURA // 2
            img[cy - ALTURA_DA_BARRA // 2 : cy + ALTURA_DA_BARRA // 2, cx - w // 2 : cx - w // 2 + w] = tinta
    if colunas:
        for i, rotulo in enumerate(colunas):
            w = _largura("abcdefgh".index(rotulo))
            cx = MOLDURA + i * CASA + CASA // 2
            cy = MOLDURA + 8 * CASA + MOLDURA // 2
            img[cy - ALTURA_DA_BARRA // 2 : cy + ALTURA_DA_BARRA // 2, cx - w // 2 : cx - w // 2 + w] = tinta
    return cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)


def _pagina_com(imagem: np.ndarray) -> tuple[fitz.Page, tuple[float, float, float, float]]:
    """Uma página com a imagem embutida numa caixa de 360 pt -- a renderização sai 1:1."""
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    caixa = (100.0, 150.0, 460.0, 510.0)
    ok, png = cv2.imencode(".png", cv2.cvtColor(imagem, cv2.COLOR_RGB2BGR))
    assert ok
    page.insert_image(fitz.Rect(*caixa), stream=png.tobytes())
    return page, caixa


class PontoDeVistaTests(unittest.TestCase):
    def test_regua_das_brancas_na_moldura_escura(self) -> None:
        page, caixa = _pagina_com(_diagrama(filas="87654321", colunas="abcdefgh"))
        coords = coordenadas_da_imagem(page, caixa, leitor=LeitorDeBarras())
        assert coords is not None
        self.assertTrue(coords.white_point_of_view)
        self.assertEqual(coords.ranks_top_to_bottom, (8, 7, 6, 5, 4, 3, 2, 1))
        self.assertEqual(coords.files_left_to_right, tuple("abcdefgh"))

    def test_regua_das_pretas_na_moldura_escura(self) -> None:
        """O caso do relato: ``1`` no topo e ``h..a`` embaixo, como no `Workbook` do Hansen."""
        page, caixa = _pagina_com(_diagrama(filas="12345678", colunas="hgfedcba"))
        coords = coordenadas_da_imagem(page, caixa, leitor=LeitorDeBarras())
        assert coords is not None
        self.assertFalse(coords.white_point_of_view)
        self.assertEqual(coords.ranks_top_to_bottom, (1, 2, 3, 4, 5, 6, 7, 8))
        self.assertEqual(coords.files_left_to_right, tuple("hgfedcba"))

    def test_regua_preta_sobre_papel_branco(self) -> None:
        """O estilo do `Catastrophes 1`: rótulo escuro fora do tabuleiro, sem moldura."""
        page, caixa = _pagina_com(_diagrama(filas="12345678", colunas=None, moldura_escura=False))
        coords = coordenadas_da_imagem(page, caixa, leitor=LeitorDeBarras())
        assert coords is not None
        self.assertFalse(coords.white_point_of_view)
        self.assertEqual(coords.files_left_to_right, ())

    def test_o_leitor_recebe_tinta_escura_sobre_claro(self) -> None:
        """É a polaridade do treino do classificador: o rótulo claro da moldura é invertido."""
        leitor = LeitorDeBarras()
        page, caixa = _pagina_com(_diagrama(filas="87654321", colunas="abcdefgh"))
        coordenadas_da_imagem(page, caixa, leitor=leitor)
        self.assertEqual(len(leitor.recortes), 16)
        for recorte in leitor.recortes:
            altura, largura = recorte.shape
            self.assertGreaterEqual(int(recorte[0, 0]), 200)  # a folga de 1 px é papel
            self.assertLessEqual(int(recorte[altura // 2, largura // 2]), 60)  # o miolo é tinta


class CalaTests(unittest.TestCase):
    def test_sem_regua_cala_sem_carregar_o_modelo(self) -> None:
        page, caixa = _pagina_com(_diagrama(filas=None, colunas=None))
        with mock.patch.object(modulo, "_leitor_padrao", side_effect=AssertionError("carregou o modelo")):
            self.assertIsNone(coordenadas_da_imagem(page, caixa))

    def test_sem_modelo_de_glifos_cala(self) -> None:
        page, caixa = _pagina_com(_diagrama(filas="12345678", colunas="hgfedcba"))
        with mock.patch.object(modulo, "_leitor_padrao", return_value=None):
            self.assertIsNone(coordenadas_da_imagem(page, caixa))

    def test_faixas_que_discordam_calam(self) -> None:
        """Filas dizem pretas e colunas dizem brancas: leitura errada ou diagrama espelhado."""
        page, caixa = _pagina_com(_diagrama(filas="12345678", colunas="abcdefgh"))
        self.assertIsNone(coordenadas_da_imagem(page, caixa, leitor=LeitorDeBarras()))

    def test_tres_rotulos_nao_sao_regua(self) -> None:
        page, caixa = _pagina_com(_diagrama(filas="123", colunas=None))
        self.assertIsNone(coordenadas_da_imagem(page, caixa, leitor=LeitorDeBarras()))

    def test_soma_abaixo_do_limiar_cala(self) -> None:
        leitura = LeituraDasCoordenadas(por_faixa={"esq": LIMIAR_DE_DECISAO * 0.9}, rotulos=8)
        self.assertIsNone(leitura.ponto_de_vista_das_brancas)
        leitura = LeituraDasCoordenadas(por_faixa={"esq": -LIMIAR_DE_DECISAO * 1.1}, rotulos=8)
        self.assertFalse(leitura.ponto_de_vista_das_brancas)

    def test_caixa_alta_sem_aperto_cala(self) -> None:
        """A caixa do `Schiller` p. 100: título acima do tabuleiro, 109 x 133 pt, e o aperto não vale.

        Um quadrado encostado no topo punha a faixa de baixo sobre a primeira fila, e as peças
        votavam como colunas. Sem saber onde o tabuleiro está, não há faixa a ler.
        """
        papel = np.full((1330, 1090, 3), 255, np.uint8)
        self.assertIsNone(quadrado_do_tabuleiro(papel, (0.0, 0.0, 1090.0, 1330.0)))
        self.assertEqual(ler_coordenadas(papel, (0.0, 0.0, 1090.0, 1330.0), LeitorDeBarras()).rotulos, 0)

    def test_caixa_quase_quadrada_sem_aperto_e_o_tabuleiro(self) -> None:
        papel = np.full((820, 800, 3), 255, np.uint8)
        self.assertEqual(quadrado_do_tabuleiro(papel, (0.0, 0.0, 800.0, 820.0)), (0, 0, 800))

    def test_caixa_vazia_cala(self) -> None:
        doc = fitz.open()
        page = doc.new_page(width=612, height=792)
        self.assertIsNone(coordenadas_da_imagem(page, (10.0, 10.0, 10.0, 10.0), leitor=LeitorDeBarras()))


class LeituraEmPixelsTests(unittest.TestCase):
    def test_a_votacao_e_por_faixa(self) -> None:
        imagem = _diagrama(filas="12345678", colunas="hgfedcba")
        leitura = ler_coordenadas(imagem, (0.0, 0.0, float(LADO), float(LADO)), LeitorDeBarras())
        self.assertEqual(set(leitura.por_faixa), {"esq", "baixo"})
        self.assertEqual(leitura.rotulos, 16)
        self.assertLess(leitura.por_faixa["esq"], -LIMIAR_DE_DECISAO)
        self.assertLess(leitura.por_faixa["baixo"], -LIMIAR_DE_DECISAO)


class ImpressaoDoLeitorTests(unittest.TestCase):
    """O relatório de campo diz se a régua tinha com que ler (S-218): sem os pesos, ela cala."""

    def test_sem_pesos_a_impressao_e_none(self) -> None:
        with mock.patch.object(modulo, "_pesos_configurados", return_value=Path("nao/existe.pt")):
            self.assertIsNone(impressao_do_leitor())

    def test_com_pesos_grava_nome_e_hash(self) -> None:
        with tempfile.TemporaryDirectory() as pasta:
            pesos = Path(pasta) / "glifos.pt"
            pesos.write_bytes(b"pesos")
            with mock.patch.object(modulo, "_pesos_configurados", return_value=pesos):
                impressao = impressao_do_leitor()
        assert impressao is not None
        self.assertEqual(impressao["file"], "glifos.pt")
        self.assertEqual(len(impressao["sha256"]), 16)

    def test_o_relatorio_de_campo_grava_a_impressao(self) -> None:
        from chess_diagram_ocr.field_eval import measurement_fingerprint

        with mock.patch.object(modulo, "impressao_do_leitor", return_value={"file": "x.pt", "sha256": "ab"}):
            self.assertEqual(measurement_fingerprint()["glyph_model"], {"file": "x.pt", "sha256": "ab"})

    def test_o_carregador_de_glifos_esta_no_fecho_medido(self) -> None:
        from chess_diagram_ocr.field_eval import measured_modules

        fecho = measured_modules()
        self.assertIn("chess_diagram_ocr.coordenadas_na_imagem", fecho)
        self.assertIn("chess_diagram_ocr.text.modelo", fecho)


class ContextoDaPaginaTests(unittest.TestCase):
    def test_o_contexto_carrega_a_regua_da_imagem(self) -> None:
        from chess_diagram_ocr.pdf_text import contexts_for_page

        page, caixa = _pagina_com(_diagrama(filas="12345678", colunas="hgfedcba"))
        with mock.patch.object(modulo, "_leitor_padrao", return_value=LeitorDeBarras()):
            contextos = contexts_for_page(page, [caixa])
        assert contextos[0].coordinates is not None
        self.assertFalse(contextos[0].coordinates.white_point_of_view)

    def test_a_camada_de_texto_vence_a_imagem(self) -> None:
        """Quando a camada responde, a imagem nem é lida: texto não é leitura."""
        from chess_diagram_ocr.pdf_text import contexts_for_page

        page, caixa = _pagina_com(_diagrama(filas="12345678", colunas="hgfedcba"))
        x0, y0, x1, y1 = caixa
        casa = (x1 - x0) / 8
        for i, digito in enumerate("87654321"):
            page.insert_text(fitz.Point(x0 - 9, y0 + i * casa + casa * 0.65), digito, fontsize=8)
        with mock.patch.object(modulo, "coordenadas_da_imagem", side_effect=AssertionError("leu a imagem")):
            contextos = contexts_for_page(page, [caixa])
        assert contextos[0].coordinates is not None
        self.assertTrue(contextos[0].coordinates.white_point_of_view)


if __name__ == "__main__":
    unittest.main()
