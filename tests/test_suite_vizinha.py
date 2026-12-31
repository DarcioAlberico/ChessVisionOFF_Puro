"""A suíte no checkout ao lado entra no caminho da janela, e só quando ele existe."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from ambiente_de_teste import pasta_temporaria

from chess_diagram_ocr import suite_vizinha as sv


class SuiteVizinhaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = pasta_temporaria(self)
        for troca in (
            mock.patch.object(sys, "path", list(sys.path)),
            mock.patch.dict(os.environ),
            mock.patch("importlib.util.find_spec", return_value=None),
        ):
            troca.start()
            self.addCleanup(troca.stop)
        os.environ.pop(sv.ENV_SUITE_DIR, None)

    def _checkout(self, nome: str = sv.PASTA_DA_SUITE) -> Path:
        pacote = self.pasta / nome / "src" / "caissa"
        pacote.mkdir(parents=True)
        (pacote / "__init__.py").write_text("", encoding="utf-8")
        return pacote.parent

    def test_o_checkout_ao_lado_entra_no_fim_do_caminho(self) -> None:
        fonte = self._checkout()
        self.assertEqual(sv.por_ao_alcance(self.pasta), fonte)
        self.assertEqual(sys.path[-1], str(fonte))

    def test_sem_o_checkout_o_caminho_nao_muda(self) -> None:
        antes = list(sys.path)
        self.assertIsNone(sv.por_ao_alcance(self.pasta))
        self.assertEqual(sys.path, antes)

    def test_a_variavel_aponta_outro_lugar_e_vazia_desliga(self) -> None:
        self._checkout()
        outro = self._checkout("outra")
        os.environ[sv.ENV_SUITE_DIR] = str(outro.parent)
        self.assertEqual(sv.por_ao_alcance(self.pasta), outro)
        os.environ[sv.ENV_SUITE_DIR] = ""
        self.assertIsNone(sv.por_ao_alcance(self.pasta))

    def test_suite_ja_importavel_ou_bundle_nao_mexe(self) -> None:
        self._checkout()
        with mock.patch("importlib.util.find_spec", return_value=object()):
            self.assertIsNone(sv.por_ao_alcance(self.pasta))
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertIsNone(sv.por_ao_alcance(self.pasta))

    def test_a_janela_procura_antes_de_ser_importada(self) -> None:
        texto = (Path(__file__).resolve().parents[1] / "app_pyqt.py").read_text(encoding="utf-8")
        main = texto[texto.index("def main()") :]
        self.assertLess(main.index("por_ao_alcance()"), main.index("import JanelaPrincipal"))


class SuiteDesligadaNosTestesTests(unittest.TestCase):
    def test_a_suite_de_testes_nao_procura_o_checkout_ao_lado(self) -> None:
        """O `conftest` a desliga: sem isso o `sys.path` do processo dependia de quem rodou antes."""
        antes = list(sys.path)
        self.assertEqual(os.environ.get(sv.ENV_SUITE_DIR), "")
        self.assertIsNone(sv.por_ao_alcance())
        self.assertEqual(sys.path, antes)


if __name__ == "__main__":
    unittest.main()
