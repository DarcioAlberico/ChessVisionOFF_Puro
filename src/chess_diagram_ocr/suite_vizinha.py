"""Põe a suíte Caïssa ao alcance da janela quando ela é um checkout na pasta ao lado.

**O defeito (2026-12-27).** *Exportar o livro para EPUB…*, *Importar livro* e as abas emprestadas só
existem com o pacote `caissa` importável, e num checkout ninguém o punha no caminho: o `app_pyqt.py`
de todo dia abria com os itens cinza, e as posições corrigidas esperavam uma janela que a pessoa não
tinha como abrir sem montar um `PYTHONPATH` à mão.

Quem chama é o ponto de entrada, e não o pacote: a suíte de testes e os comandos continuam sem ela, e
no bundle ela já vem dentro. O caminho entra **no fim** do `sys.path`, para não encobrir nada daqui.
"""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
from pathlib import Path

from .config import PROJECT_ROOT

__all__ = ["ENV_SUITE_DIR", "PASTA_DA_SUITE", "por_ao_alcance"]

logger = logging.getLogger(__name__)

ENV_SUITE_DIR = "CVOFF_SUITE_DIR"
"""O checkout da suíte, quando ele não está ao lado deste. Vazia é "não procure"."""

PASTA_DA_SUITE = "Suite_de_Edicao_de_Xadrez"


def por_ao_alcance(vizinhanca: Path = PROJECT_ROOT.parent) -> Path | None:
    """Acrescenta o `src/` da suíte ao caminho. Devolve-o, ou `None` se nada foi preciso ou achado."""
    if getattr(sys, "frozen", False) or importlib.util.find_spec("caissa") is not None:
        return None
    pedida = os.environ.get(ENV_SUITE_DIR)
    if pedida is not None and not pedida.strip():
        return None
    fonte = (Path(pedida.strip()) if pedida else vizinhanca / PASTA_DA_SUITE) / "src"
    if not (fonte / "caissa" / "__init__.py").is_file():
        logger.info("suíte Caïssa não encontrada em %s; a janela abre sem ela.", fonte.parent)
        return None
    sys.path.append(str(fonte))
    logger.info("suíte Caïssa ao alcance, de %s.", fonte.parent)
    return fonte
