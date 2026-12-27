"""As posições salvas sem a suíte ao alcance: guardadas, entregues uma vez, e as antigas achadas pelo recorte."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import cv2
import numpy as np
from ambiente_de_teste import pasta_temporaria

from chess_diagram_ocr import posicoes_do_livro as pl
from chess_diagram_ocr import service
from chess_diagram_ocr.arquivo_do_dono import GravacaoRecusada
from chess_diagram_ocr.atomic_io import write_image
from chess_diagram_ocr.detection.embedded import DiagramCandidate
from chess_diagram_ocr.labels import DatasetEntry
from chess_diagram_ocr.qt import decisoes_de_diagrama as gancho

CAIXA, PERTO, LONGE = [10.0, 10.0, 110.0, 110.0], [12.0, 11.0, 111.0, 112.0], [200.0, 10.0, 300.0, 110.0]


def _posicao(fen: str, rect: list[float], quando: str = "2026-12-26T10:00:00+00:00", livro: str = "Livro.pdf", pagina: int = 3) -> dict[str, Any]:
    return {"livro": livro, "page_index": pagina, "rect": rect, "fen": fen, "side": "w", "decided_at": quando, "reviewer": "", "source": "janela"}


def _imagem(semente: int) -> np.ndarray:
    """Um tabuleiro de mentira, em casas grandes: o ruído fino some quando o recorte é reduzido."""
    casas = np.random.default_rng(semente).integers(0, 255, (8, 8, 3), dtype=np.uint8)
    return np.kron(casas, np.ones((20, 20, 1), dtype=np.uint8))


class GuardarEEntregarTests(unittest.TestCase):
    def setUp(self) -> None:
        self.caminho = pasta_temporaria(self) / "posicoes.json"

    def _fens(self) -> list[str]:
        return [d["fen"] for d in pl.guardadas(caminho=self.caminho)]

    def test_a_segunda_posicao_do_mesmo_diagrama_vence_e_a_mais_velha_nao(self) -> None:
        pl.guardar([_posicao("a", CAIXA), _posicao("b", LONGE)], caminho=self.caminho)
        pl.guardar([_posicao("c", PERTO, "2026-12-26T11:00:00+00:00")], caminho=self.caminho)
        self.assertCountEqual(self._fens(), ["b", "c"])
        pl.guardar([_posicao("velha", CAIXA, "2026-11-15T08:00:00Z")], caminho=self.caminho)
        self.assertCountEqual(self._fens(), ["b", "c"], "a recuperada do labels.csv desfez a da janela")

    def test_entrega_so_as_do_livro_e_so_uma_vez(self) -> None:
        pl.guardar([_posicao("a", CAIXA), _posicao("b", CAIXA, livro="Outro.pdf")], caminho=self.caminho)
        recebidas: list[Any] = []
        quantas = pl.entregar("C:/livros/Livro.pdf", lambda pdf, itens: recebidas.append((pdf, itens)), caminho=self.caminho)
        self.assertEqual(quantas, 1)
        ((pdf, (item,)),) = recebidas
        self.assertEqual((pdf, item["fen"]), (Path("C:/livros/Livro.pdf"), "a"))
        self.assertNotIn("livro", item, "o contrato da suíte não tem este campo")
        self.assertEqual(self._fens(), ["b"])
        self.assertEqual(pl.entregar("Livro.pdf", mock.Mock(side_effect=AssertionError), caminho=self.caminho), 0)

    def test_a_entrega_que_falha_nao_perde_nada(self) -> None:
        pl.guardar([_posicao("a", CAIXA)], caminho=self.caminho)
        with self.assertRaises(OSError):
            pl.entregar("Livro.pdf", mock.Mock(side_effect=OSError("disco cheio")), caminho=self.caminho)
        self.assertEqual(self._fens(), ["a"])

    def test_arquivo_ilegivel_nao_e_coberto(self) -> None:
        self.caminho.write_text("{quebrado", encoding="utf-8")
        with self.assertRaises(GravacaoRecusada):
            pl.guardar([_posicao("a", CAIXA)], caminho=self.caminho)
        self.assertEqual(self.caminho.read_text(encoding="utf-8"), "{quebrado")


class GanchoTests(unittest.TestCase):
    """A janela sem a suíte guarda; a que a tem entrega."""

    def setUp(self) -> None:
        self.caminho = pasta_temporaria(self) / "posicoes.json"
        desvio = mock.patch.object(pl, "caminho_padrao", return_value=self.caminho)
        desvio.start()
        self.addCleanup(desvio.stop)

    def _salvar(self) -> Path | None:
        with mock.patch.object(gancho, "_contrato", return_value=None):
            return gancho.gravar_decisao(
                "C:/livros/Livro.pdf", page_index=3, item=mock.Mock(bbox_pdf=CAIXA), placement="8/8/8/8/8/8/8/8", side="b", dpi=220
            )

    def test_sem_a_suite_a_posicao_fica_guardada(self) -> None:
        self.assertEqual(self._salvar(), self.caminho)
        (posicao,) = pl.guardadas("Livro.pdf")
        self.assertEqual((posicao["page_index"], posicao["rect"], posicao["side"]), (3, CAIXA, "b"))
        self.assertIn(" b ", posicao["fen"])

    def test_com_a_suite_elas_vao_e_sem_ela_esperam(self) -> None:
        self._salvar()
        with mock.patch.object(gancho, "_gravar_varias", return_value=None):
            self.assertEqual(gancho.entregar_guardadas("Livro.pdf"), 0)
        self.assertEqual(len(pl.guardadas()), 1)
        gravar = mock.Mock()
        with mock.patch.object(gancho, "_gravar_varias", return_value=gravar):
            self.assertEqual(gancho.entregar_guardadas("Livro.pdf"), 1)
        gravar.assert_called_once()
        self.assertEqual(pl.guardadas(), [])

    def test_a_falha_da_suite_nao_impede_a_exportacao(self) -> None:
        self._salvar()
        with (
            mock.patch.object(gancho, "_gravar_varias", return_value=mock.Mock(side_effect=OSError("preso"))),
            self.assertLogs(gancho.logger, level="ERROR"),
        ):
            self.assertEqual(gancho.entregar_guardadas("Livro.pdf"), 0)
        self.assertEqual(len(pl.guardadas()), 1)


class RecuperarTests(unittest.TestCase):
    """O diagrama salvo é achado pela imagem, e não pelo número, que muda com o detector."""

    def setUp(self) -> None:
        self.pasta = pasta_temporaria(self)
        (self.pasta / "Livro.pdf").write_bytes(b"%PDF")
        candidatos = [
            DiagramCandidate(board_rgb=_imagem(s), bbox_pdf=tuple(c), source="contour", detector_score=1.0, native_size=(160, 160))  # type: ignore[arg-type]
            for s, c in ((1, CAIXA), (2, LONGE))
        ]
        for nome, valor in (("detect_diagrams_in_pdf_page", candidatos), ("render_pdf_page", _imagem(0))):
            troca = mock.patch.object(service, nome, return_value=valor)
            troca.start()
            self.addCleanup(troca.stop)

    def _salva(self, semente: int, numero: str, **campos: str) -> DatasetEntry:
        nome = f"s{semente}.png"
        write_image(self.pasta / nome, _imagem(semente)[:, :, ::-1])
        base = {"source_pdf": "Livro.pdf", "source_page": "4", "created_at": "2026-11-15T08:00:00Z"}
        return DatasetEntry(filename=nome, fen=f"fen{semente} b - - 0 1", source_diagram=numero, **{**base, **campos})

    def _recuperar(self, *entradas: DatasetEntry) -> pl.Recuperadas:
        return pl.recuperar(entradas, amostras=self.pasta, livros=self.pasta)

    def test_vale_o_diagrama_igual_e_nao_o_numero(self) -> None:
        achadas = self._recuperar(self._salva(2, "1"))
        (posicao,) = achadas.decisoes
        self.assertEqual((posicao["rect"], posicao["page_index"], posicao["side"]), (LONGE, 3, "b"))

    def test_o_que_nao_e_igual_a_nenhum_fica_de_fora_e_e_contado(self) -> None:
        achadas = self._recuperar(
            self._salva(9, "1"),
            self._salva(1, "1", source_pdf="Sumiu.pdf"),
            DatasetEntry(filename="nao-ha.png", fen="x", source_pdf="Livro.pdf", source_page="4", source_diagram="1"),
        )
        self.assertEqual((achadas.decisoes, achadas.sem_par, achadas.sem_livro, achadas.sem_imagem), ([], 1, 1, 1))

    def test_salvo_duas_vezes_vale_o_ultimo(self) -> None:
        nova = self._salva(1, "1", created_at="2026-11-22T08:00:00Z")
        velha = DatasetEntry(**{**nova.to_row(), "fen": "velha w - - 0 1", "created_at": "2026-11-15T08:00:00Z"})
        (posicao,) = self._recuperar(nova, velha).decisoes
        self.assertEqual(posicao["fen"], nova.fen)

    def test_diagramas_identicos_na_folha_desempatam_pelo_numero_ou_nao_se_adivinha(self) -> None:
        a, b = _imagem(1), _imagem(2)
        self.assertEqual(pl.igual_a(a, [a, b, a], 2), 2)
        self.assertIsNone(pl.igual_a(a, [a, b, a], 1))


def _tabuleiro(*pecas: tuple[int, int]) -> np.ndarray:
    """Casas claras e escuras, com um disco preto em cada casa pedida."""
    y, x = np.mgrid[0:400, 0:400]
    cinza = np.where((y // 50 + x // 50) % 2, 150, 255).astype(np.uint8)
    for linha, coluna in pecas:
        cinza[(y - linha * 50 - 25) ** 2 + (x - coluna * 50 - 25) ** 2 < 300] = 0
    return np.dstack([cinza] * 3)


class RecorteDeOutraEpocaTests(unittest.TestCase):
    """O detector passou a cortar a moldura noutro lugar: o diagrama é o mesmo, a imagem não."""

    PECAS = ((0, 1), (2, 5), (3, 3), (6, 2), (7, 6))

    def setUp(self) -> None:
        self.hoje = _tabuleiro(*self.PECAS)
        self.salvo = np.asarray(cv2.resize(self.hoje[9:397, 9:397], (400, 400)))
        self.outro = _tabuleiro((1, 6), (4, 0), (5, 5), (7, 1))

    def test_o_corte_deslocado_ainda_e_o_mesmo_diagrama(self) -> None:
        self.assertEqual(pl.igual_a(self.salvo, [self.outro, self.hoje], 1), 1)

    def test_com_outro_numero_nao_se_aceita(self) -> None:
        self.assertIsNone(pl.igual_a(self.salvo, [self.outro, self.hoje], 0))
        self.assertIsNone(pl.igual_a(self.salvo, [self.hoje], 3))

    def test_a_posicao_de_um_lance_depois_ao_lado_impede(self) -> None:
        um_lance_depois = _tabuleiro(*self.PECAS[:-1], (5, 6))
        self.assertIsNone(pl.igual_a(self.salvo, [um_lance_depois, self.hoje], 1))

    def test_tabuleiros_quase_vazios_nao_se_parecem_pelo_quadriculado(self) -> None:
        self.assertIsNone(pl.igual_a(_tabuleiro((2, 2)), [_tabuleiro((6, 5))], 0))


if __name__ == "__main__":
    unittest.main()
