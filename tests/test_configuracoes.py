"""`ui/configuracoes.py` e `qt/dialogo_de_configuracoes.py`: a janela *Configurações…*.

A metade pura cobra o contrato da tabela contra `settings.Settings` -- todo campo declarado
existe, todo campo do dataclass tem lugar declarado --, e é o que impede uma preferência nova
de nascer sem controle. A metade Qt cobra que a janela leia e devolva um `Settings` fiel, que
*Restaurar padrões* volte à fábrica e que *Salvar* entregue o que está na tela a quem grava.
"""

from __future__ import annotations

import dataclasses
import json
import unittest
from pathlib import Path
from unittest import mock

from ambiente_de_teste import pasta_temporaria
from qt_app import MOTIVO, TEM_PYQT, aplicacao, descartar

from chess_diagram_ocr import settings as preferencias
from chess_diagram_ocr.arquivo_do_dono import Lida
from chess_diagram_ocr.ui import configuracoes
from chess_diagram_ocr.ui.pedido_de_treino import TrainingRequest, pedido_de_treino

if TEM_PYQT:
    from chess_diagram_ocr.qt.dialogo_de_configuracoes import DialogoDeConfiguracoes


RAIZ_DO_PACOTE = Path(preferencias.__file__).resolve().parent


def _secoes_lidas_pela_interface() -> set[str]:
    """As seções de `Settings` que algum módulo de `qt/` ou `ui/` lê como atributo (S-882).

    O diálogo de configurações fica de fora: ele lê e grava todas, e é justamente o que não
    conta como uso. Um atributo sobre um nome importado como módulo também não conta.
    """
    import ast

    secoes = {campo.name for campo in dataclasses.fields(preferencias.Settings)}
    lidas: set[str] = set()
    for pasta in ("qt", "ui"):
        for arquivo in sorted((RAIZ_DO_PACOTE / pasta).glob("*.py")):
            if arquivo.name == "dialogo_de_configuracoes.py":
                continue
            arvore = ast.parse(arquivo.read_bytes().decode("utf-8"))
            modulos = {
                (apelido.asname or apelido.name).split(".")[0]
                for no in ast.walk(arvore) if isinstance(no, ast.Import)
                for apelido in no.names
            }
            for no in ast.walk(arvore):
                if not (isinstance(no, ast.Attribute) and no.attr in secoes):
                    continue
                if isinstance(no.value, ast.Name) and no.value.id in modulos:
                    continue
                lidas.add(no.attr)
    return lidas


class TabelaTests(unittest.TestCase):
    """A declaração e o dataclass dizem a mesma coisa."""

    def test_todo_campo_declarado_existe_em_settings(self) -> None:
        padrao = preferencias.Settings()
        for campo in configuracoes.CAMPOS:
            with self.subTest(campo=campo.chave):
                configuracoes.ler(padrao, campo)  # AttributeError se a tabela mentir

    def test_todo_campo_de_settings_tem_lugar_declarado(self) -> None:
        declarados = {campo.chave for campo in configuracoes.CAMPOS} | set(configuracoes.FORA_DA_JANELA)
        existentes = {
            f"{secao.name}.{campo.name}"
            for secao in dataclasses.fields(preferencias.Settings)
            for campo in dataclasses.fields(getattr(preferencias.Settings(), secao.name))
        }
        self.assertEqual(existentes - declarados, set(), "preferência sem lugar na janela")
        self.assertEqual(declarados - existentes, set(), "declaração sem campo no dataclass")

    def test_toda_secao_dos_campos_tem_aba(self) -> None:
        abas = {secao for secao, _titulo in configuracoes.ABAS}
        for campo in configuracoes.CAMPOS:
            self.assertIn(campo.secao, abas, campo.chave)

    def test_todo_campo_da_janela_tem_quem_o_leia(self) -> None:
        """S-882: a janela oferecia «Segunda opinião remota», o endereço e o tempo limite, e
        nenhum módulo da interface lia a seção `remote_fen` -- o recurso não existe, e o diálogo
        o prometia. Todo campo da janela tem de ter a sua seção lida por `qt/` ou `ui/`.

        A leitura é a do `Settings`: o atributo `.secao` sobre algo que não é um módulo importado
        (`chess.engine.Mate` não é ler a seção `engine`). É por seção e não por campo -- quem lê
        a seção a entrega inteira a quem usa (`build_local_provider(...local_reader)`).
        """
        lidas = _secoes_lidas_pela_interface()
        sem_leitor = [campo.chave for campo in configuracoes.CAMPOS if campo.secao not in lidas]
        self.assertEqual(sem_leitor, [], "campo na janela sem ninguém que o leia")

    def test_a_guarda_dos_leitores_acha_o_que_existe(self) -> None:
        """A guarda não é vácua: as seções de fato lidas aparecem, e a que ninguém lê, não."""
        lidas = _secoes_lidas_pela_interface()
        self.assertLessEqual({"training", "recognition", "ocr", "engine", "local_reader"}, lidas)
        self.assertNotIn("remote_fen", lidas)

    def test_trocar_devolve_um_settings_novo_e_nao_toca_no_antigo(self) -> None:
        antigo = preferencias.Settings()
        novo = configuracoes.trocar(antigo, {"training.epochs": 30, "ocr.languages": ("pt",)})
        self.assertEqual(novo.training.epochs, 30)
        self.assertEqual(novo.ocr.languages, ("pt",))
        self.assertEqual(antigo.training.epochs, 8)
        self.assertEqual(novo.engine, antigo.engine)


def _par_de_glifos(caso: unittest.TestCase) -> tuple[Path, Path]:
    """`(pesos, metadado)` da mesma rodada, de brinquedo: a conferência é por hash, sem `torch`."""
    from chess_diagram_ocr.text import modelo

    pasta = pasta_temporaria(caso)
    pesos = pasta / "meu_classificador.pt"
    pesos.write_bytes(b"pesos de caractere")
    meta = pasta / "char_meta.json"
    meta.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "idx_to_char": {"0": "a", "1": "b"},
                "num_classes": 2,
                "temperatura": 2.0,
                "modelo_sha256": modelo.impressao_do_arquivo(pesos),
                "classes_sha256": modelo.impressao_das_classes({0: "a", 1: "b"}),
                "treinado_em": "2026-01-01T00:00:00",
            }
        ),
        encoding="utf-8",
    )
    alvo = mock.patch.object(modelo, "CAMINHO_PADRAO_META", meta)
    alvo.start()
    caso.addCleanup(alvo.stop)
    return pesos, meta


class RecusaTests(unittest.TestCase):
    """O que a janela não grava como está (2026-11-22).

    O campo «Modelo de glifos» aceitava qualquer `.pt`: o classificador de peças do diagrama foi
    gravado nele, e o erro só apareceu na primeira folha lida.
    """

    def test_os_padroes_de_fabrica_gravam(self) -> None:
        self.assertIsNone(configuracoes.recusa(preferencias.Settings()))

    def test_o_pt_da_rodada_do_metadado_grava(self) -> None:
        pesos, _meta = _par_de_glifos(self)
        configuracao = configuracoes.trocar(preferencias.Settings(), {"ocr.glyph_model": str(pesos)})
        self.assertIsNone(configuracoes.recusa(configuracao))

    def test_o_pt_de_outro_modelo_e_recusado_e_diz_como_voltar_ao_de_fabrica(self) -> None:
        _par_de_glifos(self)
        pecas = pasta_temporaria(self) / "piece_classifier.pt"
        pecas.write_bytes(b"pesos do classificador de pecas")
        configuracao = configuracoes.trocar(preferencias.Settings(), {"ocr.glyph_model": str(pecas)})
        recusado = configuracoes.recusa(configuracao)
        assert recusado is not None
        campo, motivo = recusado
        self.assertEqual(campo.chave, "ocr.glyph_model")
        self.assertIn("piece_classifier.pt", motivo)
        self.assertIn("vazio", motivo)

    def test_toda_conferencia_e_de_um_campo_da_janela(self) -> None:
        chaves = {campo.chave for campo in configuracoes.CAMPOS}
        self.assertTrue(configuracoes.CONFERENCIAS, "a tabela de conferências ficou vazia")
        self.assertLessEqual(set(configuracoes.CONFERENCIAS), chaves)


class TreinoTests(unittest.TestCase):
    """As seções novas viajam pelo arquivo e o pedido de treino as lê."""

    def test_round_trip_e_padroes_de_fabrica(self) -> None:
        caminho = pasta_temporaria(self) / "settings.json"
        gravado = configuracoes.trocar(
            preferencias.Settings(),
            {"training.epochs": 25, "training.ocr_iterations": 4000, "recognition.dpi": 300},
        )
        preferencias.save_settings(Lida(preferencias.ConfiguracaoDoArquivo(gravado), caminho))
        lido = preferencias.load_settings(caminho, env={})
        self.assertEqual(lido.training.epochs, 25)
        self.assertEqual(lido.training.ocr_iterations, 4000)
        self.assertEqual(lido.recognition.dpi, 300)
        # Um arquivo antigo, sem as seções, treina como sempre treinou.
        caminho.write_text(json.dumps({"version": 1, "engine": {"threads": 2}}), encoding="utf-8")
        antigo = preferencias.load_settings(caminho, env={})
        self.assertEqual(antigo.training, preferencias.TrainingSettings())
        self.assertEqual(antigo.recognition, preferencias.RecognitionSettings())
        self.assertEqual(antigo.engine.threads, 2)

    def test_valores_absurdos_caem_na_faixa(self) -> None:
        treino = preferencias.TrainingSettings.from_dict({"epochs": 0, "ocr_negatives": -5})
        self.assertEqual((treino.epochs, treino.ocr_negatives), (1, 0))
        rec = preferencias.RecognitionSettings.from_dict({"dpi": "muito", "max_boards": 999})
        self.assertEqual((rec.dpi, rec.max_boards), (220, 64))

    def test_o_pedido_de_treino_le_o_arquivo(self) -> None:
        caminho = pasta_temporaria(self) / "settings.json"
        preferencias.save_settings(
            Lida(
                preferencias.ConfiguracaoDoArquivo(
                    configuracoes.trocar(preferencias.Settings(), {"training.epochs": 3, "training.lr": 0.01})
                ),
                caminho,
            )
        )
        original = preferencias.DEFAULT_SETTINGS_PATH
        preferencias.DEFAULT_SETTINGS_PATH = caminho
        try:
            pedido = pedido_de_treino(Path("l.csv"), Path("s"), None, model_path=Path("m.pt"))
            # C4/S-839: sem checkpoint no disco não há regime a continuar.
            self.assertIsNone(pedido.augment)
        finally:
            preferencias.DEFAULT_SETTINGS_PATH = original
        self.assertEqual((pedido.epochs, pedido.lr, pedido.batch_size), (3, 0.01, 16))

    def test_dpi_e_max_boards_releem_quando_o_arquivo_muda(self) -> None:
        caminho = pasta_temporaria(self) / "settings.json"
        preferencias.save_settings(Lida(preferencias.ConfiguracaoDoArquivo(configuracoes.trocar(preferencias.Settings(), {"recognition.dpi": 150})), caminho))
        self.assertEqual(configuracoes.reconhecimento(caminho).dpi, 150)
        preferencias.save_settings(Lida(preferencias.ConfiguracaoDoArquivo(configuracoes.trocar(preferencias.Settings(), {"recognition.dpi": 400})), caminho))
        self.assertEqual(configuracoes.reconhecimento(caminho).dpi, 400)


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class DialogoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = aplicacao()

    def test_um_controle_nomeado_por_campo_e_uma_aba_por_secao(self) -> None:
        dialogo = DialogoDeConfiguracoes()
        try:
            self.assertEqual(dialogo.abas.count(), len(configuracoes.ABAS))
            for campo in configuracoes.CAMPOS:
                controle = dialogo._controles[campo.chave]
                self.assertEqual(controle.accessibleName(), campo.rotulo, campo.chave)
        finally:
            descartar(dialogo)

    def test_le_e_devolve_o_mesmo_settings(self) -> None:
        entrada = configuracoes.trocar(
            preferencias.Settings(),
            {
                "training.epochs": 12,
                "training.lr": 0.0005,
                "ocr.enabled": True,
                "ocr.engine": "tesseract",
                "ocr.languages": ("pt", "ru"),
                "engine.path": "C:/motores/stockfish.exe",
                "remote_fen.endpoint": "https://exemplo.test/predict",
            },
        )
        dialogo = DialogoDeConfiguracoes(configuracao=entrada)
        try:
            self.assertEqual(dialogo.valores(), entrada)
        finally:
            descartar(dialogo)

    def test_restaurar_padroes_volta_a_fabrica_e_salvar_entrega_a_tela(self) -> None:
        entrada = configuracoes.trocar(preferencias.Settings(), {"training.epochs": 40})
        recebido: list[preferencias.Settings] = []
        dialogo = DialogoDeConfiguracoes(configuracao=entrada, ao_salvar=recebido.append)
        try:
            dialogo.btn_padroes.click()
            self.assertEqual(dialogo.valores().training.epochs, 8)
            dialogo._controles["training.epochs"].setValue(21)
            dialogo.btn_salvar.click()
            self.assertEqual([s.training.epochs for s in recebido], [21])
        finally:
            descartar(dialogo)

    def test_settings_que_nao_le_abre_com_salvar_desligado_e_nao_e_gravado(self) -> None:
        """**A leitura travada (S-812)**, pela porta do menu: o diálogo diz por que não grava, e nem
        um `accept` forçado (o Enter) escreve os padrões por cima do arquivo da pessoa."""
        from chess_diagram_ocr.qt import dialogo_de_configuracoes

        caminho = pasta_temporaria(self) / "settings.json"
        original = b'{"remote_fen": {"endpoint": "https://meu/fen", "enabled": true},}'
        caminho.write_bytes(original)
        vistos: list[tuple[bool, str]] = []

        def exec_(dialogo: DialogoDeConfiguracoes) -> int:
            vistos.append((dialogo.btn_salvar.isEnabled(), dialogo.lbl_onde.text()))
            dialogo.accept()
            return 1

        with (
            mock.patch.object(preferencias, "DEFAULT_SETTINGS_PATH", caminho),
            mock.patch.object(DialogoDeConfiguracoes, "exec", exec_),
        ):
            descartar(dialogo_de_configuracoes.abrir(None))
        self.assertEqual(original, caminho.read_bytes())
        [(salvar_ligado, frase)] = vistos
        self.assertFalse(salvar_ligado)
        self.assertIn("settings.json não pôde ser lido", frase)

    def test_cancelar_nao_grava(self) -> None:
        recebido: list[preferencias.Settings] = []
        dialogo = DialogoDeConfiguracoes(ao_salvar=recebido.append)
        try:
            dialogo._controles["training.epochs"].setValue(99)
            dialogo.btn_cancelar.click()
            self.assertEqual(recebido, [])
        finally:
            descartar(dialogo)

    def test_salvar_recusa_o_pt_de_outro_modelo_mostra_o_motivo_e_fica_aberta(self) -> None:
        """O caso de 2026-11-22: o `piece_classifier.pt` no campo «Modelo de glifos»."""
        _par_de_glifos(self)
        pecas = pasta_temporaria(self) / "piece_classifier.pt"
        pecas.write_bytes(b"pesos do classificador de pecas")
        entrada = configuracoes.trocar(preferencias.Settings(), {"ocr.glyph_model": str(pecas)})
        recebido: list[preferencias.Settings] = []
        dialogo = DialogoDeConfiguracoes(configuracao=entrada, ao_salvar=recebido.append)
        try:
            self.assertTrue(dialogo.lbl_recusa.isHidden(), "o motivo aparece antes de Salvar")
            dialogo.abas.setCurrentIndex(0)
            dialogo.btn_salvar.click()
            self.assertEqual(recebido, [])
            self.assertNotEqual(dialogo.result(), dialogo.DialogCode.Accepted)
            self.assertFalse(dialogo.lbl_recusa.isHidden())
            self.assertIn("piece_classifier.pt", dialogo.lbl_recusa.text())
            secoes = [secao for secao, _titulo in configuracoes.ABAS]
            self.assertEqual(dialogo.abas.currentIndex(), secoes.index("ocr"))

            dialogo._controles["ocr.glyph_model"].definir("")
            dialogo.btn_salvar.click()
            self.assertEqual([s.ocr.glyph_model for s in recebido], [""])
            self.assertTrue(dialogo.lbl_recusa.isHidden())
        finally:
            descartar(dialogo)


if __name__ == "__main__":
    unittest.main()


class RegimeDeAumentoTests(unittest.TestCase):
    """C4 do ciclo 2: a janela retreina no regime que produziu o checkpoint de produção."""

    def _pedido(self, pasta: Path, modelo: Path) -> TrainingRequest:
        original = preferencias.DEFAULT_SETTINGS_PATH
        preferencias.DEFAULT_SETTINGS_PATH = pasta / "settings.json"
        try:
            return pedido_de_treino(Path("l.csv"), Path("s"), None, model_path=modelo)
        finally:
            preferencias.DEFAULT_SETTINGS_PATH = original

    def test_o_pedido_le_o_regime_do_checkpoint(self) -> None:
        import tempfile

        import torch

        from chess_diagram_ocr.augment import AugmentConfig
        from chess_diagram_ocr.checkpoint import save_checkpoint

        with tempfile.TemporaryDirectory() as tmp:
            modelo = Path(tmp) / "m.pt"
            save_checkpoint(modelo, {"w": torch.zeros(1)}, metadata={"augment_version": "augmhsp"})
            with self.assertLogs("chess_diagram_ocr.augment", "WARNING"):
                pedido = self._pedido(Path(tmp), modelo)
            self.assertEqual(pedido.augment, AugmentConfig(hflip=0.5, hatch=0.30, speckle=0.25, paper=0.30))

    def test_o_pedido_recusa_checkpoint_truncado(self) -> None:
        """S-839: era `aug0`, e o retreino rodava no genérico por cima de um modelo que não era."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            modelo = Path(tmp) / "m.pt"
            modelo.write_bytes(b"PK truncado")
            with self.assertRaises(ValueError):
                self._pedido(Path(tmp), modelo)
