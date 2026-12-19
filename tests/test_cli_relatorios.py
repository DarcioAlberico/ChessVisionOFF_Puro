"""O que `cvoff-evaluate`, `cvoff-gallery` e `cvoff-games` dizem a quem os roda.

Os três eram os comandos de relato sem teste de saída: a conta de cada número tem dono e teste no
núcleo, mas a linha que a pessoa lê -- e anota -- não tinha. Aqui se afirma a saída, e não quem a escreve.
"""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest import mock

from ambiente_de_teste import pasta_temporaria

from chess_diagram_ocr.cli import evaluate as cli_evaluate
from chess_diagram_ocr.cli import gallery as cli_gallery
from chess_diagram_ocr.cli import games as cli_games
from chess_diagram_ocr.decode import DecodeResult
from chess_diagram_ocr.evaluation import EvaluationReport, _record
from chess_diagram_ocr.fen_utils import labels_from_fen

CERTA = "8/8/8/8/8/8/8/K6k"
ERRADA = "Q7/8/8/8/8/8/8/K6k"
"""Uma dama a mais na casa 0: um erro, e posição ainda legal."""


def _rodar(modulo: ModuleType, argv: list[str]) -> tuple[int, str]:
    with mock.patch.object(modulo, "configure_logging"), redirect_stdout(io.StringIO()) as saida:
        codigo = modulo.main(argv)
    return codigo, saida.getvalue()


def _relatorio(*, restrita: bool = True) -> EvaluationReport:
    """Três tabuleiros: um exato, um que a decodificação consertou e um com uma casa errada e baixa confiança."""
    relatorio = EvaluationReport(split="test", model_path=Path("m.pt"), device="cpu", constrained_decoding=restrita)
    certa, errada = labels_from_fen(CERTA), labels_from_fen(ERRADA)
    _record(relatorio, "a.png", certa, certa, [0.99] * 64, CERTA)
    troca = DecodeResult(certa, CERTA, -0.1, [(0, errada[0], certa[0])], True)
    _record(relatorio, "b.png", certa, certa, [0.95] * 64, CERTA, troca if restrita else None)
    _record(relatorio, "c.png", certa, errada, [0.30] + [0.97] * 63, CERTA)
    return relatorio


class AvaliacaoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = pasta_temporaria(self)
        (self.pasta / "splits.csv").write_text("filename,split\n", encoding="utf-8")

    def _avaliar(self, relatorio: EvaluationReport, *argv: str) -> str:
        with (
            mock.patch.object(cli_evaluate, "load_splits", return_value={"test": []}),
            mock.patch.object(cli_evaluate, "exige_checkpoint"),
            mock.patch.object(cli_evaluate, "evaluate_split", return_value=relatorio),
        ):
            codigo, saida = _rodar(cli_evaluate, ["--splits", str(self.pasta / "splits.csv"), *argv])
        self.assertEqual(0, codigo)
        return saida

    def test_os_numeros_do_split(self) -> None:
        saida = self._avaliar(_relatorio())
        for linha in (
            "Tabuleiros ..................... 3",
            "Exata por tabuleiro .......... 0.6667",
            "Com até 1 casa errada ........ 1.0000",
            "Casas erradas ................ 1 de 192",
            "Tabuleiros com erro .......... 1",
            "Tabuleiros reparados ......... 1",
            "viraram a classe correta ... 1",
            "Tabuleiros que viraram exatos  1",
            "Tabuleiros exatos perdidos ... 0",
            "Veredito ..................... mínimo é melhor (Δ +0.5000)",
        ):
            self.assertIn(linha, saida)
        self.assertNotIn("Ressalva", saida)
        self.assertNotIn("Limiar de aceite", saida)

    def test_o_argmax_puro_nao_relata_reparo(self) -> None:
        saida = self._avaliar(_relatorio(restrita=False))
        self.assertIn("Argmax puro (--no-constrained-decoding)", saida)
        self.assertNotIn("Tabuleiros reparados", saida)

    def test_a_ressalva_vem_antes_dos_numeros(self) -> None:
        relatorio = _relatorio()
        relatorio.split_caveat = "o modelo viu 12 destas amostras"
        saida = self._avaliar(relatorio)
        self.assertLess(saida.index("o modelo viu 12"), saida.index("Acurácia"))

    def test_o_alvo_de_calibracao_vira_limiar_ou_diz_que_nao_ha(self) -> None:
        self.assertIn("aceita 2 de 3 tabuleiros, 1.0000 deles exatos", self._avaliar(_relatorio(), "--calibration-target", "1.0"))
        so_erro = EvaluationReport(split="test", model_path=Path("m.pt"), device="cpu")
        certa, errada = labels_from_fen(CERTA), labels_from_fen(ERRADA)
        _record(so_erro, "c.png", certa, errada, [0.9] * 64, CERTA)
        self.assertIn("Nenhum limiar atinge o alvo", self._avaliar(so_erro, "--calibration-target", "0.95"))

    def test_os_tabuleiros_com_erro_respeitam_o_pedido(self) -> None:
        saida = self._avaliar(_relatorio())
        self.assertIn("c.png  erros=1  conf_min=0.300", saida)
        self.assertIn(f"predito : {ERRADA}", saida)
        self.assertNotIn("a.png", saida)
        self.assertNotIn("c.png", self._avaliar(_relatorio(), "--show-errors", "0"))

    def test_o_json_leva_as_metricas(self) -> None:
        destino = self.pasta / "m.json"
        self._avaliar(_relatorio(), "--json", str(destino))
        self.assertEqual(3, json.loads(destino.read_text(encoding="utf-8"))["board_count"])

    def test_sem_splits_sai_2(self) -> None:
        codigo, saida = _rodar(cli_evaluate, ["--splits", str(self.pasta / "splits.csv")])
        self.assertEqual(2, codigo)
        self.assertIn("vazio ou ausente", saida)


class ExtratoHumanoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = pasta_temporaria(self)
        self.galeria = self.pasta / "galeria"
        self.galeria.mkdir()
        self.extrato = self.pasta / "humano.jsonl"

    def _galeria(self, *argv: str) -> tuple[int, str]:
        return _rodar(cli_gallery, ["--gallery-dir", str(self.galeria), "--extract", str(self.extrato), *argv])

    def _livro(self) -> Path:
        from chess_diagram_ocr.gallery import DiagramAnnotation, GalleryAnnotations, save_annotations

        anotacoes = GalleryAnnotations(entries={(3, 0): DiagramAnnotation(side_to_move="b", move_number=17)})
        return save_annotations(Path("Livro.pdf"), anotacoes, directory=self.galeria)

    def test_o_trabalho_humano_vai_ao_extrato_e_volta_depois_do_desastre(self) -> None:
        anotacoes = self._livro()
        codigo, saida = self._galeria("--export-human")
        self.assertEqual(0, codigo)
        for linha in (
            "Diagramas com algo humano ...... 1 em 1 livro(s)",
            "vez a jogar declarada ........ 1",
            "número do lance .............. 1",
            "partida escolhida a mão ...... 0",
        ):
            self.assertIn(linha, saida)
        anotacoes.unlink()
        codigo, saida = self._galeria("--import-human")
        self.assertEqual(0, codigo)
        self.assertIn("1 diagrama(s) restaurados em 1 livro(s)", saida)
        self.assertIn('"b"', anotacoes.read_text(encoding="utf-8"))

    def test_o_censo_conta_sem_gravar(self) -> None:
        self._livro()
        codigo, saida = self._galeria("--census")
        self.assertEqual(0, codigo)
        self.assertIn("Diagramas com algo humano ...... 1", saida)
        self.assertFalse(self.extrato.exists())

    def test_importar_sem_extrato_sai_2(self) -> None:
        codigo, saida = self._galeria("--import-human")
        self.assertEqual(2, codigo)
        self.assertIn("Extrato vazio ou inexistente", saida)


class CasamentoDePartidasTests(unittest.TestCase):
    """`cvoff-games` de ponta a ponta sobre uma base de uma partida e um livro de dois diagramas."""

    def setUp(self) -> None:
        self.pasta = pasta_temporaria(self)
        self.base = self.pasta / "base.pgn"
        self.base.write_text(
            '[Event "Londres"]\n[White "Anderssen, Adolf"]\n[Black "Kieseritzky, Lionel"]\n[Date "1851.06.21"]\n'
            '[Result "*"]\n\n1. e4 e5 2. f4 exf4 3. Bc4 Qh4+ *\n',
            encoding="utf-8",
        )
        (self.pasta / "Livro.pdf").write_bytes(b"%PDF-1.4")

    def _indice(self, **primeira: object) -> None:
        galeria = self.pasta / "galeria"
        galeria.mkdir(exist_ok=True)
        entradas = [
            {"page_index": 0, "diagram_index": 0, "placement": "rnbqkbnr/pppp1ppp/8/8/4Pp2/8/PPPP2PP/RNBQKBNR", **primeira},
            {"page_index": 1, "diagram_index": 0, "placement": CERTA},
        ]
        dados = {"source_pdf": str(self.pasta / "Livro.pdf"), "entries": entradas, "complete": True}
        (galeria / "Livro.index.json").write_text(json.dumps(dados), encoding="utf-8")

    def _games(self, *argv: str, base: bool = True) -> tuple[int, str]:
        comuns = ["--gallery-dir", str(self.pasta / "galeria"), "--pdf-dir", str(self.pasta), "--workers", "1"]
        comuns += ["--cache", str(self.pasta / "cache.sqlite"), "--arvore", str(self.pasta / "arvore.sqlite")]
        comuns += ["--database", str(self.base if base else self.pasta / "nao_existe.pgn")]
        return _rodar(cli_games, [*comuns, *argv])

    def test_por_posicao_casa_o_diagrama_e_guarda_o_casamento(self) -> None:
        self._indice()
        casamentos = self.pasta / "casamentos.json"
        codigo, saida = self._games("--all", "--positions", "--save-matches", str(casamentos))
        self.assertEqual(0, codigo, saida)
        self.assertIn("posições-alvo distintas: 2", saida)
        self.assertIn("total: 1 casado(s), 1 identificável(is)", saida)
        self.assertIn("Nada foi gravado", saida)
        codigo, saida = self._games("--all", "--from-matches", str(casamentos))
        self.assertEqual(0, codigo)
        self.assertIn("total: 1 casado(s)", saida)

    def test_por_nome_casa_pela_legenda(self) -> None:
        self._indice(caption="Anderssen - Kieseritzky")
        codigo, saida = self._games("--all", "--names")
        self.assertEqual(0, codigo, saida)
        self.assertIn("pares de nomes distintos: 1", saida)
        self.assertIn("pares com partida na base: 1", saida)

    def test_por_nome_sem_legenda_para_antes_da_base(self) -> None:
        self._indice()
        codigo, saida = self._games("--all", "--names")
        self.assertEqual(0, codigo)
        self.assertNotIn("pares com partida", saida)

    def test_a_arvore_nasce_da_base(self) -> None:
        codigo, saida = self._games("--build-tree", "--plies", "4")
        self.assertEqual(0, codigo, saida)
        self.assertIn("de 1 partida(s) até o meio-lance 4", saida)
        self.assertTrue((self.pasta / "arvore.sqlite").exists())

    def test_sem_base_todo_trabalho_que_a_le_sai_2(self) -> None:
        self._indice()
        for pedido in (["--all"], ["--build-tree"], ["--build-index", "--index", str(self.pasta / "i.sqlite")], ["--limpar-cache"]):
            with self.subTest(pedido=pedido[0]):
                self.assertEqual(2, self._games(*pedido, base=False)[0])


if __name__ == "__main__":
    unittest.main()
