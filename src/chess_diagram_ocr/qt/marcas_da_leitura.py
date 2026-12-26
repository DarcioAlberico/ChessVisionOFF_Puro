"""As marcas impressas nos diagramas de uma página, lidas do recorte numa thread.

Quando a leitura dos diagramas chega à aba Texto, cada recorte passa pelo detector clássico e pelo modelo
de marcas (`opiniao_das_marcas`), e a folha guarda **o que os dois disseram juntos** (`concordancia`): é
dela que as marcas vão ao EPUB/DOCX da suíte, e ali não há quem confira.

**Numa thread, e não na leitura dos diagramas.** O `service.py` está no fecho de medição (S-218): pôr as
marcas lá dentro venceria os relatórios de campo por uma leitura que eles não medem. E não na thread da
janela: são ~50 ms por diagrama, e uma página de finais tem seis.

**Sem `models/marcas.pt`, nada vai à folha.** Sem a segunda opinião não há concordância, e o detector
sozinho não põe marca no livro publicado.

**O Resultado recebe mais** (`opinioes`): tudo o que cada leitor viu, com as setas, retas e molduras do
`detector_de_tracos`. Ali há quem confira: a sugestão aparece em fantasma, e só o que a pessoa aceita vira
anotação e vai à folha. Sai depois de `prontas`, porque procurar traço leva ~0,3 s por diagrama.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal

from chess_diagram_ocr import detector_de_marcas, detector_de_tracos
from chess_diagram_ocr import opiniao_das_marcas as om

__all__ = ["LeitorDeMarcas", "com_os_tracos", "opinioes_dos_recortes"]

logger = logging.getLogger(__name__)

Leitor = Callable[[np.ndarray], dict[str, str]]


def opinioes_dos_recortes(recortes: Sequence[np.ndarray], leitor: Leitor | None) -> list[om.Opiniao | None]:
    """O que os leitores viram em cada recorte, na ordem. `None` no recorte vazio ou que um deles não leu.

    `leitor=None` é o modelo ausente: a opinião é só a do detector, e a `concordancia` dela é `None`.
    """
    saida: list[om.Opiniao | None] = []
    for recorte in recortes:
        if recorte is None or getattr(recorte, "size", 0) == 0:
            saida.append(None)
            continue
        try:
            do_detector = detector_de_marcas.sugerir_marcas(recorte).casas
            saida.append(om.juntar(do_detector, None if leitor is None else leitor(recorte)))
        except (RuntimeError, ValueError, cv2.error) as exc:
            logger.warning("Marcas não lidas num diagrama: %s", exc)
            saida.append(None)
    return saida


def com_os_tracos(
    recortes: Sequence[np.ndarray], opinioes: Sequence[om.Opiniao | None]
) -> list[om.Opiniao | None]:
    """As mesmas opiniões com os traços de cada recorte. O recorte que o detector recusa fica sem traço."""
    saida: list[om.Opiniao | None] = []
    for recorte, opiniao in zip(recortes, opinioes, strict=True):
        if opiniao is not None:
            try:
                opiniao = replace(opiniao, tracos=detector_de_tracos.sugerir_tracos(recorte))
            except (RuntimeError, ValueError, cv2.error) as exc:
                logger.warning("Traços não lidos num diagrama: %s", exc)
        saida.append(opiniao)
    return saida


class _Carteiro(QObject):
    """Quem emite de dentro da thread, no lugar do leitor.

    O leitor é filho da aba, e a janela o apaga quando fecha: emitir nele naquele instante é ler memória já
    liberada, e o processo cai sem exceção que se possa pegar (foi o `access violation` do PR #84). Este não
    tem pai, e a thread o segura até acabar. Leitor apagado, o Qt desfaz a ligação e o aviso não chega a ninguém.
    """

    prontas = pyqtSignal(object, int, object)
    opinioes = pyqtSignal(object, int, object)


class LeitorDeMarcas(QObject):
    """Lê as marcas dos recortes de uma página numa thread e as entrega por `prontas(livro, página, marcas)`,
    e depois, com os traços, por `opinioes(livro, página, opiniões)`.

    `livro` é a chave que quem pediu passou, devolvida como veio: a resposta pode chegar depois de a
    pessoa trocar de livro, e quem a recebe compara antes de aplicar.
    """

    prontas = pyqtSignal(object, int, object)
    opinioes = pyqtSignal(object, int, object)

    def __init__(
        self, parent: QObject | None = None, *, modelo: Callable[[], Path], leitor: Leitor | None = None
    ) -> None:
        super().__init__(parent)
        self._modelo = modelo
        self._leitor = leitor
        self._tentado = leitor is not None
        self._trava = threading.Lock()
        self._carteiro = _Carteiro()
        self._carteiro.prontas.connect(self.prontas)
        self._carteiro.opinioes.connect(self.opinioes)

    def _leitor_carregado(self) -> Leitor | None:
        with self._trava:
            if self._tentado:
                return self._leitor
            self._tentado = True
            caminho = Path(self._modelo())
            if not caminho.exists():
                logger.info("Sem %s: as marcas dos diagramas não são lidas.", caminho)
                return None
            try:
                from chess_diagram_ocr.modelo_de_marcas import leitor_de_marcas

                self._leitor = leitor_de_marcas(caminho)
            except (OSError, RuntimeError, ValueError) as exc:
                logger.warning("Modelo de marcas não carregado (%s): %s", caminho, exc)
            return self._leitor

    def esquecer(self) -> None:
        """Esquece o modelo carregado: a próxima página relê o arquivo. É o que vem depois de instalar outro."""
        with self._trava:
            self._leitor = None
            self._tentado = False

    def ler(self, livro: object, pagina: int, recortes: Sequence[np.ndarray]) -> threading.Thread | None:
        """Começa a leitura e devolve a thread (para o teste esperar). Página sem diagrama não lê nada."""
        if not recortes:
            return None
        trabalho = threading.Thread(
            target=self._trabalho, args=(livro, int(pagina), list(recortes)), name="marcas-dos-diagramas", daemon=True
        )
        trabalho.start()
        return trabalho

    def _trabalho(self, livro: object, pagina: int, recortes: list[np.ndarray]) -> None:
        leitor = self._leitor_carregado()
        lidas = opinioes_dos_recortes(recortes, leitor)
        if leitor is not None:
            self._carteiro.prontas.emit(livro, pagina, [None if o is None else om.concordancia(o) for o in lidas])
        self._carteiro.opinioes.emit(livro, pagina, com_os_tracos(recortes, lidas))
