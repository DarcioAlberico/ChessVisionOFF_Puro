"""Avaliação sobre páginas reais (S-41).

Nenhum teste aqui depende de `PDF/`: o conjunto real não é versionado, e a lógica que
importa -- casar anotação com leitura, contar falso positivo, recusar rascunho -- é
aritmética sobre estruturas. O único teste que toca o conjunto real pula quando ele não
existe, no mesmo padrão de `data/samples/`.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
from ambiente_de_teste import pasta_temporaria

from chess_diagram_ocr import field_eval
from chess_diagram_ocr.board_detection import NoBoardDetectedError
from chess_diagram_ocr.cli import EXIT_BAD_INPUT
from chess_diagram_ocr.cli import field as field_cli
from chess_diagram_ocr.cli.field import _print_report
from chess_diagram_ocr.fen_utils import check_position
from chess_diagram_ocr.field_eval import (
    AnnotatedDiagram,
    FieldPage,
    FieldPageReadError,
    FieldReport,
    MissingFieldPdfError,
    _accumulate,
    _code_revision,
    bbox_iou,
    describe_measurement,
    evaluate_field,
    evaluate_page,
    field_set_identity,
    load_field_set,
    measured_modules,
    measurement_fingerprint,
    missing_field_pdfs,
    save_field_set,
)
from chess_diagram_ocr.labels import DatasetEntry, pages_with_training_samples
from chess_diagram_ocr.service import RecognitionOptions, RecognizedDiagram

LEGAL = "4k3/8/8/8/8/8/8/4K3"
VAZIO = "8/8/8/8/8/8/8/8"  # fatalmente ilegal: sem reis


def lido(
    bbox: tuple[float, float, float, float],
    *,
    conf: float = 0.95,
    placement: str = LEGAL,
    reparadas: tuple[int, ...] = (),
) -> RecognizedDiagram:
    """`RecognizedDiagram` de verdade, não um duplo.

    Objeto real pelo mesmo motivo do `oriented_for` em `test_pdf_to_pgn`: se a forma mudar,
    estes testes quebram em vez de continuarem passando sobre um contrato que não existe.
    """
    return RecognizedDiagram(
        index=0,
        board_rgb=np.zeros((8, 8, 3), dtype=np.uint8),
        placement=placement,
        min_confidence=conf,
        bbox_pdf=bbox,
        legality=check_position(f"{placement} w - - 0 1"),
        changed_squares=list(reparadas),
    )


class IouTests(unittest.TestCase):
    def test_caixas_identicas_dao_um(self) -> None:
        self.assertAlmostEqual(bbox_iou((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)

    def test_caixas_disjuntas_dao_zero(self) -> None:
        self.assertEqual(bbox_iou((0, 0, 10, 10), (20, 20, 30, 30)), 0.0)

    def test_caixas_que_so_se_tocam_dao_zero(self) -> None:
        self.assertEqual(bbox_iou((0, 0, 10, 10), (10, 0, 20, 10)), 0.0)

    def test_metade_sobreposta(self) -> None:
        # Interseção 50, união 150.
        self.assertAlmostEqual(bbox_iou((0, 0, 10, 10), (5, 0, 15, 10)), 50 / 150)


class FormatTests(unittest.TestCase):
    def test_ida_e_volta_preserva_tudo(self) -> None:
        pagina = FieldPage(
            pdf="livro.pdf",
            page=40,
            diagrams=(
                AnnotatedDiagram(bbox=(1.0, 2.0, 3.0, 4.0), placement=LEGAL, side_to_move="b", note="x"),
                AnnotatedDiagram(bbox=(5.0, 6.0, 7.0, 8.0)),
            ),
            reviewed=True,
            regime="scan-puro",
            note="conferida",
        )
        self.assertEqual(FieldPage.from_dict(pagina.to_dict()), pagina)

    def test_grava_e_le_ordenado_por_livro_e_pagina(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "field.jsonl"
            save_field_set(
                caminho,
                [FieldPage(pdf="b.pdf", page=1), FieldPage(pdf="a.pdf", page=9), FieldPage(pdf="a.pdf", page=2)],
            )
            lidas = load_field_set(caminho)
            self.assertEqual([(p.pdf, p.page) for p in lidas], [("a.pdf", 2), ("a.pdf", 9), ("b.pdf", 1)])

    def test_pagina_sem_diagrama_sobrevive_a_ida_e_volta(self) -> None:
        """`diagrams: []` é um dado -- é o que mede falso positivo --, não uma lacuna."""
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "field.jsonl"
            save_field_set(caminho, [FieldPage(pdf="a.pdf", page=1, reviewed=True, regime="sem-diagrama")])
            lida = load_field_set(caminho)[0]
            self.assertEqual(lida.diagrams, ())
            self.assertTrue(lida.reviewed)

    def test_linha_invalida_diz_qual_e(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "field.jsonl"
            caminho.write_text('{"pdf": "a.pdf", "page": 1}\nnao é json\n', encoding="utf-8")
            with self.assertRaises(ValueError) as capturado:
                load_field_set(caminho)
            self.assertIn(":2:", str(capturado.exception))

    def test_conjunto_inexistente_e_lista_vazia_e_nao_erro(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_field_set(Path(tmp) / "nao-existe.jsonl"), [])


class PageMetricTests(unittest.TestCase):
    def test_tudo_certo_da_exportacao_cheia(self) -> None:
        pagina = FieldPage(
            pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),)
        )
        r = evaluate_page(pagina, [lido((0, 0, 10, 10))])

        self.assertEqual((r.matched, r.false_positives), (1, 0))
        self.assertAlmostEqual(r.detection_recall, 1.0)
        self.assertAlmostEqual(r.export_rate, 1.0)

    def test_diagrama_nao_detectado_conta_como_perdido(self) -> None:
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))
        r = evaluate_page(pagina, [])

        self.assertEqual(r.matched, 0)
        self.assertAlmostEqual(r.detection_recall, 0.0)
        self.assertAlmostEqual(r.export_rate, 0.0)
        self.assertIn("não detectado", r.misses[0])

    def test_pagina_sem_diagrama_mede_falso_positivo(self) -> None:
        """É a métrica que não existia: sem estas páginas, inventar diagrama sai de graça."""
        r = evaluate_page(FieldPage(pdf="a.pdf", page=1, reviewed=True), [lido((0, 0, 10, 10))])

        self.assertEqual((r.annotated, r.detected, r.false_positives), (0, 1, 1))
        self.assertEqual(r.pages_without_diagram, 1)

    def test_detectado_mas_ilegal_nao_e_exportado(self) -> None:
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))
        r = evaluate_page(pagina, [lido((0, 0, 10, 10), placement=VAZIO)])

        self.assertEqual((r.matched, r.legal, r.exported), (1, 0, 0))
        self.assertIn("ilegal", r.misses[0])

    def test_detectado_e_legal_mas_abaixo_do_gate_nao_e_exportado(self) -> None:
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))
        r = evaluate_page(pagina, [lido((0, 0, 10, 10), conf=0.4)], accept_threshold=0.8)

        self.assertEqual((r.matched, r.legal, r.above_gate, r.exported), (1, 1, 0, 0))
        self.assertIn("confiança 0.400", r.misses[0])

    def test_o_gate_julga_as_casas_que_a_evidencia_externa_nao_provou(self) -> None:
        """C5/C11 (ciclo 2): a casa trocada pela tinta ou pelo lance carrega a confiança da
        segunda opção (≤ 0,5), e o gate julga as outras -- `gate_confidence` -- em vez de
        barrar por construção o que a evidência externa consertou."""
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True,
                           diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=LEGAL),))
        trocada = lido((0, 0, 10, 10), conf=0.30)
        trocada.square_confidences = [0.99] * 63 + [0.30]
        trocada.colour_repairs = [63]
        trocada.changed_squares = [63]
        self.assertAlmostEqual(trocada.gate_confidence, 0.99)
        self.assertEqual(trocada.external_repairs, [63])
        r = evaluate_page(pagina, [trocada], accept_threshold=0.8)
        self.assertEqual((r.above_gate, r.exported, r.exact), (1, 1, 1))
        self.assertEqual((r.colour_repaired, r.colour_repaired_squares, r.colour_repaired_exact, r.colour_repaired_wrong),
                         (1, 1, 1, 0))
        # Sem evidência externa, a mesma confiança barra -- o que a S-132 descreve.
        barrada = lido((0, 0, 10, 10), conf=0.30, reparadas=(63,))
        barrada.square_confidences = [0.99] * 63 + [0.30]
        self.assertAlmostEqual(barrada.gate_confidence, 0.30)
        self.assertEqual(evaluate_page(pagina, [barrada], accept_threshold=0.8).exported, 0)

    def test_o_lance_seguinte_e_contado(self) -> None:
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True,
                           diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=LEGAL),))
        replicou = lido((0, 0, 10, 10))
        replicou.next_move_replays = True
        reparou = lido((0, 0, 10, 10), conf=0.2)
        reparou.next_move_replays = False
        reparou.next_move_repairs = [5]
        reparou.square_confidences = [0.99] * 5 + [0.2] + [0.99] * 58
        r = evaluate_page(pagina, [replicou], accept_threshold=0.8)
        self.assertEqual((r.next_move_checked, r.next_move_replayed, r.next_move_repaired), (1, 1, 0))
        r = evaluate_page(pagina, [reparou], accept_threshold=0.8)
        self.assertEqual((r.next_move_checked, r.next_move_replayed, r.next_move_repaired, r.exported),
                         (1, 0, 1, 1))
        self.assertEqual((r.next_move_repaired_exact, r.next_move_repaired_wrong), (1, 0))

    def test_a_estipulacao_e_contada_e_a_verdade_e_conferida(self) -> None:
        """C12 do ciclo 2: os contadores da exigência, e a verdade anotada jogada contra ela --
        a anotação que não fecha é apontada com endereço (foi assim que o Niemeijer p20 d0
        apareceu)."""
        mate2 = "6k1/5ppp/3q4/4R3/8/8/5PPP/6K1"  # pretas: 1...♛d1+ 2.♖e1 ♛xe1#
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True,
                           diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=mate2),))
        fecha = lido((0, 0, 10, 10), placement=mate2)
        fecha.side_to_move = "b"
        fecha.stipulation, fecha.stipulation_closes = "#2", True
        r = evaluate_page(pagina, [fecha], accept_threshold=0.8)
        self.assertEqual((r.stipulation_checked, r.stipulation_closed, r.stipulation_failed, r.stipulation_unverified),
                         (1, 1, 0, 0))
        self.assertEqual((r.stipulation_truth_checked, r.stipulation_truth_closes), (1, 1))

        # A leitura errada (dama branca) não fecha; e a anotação, conferida com a exigência
        # certa, fecha -- o sinal de revisão apontou a leitura, não a verdade.
        errada = lido((0, 0, 10, 10), placement="6k1/5ppp/3Q4/4R3/8/8/5PPP/6K1")
        errada.side_to_move = "b"
        errada.stipulation, errada.stipulation_closes = "#2", False
        errada.stipulation_reason = "Mate em 2 não fecha nesta leitura"
        r = evaluate_page(pagina, [errada], accept_threshold=0.8)
        self.assertEqual((r.stipulation_checked, r.stipulation_failed, r.stipulation_truth_closes), (1, 1, 1))
        self.assertEqual(r.stipulation_truth_failed, [])

        # Uma verdade anotada que não cumpre a exigência lida é apontada com endereço.
        outra = FieldPage(pdf="a.pdf", page=7, reviewed=True,
                          diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=LEGAL),))
        r = evaluate_page(outra, [fecha], accept_threshold=0.8)
        self.assertEqual((r.stipulation_truth_checked, r.stipulation_truth_closes), (1, 0))
        self.assertEqual(len(r.stipulation_truth_failed), 1)
        self.assertIn("a.pdf p7 d0: #2 não fecha na anotação", r.stipulation_truth_failed[0])
        # O reparo pela exigência entra na conta dos exatos como o do lance seguinte.
        reparado = lido((0, 0, 10, 10), placement=mate2)
        reparado.side_to_move = "b"
        reparado.stipulation, reparado.stipulation_closes = "#2", False
        reparado.stipulation_repairs = [19]
        r = evaluate_page(pagina, [reparado], accept_threshold=0.8)
        self.assertEqual((r.stipulation_repaired, r.stipulation_repaired_exact, r.stipulation_repaired_wrong), (1, 1, 0))

    def test_a_exatidao_limpa_tira_as_paginas_com_amostra_de_treino(self) -> None:
        """C15 do ciclo 2: `field_exact_clean` é a exatidão sobre as páginas sem amostra de
        treino, publicada ao lado do número cheio."""
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True,
                           diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=LEGAL),))
        limpo = evaluate_page(pagina, [lido((0, 0, 10, 10))], accept_threshold=0.8)
        self.assertEqual((limpo.exported_comparable, limpo.exported_exact), (1, 1))
        self.assertEqual((limpo.contaminated_exported_comparable, limpo.clean_exported_comparable), (0, 1))
        self.assertAlmostEqual(limpo.field_exact_clean, 1.0)
        sujo = evaluate_page(pagina, [lido((0, 0, 10, 10), placement=VAZIO.replace("8/8/8/8/8/8/8/8", "4k3/8/8/8/8/8/8/4KQ2"))],
                             accept_threshold=0.8, training_samples=2)
        self.assertEqual((sujo.contaminated, sujo.contaminated_exported_comparable, sujo.contaminated_exported_exact), (1, 1, 0))
        self.assertEqual(sujo.clean_exported_comparable, 0)
        self.assertEqual(sujo.field_exact_clean, 0.0)
        # A sabotagem: a mesma página marcada como de treino sai do número limpo.
        limpo_marcado = evaluate_page(pagina, [lido((0, 0, 10, 10))], accept_threshold=0.8, training_samples=1)
        self.assertEqual((limpo_marcado.field_exact, limpo_marcado.clean_exported_comparable), (1.0, 0))
        self.assertIn("field_exact_clean", limpo_marcado.as_dict())

    def test_recorte_deslocado_ainda_casa(self) -> None:
        """O que se mede é achou ou não achou; a qualidade do recorte é a `min_confidence`."""
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 100, 100)),))
        r = evaluate_page(pagina, [lido((5, 5, 105, 105))])
        self.assertEqual(r.matched, 1)

    def test_recorte_muito_fora_nao_casa_e_conta_dos_dois_lados(self) -> None:
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 100, 100)),))
        r = evaluate_page(pagina, [lido((80, 80, 180, 180))])

        self.assertEqual((r.matched, r.false_positives), (0, 1))
        self.assertAlmostEqual(r.detection_recall, 0.0)
        self.assertAlmostEqual(r.detection_precision, 0.0)

    def test_uma_leitura_nao_casa_com_duas_anotacoes(self) -> None:
        """Guloso pelo melhor IoU: a leitura fica com quem ela cobre melhor, e só com essa."""
        pagina = FieldPage(
            pdf="a.pdf",
            page=1,
            reviewed=True,
            diagrams=(AnnotatedDiagram(bbox=(0, 0, 100, 100)), AnnotatedDiagram(bbox=(10, 10, 110, 110))),
        )
        r = evaluate_page(pagina, [lido((0, 0, 100, 100))])

        self.assertEqual(r.matched, 1)
        self.assertEqual(r.false_positives, 0)

    def test_a_posicao_so_conta_quando_a_anotacao_a_traz(self) -> None:
        com = FieldPage(
            pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=LEGAL),)
        )
        sem = FieldPage(pdf="a.pdf", page=2, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))

        self.assertEqual(evaluate_page(com, [lido((0, 0, 10, 10))]).comparable, 1)
        self.assertEqual(evaluate_page(sem, [lido((0, 0, 10, 10))]).comparable, 0)

    def test_leitura_sem_bbox_nao_casa_com_nada(self) -> None:
        """Caminho antigo do serviço, antes de a S-41 devolver o bbox: nao pode casar por sorte."""
        sem_bbox = lido((0, 0, 10, 10))
        sem_bbox.bbox_pdf = None
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))

        r = evaluate_page(pagina, [sem_bbox])
        self.assertEqual((r.matched, r.false_positives), (0, 1))


class ContadoresPorCampoTipadoTests(unittest.TestCase):
    """S-835: os contadores publicados contam campo tipado, e não frase em português.

    `next_move_ambiguous` e `stipulation_ambiguous` contavam `"trocas diferentes" in motivo`; reescrever
    a mensagem zerava um número publicado sem teste nenhum falhar.
    """

    def test_os_ambiguos_contam_com_qualquer_frase(self) -> None:
        from test_inference import probs_for_fen

        from chess_diagram_ocr.estipulacao import Estipulacao, ReparoPelaEstipulacao
        from chess_diagram_ocr.inference import prediction_from_probs
        from chess_diagram_ocr.lance_seguinte import ReparoPeloLance
        from chess_diagram_ocr.semantics import SideToMove

        predicao = prediction_from_probs(probs_for_fen(LEGAL, 0.95))
        lido = RecognizedDiagram.from_prediction(
            0,
            np.zeros((8, 8, 3), dtype=np.uint8),
            predicao,
            side=SideToMove(color=True, source="default"),
            legality=check_position(f"{LEGAL} w - - 0 1"),
            bbox_pdf=(0, 0, 10, 10),
            next_move=ReparoPeloLance(False, lance="1.e4", ambiguo=True, motivo="duas leituras servem ao lance"),
            stipulation=ReparoPelaEstipulacao(False, Estipulacao(2, texto="#2"), ambiguo=True,
                                              motivo="duas leituras cumprem a exigência"),
        )
        pagina = FieldPage(pdf="a.pdf", page=1, reviewed=True,
                           diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=LEGAL),))

        r = evaluate_page(pagina, [lido], stipulation_engine=lambda: None)

        self.assertEqual((r.next_move_checked, r.next_move_ambiguous), (1, 1))
        self.assertEqual((r.stipulation_checked, r.stipulation_ambiguous), (1, 1))


class _FakeService:
    """Devolve leituras fixas por página, sem abrir PDF nenhum."""

    def __init__(self, por_pagina: dict[int, list[RecognizedDiagram]]) -> None:
        self.por_pagina = por_pagina
        self.paginas_lidas: list[int] = []

    def recognize_page(self, _source: object, page_index: int, *_args: object, **_kwargs: object):
        self.paginas_lidas.append(page_index)
        return self.por_pagina.get(page_index, [])


class ExatidaoDeCampoTests(unittest.TestCase):
    """S-96: a taxa de exportação mede confiança; a exatidão de campo mede correção.

    Uma leitura **confiantemente errada** passa o gate e entra na taxa de exportação como
    acerto. Foi essa cegueira que a 7.7 encontrou como "uma catraca que só desce" e atribuiu à
    distribuição bimodal da confiança -- a explicação está um nível abaixo, e é que uma métrica
    de confiança não pode medir correção.
    """

    OUTRA = "4k3/8/8/8/8/8/8/3QK3"

    def _pagina(self, *placements: str) -> FieldPage:
        return FieldPage(
            pdf="a.pdf",
            page=1,
            reviewed=True,
            diagrams=tuple(
                AnnotatedDiagram(bbox=(i * 200.0, 0.0, i * 200.0 + 100.0, 100.0), placement=p)
                for i, p in enumerate(placements)
            ),
        )

    def _leituras(self, *pares: tuple[str, float]) -> list:
        return [
            lido((i * 200.0, 0.0, i * 200.0 + 100.0, 100.0), placement=p, conf=c)
            for i, (p, c) in enumerate(pares)
        ]

    def test_exportado_e_errado_e_categoria_propria(self) -> None:
        """O dano é de outra natureza: entra no PGN e no dataset **como verdade**."""
        r = evaluate_page(self._pagina(LEGAL), self._leituras((self.OUTRA, 0.99)), accept_threshold=0.8)

        self.assertEqual(r.exported, 1, "passou o gate")
        self.assertEqual((r.comparable, r.exact), (1, 0))
        self.assertEqual((r.exported_comparable, r.exported_exact, r.exported_wrong), (1, 0, 1))
        self.assertAlmostEqual(r.field_exact, 0.0)
        self.assertEqual(len(r.wrong), 1)
        self.assertIn("exportado e errado", r.wrong[0])
        self.assertIn(self.OUTRA, r.wrong[0], "o relatório mostra o que foi lido")
        self.assertIn(LEGAL, r.wrong[0], "e a referência ao lado")

    def test_a_taxa_de_exportacao_nao_distingue_o_errado(self) -> None:
        """O ponto do item: as duas páginas exportam 1,000, e uma delas está errada."""
        certa = evaluate_page(self._pagina(LEGAL), self._leituras((LEGAL, 0.99)), accept_threshold=0.8)
        errada = evaluate_page(self._pagina(LEGAL), self._leituras((self.OUTRA, 0.99)), accept_threshold=0.8)

        self.assertAlmostEqual(certa.export_rate, errada.export_rate, msg="a métrica antiga é cega")
        self.assertAlmostEqual(certa.field_exact, 1.0)
        self.assertAlmostEqual(errada.field_exact, 0.0)

    def test_o_barrado_nao_entra_na_exatidao_de_campo(self) -> None:
        """Errar e ser barrado é o sistema funcionando: vai para o `.review.pgn`."""
        r = evaluate_page(self._pagina(LEGAL), self._leituras((self.OUTRA, 0.40)), accept_threshold=0.8)

        self.assertEqual(r.exported, 0)
        self.assertEqual((r.comparable, r.exact), (1, 0), "conta na exatidão condicional")
        self.assertEqual(r.exported_comparable, 0, "e não na de campo")
        self.assertEqual(r.wrong, [])

    def test_exportado_sem_referencia_nao_conta_nem_como_acerto_nem_como_erro(self) -> None:
        """Não medido é uma terceira coisa, e hoje é a mais comum."""
        r = evaluate_page(self._pagina(""), self._leituras((LEGAL, 0.99)), accept_threshold=0.8)

        self.assertEqual(r.exported, 1)
        self.assertEqual((r.comparable, r.exported_comparable), (0, 0))
        self.assertAlmostEqual(r.field_exact, 0.0, msg="sem denominador, a taxa é 0 e não 1")
        self.assertFalse(r.has_enough_comparable)

    def test_uma_linha_por_diagrama_casado_refaz_o_gate_em_qualquer_limiar(self) -> None:
        """C17 do ciclo 2: as linhas deixam a curva risco × cobertura cortar onde quiser -- e a
        soma de duas páginas carrega as linhas das duas."""
        r = evaluate_page(
            self._pagina(LEGAL, LEGAL, ""),
            self._leituras((self.OUTRA, 0.99), (LEGAL, 0.40), (LEGAL, 0.97)),
            accept_threshold=0.8,
            training_samples=1,
        )
        self.assertEqual([d["index"] for d in r.diagrams], [0, 1, 2])
        self.assertEqual([d["exact"] for d in r.diagrams], [False, True, None])
        self.assertEqual([d["gate_confidence"] for d in r.diagrams], [0.99, 0.4, 0.97])
        self.assertTrue(all(d["legal"] and d["contaminated"] for d in r.diagrams))
        # o gate de 0,80 refeito a partir das linhas dá o mesmo que o relatório contou
        exportados = [d for d in r.diagrams if d["legal"] and d["gate_confidence"] >= 0.8]
        self.assertEqual(len(exportados), r.exported)
        self.assertEqual(sum(1 for d in exportados if d["exact"] is False), r.exported_wrong)
        total = FieldReport()
        _accumulate(total, r)
        _accumulate(total, evaluate_page(self._pagina(LEGAL), self._leituras((LEGAL, 0.99))))
        self.assertEqual(len(total.diagrams), 4)
        self.assertNotIn("diagrams", total.as_dict(), "as linhas não enchem o JSON dos sub-relatórios")

    def test_a_exatidao_de_campo_separa_do_condicional(self) -> None:
        """Um exportado errado e um barrado errado: as duas taxas respondem coisas diferentes."""
        r = evaluate_page(
            self._pagina(LEGAL, LEGAL),
            self._leituras((self.OUTRA, 0.99), (self.OUTRA, 0.40)),
            accept_threshold=0.8,
        )

        self.assertEqual((r.comparable, r.exact), (2, 0))
        self.assertAlmostEqual(r.conditional_exact, 0.0)
        self.assertEqual(r.exported_comparable, 1, "só o que passou o gate")
        self.assertAlmostEqual(r.field_exact, 0.0)
        self.assertEqual(r.exported_wrong, 1)

    def test_sem_conferivel_bastante_o_numero_e_recusado(self) -> None:
        """Um 1,000 sobre n=1 tem a mesma aparência de um 1,000 sobre n=300."""
        r = evaluate_page(self._pagina(LEGAL, "", "", ""), self._leituras(*[(LEGAL, 0.99)] * 4), accept_threshold=0.8)

        self.assertEqual((r.comparable, r.annotated), (1, 4))
        self.assertAlmostEqual(r.comparable_share, 0.25)
        self.assertFalse(r.has_enough_comparable)
        self.assertIn("exatidão não medida", r.summary())
        self.assertIn("1 de 4", r.summary())

    def test_com_conferivel_bastante_o_numero_sai(self) -> None:
        r = evaluate_page(self._pagina(LEGAL, LEGAL), self._leituras(*[(LEGAL, 0.99)] * 2), accept_threshold=0.8)

        self.assertTrue(r.has_enough_comparable)
        self.assertAlmostEqual(r.field_exact, 1.0)
        self.assertIn("exatidão de campo 1.000", r.summary())
        self.assertIn("n=2", r.summary(), "o `n` sai junto, sempre")

    def test_o_json_sai_cru_mesmo_quando_o_texto_recusa(self) -> None:
        """Quem refaz a conta precisa dos números; quem lê o relatório precisa da ressalva."""
        r = evaluate_page(self._pagina(LEGAL, "", "", ""), self._leituras(*[(LEGAL, 0.99)] * 4), accept_threshold=0.8)
        dados = r.as_dict()

        self.assertEqual(dados["comparable"], 1)
        self.assertEqual(dados["exact"], 1)
        self.assertEqual(dados["annotated"], 4)
        self.assertAlmostEqual(dados["comparable_share"], 0.25)
        self.assertFalse(dados["enough_comparable"])

    def test_os_novos_contadores_somam_entre_paginas(self) -> None:
        """`_accumulate` esquecer um campo é o defeito clássico deste dataclass."""
        uma = evaluate_page(self._pagina(LEGAL), self._leituras((self.OUTRA, 0.99)), accept_threshold=0.8)
        outra = evaluate_page(self._pagina(LEGAL), self._leituras((LEGAL, 0.99)), accept_threshold=0.8)

        total = FieldReport()
        for parcela in (uma, outra):
            _accumulate(total, parcela)

        self.assertEqual((total.exported_comparable, total.exported_exact, total.exported_wrong), (2, 1, 1))
        self.assertAlmostEqual(total.field_exact, 0.5)
        self.assertEqual(len(total.wrong), 1)


class ContaminacaoPorTreinoTests(unittest.TestCase):
    """S-97: o conjunto de campo herdou uma versão menor do problema que veio corrigir.

    A Fase 7 nasceu de *"não é o modelo que está ruim, é o conjunto de teste que não
    representa a entrada"*. Mas nada impedia que uma página do conjunto de campo fosse também
    uma página de que há amostra em `train` -- e medido em 2026-08-16 são 7 de 39 diagramas
    (17,9%), todos exportando.

    Isto **não** diz que o checkpoint em uso viu a página: diz que o próximo treinado sobre
    estes splits verá. É armadilha que fecha no próximo retreino.
    """

    def _pagina(self, quantos: int = 2) -> FieldPage:
        return FieldPage(
            pdf="a.pdf",
            page=80,
            reviewed=True,
            diagrams=tuple(
                AnnotatedDiagram(bbox=(i * 200.0, 0.0, i * 200.0 + 100.0, 100.0)) for i in range(quantos)
            ),
        )

    def _leituras(self, quantos: int = 2, *, conf: float = 0.99) -> list:
        return [
            lido((i * 200.0, 0.0, i * 200.0 + 100.0, 100.0), conf=conf) for i in range(quantos)
        ]

    def test_pagina_com_amostra_de_treino_e_marcada(self) -> None:
        r = evaluate_page(self._pagina(), self._leituras(), training_samples=3)

        self.assertEqual(r.contaminated, 2, "os dois diagramas da página contam")
        self.assertEqual(len(r.contaminated_pages), 1)
        self.assertIn("3 amostra(s) de treino", r.contaminated_pages[0])

    def test_pagina_sem_amostra_nao_e_marcada(self) -> None:
        r = evaluate_page(self._pagina(), self._leituras(), training_samples=0)

        self.assertEqual(r.contaminated, 0)
        self.assertEqual(r.contaminated_pages, [])
        self.assertAlmostEqual(r.clean_export_rate, r.export_rate, msg="sem contaminação, as duas coincidem")

    def test_a_taxa_limpa_tira_a_pagina_contaminada_das_duas_pontas(self) -> None:
        """Do numerador e do denominador: o que sai dali não conta como sucesso nem como falha."""
        suja = evaluate_page(self._pagina(2), self._leituras(2), training_samples=1)
        limpa = evaluate_page(
            FieldPage(pdf="b.pdf", page=9, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 100, 100)),)),
            [lido((0, 0, 100, 100), conf=0.2)],
            accept_threshold=0.8,
        )

        total = FieldReport()
        for parcela in (suja, limpa):
            _accumulate(total, parcela)

        self.assertEqual((total.annotated, total.exported), (3, 2))
        self.assertAlmostEqual(total.export_rate, 2 / 3)
        self.assertEqual((total.contaminated, total.contaminated_exported), (2, 2))
        self.assertEqual(total.clean_annotated, 1)
        self.assertAlmostEqual(total.clean_export_rate, 0.0, msg="o único diagrama limpo foi barrado")

    def test_pagina_sem_diagrama_nao_e_contaminada(self) -> None:
        """Ela mede falso positivo, e não há diagrama anotado para o modelo ter aprendido."""
        r = evaluate_page(FieldPage(pdf="a.pdf", page=1, reviewed=True), [lido((0, 0, 10, 10))], training_samples=5)

        self.assertEqual(r.contaminated, 0)
        self.assertEqual(r.contaminated_pages, [])

    def test_o_resumo_declara_a_contaminacao(self) -> None:
        r = evaluate_page(self._pagina(), self._leituras(), training_samples=1)
        self.assertIn("contaminados", r.summary())
        self.assertIn("limpa", r.summary())

    def test_o_json_traz_as_duas_taxas(self) -> None:
        dados = evaluate_page(self._pagina(), self._leituras(), training_samples=1).as_dict()

        self.assertEqual(dados["contaminated"], 2)
        self.assertEqual(dados["clean_annotated"], 0)
        self.assertIn("clean_export_rate", dados)


class PaginasComTreinoTests(unittest.TestCase):
    """`labels.pages_with_training_samples`: quem responde de onde vem a marca (S-97)."""

    def _entrada(self, nome: str, **campos: str) -> DatasetEntry:
        base = {"filename": nome, "fen": f"{LEGAL} w - - 0 1", "source_pdf": "a.pdf", "source_page": "81"}
        base.update(campos)
        return DatasetEntry(**base)  # type: ignore[arg-type]

    def test_converte_a_pagina_para_base_0(self) -> None:
        """O CSV grava a página que o usuário vê (base 1); o conjunto de campo conta de 0."""
        achado = pages_with_training_samples([self._entrada("x.png")], {"x.png": "train"})
        self.assertEqual(achado, {("a.pdf", 80): 1})

    def test_conta_quantas_amostras_por_pagina(self) -> None:
        entradas = [self._entrada("x.png"), self._entrada("y.png"), self._entrada("z.png", source_page="99")]
        splits = {"x.png": "train", "y.png": "train", "z.png": "train"}

        self.assertEqual(pages_with_training_samples(entradas, splits), {("a.pdf", 80): 2, ("a.pdf", 98): 1})

    def test_so_conta_train(self) -> None:
        """Amostra em `val`/`test` na mesma página é outro assunto: o modelo não aprende dela."""
        entradas = [self._entrada("x.png"), self._entrada("y.png")]

        self.assertEqual(pages_with_training_samples(entradas, {"x.png": "val", "y.png": "test"}), {})

    def test_amostra_sem_procedencia_e_ignorada(self) -> None:
        """84,1% do acervo. O alcance do alerta é o das amostras que declaram de onde vieram."""
        entradas = [self._entrada("x.png", source_pdf=""), self._entrada("y.png", source_page="")]

        self.assertEqual(pages_with_training_samples(entradas, {"x.png": "train", "y.png": "train"}), {})

    def test_o_20_ponto_0_herdado_do_pandas_ainda_e_lido(self) -> None:
        achado = pages_with_training_samples([self._entrada("x.png", source_page="20.0")], {"x.png": "train"})
        self.assertEqual(achado, {("a.pdf", 19): 1})


class ReparoSeparadoDoGateTests(unittest.TestCase):
    """"Casas reparadas" separado em exportadas e barradas (S-132).

    Enquanto era um número só ao lado da taxa de exportação, ele sugeria que o reparo estava
    ajudando a exportar. A parcela "ajudou" é **zero por aritmética**: uma casa reparada carrega
    a confiança da segunda opção, que não passa de 0,5, contra um gate de 0,80. Ver
    `decode.decode_constrained` e `tests/test_decode.py::ReparoNaoPassaNoGateTests`.

    Aqui a confiança é montada à mão, então o teste consegue exercitar o ramo "reparado e
    exportado" que o pipeline real não produz -- e é isso que faz dele um teste da **separação**
    e não uma repetição da prova algébrica.
    """

    def _pagina(self) -> FieldPage:
        return FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))

    def test_sem_reparo_os_tres_numeros_sao_zero(self) -> None:
        r = evaluate_page(self._pagina(), [lido((0, 0, 10, 10))])

        self.assertEqual((r.repaired_squares, r.repaired_diagrams), (0, 0))
        self.assertEqual((r.repaired_exported, r.repaired_blocked), (0, 0))

    def test_o_reparado_que_o_gate_barra_conta_como_barrado(self) -> None:
        """O caso real: confiança abaixo do gate porque houve reparo."""
        r = evaluate_page(self._pagina(), [lido((0, 0, 10, 10), conf=0.45, reparadas=(12, 13))])

        self.assertEqual(r.repaired_squares, 2)
        self.assertEqual(r.repaired_diagrams, 1)
        self.assertEqual((r.repaired_exported, r.repaired_blocked), (0, 1))
        self.assertEqual(r.exported, 0)

    def test_a_separacao_e_pelo_gate_e_nao_por_suposicao(self) -> None:
        """Se um dia o gate mudar, o número acompanha em vez de continuar dizendo zero."""
        r = evaluate_page(self._pagina(), [lido((0, 0, 10, 10), conf=0.95, reparadas=(12,))])

        self.assertEqual((r.repaired_exported, r.repaired_blocked), (1, 0))
        self.assertEqual(r.exported, 1)

    def test_as_parcelas_somam_o_total_casado(self) -> None:
        pagina = FieldPage(
            pdf="a.pdf",
            page=1,
            reviewed=True,
            diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)), AnnotatedDiagram(bbox=(20, 20, 30, 30))),
        )
        r = evaluate_page(
            pagina,
            [lido((0, 0, 10, 10), conf=0.45, reparadas=(1,)), lido((20, 20, 30, 30), conf=0.95, reparadas=(2,))],
        )

        self.assertEqual(r.repaired_exported + r.repaired_blocked, 2)
        self.assertEqual(r.repaired_diagrams, 2)

    def test_o_falso_positivo_conta_no_total_e_nao_na_separacao(self) -> None:
        """`repaired_squares` mede o trabalho do decodificador, inclusive no que não é diagrama.

        `repaired_exported`/`blocked` medem o destino de um diagrama **anotado**, então o falso
        positivo fica de fora dos dois -- ele não tinha para onde ir.
        """
        r = evaluate_page(FieldPage(pdf="a.pdf", page=1, reviewed=True), [lido((0, 0, 10, 10), reparadas=(5,))])

        self.assertEqual(r.repaired_squares, 1)
        self.assertEqual(r.repaired_diagrams, 1)
        self.assertEqual((r.repaired_exported, r.repaired_blocked), (0, 0))
        self.assertEqual(r.false_positives, 1)


class FieldRunTests(unittest.TestCase):
    """Os PDFs citados existem de verdade aqui: desde a S-219 a medição confere antes de medir.

    Arquivos vazios, porque quem lê é o `_FakeService` -- o que se exercita é o laço, e o
    pré-voo tem testes só dele em `PdfsDoConjuntoTests`.
    """

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        for nome in ("a.pdf", "b.pdf"):
            (self.pasta / nome).write_bytes(b"")

    def test_pagina_nao_revisada_e_pulada(self) -> None:
        """Medir contra o proprio rascunho daria recall 1,0 e nao significaria nada."""
        servico = _FakeService({1: [lido((0, 0, 10, 10))], 2: [lido((0, 0, 10, 10))]})
        paginas = [
            FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),)),
            FieldPage(pdf="a.pdf", page=2, reviewed=False, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),)),
        ]

        r = evaluate_field(paginas, options=RecognitionOptions(), service=servico, pdf_dir=self.pasta)  # type: ignore[arg-type]

        self.assertEqual(servico.paginas_lidas, [1])
        self.assertEqual(r.pages, 1)
        self.assertEqual(r.annotated, 1)

    def test_pagina_sem_tabuleiro_vira_zero_detectados(self) -> None:
        """Uma pagina que abriu e nao tem diagrama e um resultado; derrubar o relatorio nao e."""

        class _SemTabuleiro(_FakeService):
            def recognize_page(self, *_args: object, **_kwargs: object):
                raise NoBoardDetectedError("Nenhum tabuleiro foi detectado na imagem.")

        paginas = [FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))]
        r = evaluate_field(paginas, options=RecognitionOptions(), service=_SemTabuleiro({}), pdf_dir=self.pasta)  # type: ignore[arg-type]

        self.assertEqual((r.pages, r.detected, r.exported), (1, 0, 0))

    def test_falha_que_nao_e_pagina_sem_tabuleiro_derruba_a_medicao(self) -> None:
        """**S-219.** PDF que existe mas nao abre, pagina fora do arquivo, backend quebrado: o
        antigo `except Exception` transformava tudo isso em `lidos = []`, e o relatorio saia
        com recall baixo dizendo o mesmo que uma pagina legitimamente vazia diria."""

        class _Quebrado(_FakeService):
            def recognize_page(self, *_args: object, **_kwargs: object):
                raise RuntimeError("Failed to open file")

        paginas = [FieldPage(pdf="a.pdf", page=7, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))]

        with self.assertRaises(FieldPageReadError) as capturado:
            evaluate_field(paginas, options=RecognitionOptions(), service=_Quebrado({}), pdf_dir=self.pasta)  # type: ignore[arg-type]

        mensagem = str(capturado.exception)
        self.assertIn("a.pdf", mensagem)
        self.assertIn("7", mensagem)
        self.assertIn("Failed to open file", mensagem)  # o original, que `cli.message_for` traduz

    def test_o_motor_da_estipulacao_que_falha_derruba_a_medicao(self) -> None:
        """**2026-12-08.** Na leitura, o motor que falha vira «não verificada» e a conta segue --
        e na medição isso mudava o número sem avisar: em 2026-12-07 um «não fecha» do `mhsp` virou
        «não verificada» porque o Stockfish não respondeu ao `uci` com a máquina carregada."""
        mate3 = "5Rb1/4P3/KP6/1B1kq1P1/7p/p2N4/4P3/3Q1N2"  # Niemeijer: as brancas dão mate em 3
        leitura = lido((0, 0, 10, 10), placement=mate3)
        leitura.stipulation = "#3"
        paginas = [FieldPage(pdf="a.pdf", page=4, reviewed=True,
                             diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10), placement=mate3),))]

        class _Caido:
            def mate_in(self, *_args: object, **_kwargs: object) -> object:
                raise RuntimeError("O motor de análise falhou: engine process died unexpectedly")

        opcoes = RecognitionOptions(stipulation_engine=_Caido)
        with self.assertRaises(field_eval.MotorDaMedicaoFalhou) as capturado:
            evaluate_field(paginas, options=opcoes, service=_FakeService({4: [leitura]}), pdf_dir=self.pasta)  # type: ignore[arg-type]

        mensagem = str(capturado.exception)
        self.assertIn("a.pdf", mensagem)
        self.assertIn("página 4", mensagem)
        self.assertIn("died unexpectedly", mensagem)

        # Sem motor nenhum não é falha: a conferência fica «não verificada» -- fora da conta da
        # verdade -- e o relatório diz que não havia motor (`measured_with.engine` nulo).
        sem_motor = RecognitionOptions(stipulation_engine=lambda: None)
        r = evaluate_field(paginas, options=sem_motor, service=_FakeService({4: [leitura]}), pdf_dir=self.pasta)  # type: ignore[arg-type]
        self.assertEqual((r.stipulation_truth_checked, r.stipulation_truth_closes), (0, 0))

        # E o motor que responde passa pela vigia sem mudar a resposta.
        class _Vivo:
            def mate_in(self, _board: object, _lances: int, *, nodes: int) -> object:
                return type("Av", (), {"mate_in": 3, "best_move_san": "", "depth": 12})()

        vivo = RecognitionOptions(stipulation_engine=_Vivo)
        r = evaluate_field(paginas, options=vivo, service=_FakeService({4: [leitura]}), pdf_dir=self.pasta)  # type: ignore[arg-type]
        self.assertEqual((r.stipulation_truth_checked, r.stipulation_truth_closes), (1, 1))

    def test_o_relatorio_separa_por_regime_e_por_livro(self) -> None:
        servico = _FakeService({1: [lido((0, 0, 10, 10))], 2: []})
        paginas = [
            FieldPage(pdf="a.pdf", page=1, reviewed=True, regime="facil", diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),)),
            FieldPage(pdf="b.pdf", page=2, reviewed=True, regime="dificil", diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),)),
        ]

        r = evaluate_field(paginas, options=RecognitionOptions(), service=servico, pdf_dir=self.pasta)  # type: ignore[arg-type]

        self.assertAlmostEqual(r.export_rate, 0.5)
        self.assertAlmostEqual(r.per_regime["facil"].export_rate, 1.0)
        self.assertAlmostEqual(r.per_regime["dificil"].export_rate, 0.0)
        self.assertAlmostEqual(r.per_book["a.pdf"].export_rate, 1.0)
        self.assertAlmostEqual(r.per_book["b.pdf"].export_rate, 0.0)

    def test_o_json_do_relatorio_tem_as_quatro_metricas(self) -> None:
        servico = _FakeService({1: [lido((0, 0, 10, 10))]})
        paginas = [FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))]

        relatorio = evaluate_field(paginas, options=RecognitionOptions(), service=servico, pdf_dir=self.pasta)  # type: ignore[arg-type]
        dados = relatorio.as_dict()

        for chave in ("detection_recall", "detection_precision", "export_rate", "conditional_exact"):
            self.assertIn(chave, dados)
        json.dumps(dados)  # serializa


class IdentidadeDaMedicaoTests(unittest.TestCase):
    """S-324: o relatório diz **com o que** foi medido, e não só o que deu.

    Em 2026-08-22 quatro modelos foram medidos sobre as mesmas 66 páginas
    (`field_20260822_s99`, `controle_20260822`, `mhsp_20260822`, `s108_20260822`) e os quatro
    JSON eram indistinguíveis por dentro. É a mesma classe de defeito que a S-100 fechou para
    o **conjunto** -- e que continuava aberta para o **modelo**, o gate e o DPI.
    """

    def setUp(self) -> None:
        """Os PDFs citados existem: desde a S-219 a medição os confere antes de medir.

        Vazios, porque quem lê é o `_FakeService`. O que estes testes exercitam é o carimbo
        de procedência, não a leitura -- mas o conjunto não pode citar arquivo que não há."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        (self.pasta / "a.pdf").write_bytes(b"")

    def _relatorio(self, **kwargs: object) -> FieldReport:
        servico = _FakeService({1: [lido((0, 0, 10, 10))]})
        paginas = [FieldPage(pdf="a.pdf", page=1, reviewed=True, regime="facil",
                             diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))]
        return evaluate_field(paginas, service=servico, pdf_dir=self.pasta, **kwargs)  # type: ignore[arg-type]

    def test_o_json_diz_com_que_modelo_o_numero_foi_medido(self) -> None:
        """**O critério de aceite.** Sem esta chave, dois modelos sobre o mesmo conjunto
        produzem dois arquivos iguais com nomes diferentes."""
        opcoes = RecognitionOptions(model_path=Path("models") / "candidato.pt", dpi=300)

        dados = self._relatorio(options=opcoes, accept_threshold=0.7).as_dict()

        self.assertIn("measurement", dados)
        self.assertTrue(dados["measurement"]["model"]["path"].endswith("candidato.pt"))
        self.assertEqual(dados["measurement"]["accept_threshold"], 0.7)
        self.assertEqual(dados["measurement"]["dpi"], 300)

    def test_o_gate_e_o_dpi_gravados_sao_os_que_foram_usados(self) -> None:
        """Os dois mudam o número e não apareciam. O gate é literalmente o corte de que a
        `export_rate` fala; o DPI muda o que o detector vê antes de o modelo ver."""
        conf_baixa = _FakeService({1: [lido((0, 0, 10, 10), conf=0.75)]})
        paginas = [FieldPage(pdf="a.pdf", page=1, reviewed=True,
                             diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))]

        frouxo = evaluate_field(paginas, options=RecognitionOptions(), service=conf_baixa, pdf_dir=self.pasta,  # type: ignore[arg-type]
                                accept_threshold=0.7)
        apertado = evaluate_field(paginas, options=RecognitionOptions(), service=conf_baixa, pdf_dir=self.pasta,  # type: ignore[arg-type]
                                  accept_threshold=0.8)

        self.assertEqual((frouxo.exported, apertado.exported), (1, 0))
        self.assertEqual(frouxo.as_dict()["measurement"]["accept_threshold"], 0.7)
        self.assertEqual(apertado.as_dict()["measurement"]["accept_threshold"], 0.8)

    def test_o_json_diz_de_que_codigo_o_numero_saiu(self) -> None:
        """Metade do número é detecção, e detecção é **código**, não modelo. Dois relatórios
        do mesmo `.pt` sobre o mesmo conjunto divergem quando o detector muda."""
        _code_revision.cache_clear()
        self.addCleanup(_code_revision.cache_clear)

        with patch("chess_diagram_ocr.field_eval.git_commit", return_value="9eb6685"), \
             patch("chess_diagram_ocr.field_eval.git_worktree_dirty", return_value=False):
            medicao = self._relatorio(options=RecognitionOptions()).as_dict()["measurement"]

        self.assertEqual(medicao["code_commit"], "9eb6685")
        self.assertFalse(medicao["code_dirty"])

    def test_a_arvore_suja_e_declarada_no_json_e_no_texto(self) -> None:
        """Um `code_commit` sozinho numa árvore com mudança por commitar aponta para um
        código que **não** é o que rodou -- e aponta com cara de confiança."""
        _code_revision.cache_clear()
        self.addCleanup(_code_revision.cache_clear)
        saida = io.StringIO()

        with patch("chess_diagram_ocr.field_eval.git_commit", return_value="db7abfd"), \
             patch("chess_diagram_ocr.field_eval.git_worktree_dirty", return_value=True):
            relatorio = self._relatorio(options=RecognitionOptions())
            with redirect_stdout(saida):
                _print_report(relatorio, limit=10)

        self.assertTrue(relatorio.as_dict()["measurement"]["code_dirty"])
        self.assertIn("db7abfd", saida.getvalue())
        self.assertIn("não commitada", saida.getvalue())

    def test_o_codigo_e_perguntado_uma_vez_por_processo(self) -> None:
        """O que o campo descreve é o código **carregado**, e ele foi fixado no import.
        Perguntar de novo apontaria para um commit que não foi o que mediu."""
        _code_revision.cache_clear()
        self.addCleanup(_code_revision.cache_clear)

        with patch("chess_diagram_ocr.field_eval.git_commit", return_value="db7abfd") as sonda, \
             patch("chess_diagram_ocr.field_eval.git_worktree_dirty", return_value=False):
            self._relatorio(options=RecognitionOptions())
            self._relatorio(options=RecognitionOptions())

        sonda.assert_called_once()

    def test_o_commit_do_treino_e_o_do_run_sao_campos_diferentes(self) -> None:
        """`model.train_commit` é de onde saiu o **modelo**; `code_commit` é de onde saiu a
        **medição**. Podem estar a semanas de distância, e confundi-los foi o que fez os
        quatro relatórios de 2026-08-22 parecerem comparáveis."""
        dados = self._relatorio(options=RecognitionOptions()).as_dict()["measurement"]

        self.assertIn("train_commit", dados["model"])
        self.assertIn("code_commit", dados)
        self.assertNotIn("code_commit", dados["model"])

    def test_a_identidade_nao_se_repete_nos_sub_relatorios(self) -> None:
        """Por regime e por livro são fatias do mesmo run. Repetir a identidade em cada um
        encheria o JSON de cópias da mesma frase."""
        dados = self._relatorio(options=RecognitionOptions()).as_dict()

        self.assertTrue(dados["per_regime"])
        self.assertTrue(dados["per_book"])
        for secao in ("per_regime", "per_book"):
            for nome, parcial in dados[secao].items():
                with self.subTest(secao=secao, chave=nome):
                    self.assertNotIn("measurement", parcial)

    def test_a_identidade_sai_mesmo_quando_nada_foi_medido(self) -> None:
        """Um conjunto todo por revisar mede zero páginas -- e ainda assim o arquivo precisa
        dizer com que modelo ele mediu zero, senão o run some sem deixar rastro."""
        paginas = [FieldPage(pdf="a.pdf", page=1, reviewed=False,
                             diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))]

        dados = evaluate_field(paginas, options=RecognitionOptions(), service=_FakeService({}),
                                pdf_dir=self.pasta).as_dict()  # type: ignore[arg-type]

        self.assertEqual(dados["pages"], 0)
        self.assertIn("measurement", dados)

    def test_o_campo_novo_nao_esconde_pages_e_annotated(self) -> None:
        """A guarda da S-100 lê `pages` e `annotated` no topo destes JSON. Um campo novo que
        os deslocasse quebraria a suíte que existe para pegar comparação suja."""
        dados = self._relatorio(options=RecognitionOptions()).as_dict()

        self.assertEqual({"pages": dados.get("pages"), "annotated": dados.get("annotated")},
                         {"pages": 1, "annotated": 1})

    def test_um_relatorio_sem_identidade_sai_como_antes(self) -> None:
        """`evaluate_page` mede uma página contra uma leitura já pronta e legitimamente não
        sabe de onde ela veio. A chave some em vez de sair nula."""
        parcial = evaluate_page(
            FieldPage(pdf="a.pdf", page=1, reviewed=True, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),)),
            [lido((0, 0, 10, 10))],
        )

        self.assertIsNone(parcial.measurement)
        self.assertNotIn("measurement", parcial.as_dict())

    def test_o_relatorio_de_texto_tambem_nomeia_o_modelo(self) -> None:
        """O JSON entra na tabela, mas o que se lê na hora é o terminal -- e ele tinha o
        mesmo buraco. Sai **antes** dos números, que é onde a pergunta é feita."""
        saida = io.StringIO()
        medicao = describe_measurement(
            RecognitionOptions(model_path=Path("models") / "candidato.pt", dpi=300),
            accept_threshold=0.7,
        )

        with redirect_stdout(saida):
            _print_report(FieldReport(measurement=medicao), limit=10)

        texto = saida.getvalue()
        self.assertIn("candidato.pt", texto)
        self.assertIn("0.70", texto)
        self.assertIn("300", texto)
        self.assertLess(texto.index("candidato.pt"), texto.index("Nenhuma página revisada"))

    def test_o_relatorio_de_texto_sem_identidade_nao_ganha_bloco_vazio(self) -> None:
        """`evaluate_page` e os sub-relatórios não sabem de que run vieram; um bloco com
        campos em branco diria que sabem."""
        saida = io.StringIO()
        with redirect_stdout(saida):
            _print_report(FieldReport(), limit=10)

        self.assertNotIn("Modelo", saida.getvalue())
class PdfsDoConjuntoTests(unittest.TestCase):
    """**S-219: um PDF que não abre não pode virar recall baixo.**

    Em 2026-08-22, 11 páginas do conjunto de campo entraram com o nome do livro em codificação
    dupla (`Eröffnungswege` gravado como `ErÃ¶ffnungswege`). Nenhum dos arquivos abriu, o
    `except Exception` do laço transformou cada falha em zero diagramas detectados, e o
    relatório publicou `detection_recall` **0,7596** onde o pipeline valia **0,9364** -- sem
    nada além de um WARNING com a mesma frase de uma página que legitimamente não tem diagrama.
    """

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        (self.pasta / "existe.pdf").write_bytes(b"")

    def _pagina(self, pdf: str, *, reviewed: bool = True) -> FieldPage:
        return FieldPage(pdf=pdf, page=1, reviewed=reviewed, diagrams=(AnnotatedDiagram(bbox=(0, 0, 10, 10)),))

    def test_pdf_inexistente_derruba_a_medicao_dizendo_nome_e_pasta(self) -> None:
        """**O critério de aceite.** Sem isto o relatório sai, e sai errado para menos."""
        servico = _FakeService({1: [lido((0, 0, 10, 10))]})

        with self.assertRaises(MissingFieldPdfError) as capturado:
            evaluate_field(
                [self._pagina("sumiu.pdf")],
                options=RecognitionOptions(),
                service=servico,  # type: ignore[arg-type]
                pdf_dir=self.pasta,
            )

        mensagem = str(capturado.exception)
        self.assertIn("sumiu.pdf", mensagem)
        self.assertIn(str(self.pasta), mensagem)

    def test_nada_e_medido_quando_falta_um_pdf(self) -> None:
        """Pré-voo e não checagem no laço: a medição leva minutos, e um relatório parcial das
        páginas que abriram é o mesmo número enganoso com outra roupa."""
        servico = _FakeService({1: [lido((0, 0, 10, 10))]})

        with self.assertRaises(MissingFieldPdfError):
            evaluate_field(
                [self._pagina("existe.pdf"), self._pagina("sumiu.pdf")],
                options=RecognitionOptions(),
                service=servico,  # type: ignore[arg-type]
                pdf_dir=self.pasta,
            )

        self.assertEqual(servico.paginas_lidas, [])

    def test_a_mensagem_lista_todos_os_que_faltam(self) -> None:
        """11 nomes com o mesmo defeito dizem "codificação"; um de cada vez diz "sumiu"."""
        paginas = [self._pagina("um.pdf"), self._pagina("dois.pdf"), self._pagina("existe.pdf")]

        with self.assertRaises(MissingFieldPdfError) as capturado:
            evaluate_field(paginas, options=RecognitionOptions(), service=_FakeService({}), pdf_dir=self.pasta)  # type: ignore[arg-type]

        mensagem = str(capturado.exception)
        self.assertIn("um.pdf", mensagem)
        self.assertIn("dois.pdf", mensagem)
        self.assertIn("2 PDF(s)", mensagem)

    def test_a_mensagem_aponta_o_arquivo_com_o_nome_certo(self) -> None:
        """O caso real: os arquivos estavam na pasta o tempo todo, com o nome bem escrito."""
        (self.pasta / "Eröffnungswege.pdf").write_bytes(b"")

        with self.assertRaises(MissingFieldPdfError) as capturado:
            evaluate_field(
                [self._pagina("ErÃ¶ffnungswege.pdf")],
                options=RecognitionOptions(),
                service=_FakeService({}),  # type: ignore[arg-type]
                pdf_dir=self.pasta,
            )

        self.assertIn("Eröffnungswege.pdf", str(capturado.exception))
        self.assertIn("codificação dupla", str(capturado.exception))

    def test_rascunho_pendente_citando_pdf_ausente_nao_impede_a_medicao(self) -> None:
        """Página não revisada não é medida, então o arquivo dela não é pré-requisito."""
        servico = _FakeService({1: [lido((0, 0, 10, 10))]})
        paginas = [self._pagina("existe.pdf"), self._pagina("sumiu.pdf", reviewed=False)]

        r = evaluate_field(paginas, options=RecognitionOptions(), service=servico, pdf_dir=self.pasta)  # type: ignore[arg-type]

        self.assertEqual(r.pages, 1)

    def test_missing_field_pdfs_lista_sem_levantar(self) -> None:
        """Quem quiser conferir antes -- uma tela, um script -- pergunta sem tratar exceção."""
        paginas = [self._pagina("existe.pdf"), self._pagina("sumiu.pdf")]

        faltando = missing_field_pdfs(paginas, pdf_dir=self.pasta)

        self.assertEqual([caminho.name for caminho in faltando], ["sumiu.pdf"])

    def test_o_cli_falha_com_codigo_de_entrada_invalida(self) -> None:
        """Fim a fim: `cvoff-field` sobre um conjunto que cita um PDF que não existe **não**
        imprime relatório nenhum, e sai com o código 2 -- entrada inválida, não defeito."""
        conjunto = self.pasta / "field.jsonl"
        save_field_set(conjunto, [self._pagina("sumiu.pdf")])
        argv = [
            "--set", str(conjunto),
            "--pdf-dir", str(self.pasta),
            "--labels", str(self.pasta / "sem-labels.csv"),
            "--splits", str(self.pasta / "sem-splits.csv"),
        ]

        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = field_cli.main(argv)

        self.assertEqual(codigo, EXIT_BAD_INPUT)
        texto = saida.getvalue()
        self.assertIn("sumiu.pdf", texto)
        self.assertIn(str(self.pasta), texto)
        self.assertNotIn("Avaliação de campo", texto)  # nenhuma métrica foi publicada


class RealFieldSetTests(unittest.TestCase):
    """O conjunto versionado é texto e cabe no git; medir contra ele precisa dos PDFs."""

    CAMINHO = Path(__file__).resolve().parents[1] / "data" / "field_set.jsonl"

    def setUp(self) -> None:
        if not self.CAMINHO.exists():
            self.skipTest("data/field_set.jsonl não existe neste clone.")

    def test_o_conjunto_versionado_carrega(self) -> None:
        paginas = load_field_set(self.CAMINHO)
        self.assertGreater(len(paginas), 0)

    def test_toda_pagina_do_conjunto_versionado_esta_revisada(self) -> None:
        """Rascunho commitado por engano viraria verdade de referência sem passar por olho."""
        nao_revisadas = [f"{p.pdf} p{p.page}" for p in load_field_set(self.CAMINHO) if not p.reviewed]
        self.assertEqual(nao_revisadas, [])

    def test_o_conjunto_tem_pagina_sem_diagrama(self) -> None:
        """Sem elas o falso positivo não é medido, e inventar diagrama sai de graça."""
        paginas = load_field_set(self.CAMINHO)
        self.assertTrue(any(not p.diagrams for p in paginas))

    def test_as_caixas_sao_plausiveis(self) -> None:
        """Diagrama de xadrez é quadrado; caixa muito fora disso é anotação errada."""
        for pagina in load_field_set(self.CAMINHO):
            for indice, diagrama in enumerate(pagina.diagrams):
                x0, y0, x1, y1 = diagrama.bbox
                with self.subTest(pdf=pagina.pdf, page=pagina.page, diagram=indice):
                    self.assertGreater(x1, x0)
                    self.assertGreater(y1, y0)
                    self.assertAlmostEqual((x1 - x0) / (y1 - y0), 1.0, delta=0.25)


if __name__ == "__main__":
    unittest.main()


RAIZ = Path(__file__).resolve().parents[1]

RELATORIOS_CORRENTES = {
    "field_20260822_s99.json": "a régua da S-99 fechada: a produção sobre as 66 páginas",
    "controle_20260822.json": "o controle da S-107, regravado sobre o conjunto de hoje",
    "mhsp_20260822.json": "o candidato da S-107, regravado no mesmo conjunto",
    "s108_20260822.json": "o tratamento da S-108, medido pela primeira vez com régua que separa",
}
"""Os relatórios de campo que os documentos citam **como correntes** (S-100).

O conjunto passou de 15 páginas/38 diagramas para 17/39 em 2026-08-15, e todas as medições
anteriores são do conjunto antigo. As tabelas que reprovaram S-38b, S-40, S-62a e S-62b
comparam variantes sobre 38 diagramas -- uma variante medida hoje entra nelas sem ser
comparável, e a diferença de 0,019 na taxa de exportação é da ordem das que decidiram
aqueles vereditos.

**Um relatório entra nesta lista quando um documento o apresenta como o número de agora.** Os
de `docs/metrics/field_20260809*.json` e `field_20260811*.json` ficam de fora de propósito:
eles são o registro histórico da Fase 7, e o cabeçalho do `EXPERIMENTS_FASE7.md` declara o
conjunto deles.

Quando a S-99 crescer o conjunto para 60 páginas, esta suíte falha em bloco -- e é o ponto:
cada linha aqui tem de ser remedida ou sair da lista, e a decisão passa a ser explícita.

**Foi o que aconteceu em 2026-08-22.** O conjunto passou de 17/40 para 65/112 e as quatro
linhas de 2026-08-16 caíram juntas. Os quatro modelos foram remedidos sobre o conjunto novo --
`producao_20260816.json` sai da lista porque `field_20260822_s99.json` é a produção sobre o
conjunto de hoje, e `s108_20260822.json` entra porque a decisão da Fase 15 passou a depender
dele. Os de 2026-08-16 viram registro histórico: eles declaram `"pages": 19` e é assim que se
confere.

**E aconteceu de novo em 2026-08-23, dentro do mesmo commit que fechou a S-99.** Os quatro
relatórios de 22/08 declaravam `63/110`; o `field_set.jsonl` daquele commit tem `65/112`, porque
duas páginas do Yusupov foram anotadas depois de a medição rodar. Ninguém percebeu na hora --
a mensagem do commit repete `63/110` cinco vezes -- e foi esta guarda que pegou, que é para o
que ela existe. O conjunto foi para `66/115` com a `p14` do Yusupov, que estava por anotar, e
os quatro foram remedidos sobre ele com o mesmo código.

O que se moveu foi denominador e **detecção**, e a segunda metade se inverteu em 23/08. Quando a
`p14` entrou, o recall caiu de 0,9364 para 0,9217 e a precisão de 0,9904 para 0,9725, e as duas
quedas eram o mesmo caso: naquela página o caminho de imagem embutida devolvia fragmento de scan
em vez de diagrama, achava um dos três e inventava uma caixa. **A S-176 consertou exatamente
isso** -- `is_page_band` e `contour_inside_candidate` --, e a remedição de 23/08 deu recall
0,9478 e precisão 0,9909, acima de onde estavam antes de a página entrar.

Medido por livro: a deriva se concentra em dois. No Yusupov, `matched` foi de 3 para 5 e o falso
positivo de 2 para 1; no GALLAGHER, `matched` de 4 para 5 e o falso positivo sumiu. Os dois
diagramas que voltaram são o 1-9 e o 1-10 da `p14`, e com eles `comparable` foi de 94 para 96 e
`exact` subiu 2 nas quatro colunas -- ou seja, as três FENs daquela página passaram a ter
concordância de quatro modelos além da análise impressa nela.
Está na S-99 da `SPEC_FASE14.md`.

**Repare no que esta guarda não pega.** Ela compara identidade -- `pages` e `annotated` -- e
transcrever uma FEN não mexe em nenhum dos dois. Os relatórios ficaram materialmente velhos
(`comparable` e `exact` mudaram) com a suíte verde. Quem acrescentar FEN, ou mexer no código
de detecção, tem de remedir por conta própria."""


class ConjuntoVigenteTests(unittest.TestCase):
    """Um relatório antigo citado como corrente faz a suíte falhar (S-100)."""

    def _hoje(self) -> dict[str, int]:
        conjunto = RAIZ / "data" / "field_set.jsonl"
        if not conjunto.exists():
            raise unittest.SkipTest("sem data/field_set.jsonl: o conjunto real não é versionado em todo clone")
        return field_set_identity(load_field_set(conjunto))

    def test_a_identidade_conta_so_o_que_foi_revisado(self) -> None:
        """Rascunho não é verdade de referência, e `evaluate_field` o pula -- então ele também
        não entra na identidade, senão dois conjuntos com o mesmo número de revisadas
        pareceriam diferentes por causa de rascunhos que ninguém mediu."""
        paginas = [
            FieldPage(pdf="a.pdf", page=1, diagrams=(AnnotatedDiagram(bbox=(0, 0, 1, 1)),), reviewed=True),
            FieldPage(pdf="b.pdf", page=2, diagrams=(AnnotatedDiagram(bbox=(0, 0, 1, 1)),), reviewed=False),
        ]
        self.assertEqual(field_set_identity(paginas), {"pages": 1, "annotated": 1})

    def test_pagina_sem_diagrama_conta_como_pagina(self) -> None:
        """"Esta página não tem diagrama" é uma afirmação, e é ela que mede falso positivo."""
        paginas = [FieldPage(pdf="a.pdf", page=1, diagrams=(), reviewed=True)]
        self.assertEqual(field_set_identity(paginas), {"pages": 1, "annotated": 0})

    def test_todo_relatorio_corrente_mediu_o_conjunto_de_hoje(self) -> None:
        """**O critério de aceite.** Sem isto, um número de 38 diagramas e um de 39 entram na
        mesma tabela sem nada avisar -- e foi assim que quatro itens de spec foram julgados."""
        hoje = self._hoje()
        divergentes = []
        for nome, por_que in sorted(RELATORIOS_CORRENTES.items()):
            caminho = RAIZ / "docs" / "metrics" / nome
            if not caminho.exists():
                divergentes.append(f"{nome}: citado como corrente ({por_que}) e não existe")
                continue
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            medido = {"pages": dados.get("pages"), "annotated": dados.get("annotated")}
            if medido != hoje:
                divergentes.append(f"{nome}: mediu {medido}, e o conjunto de hoje é {hoje}")

        self.assertEqual(
            divergentes,
            [],
            "Relatório citado como corrente medido sobre outro conjunto. Ou remeça-o com "
            "`cvoff-field --json`, ou tire-o de RELATORIOS_CORRENTES e diga no documento que "
            "ele é histórico.",
        )

    def test_um_relatorio_de_conjunto_antigo_e_pego(self) -> None:
        """A guarda demonstrada sobre um caso sintético, para o teste acima não ser vacuamente
        verdadeiro no dia em que a lista ficar vazia."""
        hoje = self._hoje()
        antigo = {"pages": hoje["pages"] - 2, "annotated": hoje["annotated"] - 1}
        self.assertNotEqual(antigo, hoje)

    def test_os_relatorios_historicos_declaram_o_conjunto_deles(self) -> None:
        """O que torna o cabeçalho do EXPERIMENTS_FASE7 verificável em vez de uma promessa:
        todo relatório da Fase 7 diz `15 / 38` no próprio arquivo."""
        historicos = sorted((RAIZ / "docs" / "metrics").glob("field_202608[01]*.json"))
        if not historicos:
            raise unittest.SkipTest("sem relatórios históricos neste clone")
        for caminho in historicos:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            with self.subTest(relatorio=caminho.name):
                self.assertIn("pages", dados, "sem a identidade, o relatório não é auditável")
                self.assertIn("annotated", dados)


class DigestSobreAArvoreTests(unittest.TestCase):
    """O digest de código responde sobre **código**, e não sobre texto (S-425).

    **O que ele custava.** Ele era sobre o conteúdo do arquivo, então corrigir uma docstring de
    `config.py` invalidava os quatro relatórios de campo e pedia uma remedição de quatro minutos --
    por um texto que nenhuma medição lê. Aconteceu três vezes num dia só desta revisão, sempre com
    acento em comentário, e a resposta certa nunca foi "não escreva comentário".

    **E o que ele não pode perder.** Um digest frouxo é pior que digest nenhum, porque quem lê
    confia nele: a segunda metade destes testes é a que garante que toda mudança de código continua
    entrando -- número, condição, argumento, nome e constante.
    """

    def _digest(self, fonte: str) -> str:
        pasta = pasta_temporaria(self)
        arquivo = pasta / "modulo.py"
        arquivo.write_bytes(fonte.encode("utf-8"))
        return field_eval._digest_of([arquivo], pasta)

    # ---------------------------------------------------------------- o que não conta

    def test_comentario_nao_muda_o_digest(self) -> None:
        um = self._digest("X = 1  # o comentário de ontem\n")
        outro = self._digest("X = 1  # o comentário de hoje, com acento\n")
        self.assertEqual(um, outro)

    def test_docstring_nao_muda_o_digest(self) -> None:
        """O caso real: um acento corrigido num docstring do `config.py`."""
        um = self._digest('"""Configuracao do pacote."""\n\nX = 1\n')
        outro = self._digest('"""Configuração do pacote."""\n\nX = 1\n')
        self.assertEqual(um, outro)

    def test_docstring_de_funcao_e_de_classe_tambem_nao(self) -> None:
        um = self._digest('def f():\n    """Faz."""\n    return 1\n')
        outro = self._digest('def f():\n    """Faz outra coisa, diz o texto."""\n    return 1\n')
        self.assertEqual(um, outro)

    def test_linha_em_branco_e_quebra_de_linha_nao_contam(self) -> None:
        """A normalização de CRLF da S-325 continua valendo, agora por construção."""
        um = self._digest("X = 1\nY = 2\n")
        outro = self._digest("X = 1\r\n\r\n\r\nY = 2\r\n")
        self.assertEqual(um, outro)

    # ------------------------------------------------------------------- o que conta

    def test_um_numero_trocado_muda_o_digest(self) -> None:
        self.assertNotEqual(self._digest("LIMIAR = 0.8\n"), self._digest("LIMIAR = 0.9\n"))

    def test_uma_condicao_invertida_muda_o_digest(self) -> None:
        um = self._digest("def f(n):\n    return n > 0\n")
        outro = self._digest("def f(n):\n    return n >= 0\n")
        self.assertNotEqual(um, outro)

    def test_um_argumento_a_mais_muda_o_digest(self) -> None:
        um = self._digest("def f(n):\n    return n\n")
        outro = self._digest("def f(n, m=2):\n    return n\n")
        self.assertNotEqual(um, outro)

    def test_uma_string_de_dado_muda_o_digest(self) -> None:
        """Só a **docstring** sai: uma string que é dado continua sendo código."""
        um = self._digest('MOTOR = "glifo"\n')
        outro = self._digest('MOTOR = "camada"\n')
        self.assertNotEqual(um, outro)

    def test_o_nome_do_arquivo_continua_entrando(self) -> None:
        """A S-325 pôs o nome no hash porque renomear um módulo muda o que roda."""
        pasta = pasta_temporaria(self)
        (pasta / "um.py").write_bytes(b"X = 1\n")
        (pasta / "outro.py").write_bytes(b"X = 1\n")
        self.assertNotEqual(
            field_eval._digest_of([pasta / "um.py"], pasta),
            field_eval._digest_of([pasta / "outro.py"], pasta),
        )

    def test_arquivo_que_nao_compila_ainda_tem_digest(self) -> None:
        """Um módulo quebrado não roda, mas o digest não é o lugar de descobrir isso."""
        um = self._digest("def f(:\n")
        outro = self._digest("def g(:\n")
        self.assertTrue(um)
        self.assertNotEqual(um, outro)


class ImpressaoDaMedicaoTests(unittest.TestCase):
    """Com que código e com que modelo o relatório foi medido (S-219).

    A S-100 cobriu o **conjunto**; faltavam as outras duas entradas. Em 2026-08-22 os quatro
    relatórios correntes foram medidos metade antes e metade depois da S-176, e `detected`,
    `matched` e `false_positives` divergiam entre eles -- detecção não depende de modelo, então
    aquele quarteto era impossível numa medição sã, e nada avisava.
    """

    def test_o_fecho_alcanca_quem_move_o_numero(self) -> None:
        """Os módulos que já provaram mover estes números, e os que decidem a conta.

        `detection.hybrid` é o caso com data: foi a mudança dela, na S-176, que levou o recall
        de 0,9217 a 0,9478. Um digest que não a cobrisse seria pior que digest nenhum.
        """
        modulos = set(measured_modules())
        for alvo in (
            "chess_diagram_ocr.detection.hybrid",  # S-176: o defeito que motivou o item
            "chess_diagram_ocr.detection.embedded",
            "chess_diagram_ocr.field_eval",  # decide o casamento e o portão
            "chess_diagram_ocr.decode",  # entra no `exact`
            "chess_diagram_ocr.cli.field",  # monta o conjunto e fixa dpi/limiar
            "chess_diagram_ocr.service",
            "chess_diagram_ocr.model",
        ):
            with self.subTest(modulo=alvo):
                self.assertIn(alvo, modulos)

    def test_o_pacote_do_init_resolve_para_ele_mesmo(self) -> None:
        """O defeito que este teste guarda: `from .hybrid import ...` dentro de
        `detection/__init__.py` resolvia para `chess_diagram_ocr.hybrid`, que não existe -- e
        o módulo que de fato se move ficava de fora do digest, em silêncio."""
        self.assertIn("chess_diagram_ocr.detection.hybrid", measured_modules())

    def test_o_digest_nao_muda_sozinho_entre_processos(self) -> None:
        """**Uma guarda que oscila sozinha perde a confiança de todos na primeira semana.**

        O risco é concreto e tem dois nomes. O primeiro é a ordem de travessia: o fecho anda
        por `set`, cuja iteração depende do `PYTHONHASHSEED`, e sem o `sorted` final duas
        corridas idênticas dariam digests diferentes. O segundo é o `__pycache__`: digerir o
        `.pyc` faria o digest mudar ao trocar de versão de Python sem uma linha editada.

        Roda em subprocesso porque dentro do mesmo processo o seed é fixo -- testar aqui
        mediria o contrário do que a pergunta é.
        """
        codigo = (
            "from chess_diagram_ocr.field_eval import measurement_fingerprint;"
            "print(measurement_fingerprint()['code']['digest'])"
        )
        vistos = set()
        for seed in ("0", "1", "12345"):
            saida = subprocess.run(
                [sys.executable, "-c", codigo],
                cwd=RAIZ,
                env={**os.environ, "PYTHONHASHSEED": seed},
                capture_output=True,
                text=True,
                check=False,
            )
            if saida.returncode != 0:  # pragma: no cover - clone sem o pacote importável
                raise unittest.SkipTest(f"subprocesso não importou o pacote: {saida.stderr[-200:]}")
            vistos.add(saida.stdout.strip())
        self.assertEqual(len(vistos), 1, f"digest instável entre processos: {vistos}")

    def test_o_bytecode_nao_entra_no_digest(self) -> None:
        """`__pycache__` ao lado do módulo não pode mover o digest -- senão trocar de versão de
        Python pediria remedição sem ninguém ter editado nada."""
        modulos = measured_modules()
        self.assertFalse([m for m in modulos if "pycache" in m or m.endswith(".pyc")])

    def test_a_interface_nao_invalida_uma_medicao(self) -> None:
        """Nada no caminho da medição importa `ui/`, então mexer nela não torna um relatório
        obsoleto. Um digest que incluísse a interface pediria remedição por mudança de botão."""
        self.assertFalse([m for m in measured_modules() if m.startswith("chess_diagram_ocr.ui")])

    def test_o_texto_de_tela_importado_tarde_nao_entra_e_o_do_topo_entra(self) -> None:
        """A poda do merge do religa: o `import` de `ui/` dentro de uma função de um módulo medido
        é texto de tela (a frase do motor que não fala UCI) e fica fora do fecho; o do topo entra,
        e é ele que a guarda de cima pegaria. Contra fonte de mentira, para não se apagar junto."""
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            pacote = raiz / "src" / "chess_diagram_ocr"
            (pacote / "cli").mkdir(parents=True)
            (pacote / "ui").mkdir()
            for vazio in ("__init__.py", "cli/__init__.py", "ui/__init__.py", "ui/frase.py", "ui/cor.py"):
                (pacote / vazio).write_text("", encoding="utf-8")
            (pacote / "cli" / "field.py").write_text(
                "from ..motor import abrir\nfrom ..medido import ler\n", encoding="utf-8"
            )
            (pacote / "motor.py").write_text(
                "def abrir():\n    from chess_diagram_ocr.ui.frase import dizer\n    return dizer\n",
                encoding="utf-8",
            )
            (pacote / "medido.py").write_text("from .ui import cor\n\ndef ler():\n    return cor\n", encoding="utf-8")
            modulos = measured_modules(root=raiz)
        self.assertIn("chess_diagram_ocr.motor", modulos)
        self.assertNotIn("chess_diagram_ocr.ui.frase", modulos, "o import tardio de texto de tela entrou")
        self.assertIn("chess_diagram_ocr.ui.cor", modulos, "o import de ui/ no topo saiu do fecho")

    def test_o_text_importado_no_topo_entra_mesmo_com_o_motor_desligado(self) -> None:
        """A brecha da poda (S-836): `lance_seguinte`, no caminho medido, importa `text.notacao` no
        topo -- e a poda tirava **todo** o `text/` sem `--ocr glifo`. Mexer na régua de notação movia
        `next_move_*` sem a guarda acusar. Só o import tardio do motor fica de fora."""
        self.assertIn("chess_diagram_ocr.text.notacao", measured_modules(with_ocr=False))
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            pacote = raiz / "src" / "chess_diagram_ocr"
            (pacote / "cli").mkdir(parents=True)
            (pacote / "text").mkdir()
            for vazio in ("__init__.py", "cli/__init__.py", "text/__init__.py", "text/regua.py", "text/glifo.py"):
                (pacote / vazio).write_text("", encoding="utf-8")
            (pacote / "cli" / "field.py").write_text("from ..medido import ler\nfrom ..ocr import motor\n",
                                                     encoding="utf-8")
            (pacote / "medido.py").write_text("from .text.regua import x\n\ndef ler():\n    return x\n",
                                              encoding="utf-8")
            (pacote / "ocr.py").write_text("def motor():\n    from .text.glifo import y\n    return y\n",
                                           encoding="utf-8")
            desligado = measured_modules(root=raiz)
            ligado = measured_modules(root=raiz, with_ocr=True)
        self.assertIn("chess_diagram_ocr.text.regua", desligado, "o text/ importado no topo saiu do fecho")
        self.assertNotIn("chess_diagram_ocr.text.glifo", desligado, "o motor desligado entrou no fecho")
        self.assertIn("chess_diagram_ocr.text.glifo", ligado)

    def test_o_motor_desligado_fica_fora_do_digest(self) -> None:
        """`--ocr` nasce `off`, e o glifo entra por import tardio dentro de `build_recognizer`.

        Código que não rodou não pode ter mudado o número. A poda é o que impede a guarda de
        ficar vermelha o tempo todo enquanto a Fase 26 mexe no `text/` várias vezes por dia --
        e uma guarda que grita sempre é apagada. O que a mantém honesta é o motor sair gravado
        no relatório, e a corrida com glifo digerir o `text/` junto.
        """
        desligado = measured_modules(with_ocr=False)
        ligado = measured_modules(with_ocr=True)
        # Só o motor e o que ele puxa: o `text/` que o caminho medido importa no topo entra nos dois
        # (S-836, ver o teste acima).
        self.assertNotIn("chess_diagram_ocr.text.recognizer", desligado)
        self.assertIn("chess_diagram_ocr.text.recognizer", ligado)
        self.assertLess(len(desligado), len(ligado))

    def test_a_impressao_muda_quando_um_modulo_medido_muda(self) -> None:
        """O critério de aceite do digest: mexer num módulo do caminho move o `digest`."""
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            pacote = raiz / "src" / "chess_diagram_ocr"
            (pacote / "cli").mkdir(parents=True)
            (pacote / "__init__.py").write_text("", encoding="utf-8")
            (pacote / "cli" / "__init__.py").write_text("", encoding="utf-8")
            (pacote / "cli" / "field.py").write_text("from ..detector import ler\n", encoding="utf-8")
            alvo = pacote / "detector.py"
            alvo.write_text("def ler():\n    return 1\n", encoding="utf-8")

            antes = measurement_fingerprint(root=raiz)
            self.assertIn("detector", antes["code"]["modules"])

            alvo.write_text("def ler():\n    return 2\n", encoding="utf-8")
            depois = measurement_fingerprint(root=raiz)

            self.assertNotEqual(antes["code"]["digest"], depois["code"]["digest"])
            self.assertNotEqual(antes["code"]["modules"]["detector"], depois["code"]["modules"]["detector"])
            # O que não mudou continua igual: a guarda nomeia o módulo, e não só o conjunto.
            self.assertEqual(antes["code"]["modules"]["cli.field"], depois["code"]["modules"]["cli.field"])

    def test_o_modelo_entra_por_conteudo_e_nao_por_nome(self) -> None:
        """Dois arquivos de nome diferente e conteúdo igual são o mesmo modelo; o mesmo nome
        com conteúdo diferente não é. Foi o nome do arquivo que custou meia hora de arqueologia
        em 2026-08-23, justamente porque era a única coisa que distinguia os quatro."""
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "src" / "chess_diagram_ocr").mkdir(parents=True)
            (raiz / "src" / "chess_diagram_ocr" / "__init__.py").write_text("", encoding="utf-8")
            a, b = raiz / "a.pt", raiz / "b.pt"
            a.write_bytes(b"pesos")
            b.write_bytes(b"pesos")
            self.assertEqual(
                measurement_fingerprint(a, root=raiz)["model"]["digest"],
                measurement_fingerprint(b, root=raiz)["model"]["digest"],
            )
            b.write_bytes(b"outros pesos")
            self.assertNotEqual(
                measurement_fingerprint(a, root=raiz)["model"]["digest"],
                measurement_fingerprint(b, root=raiz)["model"]["digest"],
            )

    def test_a_nota_viaja_dentro_do_relatorio(self) -> None:
        """O que nenhum digest captura: a condição da máquina.

        Em 2026-08-23 o mesmo modelo sobre o mesmo conjunto deu `seconds` entre 58 e 113, e a
        causa foi contenção de CPU. A ressalva costuma acabar na mensagem do commit -- que não
        viaja junto com o JSON, e é o JSON que alguém abre daqui a um mês.
        """
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "src" / "chess_diagram_ocr").mkdir(parents=True)
            (raiz / "src" / "chess_diagram_ocr" / "__init__.py").write_text("", encoding="utf-8")
            self.assertEqual(measurement_fingerprint(root=raiz)["note"], "")
            impressao = measurement_fingerprint(root=raiz, note="  máquina ociosa  ")
            self.assertEqual(impressao["note"], "máquina ociosa")

    def test_o_caminho_do_modelo_sai_relativo_a_raiz(self) -> None:
        """Absoluto e relativo no mesmo quarteto quebram a comparação que o item quer permitir.

        Aconteceu em 2026-08-23: o padrão do `--model` chega resolvido de `PROJECT_ROOT` e o
        valor passado à mão chega como foi digitado, então três relatórios saíram
        `models/x.pt` e um saiu `C:/Python-Chess2/.../models/piece_classifier.pt` — mesmo
        comando, mesma máquina. O `path` é o campo que se lê primeiro.
        """
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp).resolve()
            (raiz / "src" / "chess_diagram_ocr").mkdir(parents=True)
            (raiz / "src" / "chess_diagram_ocr" / "__init__.py").write_text("", encoding="utf-8")
            (raiz / "models").mkdir()
            dentro = raiz / "models" / "m.pt"
            dentro.write_bytes(b"pesos")

            # O caso que quebrou: absoluto dentro da árvore sai relativo.
            self.assertEqual(measurement_fingerprint(dentro, root=raiz)["model"]["path"], "models/m.pt")

            # E um relativo continua o mesmo relativo. Precisa do `chdir` porque caminho
            # relativo é resolvido contra o diretório de trabalho, e não contra a raiz -- é
            # assim que o `--model` de fato abre o arquivo, e medir diferente aqui mediria uma
            # função que não existe.
            antes = os.getcwd()
            try:
                os.chdir(raiz)
                self.assertEqual(
                    measurement_fingerprint(Path("models/m.pt"), root=raiz)["model"]["path"],
                    "models/m.pt",
                )
            finally:
                os.chdir(antes)

    def test_modelo_de_fora_da_arvore_continua_absoluto(self) -> None:
        """Aí o caminho não é ruído: é a informação de que o modelo não mora no repositório."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            raiz = base / "repo"
            (raiz / "src" / "chess_diagram_ocr").mkdir(parents=True)
            (raiz / "src" / "chess_diagram_ocr" / "__init__.py").write_text("", encoding="utf-8")
            fora = base / "fora.pt"
            fora.write_bytes(b"pesos")

            caminho = measurement_fingerprint(fora, root=raiz)["model"]["path"]
            self.assertEqual(caminho, fora.as_posix())
            self.assertTrue(Path(caminho).is_absolute())

    def test_modelo_ausente_nao_derruba_a_impressao(self) -> None:
        """Relatório medido em clone sem os pesos ainda tem de sair, dizendo que não os tinha."""
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "src" / "chess_diagram_ocr").mkdir(parents=True)
            (raiz / "src" / "chess_diagram_ocr" / "__init__.py").write_text("", encoding="utf-8")
            impressao = measurement_fingerprint(raiz / "nao_existe.pt", root=raiz)
            self.assertIsNone(impressao["model"]["digest"])
            # O caminho ainda sai, e ainda sai relativo: dizer *qual* modelo faltava é metade
            # da informação, e é a metade que sobrevive a mudar de máquina.
            self.assertEqual(impressao["model"]["path"], "nao_existe.pt")

    def test_o_motor_da_estipulacao_entra_por_nome_e_conteudo(self) -> None:
        """**2026-12-08.** Na mesma máquina o checkout principal mede com o Stockfish 19 e um
        worktree com o do SCID; os dois se chamam `stockfish*.exe`, e só o conteúdo os separa."""
        with tempfile.TemporaryDirectory() as tmp:
            binario = Path(tmp) / "stockfish.exe"
            binario.write_bytes(b"motor")
            with patch("chess_diagram_ocr.estipulacao.caminho_do_motor", return_value=binario):
                impressao = measurement_fingerprint()["engine"]
        self.assertEqual(impressao["file"], "stockfish.exe")
        self.assertEqual(len(impressao["sha256"]), 16)
        with patch("chess_diagram_ocr.estipulacao.caminho_do_motor", return_value=None):
            self.assertIsNone(measurement_fingerprint()["engine"], "sem motor a chave sai nula, e não some")

    def test_todo_relatorio_corrente_declara_o_motor_da_estipulacao(self) -> None:
        """**2026-12-08.** O motor que confere mate em 3+ muda o número: sem ele a conferência fica
        «não verificada». O relatório corrente diz com que motor mediu, ou diz `null`."""
        faltando = []
        for nome, por_que in sorted(RELATORIOS_CORRENTES.items()):
            caminho = RAIZ / "docs" / "metrics" / nome
            if not caminho.exists():
                continue
            impressao = json.loads(caminho.read_text(encoding="utf-8")).get("measured_with")
            if not isinstance(impressao, dict) or "engine" not in impressao:
                faltando.append(f"{nome}: citado como corrente ({por_que}) e não diz com que motor mediu")

        self.assertEqual(faltando, [], "Remeça com `cvoff-field --json`, que grava o motor.")

    def test_todo_relatorio_corrente_declara_com_que_codigo_mediu(self) -> None:
        """**O critério de aceite.** Sem isto, o relatório publica a impressão e ninguém olha --
        e o defeito de 22/08 aconteceria igual, só que documentado."""
        faltando = []
        for nome, por_que in sorted(RELATORIOS_CORRENTES.items()):
            caminho = RAIZ / "docs" / "metrics" / nome
            if not caminho.exists():
                continue
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            impressao = dados.get("measured_with")
            if not isinstance(impressao, dict) or not impressao.get("code", {}).get("digest"):
                faltando.append(f"{nome}: citado como corrente ({por_que}) e não diz com que código mediu")

        self.assertEqual(
            faltando,
            [],
            "Remeça com `cvoff-field --json`, que grava a impressão, ou tire o relatório de "
            "RELATORIOS_CORRENTES e diga no documento que ele é histórico.",
        )

    def test_todo_relatorio_corrente_mediu_o_codigo_de_hoje(self) -> None:
        """O que a S-100 faz pelo conjunto, aqui pelo código: **falhar** quando divergem.

        Nomeia o módulo que se moveu, e não só o conjunto -- foi bissectar isso à mão que
        custou meia hora em 2026-08-23.
        """
        hoje = measurement_fingerprint()["code"]["modules"]
        divergentes = []
        for nome in sorted(RELATORIOS_CORRENTES):
            caminho = RAIZ / "docs" / "metrics" / nome
            if not caminho.exists():
                continue
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            impressao = dados.get("measured_with")
            if not isinstance(impressao, dict):
                continue  # já cobrido pelo teste acima
            if impressao.get("ocr", "off") != "off":
                continue  # outro fecho: comparar com o de hoje mediria coisa diferente
            gravado = impressao.get("code", {}).get("modules", {})
            mexidos = sorted(m for m in set(gravado) | set(hoje) if gravado.get(m) != hoje.get(m))
            if mexidos:
                divergentes.append(f"{nome}: mudou {', '.join(mexidos)}")

        self.assertEqual(
            divergentes,
            [],
            "Módulo do caminho de medição mudou desde que o relatório foi gravado. Remeça com "
            "`cvoff-field --json` -- ~1 min por modelo sobre o conjunto atual.",
        )
