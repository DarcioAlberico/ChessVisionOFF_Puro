"""As marcas dos diagramas lidos (`qt/marcas_da_leitura.py`) e o caminho delas até a folha da aba Texto.

O detector e o modelo são respostas fixas aqui: o que eles acham é de `tests/test_detector_de_marcas.py` e
`tests/test_modelo_de_marcas.py`. O que se afirma é a regra da concordância no caminho, a thread, e que a
marca chega à folha como leitura -- sem virar alteração por gravar -- e de lá à folha da suíte.
"""

from __future__ import annotations

import threading
import unittest
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from unittest import mock

import numpy as np
from ambiente_de_teste import pasta_temporaria
from qt_app import MOTIVO, TEM_PYQT, aplicacao, descartar

from chess_diagram_ocr import marcas_de_casa as mc
from chess_diagram_ocr import opiniao_das_marcas as om
from chess_diagram_ocr.text import caderno, caderno_na_suite, rico
from chess_diagram_ocr.text.pagina import BlocoDeDiagrama, Coluna, PaginaLida

if TEM_PYQT:
    from PyQt6 import sip

    from chess_diagram_ocr.qt import marcas_da_leitura as ml
    from chess_diagram_ocr.qt.painel_de_texto import PainelDeTexto

RECORTE = np.full((80, 80, 3), 230, np.uint8)
DETECTOR = {"c5": mc.X, "d3": mc.ESTRELA_PRETA}
MODELO = {"c5": mc.X, "f6": mc.BOLINHA_BRANCA}
SETA = mc.Traco(mc.SETA, (5.0, 4.0), (7.0, 2.0))


def _detector(_recorte: np.ndarray) -> mc.MarcasDoDiagrama:
    return mc.MarcasDoDiagrama(casas=dict(DETECTOR))


def _modelo(_recorte: np.ndarray) -> dict[str, str]:
    return dict(MODELO)


def _remendar(teste: unittest.TestCase) -> None:
    for modulo, nome, falso in (
        (ml.detector_de_marcas, "sugerir_marcas", _detector),
        (ml.detector_de_tracos, "sugerir_tracos", lambda _recorte: (SETA,)),
    ):
        remendo = mock.patch.object(modulo, nome, falso)
        remendo.start()
        teste.addCleanup(remendo.stop)


@dataclass
class _Lido:
    placement: str
    board_rgb: np.ndarray


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class LeitorDeMarcasTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = aplicacao()
        _remendar(self)

    def test_so_a_concordancia_e_o_recorte_vazio_e_nao_lido(self) -> None:
        lida, vazia = ml.opinioes_dos_recortes([RECORTE, np.zeros((0, 0, 3), np.uint8)], _modelo)
        assert lida is not None
        self.assertEqual(om.concordancia(lida), {"c5": mc.X})
        self.assertIsNone(vazia)

    def test_o_modelo_que_falha_deixa_o_diagrama_sem_leitura(self) -> None:
        def quebrado(_recorte: np.ndarray) -> dict[str, str]:
            raise RuntimeError("pesos estragados")

        self.assertEqual(ml.opinioes_dos_recortes([RECORTE], quebrado), [None])

    def test_o_detector_de_tracos_que_falha_nao_leva_as_casas_junto(self) -> None:
        opinioes = ml.opinioes_dos_recortes([RECORTE], _modelo)
        with mock.patch.object(ml.detector_de_tracos, "sugerir_tracos", side_effect=ValueError("recorte estranho")):
            self.assertEqual(ml.com_os_tracos([RECORTE], opinioes), opinioes)

    def test_a_thread_entrega_pelo_sinal_com_o_livro_que_pediu(self) -> None:
        leitor = ml.LeitorDeMarcas(modelo=lambda: Path("nao-existe.pt"), leitor=_modelo)
        self.addCleanup(descartar, leitor)
        chegou: list[tuple[object, int, object]] = []
        leitor.prontas.connect(lambda livro, pagina, marcas: chegou.append((livro, pagina, marcas)))
        trabalho = leitor.ler("livro", 4, [RECORTE])
        assert trabalho is not None
        trabalho.join(10)
        self.app.processEvents()
        self.assertEqual(chegou, [("livro", 4, [{"c5": mc.X}])])

    def test_os_tracos_vao_na_opiniao_e_nunca_nas_marcas_prontas(self) -> None:
        leitor = ml.LeitorDeMarcas(modelo=lambda: Path("nao-existe.pt"), leitor=_modelo)
        self.addCleanup(descartar, leitor)
        chegou: list[object] = []
        leitor.opinioes.connect(lambda _livro, _pagina, opinioes: chegou.extend(opinioes))
        trabalho = leitor.ler("livro", 4, [RECORTE])
        assert trabalho is not None
        trabalho.join(10)
        self.app.processEvents()
        (opiniao,) = chegou
        assert isinstance(opiniao, om.Opiniao)
        self.assertEqual(opiniao.tracos, (SETA,))
        self.assertEqual(set(opiniao.casas), {"c5", "d3", "f6"}, "ao Resultado vai a união: ali há quem confira")

    def test_sem_o_arquivo_do_modelo_nada_chega(self) -> None:
        leitor = ml.LeitorDeMarcas(modelo=lambda: pasta_temporaria(self) / "nao-existe.pt")
        self.addCleanup(descartar, leitor)
        chegou: list[object] = []
        leitor.prontas.connect(lambda *args: chegou.append(args))
        sugeridas: list[object] = []
        leitor.opinioes.connect(lambda *args: sugeridas.append(args))
        trabalho = leitor.ler("livro", 0, [RECORTE])
        assert trabalho is not None
        trabalho.join(10)
        self.app.processEvents()
        self.assertEqual(chegou, [], "sem a segunda opinião, o detector sozinho não marca a folha")
        self.assertEqual(len(sugeridas), 1, "a sugestão do Resultado não depende do modelo")

    def test_a_aba_que_fecha_no_meio_da_leitura_nao_derruba_a_thread(self) -> None:
        leitor = ml.LeitorDeMarcas(modelo=lambda: Path("nao-existe.pt"), leitor=_modelo)
        comecou, solta = threading.Event(), threading.Event()

        def devagar(_recorte: np.ndarray) -> tuple[mc.Traco, ...]:
            comecou.set()
            solta.wait(10)
            return ()

        with mock.patch.object(ml.detector_de_tracos, "sugerir_tracos", devagar):
            trabalho = leitor.ler("livro", 0, [RECORTE])
            assert trabalho is not None
            self.assertTrue(comecou.wait(10))
            descartar(leitor)
            self.assertTrue(sip.isdeleted(leitor))
            # Quem emite na thread não morre com a aba: emitir no leitor apagado derruba o processo.
            self.assertFalse(sip.isdeleted(leitor._carteiro))
            solta.set()
            trabalho.join(10)  # a exceção na thread reprovaria este teste no `conftest`
        self.assertFalse(trabalho.is_alive())

    def test_pagina_sem_diagrama_nao_abre_thread(self) -> None:
        leitor = ml.LeitorDeMarcas(modelo=lambda: Path("nao-existe.pt"), leitor=_modelo)
        self.addCleanup(descartar, leitor)
        self.assertIsNone(leitor.ler("livro", 0, []))


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class MarcasNaFolhaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = aplicacao()
        _remendar(self)
        self.pasta = pasta_temporaria(self)
        self.livro = self.pasta / "livro.pdf"
        self.livro.write_bytes(b"%PDF-1.7\n" + bytes(range(256)) * 64)
        self.painel = PainelDeTexto(
            dpi=72, pasta_de_rascunhos=self.pasta / "rascunhos", pasta_de_cadernos=self.pasta / "cadernos"
        )
        self.addCleanup(descartar, self.painel)
        self.addCleanup(self.painel.caderno.fechar_caderno)
        self.painel.definir_livro(self.livro, pagina=0)
        # O modelo de verdade não entra no teste: o leitor recebe a resposta fixa.
        self.painel.leitor_de_marcas._leitor = _modelo
        self.painel.leitor_de_marcas._tentado = True

    def pagina(self) -> PaginaLida:
        return PaginaLida(
            documento=str(self.livro), pagina=0, colunas=(Coluna(indice=0, blocos=(BlocoDeDiagrama(indice=0, bbox=(10.0, 10.0, 60.0, 60.0)),)),)
        )

    def ler(self, pagina: int = 0) -> None:
        leitor = self.painel.leitor_de_marcas
        original = leitor.ler
        trabalhos: list[threading.Thread] = []

        def ler_e_guardar(livro: object, folha: int, recortes: Sequence[np.ndarray]) -> threading.Thread | None:
            trabalho = original(livro, folha, recortes)
            if trabalho is not None:
                trabalhos.append(trabalho)
            return trabalho

        with mock.patch.object(leitor, "ler", ler_e_guardar):
            self.painel.definir_leitura_dos_diagramas(pagina, [_Lido("8/8/8/8/8/8/8/K6k", RECORTE)])
        for trabalho in trabalhos:
            trabalho.join(10)
        self.app.processEvents()

    def test_a_marca_chega_a_folha_sem_virar_alteracao_e_vai_a_suite(self) -> None:
        self.painel.mostrar_pagina(self.pagina())
        self.ler()
        assert self.painel._pagina is not None
        self.assertEqual(self.painel._pagina.diagramas[0].placement, "8/8/8/8/8/8/8/K6k")
        self.assertEqual(self.painel._pagina.diagramas[0].marcas, (("c5", mc.X),))
        self.assertFalse(self.painel.tem_alteracoes, "a marca é leitura, não edição")
        (diagrama,) = [p for p in caderno_na_suite.paragrafos_da_folha(self.painel.documento) if p["kind"] == "diagram"]
        self.assertEqual(diagrama["marks"], {"c5": mc.X})

    def test_a_marca_que_chega_antes_espera_a_folha(self) -> None:
        self.ler()
        self.painel.mostrar_pagina(self.pagina())
        assert self.painel._pagina is not None
        self.assertEqual(self.painel._pagina.diagramas[0].marcas, (("c5", mc.X),))

    def test_resposta_de_outro_livro_e_ignorada(self) -> None:
        self.painel.mostrar_pagina(self.pagina())
        self.painel._chegaram_marcas("outro-livro", 0, [{"a1": mc.X}])
        assert self.painel._pagina is not None
        self.assertEqual(self.painel._pagina.diagramas[0].marcas, ())

    # ------------------------------------------------- o que a pessoa anotou no Resultado

    def anotar(self, marcas: mc.MarcasDoDiagrama, *, pagina: int = 0, livro: str | None = None) -> None:
        self.painel.miniaturas.anotar_marcas(livro or str(self.livro), pagina, 0, marcas)

    def bloco(self) -> BlocoDeDiagrama:
        assert self.painel._pagina is not None
        return self.painel._pagina.diagramas[0]

    def test_a_seta_da_pessoa_entra_na_folha_e_nao_tira_o_que_os_leitores_viram(self) -> None:
        self.painel.mostrar_pagina(self.pagina())
        self.ler()
        self.anotar(mc.MarcasDoDiagrama(casas={"d3": mc.CRUZ}, tracos=(SETA,)))
        self.assertEqual(self.bloco().marcas, (("c5", mc.X), ("d3", mc.CRUZ)))
        self.assertEqual(self.bloco().tracos, ((mc.SETA, 5.0, 4.0, 7.0, 2.0),))
        self.assertFalse(self.painel.tem_alteracoes)
        (diagrama,) = [p for p in caderno_na_suite.paragrafos_da_folha(self.painel.documento) if p["kind"] == "diagram"]
        self.assertEqual(diagrama["strokes"], [{"kind": "seta", "from": [5.0, 4.0], "to": [7.0, 2.0]}])

    def test_a_anotacao_vence_a_leitura_que_chega_depois_e_desfazer_a_tira(self) -> None:
        self.painel.mostrar_pagina(self.pagina())
        self.anotar(mc.MarcasDoDiagrama(casas={"c5": mc.ESTRELA_PRETA}, tracos=(SETA,)))
        self.ler()
        self.assertEqual(self.bloco().marcas, (("c5", mc.ESTRELA_PRETA),))
        self.anotar(mc.MarcasDoDiagrama())
        self.assertEqual((self.bloco().marcas, self.bloco().tracos), ((("c5", mc.X),), ()))

    def test_a_anotacao_feita_antes_espera_a_folha(self) -> None:
        self.anotar(mc.MarcasDoDiagrama(tracos=(SETA,)))
        self.painel.mostrar_pagina(self.pagina())
        self.assertEqual(len(self.bloco().tracos), 1)

    def test_outra_contagem_de_diagramas_larga_a_anotacao(self) -> None:
        self.painel.definir_posicoes(0, ["8/8/8/8/8/8/8/8"])
        self.anotar(mc.MarcasDoDiagrama(tracos=(SETA,)))
        self.painel.definir_posicoes(0, ["8/8/8/8/8/8/8/8"] * 2)
        self.painel.mostrar_pagina(self.pagina())
        self.assertEqual(self.bloco().tracos, (), "o diagrama 0 de agora pode ser outro")

    def test_outro_livro_nao_recebe_a_anotacao(self) -> None:
        self.painel.mostrar_pagina(self.pagina())
        self.anotar(mc.MarcasDoDiagrama(tracos=(SETA,)), livro=str(self.pasta / "outro.pdf"))
        self.assertEqual(self.bloco().tracos, ())

    def test_a_folha_ja_corrigida_no_caderno_recebe_a_seta_e_continua_conferida(self) -> None:
        """Quem anota depois de fechar a folha não a reabre só para gravar, e a folha não perde o estado."""
        cad = self.painel.caderno.aberto
        assert cad is not None
        doc = rico.de_pagina(replace(self.pagina(), pagina=3))
        self.assertEqual(cad.gravar(doc, estado=caderno.CONFERIDA, correcoes=2), caderno.GRAVADA)
        self.anotar(mc.MarcasDoDiagrama(casas={"c6": mc.X}, tracos=(SETA,)), pagina=3)
        (folha,) = caderno_na_suite.folhas_para_a_suite(cad)
        (diagrama,) = [p for p in folha["paragraphs"] if p["kind"] == "diagram"]
        self.assertEqual((folha["state"], diagrama["marks"], len(diagrama["strokes"])), (caderno.CONFERIDA, {"c6": mc.X}, 1))
        estado = cad.estado(3)
        assert estado is not None
        self.assertEqual(estado.correcoes, 2)
        self.anotar(mc.MarcasDoDiagrama(), pagina=3)
        guardada = cad.folha(3)
        assert guardada is not None and guardada.origem is not None
        self.assertEqual((guardada.origem.diagramas[0].marcas, guardada.origem.diagramas[0].tracos), ((), ()))

    def test_a_falha_do_disco_e_dita_e_nao_levanta(self) -> None:
        cad = self.painel.caderno.aberto
        assert cad is not None
        cad.gravar(rico.de_pagina(self.pagina()), correcoes=1)
        recados: list[str] = []
        self.painel.estado.connect(recados.append)
        with mock.patch.object(cad, "gravar", side_effect=OSError("disco cheio")):
            self.anotar(mc.MarcasDoDiagrama(tracos=(SETA,)))
        self.assertIn("disco cheio", recados[-1])


if __name__ == "__main__":
    unittest.main()
