"""O painel "Resultado": o editor de diagramas reconhecidos, no Qt (S-31/S-49/S-503).

**O que ele é.** O lugar onde se conserta o que o OCR leu -- o tabuleiro editável da S-20, o
painel de legalidade da S-21, o histórico por diagrama da S-229 e a gravação da amostra. É o
porte de `ui/result_panel.py`, e a comparação de tamanho diz o que a migração de fato é: **1.402
linhas lá, e nem um terço aqui.** A diferença não é código omitido; é o que já estava fora do Tk
e agora é chamado em vez de reescrito.

O que este arquivo **não** escreve, porque já existe e é puro:

- `ui/editor_model.DiagramEditorModel` -- as três listas paralelas, o vínculo e, sobretudo,
  `save_target()`: se `Ctrl+S` grava amostra nova ou regrava a linha existente. É a regra mais
  delicada da interface (S-49), e os dois frontends a obedecem.
- `ui/historico.Historico` -- a pilha de desfazer, **por diagrama** (S-229).
- `ui/legality.explain_position` -- o problema em pt-BR e as casas culpadas.
- `ui/board_edit` e `ui/board_model` -- as operações sobre o campo de peças e a máquina de
  estados do tabuleiro, já usadas por `qt/tabuleiro_editavel.py`.
- `ui/comandos`, `ui/strings`, `ui/estilos`, `ui/espaco` -- rótulo, papel e espaço.

**Por que ele é um widget e não parte da janela.** Era parte dela: `qt/janela.py` tinha a lista, o
tabuleiro, a FEN e o salvar embutidos, e foi assim que a gravação chegou na S-502. Isso não
escala pela mesma razão que fez a S-31 tirar o editor do `ChessOcrTkApp`: com o estado do PDF, o
do editor e o do estudo no mesmo objeto, um método de navegação de página mexe no que está sendo
editado sem que nada diga. A janela passa a conversar com este painel por sinal.

**O recorte ao lado do tabuleiro (OCR_UI passo 13, U1).** O lado direito da janela é a página
inteira; para conferir uma casa a pessoa achava o diagrama nela, dava zoom e voltava. Desde o
passo 13 o diagrama como o classificador o leu (`board_rgb`) fica ampliado ao lado do tabuleiro,
num divisor; a casa sob o ponteiro e a selecionada se espelham nos dois, a dica de qualquer casa
diz as três leituras e a margem, e um clique no recorte é um clique no tabuleiro
(`TabuleiroEditavel.pressionar`: pinta com pincel, seleciona sem). A regra é de
`ui/recorte_do_diagrama.py`; a pintura, de `qt/painel_de_recorte.py`. A tinta de incerteza passou
a ser **por margem** e ligada por padrão -- a caixa virou «Esconder incerteza».

**As quatro origens estão aqui (S-505).** Página de PDF (`carregar_pagina`), item da fila de
revisão (`carregar_item_de_revisao`), amostra do dataset (`carregar_amostra`) e imagem avulsa
(`carregar_avulsos`). Cada uma declara o seu vínculo, e é o vínculo que impede `Ctrl+S` de gravar
pelo caminho errado: a amostra do dataset **regrava a linha** em vez de criar uma segunda com o
rótulo velho ao lado do novo -- ver `salvar_atual` e `ui/editor_model.save_target()`.
"""

from __future__ import annotations

import logging
import weakref
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from chess_diagram_ocr import marcas_de_casa as mc
from chess_diagram_ocr import opiniao_das_marcas as om
from chess_diagram_ocr.config import DEFAULT_DPI, DEFAULT_MAX_BOARDS
from chess_diagram_ocr.fen_utils import is_valid_fen, square_name
from chess_diagram_ocr.qt import atalhos as qt_atalhos
from chess_diagram_ocr.qt import decisoes_de_diagrama, dialogos, tema
from chess_diagram_ocr.qt import icones as qt_icones
from chess_diagram_ocr.qt.atalhos import sequencia_qt
from chess_diagram_ocr.qt.barra import BarraFluida
from chess_diagram_ocr.qt.dica import DicaEmDesabilitado, dica_em
from chess_diagram_ocr.qt.painel_de_recorte import PainelDeRecorte
from chess_diagram_ocr.qt.paleta_de_marcas import PaletaDeMarcas
from chess_diagram_ocr.qt.paleta_de_pecas import PaletaDePecas
from chess_diagram_ocr.qt.rotulo import CampoQueAvisaQueContinua
from chess_diagram_ocr.qt.tabuleiro_de_marcas import TabuleiroDeMarcas
from chess_diagram_ocr.semantics import compose_fen
from chess_diagram_ocr.service import OcrService, RecognitionOrigin, RecognizedDiagram
from chess_diagram_ocr.ui import (
    atalhos,
    barra_do_resultado,
    board_edit,
    comandos,
    espaco,
    estilos,
    formato,
    strings,
    tipografia,
    tokens,
)
from chess_diagram_ocr.ui import recorte_do_diagrama as regra_do_recorte
from chess_diagram_ocr.ui.editor_model import DiagramEditorModel, EditorBinding, SaveKind, SaveTarget
from chess_diagram_ocr.ui.historico import Historico
from chess_diagram_ocr.ui.legality import ILLEGAL_SAVE_TITLE, explain_position, illegal_save_question
from chess_diagram_ocr.ui.livros import ChaveDoLivro, chave_do_livro
from chess_diagram_ocr.ui.marcas_do_editor import EstadoComMarcas, MarcasDoEditor
from chess_diagram_ocr.ui.page_results import (
    PageOcrParams,
    PageResults,
    PageResultsCache,
    PageSwitch,
    decide_page_switch,
)
from chess_diagram_ocr.ui.sala_declarada import posicao_de_estudo

logger = logging.getLogger(__name__)

__all__ = ["MENSAGEM_VAZIA", "PainelDeResultado"]

MENSAGEM_VAZIA = strings.sem_orfa(
    "Nenhum diagrama aberto. Clique num diagrama marcado da página, "
    f"ou use {strings.ASPA_ABRE}{comandos.rotulo_de_botao('ler_pagina')}{strings.ASPA_FECHA} "
    "para ler a página inteira."
)
"""O mesmo texto de `ui/result_panel.MENSAGEM_VAZIA`, com o nome do botão desta janela.

**O nome vem do catálogo, e o literal que estava aqui apontava para um botão inexistente**
(F9-C5, §7 defeito 1). A frase mandava usar *"Ler página"*, e a sonda dos controles visíveis
devolve **0** nas duas peles -- 0 por `text()`, 0 por `accessibleName()`, 0 por `toolTip()`, 0
no menu. Estado vazio sem orientação é defeito da carta §3.3; orientação que aponta para o
lugar errado é pior, porque o usuário procura e não acha.

**É o `rotulo_de_botao`, e a frase só é honesta porque o botão passou a desenhá-lo** (F9-C7,
§3). O ciclo 6 citou este nome e o pôs na **dica** do botão só-de-ícone da pele clássica -- e o
crítico do ciclo 7 mediu o resultado: *"OCR todos diagramas"* desenhado por **zero** controles
visíveis na pele padrão, nas três larguras, com `OCR melhor diagrama` -- `ler_melhor`, **outro
comando** -- em azul a 40 px. A frase não deixou de orientar; passou a orientar para o controle
errado. Uma dica não é a tela.

Hoje o nome está desenhado em toda pele registrada, e a frase cita o que está desenhado: onde o
cromo da pele não escreve o nome, a barra do visor escreve
(`qt/painel_do_pdf.PainelDoPdf.nomear_o_que_o_cromo_nao_desenha`). Derivada, ela não volta a
divergir: renomear o comando renomeia a frase, e `tests/test_qt_janela.EstadoVazioNaTelaTests`
cobra o cruzamento contra o `text()` -- e **só** contra o `text()` -- de um controle visível, em
cada pele e nas três larguras.

**O estado vazio é um item, e não zelo** (S-170): sem ele o painel abre com um tabuleiro na
posição inicial e o campo de FEN vazio -- parece um diagrama reconhecido, e quem clicasse em
"Salvar" gravaria a posição inicial no `labels.csv` como se fosse leitura de uma página."""

MOTIVO_LEITURA_EM_CURSO = "Gravar espera a leitura terminar: a amostra seria de uma página que está sendo substituída."
MOTIVO_PAINEL_TRANCADO = "Gravar espera a operação em andamento terminar: ela usa o dataset."
MOTIVO_SEM_DIAGRAMA = "Não há diagrama aberto."
MOTIVO_SEM_DESFAZER = "Não há mudança anterior neste diagrama."
MOTIVO_SEM_REFAZER = "Não há o que refazer: nada foi desfeito."
MOTIVO_SEM_LANCE = (
    "O número do lance da legenda impressa, para a exportação. Fica cinza quando o diagrama "
    "não veio de uma página do livro -- uma imagem solta não tem onde gravá-lo."
)
"""As três razões de um botão estar cinza, ditas na dica -- a regra da S-165, que achou treze
botões cinzas e mudos. As duas do histórico são diferentes entre si, e quem olha precisa saber
qual é a sua: sem diagrama não há posição nenhuma; com diagrama e pilha vazia, não há mudança
anterior **neste** diagrama, que é a consequência de a pilha ser por diagrama."""

ALTURA_MAXIMA_DA_LISTA = 140
"""Cinco linhas. A página mais cheia do acervo tem nove diagramas, e a lista rola."""

ESTICAMENTO_DO_CANVAS = 12
"""Quanto da folga vertical do painel vai para o tabuleiro, contra o `1` do rótulo de detalhes.

**Era `3`, e o `1` do outro lado valia 212 px de nada no pé da aba** (F9-C6, item 6). Ver o
comentário em `_montar`: o tabuleiro é limitado pela altura, então a folga que ia para o rótulo
saía do lado do quadrado -- e voltava como vazio à direita da paleta."""


def _casas_a_conferir(item: RecognizedDiagram, tinta: Any, placement: str) -> tuple[int, ...]:
    """A ordem do `Tab` (C8): âmbar por margem, senão incertas, senão ocupadas por confiança."""
    probs = getattr(item, "probs", None)
    if tinta.casas:
        if probs is not None:
            return tuple(sorted(tinta.casas, key=lambda c: regra_do_recorte.margem(probs, c)))
        return tuple(tinta.casas)
    corrigidas = set(board_edit.differing_squares(item.placement, placement))
    if incertas := tuple(int(c) for c in item.uncertain_squares if int(c) not in corrigidas):
        return incertas
    confiancas = list(item.square_confidences) or [1.0] * 64
    ocupadas = [c for c in range(64) if board_edit.piece_at(placement, c)]
    return tuple(sorted(ocupadas, key=lambda c: confiancas[c] if c < len(confiancas) else 1.0))


def _girar_180(placement: str) -> str:
    """A mesma posição vista do outro lado da mesa: as 64 casas em ordem inversa.

    É a leitura alternativa de um diagrama de orientação ambígua (C1/X5): o serviço decidiu
    entre 0° e 180° por uma margem pequena, e a outra hipótese é esta. Colocação malformada
    volta como veio -- quem chama já a validou.
    """
    try:
        return board_edit.placement_from_squares(list(reversed(board_edit.squares_from_placement(placement))))
    except ValueError:
        return placement


class PainelDeResultado(QWidget):
    """O editor inteiro: lista, tabuleiro, FEN, lado, legalidade, histórico e gravação."""

    estado = pyqtSignal(str)
    """Uma frase para a barra de status. A janela decide onde ela aparece."""

    salvou = pyqtSignal(int)
    """O índice do diagrama gravado. A janela usa para carimbar a caixa de verde sobre a página."""

    selecionou = pyqtSignal(int)
    """O diagrama que passou a estar em edição, para o visor destacar a caixa dele."""

    posicao_mudou = pyqtSignal()
    """A posição mostrada aqui mudou -- por troca de diagrama, por casa corrigida ou por desfazer.

    **É o `on_sync_study` do outro frontend, com um sinal no lugar de três chamadas** (S-512). Lá o
    `result_panel` o chamava em três pontos e `app_tkinter.py:1537` o repassava à sala; o porte para
    o Qt não trouxe nenhum dos três, e a caixa "Seguir OCR selecionado" -- marcada de fábrica --
    deixou de seguir qualquer coisa.

    Sai de `_atualizar_tudo` porque é ali que os três pontos do Tk se encontram: um lugar só, que é
    a mesma razão de aquele método existir. Quem escuta é a sala, e **quem decide se há o que
    fazer** é `ui/sala_declarada.decidir_sincronia` -- este sinal dispara a cada casa corrigida, e
    reabrir o estudo a cada uma apagaria a pilha de desfazer de quem o estava analisando."""

    revisou = pyqtSignal(int, str, str)
    """`(posição na fila, FEN, lado)` -- o item da fila que acabou de ser corrigido e gravado.

    A janela o repassa à aba de Revisão, que o fecha (S-22). **Sinal e não chamada direta** pela
    razão de sempre neste pacote: o painel de Resultado não conhece o de Revisão, e não deveria --
    são abas irmãs, e quem as liga é a janela."""

    regravou = pyqtSignal()
    """A linha de uma amostra do dataset foi regravada. A aba Dataset relê o que mudou."""

    anotou_marcas = pyqtSignal(str, int, int, object)
    """`(documento, página, diagrama, marcas)` -- a pessoa mudou as marcas de um diagrama de uma página do livro.

    A aba Texto as leva à folha, e a folha ao EPUB/DOCX. Só do vínculo `PAGE`: o recorte de área, a fila e a
    amostra do dataset não são de folha nenhuma."""

    mudou = pyqtSignal()
    """O que está na tela mudou -- posição, seleção, diagrama (OCR_UI passo 13).

    A janela o usa para recarimbar as caixas da página: o diagrama corrigido e ainda não gravado
    ganha o estado «corrigido» na hora, e não na próxima visita à página."""

    def __init__(
        self,
        servico: OcrService,
        *,
        csv_de_rotulos: Path,
        parent: QWidget | None = None,
        arquivo_de_marcas: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self._servico = servico
        self._segunda_em_curso: Any = None
        self._csv_de_rotulos = Path(csv_de_rotulos)
        self.anotacoes = MarcasDoEditor(
            arquivo_de_marcas
            if arquivo_de_marcas is not None
            else self._csv_de_rotulos.parent / mc.ARQUIVO_DAS_MARCAS.parent.name / mc.ARQUIVO_DAS_MARCAS.name
        )
        """As marcas impressas de cada diagrama aberto, até e depois do Salvar.

        **Ao lado do `labels.csv`, como `samples/`**: a anotação aponta para o PNG da amostra pelo
        nome, e um dataset em outra pasta tem as amostras dele. No padrão é o mesmo
        `data/marcas/anotacoes.json` da conferência da importação."""
        self._opinioes: dict[tuple[ChaveDoLivro | None, int], tuple[om.Opiniao | None, ...]] = {}
        """O que os leitores de marcas viram em cada diagrama, por página: a sugestão em fantasma."""
        self._marcas_que_falharam = 0
        """Quantas amostras do «Salvar todos» entraram sem as marcas, para a frase final dizer."""
        self.modelo = DiagramEditorModel()
        self.historico: Historico[EstadoComMarcas] = Historico(EstadoComMarcas())
        """A pilha de desfazer, **por diagrama, com o lado, a procedência e as marcas** (S-229;
        OCR_UI C2, A7; S-888): cada estado é um `DiagramState` com as marcas impressas ao lado, então
        trocar a vez entra na pilha, `Ctrl+Z` depois da segunda opinião ou do livro devolve a
        leitura **e** a rota de rótulo dela, e a marca errada sai com o mesmo `Ctrl+Z`."""
        self._mostrando_reparadas = False
        """Se as casas que o decodificador trocou estão pintadas no tabuleiro (C1/X5)."""
        self._gravacao_trancada = False
        self._edicao = 0
        """Quantas edições este painel recebeu. É o desempate do `Ctrl+Z` sem foco (S-243)."""
        """A pilha de desfazer, **por diagrama** (S-229): ela é zerada ao trocar de diagrama, e
        é isso que faz `Ctrl+Z` devolver a posição anterior *deste* diagrama em vez de andar para
        trás na correção do vizinho."""
        self._montando = False
        """Guarda contra o laço: escrever na FEN ou no rádio de lado dispara o sinal deles, que
        chamaria de volta quem acabou de escrever. É o `_montando` do Tk sob outro nome."""

        self.paginas = PageResultsCache(por_gravar=self.anotacoes.por_gravar)
        """O que já foi lido de cada página, para virar a página e voltar não custar outra leitura.

        **A chave inclui os parâmetros do OCR**, e é o que impede o cache de responder sobre uma
        leitura feita com outro DPI ou outro teto de diagramas -- ver `PageResultsCache.get`."""
        self._parametros: Callable[[], PageOcrParams] = lambda: PageOcrParams(
            dpi=DEFAULT_DPI, max_boards=DEFAULT_MAX_BOARDS, orientation="auto", model_path=""
        )
        """Os parâmetros com que a página foi lida. A janela substitui pelos dela na montagem;
        o padrão existe para o painel montado sozinho num teste ter uma resposta.

        **Os quatro campos são obrigatórios**, então a classe não serve de padrão: `PageOcrParams`
        sem argumento é `TypeError`, e o painel montado sozinho quebraria na primeira virada de
        página em vez de responder."""
        self._documento: Callable[[], str] = str
        self.diagramas_salvos: Callable[[str, int], set[int]] = lambda _doc, _pag: set()
        """Que diagramas daquela página já têm amostra no dataset. A janela substitui pelo dela.

        Existe pela S-451: sem isto, voltar a uma página já feita e clicar "Salvar todos" era
        indistinguível de fazê-la pela primeira vez -- e gravava em silêncio a segunda cópia de
        cada diagrama. `append_training_sample` nomeia por timestamp e sempre acrescenta, então
        o preço é uma linha e um PNG duplicados por diagrama, num arquivo que este projeto existe
        para fazer crescer limpo."""
        """A chave do livro aberto. Mesma razão do de cima."""
        self.lance_de: Callable[[int, int], int | None] = lambda _pagina, _diagrama: None
        self.gravar_lance: Callable[[int, int, int | None], None] = lambda _p, _d, _v: None
        """Leitura e gravação do número do lance, por (página, diagrama) (S-71).

        Moram fora porque o dono da anotação é a aba Galeria: ela já edita o mesmo campo, do
        mesmo diagrama, no mesmo arquivo. Duas cópias em memória do `data/gallery/<livro>.json`
        divergiriam, e a última a gravar apagaria o que a outra tivesse escrito. A janela
        substitui os dois pelos da galeria; o padrão deixa o campo cinza -- que é melhor que
        gravar no lugar errado."""
        self._alvo_do_lance: tuple[int, int] | None = None
        """(página, diagrama) de quem o campo de lance está mostrando **agora**. É o que
        `_gravar_lance` grava, e não o diagrama selecionado: a lista dispara `currentRowChanged`
        depois de o modelo já ter trocado de página, e gravar "no selecionado" ali poria o
        número digitado para o diagrama anterior no primeiro diagrama da página seguinte."""

        self._montar()
        self._atualizar_tudo()
        atalhos.conferir_dono(self, "PainelDeResultado")

    # ------------------------------------------------------------------------------ montagem

    def _montar(self) -> None:
        caixa = QVBoxLayout(self)
        caixa.setContentsMargins(*(espaco.margem_da_aba(),) * 4)
        caixa.setSpacing(espaco.linha())

        self.lista = QListWidget(self)
        self.lista.setMaximumHeight(ALTURA_MAXIMA_DA_LISTA)
        # **`"Lista"` não nomeia** (F9-C2, defeito nº 1): era o nome genérico da classe, e o portão
        # do `teclado.py` passou a reprovar eco do papel -- "Lista, lista" gasta duas palavras
        # para não dizer nada. O que ela guarda é o que a página tem.
        self.lista.setAccessibleName(strings.DIAGRAMAS_DA_PAGINA)
        self.lista.currentRowChanged.connect(self._trocou_de_item)
        # Nasce escondida: a aba abre **sem** diagrama nenhum, e o crítico do ciclo 1 mediu o que
        # uma lista vazia de 1059x140 com anel de foco faz no topo da tela principal -- ela é o
        # elemento mais destacado da janela dizendo que não há nada. Ver `_repovoar_lista`.
        self.lista.setVisible(False)
        # **Piso de um pixel, e não o do Qt** (OCR_UI passo 13): o `QAbstractScrollArea` pede 62 px
        # de mínimo, e o painel com um diagrama lido somava 697 px de piso -- a janela deixava de
        # caber em 768 na primeira página lida. A lista tem teto de 140 e esticamento zero: com
        # espaço ela fica com o que pede; sem espaço, encolhe em vez de empurrar a janela.
        self.lista.setMinimumHeight(1)
        caixa.addWidget(self.lista, 0)

        # **O recorte à esquerda do tabuleiro, num divisor** (OCR_UI passo 13, tarefa 1): o diagrama
        # impresso e o diagrama lido lado a lado, na mesma altura, e a pessoa decide quanto de cada.
        self.divisor = QSplitter(Qt.Orientation.Horizontal, self)
        self.divisor.setChildrenCollapsible(False)
        self.recorte = PainelDeRecorte(self.divisor)
        self.divisor.addWidget(self.recorte)

        # O mesmo texto do `LabelFrame` de `ui/result_panel.py`, literal nos dois lados: ele diz
        # o que fazer com o widget que está dentro dele, e é a única frase do painel que não
        # nomeia um comando -- que é o critério de `ui/strings.py`.
        grupo = QGroupBox("Reconhecido (clique e arraste para corrigir)", self.divisor)
        dentro = QHBoxLayout(grupo)
        # **O tabuleiro de marcas, e não o editável puro**: sem marca na mão ele é o editável
        # inteiro; com uma, o clique anota a marca impressa (ver `qt/tabuleiro_de_marcas.py`).
        self.tabuleiro = TabuleiroDeMarcas(grupo)
        self.tabuleiro.posicao_mudou.connect(self._tabuleiro_mudou)
        self.tabuleiro.selecao_mudou.connect(self._casa_selecionada)
        self.tabuleiro.recado.connect(self.estado)
        self.tabuleiro.marcas_mudaram.connect(self._marcas_mudaram)
        dentro.addWidget(self.tabuleiro, 1)
        # **A paleta é do tabuleiro, e por isso ela mora dentro do mesmo grupo** (S-65). O rótulo
        # do grupo diz "clique e arraste para corrigir", e escolher a peça é a outra metade
        # daquela frase: sem ela, `definir_pincel` não tinha chamador no produto e a única
        # correção possível era arrastar.
        #
        # **Ao lado e alinhada por cima**: a coluna de peças é mais baixa que o tabuleiro, e sem o
        # `AlignTop` o layout a centraria na altura dele -- catorze botões flutuando no meio da
        # borda direita. O preço da vizinhança é largura: o grupo passa a pedir o mínimo do
        # tabuleiro (240 px) **mais** a coluna, e é o que o divisor da janela vai respeitar.
        self.paleta = PaletaDePecas(grupo)
        self.paleta.pincel.connect(self.tabuleiro.definir_pincel)
        self.paleta.pincel.connect(self._pincel_mudou)
        dentro.addWidget(self.paleta, 0, Qt.AlignmentFlag.AlignTop)
        # **A paleta de marcas ao lado da de peças**, como na conferência da importação: a marca
        # impressa é anotada no mesmo diagrama que se corrige, e só uma das duas tem algo na mão.
        self.paleta_de_marcas = PaletaDeMarcas(grupo)
        self.paleta_de_marcas.ferramenta.connect(self.tabuleiro.definir_ferramenta)
        self.paleta_de_marcas.ferramenta.connect(self._ferramenta_mudou)
        dentro.addWidget(self.paleta_de_marcas, 0, Qt.AlignmentFlag.AlignTop)
        # **A largura que sobra sai daqui e não fica entre os dois** (F9-C3, item 13). O canvas do
        # tabuleiro ganhou teto de largura igual à altura
        # (`ui/desenho_do_tabuleiro.largura_util_do_canvas`); sem este esticamento no fim o
        # `QHBoxLayout` devolveria a folga ao próprio canvas, que é como os
        # `180×580 = 104,4 kpx a 0,17 % de tinta` nasceram entre o tabuleiro e a paleta.
        dentro.addStretch(0)
        # **A folga vertical é do tabuleiro, e era dividida 3 para 1 com um rótulo de texto**
        # (F9-C6, item 6). O `detalhes` lá embaixo é uma `QLabel` de três linhas com
        # `AlignTop`: com `stretch=1` contra os 3 daqui, ele ficava com **um quarto** de toda a
        # altura que sobra do painel -- e o crítico do ciclo 5 mediu o resultado com o algoritmo
        # do maior retângulo exato: `960×212 = 203,5 kpx a 0 % de tinta` no pé da aba, a 1920.
        #
        # O tabuleiro é quadrado e limitado pela **altura** (`largura_util_do_canvas`), então
        # aquela faixa não era só vazio: era o motivo de o tabuleiro parar em 552 px num painel
        # de 991 px de altura, e de sobrarem `295×552 = 162,8 kpx` à direita da paleta. Dar a
        # folga ao canvas fecha os dois vazios de uma vez -- o de baixo e o da direita --,
        # porque a largura do canvas segue a altura dele.
        #
        # `12` e não `stretch=0` no `detalhes`: uma `QLabel` com `wordWrap` mente sobre a
        # própria altura em `QVBoxLayout` (o `heightForWidth` clássico do Qt), e stretch zero a
        # deixaria à mercê desse `sizeHint`. Com 12 contra 1 ela continua recebendo folga -- um
        # treze avos em vez de um quarto -- e o texto longo continua cabendo.
        self.divisor.addWidget(grupo)
        # **Ao lado, e sempre ao lado.** Uma versão empilhava os dois quadrados quando a coluna era
        # estreita; a altura mínima do empilhado (recorte + tabuleiro + paleta) forçava a janela
        # acima de 768 px, e a janela alta fazia a coluna parecer estreita -- um laço. Lado a lado o
        # piso de altura não muda, e a 1366 × 768 (a tela da F9) o tabuleiro continua com os ~300 px
        # que a altura já lhe dava; quem quiser mais recorte arrasta a alça. **1:1 sobre pisos
        # iguais** é o que faz os dois quadrados saírem do mesmo tamanho -- ver
        # `painel_de_recorte.LADO_PREFERIDO`.
        self.divisor.setStretchFactor(0, 1)
        self.divisor.setStretchFactor(1, 1)
        caixa.addWidget(self.divisor, ESTICAMENTO_DO_CANVAS)
        self._ligar_o_recorte()

        self.legalidade = QLabel("", self)
        self.legalidade.setWordWrap(True)
        caixa.addWidget(self.legalidade)
        self.material = QLabel("", self)
        self.material.setWordWrap(True)
        self.material.setFont(tema.fonte_atual(tipografia.AUXILIAR))
        tema.pintar(self.material, "color", tokens.TEXTO_SECUNDARIO)
        caixa.addWidget(self.material)
        caixa.addWidget(self._linha_de_marcas())

        caixa.addLayout(self._linha_de_navegacao())
        caixa.addLayout(self._linha_de_fen())
        caixa.addLayout(self._linha_de_lado())
        caixa.addWidget(self._barra_de_acoes())

        self.detalhes = QLabel("", self)
        self.detalhes.setWordWrap(True)
        self.detalhes.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # Texto selecionável recebe foco de clique, e foco sem nome é anúncio mudo (F9).
        self.detalhes.setAccessibleName(strings.DETALHES_DO_DIAGRAMA)
        self.detalhes.setAlignment(Qt.AlignmentFlag.AlignTop)
        # O mesmo piso de um pixel da lista, e pela mesma medição: seis linhas de detalhes pediam
        # 96 px de **mínimo**. Com folga o parágrafo aparece inteiro (ele tem esticamento); sem
        # folga, é ele que cede, e não a janela.
        self.detalhes.setMinimumHeight(1)
        caixa.addWidget(self.detalhes, 1)
        caixa.addWidget(self._barra_de_estados())

        # Uma dica por painel, e não por botão: quem a mostra é o pai, porque um controle
        # desabilitado não recebe evento de ponteiro no Qt (S-32).
        self._dicas = DicaEmDesabilitado(self)

    def _linha_de_marcas(self) -> QWidget:
        """O que está marcado neste diagrama e se marcar esvazia a casa.

        **Nasce escondida e só aparece com marca na mão ou marca no diagrama**: é a regra dos
        botões de estado logo abaixo -- o que não se aplica não ocupa a altura que a 768 px falta
        ao tabuleiro.
        """
        linha = QWidget(self)
        dentro = QHBoxLayout(linha)
        dentro.setContentsMargins(0, 0, 0, 0)
        self.lbl_marcas = QLabel("", linha)
        self.lbl_marcas.setWordWrap(True)
        # O piso de um pixel de `detalhes`, pela mesma razão: texto que quebra linha não pode
        # virar altura mínima da janela.
        self.lbl_marcas.setMinimumHeight(1)
        self.chk_esvaziar = QCheckBox("Marcar esvazia a casa", linha)
        self.chk_esvaziar.setChecked(True)
        dica_em(
            self.chk_esvaziar,
            "Pôr uma marca de casa tira a peça que estiver nela: o modelo costuma ler marca como peça.\n"
            "Desligue quando a marca está mesmo sobre uma peça, como numa peça riscada.",
        )
        self.chk_esvaziar.toggled.connect(self.tabuleiro.definir_esvaziar)
        self.btn_sugestao = QPushButton("Aceitar a sugestão", linha)
        tema.aplicar_papel(self.btn_sugestao, estilos.NEUTRO)
        self.btn_sugestao.clicked.connect(self.tabuleiro.aceitar_sugestao)
        dica_em(
            self.btn_sugestao,
            "Anota as marcas sugeridas, em azul tracejado no tabuleiro.\n"
            "Seta, reta e moldura só vão ao livro depois de aceitas ou desenhadas aqui.",
        )
        self.btn_sugestao.setVisible(False)
        dentro.addWidget(self.lbl_marcas, 1)
        dentro.addWidget(self.btn_sugestao, 0, Qt.AlignmentFlag.AlignTop)
        dentro.addWidget(self.chk_esvaziar, 0, Qt.AlignmentFlag.AlignTop)
        linha.setVisible(False)
        self.linha_de_marcas = linha
        return linha

    def _barra_de_estados(self) -> BarraFluida:
        """Os três estados com ação (OCR_UI C2, C1/X5; análise §7.5).

        O serviço já calculava `changed_squares`, `orientation_ambiguous` e `side_conflicting`, e a
        tela mostrava só o terceiro -- como rótulo, sem nada a fazer. Cada estado vira um botão que
        **nasce escondido** e aparece com o diagrama que o tem: mostrar as casas reparadas, ver a
        posição girada de 180°, trocar o lado que a legenda contradiz. Escondido e não cinza: um
        estado que não se aplica não é um botão desabilitado, é um botão que não existe.
        """
        barra = BarraFluida(self)
        self.btn_reparadas = QPushButton(strings.REPARADAS_MOSTRAR, barra)
        self.btn_reparadas.clicked.connect(self._alternar_reparadas)
        self.btn_orientacao = QPushButton(strings.ORIENTACAO_COMPARAR, barra)
        self.btn_orientacao.clicked.connect(self._girar_180)
        self.btn_lado = QPushButton(strings.trocar_o_lado_para("b"), barra)
        self.btn_lado.clicked.connect(self._trocar_o_lado_do_conflito)
        self.btn_segunda = QPushButton(strings.SEGUNDA_OPINIAO, barra)
        self.btn_segunda.clicked.connect(self.segunda_opiniao)
        for botao in (self.btn_reparadas, self.btn_orientacao, self.btn_lado, self.btn_segunda):
            tema.aplicar_papel(botao, estilos.NEUTRO)
            botao.setVisible(False)
            barra.adicionar(botao)
        return barra

    def _ligar_o_recorte(self) -> None:
        """A sincronia entre o recorte e o tabuleiro, nos dois sentidos (passo 13, tarefa 2).

        Ponteiro e seleção se espelham; o clique no recorte chega ao tabuleiro por `pressionar`,
        que é o gesto inteiro -- pinta com pincel, seleciona sem. **É este último fio que
        `ligar_recorte(False)` corta**, e é como o portão `percurso --sabotar sem_sincronia`
        prova que sem ele a correção custa um clique a mais.
        """
        self._recorte_ligado = True
        self.tabuleiro.casa_apontada.connect(self.recorte.apontar)
        self.recorte.casa_apontada.connect(self.tabuleiro.apontar)
        self.tabuleiro.selecao_mudou.connect(self.recorte.selecionar)
        self.recorte.casa_clicada.connect(self._clicou_no_recorte)

    def ligar_recorte(self, ligado: bool) -> None:
        """Liga ou corta o clique do recorte. Existe para o portão medir a sabotagem; o produto
        nasce ligado e nunca chama isto."""
        self._recorte_ligado = bool(ligado)

    def _clicou_no_recorte(self, casa: int) -> None:
        if self._recorte_ligado and self.modelo.items:
            self.tabuleiro.pressionar(casa)

    def _linha_de_navegacao(self) -> QHBoxLayout:
        linha = QHBoxLayout()
        self.anterior = QPushButton(strings.ANTERIOR, self)
        # Os dois glifos ganham nome por extenso (F9-C2): ver `comandos.Comando.no_leitor`.
        self.anterior.setAccessibleName("Diagrama anterior")
        # O método que `ui/barra_do_resultado.METODOS_DO_PAINEL` nomeia (S-528), e não um `lambda`.
        self.anterior.clicked.connect(self.diagrama_anterior)
        tema.aplicar_papel(self.anterior, estilos.NEUTRO)
        # O desenho no lugar do glifo (F9-C7, §4.7): ver `qt/icones.vestir`.
        qt_icones.vestir(self.anterior, "diagrama_anterior", estilos.NEUTRO)
        linha.addWidget(self.anterior)
        self.proximo = QPushButton(strings.PROXIMO, self)
        self.proximo.setAccessibleName("Próximo diagrama")
        self.proximo.clicked.connect(self.proximo_diagrama)
        tema.aplicar_papel(self.proximo, estilos.NEUTRO)
        qt_icones.vestir(self.proximo, "proximo_diagrama", estilos.NEUTRO)
        linha.addWidget(self.proximo)
        linha.addWidget(QLabel("Selecionado", self))
        self.seletor = QSpinBox(self)
        self.seletor.setMinimum(1)
        self.seletor.setMaximum(1)
        # O total é o **sufixo** do campo (S-528, terceira barra): "Selecionado" sozinho não dizia
        # de quantos, e para saber quantos diagramas a página tinha era preciso contar a lista.
        self.seletor.setSuffix(barra_do_resultado.sufixo_de_diagramas(0))
        self.seletor.setAccessibleName("Diagrama selecionado")
        self.seletor.valueChanged.connect(self._pediu_diagrama)
        linha.addWidget(self.seletor)
        linha.addStretch(1)
        return linha

    def _linha_de_fen(self) -> QHBoxLayout:
        linha = QHBoxLayout()
        linha.addWidget(QLabel("FEN", self))
        # **O mesmo campo que avisa quando a FEN nao cabe** da aba Estudo (F9-C7, §4.5). Aqui
        # ele tem 592 px a 1920 e menos abaixo disso, e a FEN de meio-jogo pede 504.
        self.campo_fen = CampoQueAvisaQueContinua("", self)
        self.campo_fen.setAccessibleName("FEN do diagrama")
        self.campo_fen.setFont(tema.fonte_atual(tipografia.DADO))
        self.campo_fen.setPlaceholderText("a FEN do diagrama selecionado")
        # **A tecla é declarada no próprio campo**, e é o mecanismo da S-117: quem declara a
        # sequência fica com ela, e a guarda de foco cede. Sem isto `Ctrl+Enter` dentro do campo
        # não aplicaria nada -- a guarda cede a tecla ao campo, e o campo não faria nada com ela.
        aplicar = atalhos.por_acao.get("aplicar_fen")
        if aplicar is not None:
            self.campo_fen.returnPressed.connect(self.aplicar_fen)
            atalho = QKeySequence(sequencia_qt(aplicar.sequencia))
            self.campo_fen.addAction(self._acao_local("aplicar_fen", atalho, self.aplicar_fen))
        linha.addWidget(self.campo_fen, 1)
        self.btn_aplicar = QPushButton(comandos.rotulo_de_botao("aplicar_fen"), self)
        self.btn_aplicar.clicked.connect(self.aplicar_fen)
        tema.aplicar_papel(self.btn_aplicar, comandos.papel("aplicar_fen"))
        linha.addWidget(self.btn_aplicar)
        # Copiar fica ao lado da FEN e **fora** da barra de ações: ele não muda nada, e uma ação
        # inócua no meio de cinco que gravam ou apagam é a que se clica por engano.
        self.copiar = QPushButton("Copiar FEN", self)
        self.copiar.clicked.connect(self.copiar_fen_lida)
        tema.aplicar_papel(self.copiar, estilos.NEUTRO)
        linha.addWidget(self.copiar)
        return linha

    def _acao_local(self, acao: str, tecla: QKeySequence, alvo: Callable[[], object]) -> QAction:
        """Uma `QAction` presa ao widget, com contexto de widget. Ver `_linha_de_fen`."""
        local = QAction(comandos.rotulo(acao), self)
        local.setShortcut(tecla)
        local.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        local.triggered.connect(lambda _marcado=False: alvo())
        return local

    def _linha_de_lado(self) -> QHBoxLayout:
        linha = QHBoxLayout()
        linha.addWidget(QLabel(strings.LADO_A_JOGAR, self))
        self._lados = QButtonGroup(self)
        # Do catálogo e não cravado, pela razão do §5.4 do ciclo 15: o outro par destes mesmos
        # dois rádios morava em `qt/painel_da_galeria.py` em minúscula. Ver `ui/strings.SIDE_LABELS`.
        for valor, rotulo in strings.SIDE_LABELS.items():
            botao = QRadioButton(rotulo, self)
            botao.setProperty("lado", valor)
            self._lados.addButton(botao)
            linha.addWidget(botao)
        self._lados.buttonClicked.connect(self._trocou_o_lado)
        # Número do lance (S-71), ao lado do lado a jogar porque é a mesma leitura: os dois saem
        # da legenda impressa, e quem está com o livro aberto declara os dois de uma vez. O Tk
        # tinha este campo e o porte não o trouxe (pedido do usuário, 2026-09-22). A gravação vai
        # para a anotação da galeria -- ver `_gravar_lance` -- e o campo é o mesmo da aba Galeria:
        # `QLineEdit` de 60 px, gravado no `editingFinished`.
        linha.addSpacing(espaco.folga())
        linha.addWidget(QLabel("Lance", self))
        self.campo_lance = QLineEdit(self)
        self.campo_lance.setFixedWidth(60)
        self.campo_lance.setAccessibleName("Número do lance")
        self.campo_lance.setFont(tema.fonte_atual(tipografia.DADO))
        self.campo_lance.editingFinished.connect(self._gravar_lance)
        dica_em(self.campo_lance, MOTIVO_SEM_LANCE)
        linha.addWidget(self.campo_lance)
        linha.addStretch(1)
        return linha

    def _barra_de_acoes(self) -> BarraFluida:
        """As ações, numa `BarraFluida` -- que quebra em vez de cortar (S-151).

        Seis botões numa coluna de 360 px não cabem numa linha, e o `QHBoxLayout` responderia
        com uma largura mínima maior que o painel: o divisor da janela deixaria de poder ser
        arrastado. A barra da S-151 existe exatamente para isso.
        """
        barra = BarraFluida(self)
        self.btn_salvar = self._botao(barra, "salvar", self.salvar_atual, estilos.NEUTRO)
        self.btn_salvar_todos = self._botao(barra, "salvar_todos", self.salvar_todos, estilos.NEUTRO)
        self.btn_desfazer = self._botao(barra, "desfazer", self.desfazer, estilos.NEUTRO)
        self.btn_refazer = self._botao(barra, "refazer", self.refazer, estilos.NEUTRO)
        self.btn_limpar = self._botao(barra, "limpar_tabuleiro", self.limpar_tabuleiro, estilos.NEUTRO)
        # **Uma ênfase por barra, cobrada aqui** (S-446). `estilos.conferir_barra` é pura e
        # recusa a segunda: duas ênfases numa barra é o mesmo que nenhuma, e o teste não tem como
        # saber qual das duas era para ser a ação.
        # **E zero ênfases aqui, desde o F9-C2** (item 10 do §7): a tela inteira tem direito a
        # uma, e ela é `ler_melhor`, no painel do PDF, que está visível em todas as seis abas.
        # `Salvar a posição` continua sendo a ação desta barra -- ela tem `Ctrl+S`, tem o ícone e
        # é a primeira da fila --, e o que ela deixou de ter é a única cor que a tela reserva para
        # dizer "é aqui". Zero primário passa em `conferir_barra` de propósito: ver o docstring de
        # lá, e o motivo é exatamente este.
        estilos.conferir_barra(
            [estilos.NEUTRO, estilos.NEUTRO, estilos.NEUTRO, estilos.NEUTRO, estilos.NEUTRO],
            onde="a barra do painel de resultado",
        )
        # **O mapa de incerteza volta a ser desligavel (S-21/S-506).** Ele existia no painel do Tk
        # e o porte nao o trouxe: a tinta ficava ligada para sempre, e quem confere uma pagina ja
        # revista trabalhava com todas as casas duvidosas pintadas por baixo das pecas. Nao entra
        # em `conferir_barra` porque a regra dela e sobre enfase de **botao**, e uma caixa de
        # marcacao nao tem enfase.
        #
        # **A caixa virou «Esconder incerteza»** (OCR_UI passo 13, tarefa 3): a tinta -- agora
        # por margem -- é o padrão, e a caixa é o gesto de quem já conferiu. Nasce desmarcada;
        # marcada, o tabuleiro mostra as peças limpas. O estado guarda `show_heatmap`, que é o
        # inverso dela (`mostrar_incerteza`).
        self.heatmap = QCheckBox(strings.ESCONDER_INCERTEZA, barra)
        self.heatmap.setChecked(False)
        self.heatmap.toggled.connect(self.alternou_mapa_de_incerteza)
        dica_em(self.heatmap, "Esconde a tinta das casas em que o modelo hesitou: a peça lida aparece limpa.")
        barra.adicionar(self.heatmap)
        return barra

    @property
    def mostrar_incerteza(self) -> bool:
        """Se a tinta de hesitação está à vista. É o inverso da caixa, e é o que o estado guarda."""
        return not self.heatmap.isChecked()

    @mostrar_incerteza.setter
    def mostrar_incerteza(self, mostrar: bool) -> None:
        self.heatmap.setChecked(not bool(mostrar))

    def _botao(self, barra: BarraFluida, acao: str, alvo: Callable[[], object], papel: str) -> QPushButton:
        """Um botão de comando: rótulo, papel e dica saem do catálogo e da tabela de teclas.

        O rótulo vem de `ui/comandos.py` e a tecla de `ui/atalhos.py`, pela razão da S-324 e da
        S-165 -- este arquivo não escreve texto de interface nem sequência de tecla.
        """
        botao = QPushButton(comandos.rotulo_de_botao(acao), barra)
        # **O nome acessível é o rótulo por extenso, e não o texto do botão** (F9-C2).
        # O crítico do ciclo 1 mediu 28 controles que chegavam ao leitor de tela como "-",
        # "+", "|◀" ou ".md" -- o `rotulo_curto` passando pela cascata de
        # `ui/nomes_acessiveis.py` no passo `text()`. Ver `comandos.Comando.no_leitor`.
        botao.setAccessibleName(comandos.nome_acessivel(acao))
        botao.clicked.connect(lambda _marcado=False: alvo())
        tema.aplicar_papel(botao, papel)
        self._explicar(botao, acao, comandos.rotulo(acao))
        barra.adicionar(botao)
        return botao

    def _explicar(self, botao: QPushButton, acao: str, motivo: str) -> None:
        """A dica do botão: o que ele faz (ou por que está cinza) e a tecla dele."""
        tecla = atalhos.acelerador(acao)
        dica_em(botao, f"{motivo}\nTecla: {tecla}" if tecla else motivo)

    def executar(self, acao: str) -> None:
        """Roda o método que `barra_do_resultado.METODOS_DO_PAINEL` liga àquela ação.

        É a mesma forma de `PainelDoPdf.executar` (S-528) e de `PainelDeEstudo.executar` (S-280):
        o par ação-método é declarado **uma** vez, na tabela, e não num `lambda` escrito no meio da
        montagem. Levanta para ação que a tabela não tem.
        """
        getattr(self, barra_do_resultado.METODOS_DO_PAINEL[acao])()

    # ------------------------------------------- o que cada ação da fila faz (S-528, 3ª barra)

    def diagrama_anterior(self) -> None:
        """O diagrama de cima da lista desta página."""
        self.andar(-1)

    def proximo_diagrama(self) -> None:
        """O de baixo."""
        self.andar(1)

    def alternou_mapa_de_incerteza(self) -> None:
        """O interruptor da tinta de dúvida mudou.

        O método **lê** o estado e não o inverte -- ver `ui/barra.Acao.alterna_no_metodo`: quem
        alterna é o próprio item. A caixa é «Esconder incerteza» (OCR_UI passo 13): marcada, a
        tinta some, e por isso quem decide o que o tabuleiro desenha é `mostrar_incerteza`.
        """
        self.tabuleiro.definir_heatmap(self.mostrar_incerteza)

    # ------------------------------------------------------------------------------ carga

    def carregar_pagina(self, itens: Sequence[RecognizedDiagram], *, chave: str, pagina: int) -> None:
        """Abre o resultado de uma página inteira. **Ponto único de troca de vínculo** (S-49).

        O vínculo é `PAGE` e a âncora é o par (documento, página): é ela que faz `Ctrl+S` gravar
        amostra nova em vez de regravar a linha de um dataset que não está aberto.
        """
        self.modelo.load(
            list(itens),
            binding=EditorBinding.PAGE,
            page_key=(chave, pagina),
            origin=RecognitionOrigin.for_page(chave, pagina),
        )
        self._repovoar_lista()
        if self.modelo.items:
            self.lista.setCurrentRow(0)
        else:
            self._atualizar_tudo()

    # ------------------------------------------------------- as outras três origens (S-49)

    def declarar_contexto(
        self, *, documento: Callable[[], str], parametros: Callable[[], PageOcrParams]
    ) -> None:
        """Diz ao painel de que livro e com que parâmetros as páginas estão sendo lidas.

        **Duas funções e não dois valores**, pela razão de sempre: quem sabe o livro aberto é a
        janela, e ela troca de livro sem avisar o painel. Guardar o valor faria o cache responder
        sobre o livro anterior na primeira virada de página depois de abrir outro.
        """
        self._documento = documento
        self._parametros = parametros

    def lembrar_pagina(self) -> None:
        """Guarda o que está no editor no cache da página de onde ele veio.

        As listas vão **por referência**, então a correção feita durante a edição já está no
        cache; o que precisa ser copiado é o índice selecionado, que é escalar.

        Chamado **antes** de a página virar: é a janela de tempo em que o editor ainda tem o
        reconhecimento da página de origem.
        """
        if self.modelo.page_key is None or not self.modelo.items:
            return
        documento, pagina = self.modelo.page_key
        self.paginas.put(
            documento,
            PageResults(
                page_index=pagina,
                params=self._parametros(),
                items=self.modelo.items,
                fen_edits=self.modelo.fen_edits,
                side_edits=self.modelo.side_edits,
                selected_index=self.modelo.clamped_index(),
                origin=self.modelo.origin,
                leitores=self.modelo.outros_leitores(),
            ),
        )

    def perde_ao_trocar(self, chave: tuple[str, int] | None = None) -> bool:
        """Se pôr outra coisa no editor perde trabalho: o que está nele não foi gravado **e** não tem
        para onde ir.

        A página lida vai ao cache ao ser deixada, e de lá volta. O recorte de área, o item da fila e a
        amostra do dataset não são de página nenhuma; e a página `chave`, relida, é trocada por si mesma.
        """
        if self.modelo.page_key not in (None, chave):
            return False
        return self.modelo.por_gravar_da_pessoa() or any(map(self.anotacoes.por_gravar, self.modelo.items))

    def pode_trocar(self, chave: tuple[str, int] | None = None) -> bool:
        """Pergunta antes de perder (`perde_ao_trocar`). `False`: a pessoa quer ficar com o que está aberto."""
        return not self.perde_ao_trocar(chave) or dialogos.perguntar_substituir(self)

    def lidos_da_pagina(self, pagina: int) -> list[RecognizedDiagram]:
        """Os diagramas já lidos dessa página, esteja ela no editor ou só guardada."""
        guardado = self.paginas.get(self._documento(), pagina, self._parametros())
        return list(guardado.items) if guardado is not None else []

    def restaurar_pagina(self, pagina: int) -> None:
        """Traz de volta o reconhecimento daquela página, se houver, ao trocar de página.

        Quem decide entre restaurar, limpar e não mexer é `page_results.decide_page_switch`, que é
        puro: **não mexer** é o caso de quem estava editando uma amostra do dataset ou um item da
        fila, e virar a página não pode tirar da tela o que não veio de página nenhuma.
        """
        documento = self._documento()
        guardado = self.paginas.get(documento, pagina, self._parametros())
        acao = decide_page_switch(stored=guardado, current_is_page_result=self.modelo.page_key is not None)
        if self.perde_ao_trocar():
            acao = PageSwitch.KEEP  # virar a página não é pedir para trocar a amostra que está sendo corrigida
        if acao is PageSwitch.RESTORE:
            assert guardado is not None
            # `adopt` e não `load`: as listas voltam **por referência**, e copiá-las desfaria a
            # correção feita antes de virar a página. A procedência entra junto (S-451) -- sem
            # ela, gravar uma amostra de uma página restaurada escrevia o `source_page` da
            # página errada, e o diagrama nunca ficava verde.
            self.modelo.adopt(
                guardado.items,
                guardado.fen_edits,
                guardado.side_edits,
                page_key=(documento, guardado.page_index),
                origin=guardado.origin,
                selected=guardado.clamped_index(),
                leitores=guardado.leitores,
            )
            self._repovoar_lista()
            self.lista.setCurrentRow(self.modelo.clamped_index())
        elif acao is PageSwitch.CLEAR:
            self.limpar()
            self.estado.emit(f"Página {pagina + 1}: sem reconhecimento ainda. Rode o OCR.")

    def selecionar_da_pagina(self, pagina: int, itens: Sequence[RecognizedDiagram], indice: int) -> bool:
        """Seleciona um diagrama lido desta página, trazendo-a de volta se o editor mostra um recorte ou uma amostra.

        `False`: a pessoa quis ficar com o que estava aberto.
        """
        chave = (self._documento(), pagina)
        if self.modelo.page_key != chave:
            if not self.pode_trocar():
                return False
            self.lembrar_pagina()
            self.modelo.clear()
            self.restaurar_pagina(pagina)
            if self.modelo.page_key != chave:  # a página já tinha saído do cache
                self.carregar_pagina(itens, chave=chave[0], pagina=pagina)
        self.lista.setCurrentRow(indice)
        return True

    def descartar_livro(self, documento: str) -> None:
        """Esquece o que foi lido daquele livro. Chamado ao abrir outro."""
        self.paginas.discard_document(documento)
        for chave in [c for c in self._opinioes if c[0] == chave_do_livro(documento)]:
            del self._opinioes[chave]


    # ------------------------------------------- o que a sala de estudo pergunta (S-269/S-282)

    def posicao_de_estudo(self, *, lance_de: Callable[[int, int], int | None] | None = None) -> Any:
        """A posição do diagrama selecionado, **inteira**: campo, vez, lance e endereço no livro.

        **O adaptador é daqui, e o núcleo é de `ui/sala_declarada.py`.** Montar a posição é
        decisão -- a S-269 mediu que *todo* estudo abria com as brancas a jogar e sem direito a
        roque --, e de onde sai o texto da FEN é do toolkit: no Tk o estado vivo é o widget, aqui é
        o modelo. É a mesma divisão de `linhas_de_fonte` na fita.

        **A página vem do `page_key`, e não da página exibida**: o editor pode estar mostrando o
        diagrama de uma página que o visualizador já deixou para trás, e ancorar o estudo na página
        *exibida* o poria na mesa errada. Item da fila e amostra do dataset não têm par, e ali o
        estudo nasce avulso -- que é o que ele é.
        """
        indice = self.modelo.clamped_index()
        chave = self.modelo.page_key
        lados = self.modelo.side_edits
        fens = self.modelo.fen_edits
        return posicao_de_estudo(
            fens[indice] if 0 <= indice < len(fens) else "",
            lados[indice] if 0 <= indice < len(lados) else "w",
            documento=chave[0] if chave is not None else "",
            pagina=chave[1] if chave is not None else -1,
            diagrama=indice if chave is not None else -1,
            lance=(lance_de(chave[1], indice) if chave is not None and lance_de is not None else None),
        )

    def recorte_de(self, ancora: Any) -> Any:
        """O recorte daquele diagrama, como este painel o tem em memória (S-282).

        `None` quando o editor está mostrando **outra** página: o recorte tem de ser o do diagrama
        que ancorou o estudo, e não o do que está selecionado agora -- mostrar o segundo seria pôr
        lado a lado duas posições diferentes dizendo que são a mesma, que é o defeito exato que a
        miniatura existe para impedir.
        """
        chave = self.modelo.page_key
        if not getattr(ancora, "valida", False) or chave is None:
            return None
        if chave[0] != ancora.documento or int(chave[1]) != int(ancora.pagina):
            return None
        if not 0 <= int(ancora.diagrama) < len(self.modelo.items):
            return None
        return getattr(self.modelo.items[int(ancora.diagrama)], "board_rgb", None)

    def carregar_avulsos(self, itens: Sequence[RecognizedDiagram]) -> bool:
        """Abre um recorte de área ou uma imagem local. **Vínculo `NONE`** (S-49).

        `NONE` é "não há nada para onde voltar": o que entrou não veio de página nenhuma, de item
        de fila nenhum e de linha de dataset nenhuma, então `Ctrl+S` grava amostra nova e virar a
        página não pode restaurar coisa alguma por cima disto. `False`: a pessoa ficou com o que estava aberto.
        """
        if not self.pode_trocar():
            return False
        self.lembrar_pagina()
        self.modelo.load(list(itens), binding=EditorBinding.NONE)
        self._repovoar_lista()
        if self.modelo.items:
            self.lista.setCurrentRow(0)
        else:
            self._atualizar_tudo()
        return True

    def carregar_item_de_revisao(self, item: Any, posicao: int) -> bool:
        """Abre um item da fila no editor, **já na casa suspeita** (S-22). `False` se a imagem sumiu.

        Abrir na casa suspeita é o que a fila pede do "corrigir agora": sem isso a pessoa recebe o
        tabuleiro inteiro de novo e a fila não economizou nada.

        **O vínculo é `REVIEW`**, e é ele que faz `Ctrl+S` também fechar o item na fila. O que
        estava aberto antes vai para o cache da página dele -- navegar depois não pode apagar o
        item da fila nem confundi-lo com resultado de página.
        """
        from chess_diagram_ocr.atomic_io import read_board_image

        tabuleiro_rgb = read_board_image(item.board_image)
        if tabuleiro_rgb is None:
            QMessageBox.critical(self, "Fila de revisão", f"Miniatura não encontrada:\n{item.board_image}")
            return False
        if not self.pode_trocar():
            return False

        placement = str(item.fen).split(" ")[0]
        self.lembrar_pagina()
        # A fila guarda as 64 confianças, e não a matriz (64, 13) -- ela custaria ~5,6 MB por livro
        # em JSON (decisão da S-22). Então vem a rampa de calor, e não a dica das três classes.
        diagrama = RecognizedDiagram.from_label(
            tabuleiro_rgb,
            placement,
            side_to_move=item.side_to_move,
            side_to_move_source="queue",
            side_to_move_reason="; ".join(item.reasons),
            min_confidence=item.min_confidence,
            mean_confidence=item.min_confidence,
            uncertain_squares=list(item.uncertain_squares),
            square_confidences=list(item.square_confidences),
            changed_squares=list(item.changed_squares),
        )
        self.modelo.load(
            [diagrama],
            [placement],
            [str(item.side_to_move)],
            binding=EditorBinding.REVIEW,
            review_position=posicao,
        )
        self._repovoar_lista()
        self.lista.setCurrentRow(0)
        casa = getattr(item, "first_uncertain_square", None)
        if casa is not None:
            self.tabuleiro.modelo.select(int(casa))
            self.tabuleiro.update()
        self.estado.emit(f"Revisão {item.label}: {'; '.join(item.reasons)}")
        return True

    def carregar_amostra(self, row: Any, samples_dir: Path) -> bool:
        """Abre uma amostra do dataset no editor. **Salvar regrava a linha**, não cria outra.

        É o vínculo `SAMPLE`, e ele existe para não repetir o defeito da S-23: uma segunda amostra
        da mesma imagem, com o rótulo velho ao lado do novo.
        """
        from chess_diagram_ocr.atomic_io import read_board_image

        caminho = row.image_path(samples_dir)
        tabuleiro_rgb = read_board_image(str(caminho))
        if tabuleiro_rgb is None:
            QMessageBox.critical(self, "Dataset", f"Imagem não encontrada:\n{caminho}")
            return False
        if not self.pode_trocar():
            return False

        lado = row.side_to_move if row.side_to_move in ("w", "b") else "w"
        self.lembrar_pagina()
        diagrama = RecognizedDiagram.from_label(
            tabuleiro_rgb,
            row.placement,
            side_to_move=lado,
            side_to_move_source="manual",
            side_to_move_reason="rotulo do dataset",
            detection_source=row.detection_source,
        )
        # A legalidade sai da própria posição rotulada, e não das colunas do CSV: o rótulo foi
        # gravado com um lado a jogar, e é com ele que a checagem tem de bater (S-17).
        diagrama.resolve_legality()
        # A amostra já tem PNG, então já tem chave: a marca anotada antes -- aqui ou na conferência
        # da importação -- aparece, e cada anotação nova vai direto para o disco.
        sobre_as_marcas = ""
        try:
            self.anotacoes.abrir_amostra(
                diagrama, caminho, nome=row.filename, livro=str(getattr(row, "source_pdf", "") or "")
            )
        except (OSError, ValueError) as exc:
            logger.warning("Marcas de %s não lidas: %s", row.filename, exc)
            sobre_as_marcas = f" As marcas dela não foram lidas: {exc}"
        self.modelo.load(
            [diagrama],
            [row.placement],
            [lado],
            binding=EditorBinding.SAMPLE,
            editing_sample=row.filename,
        )
        self.modelo.mark_saved(0)  # a vez declarada é `manual`, e sem isto a amostra intacta contaria como por gravar
        self._repovoar_lista()
        self.lista.setCurrentRow(0)
        self.estado.emit(f"Editando amostra {row.filename} (Ctrl+S regrava o rótulo).{sobre_as_marcas}")
        return True

    def _regravar_linha(self, alvo: SaveTarget, *, permitir_ilegal: bool) -> bool:
        """Regrava o rótulo da amostra aberta, em vez de criar outra (S-23).

        **Sem caixa de sucesso** (S-164): a frase do rodapé diz a mesma coisa, e um clique para
        confirmar que deu certo é o que treina a pessoa a fechar caixas sem ler -- inclusive as
        que perguntam alguma coisa.
        """
        from chess_diagram_ocr.dataset_browser import update_row

        nome = alvo.filename or ""
        try:
            atualizado = update_row(
                self._csv_de_rotulos,
                nome,
                fen=alvo.fen,
                side_to_move=alvo.side,
                corrected_by=alvo.route,
                allow_illegal=permitir_ilegal,
            )
        except ValueError as exc:
            QMessageBox.critical(self, "Dataset", str(exc))
            return False
        if not atualizado:
            QMessageBox.critical(self, "Dataset", f"Amostra não encontrada no CSV: {nome}")
            return False
        self.estado.emit(f"Rótulo de {nome} regravado.")
        self.modelo.mark_saved(alvo.index)  # regravado é gravado (A7)
        # **Não emite `salvou`**, e é resposta: regravar a linha de uma amostra que já existia não
        # faz diagrama nenhum ficar verde na página -- ele já estava. O que mudou foi o rótulo, e
        # disso quem precisa saber é a aba Dataset.
        self.regravou.emit()
        return True


    def limpar(self) -> None:
        """Desfaz o vínculo e esvazia o painel. É o estado de abertura."""
        self.modelo.clear()
        self._repovoar_lista()
        self._atualizar_tudo()

    def _repovoar_lista(self) -> None:
        """Repõe a lista, e **some com ela quando não há item** (F9-C2, §7 item 14).

        O crítico do ciclo 1: *"a `QListWidget` de 1059×140 não pode ficar vazia e com anel de
        foco"* -- 148 kpx do topo da tela principal ocupados pelo elemento mais destacado da
        janela, que era uma lista sem nada dentro. O §7 dá duas saídas e esta é a segunda: a lista
        **colapsa a zero** quando não há diagrama, e o que a pessoa vê no lugar dela é o tabuleiro,
        que é onde ela vai trabalhar. Ela volta inteira no primeiro diagrama reconhecido.
        """
        self._montando = True
        try:
            self.lista.clear()
            for posicao, item in enumerate(self.modelo.items):
                self.lista.addItem(self._texto_do_item(item, posicao))
            self.seletor.setMaximum(max(1, len(self.modelo.items)))
            self.lista.setVisible(bool(self.modelo.items))
        finally:
            self._montando = False

    # -------------------------------------------------------------------------- navegação

    def andar(self, passo: int) -> None:
        """Anda na lista, **parando nas pontas**.

        Não dá a volta: quem aperta `→` no último diagrama quer o último, e voltar ao primeiro
        faz a pessoa perder onde estava numa página de nove.
        """
        if not self.modelo.items:
            return
        self.lista.setCurrentRow(min(len(self.modelo.items) - 1, max(0, self.lista.currentRow() + passo)))

    def _pediu_diagrama(self, numero: int) -> None:
        if self._montando or not self.modelo.items:
            return
        self.lista.setCurrentRow(min(len(self.modelo.items), max(1, numero)) - 1)

    def _trocou_de_item(self, linha: int) -> None:
        # O lance digitado entra **antes** de a seleção mudar, e não só no `editingFinished`:
        # `→` com o foco no campo de FEN não tira o foco do campo de lance, e o que a pessoa
        # digitou iria embora sem aviso. Grava em `_alvo_do_lance`, que é quem o campo mostra.
        self._gravar_lance()
        if not 0 <= linha < len(self.modelo.items):
            self._atualizar_tudo()
            return
        self.modelo.select(linha)
        # **A pilha é zerada na troca** (S-229): ela é por diagrama, e `Ctrl+Z` depois de andar
        # tem de devolver a posição anterior *deste* diagrama, não a correção do vizinho.
        self.historico.zerar(self._estado_de(linha))
        self._mostrando_reparadas = False
        self.selecionou.emit(linha)
        self._atualizar_tudo()

    def _estado_de(self, indice: int | None = None) -> EstadoComMarcas:
        """O que entra na pilha: colocação, lado, procedência (A7, S-888) e marcas do diagrama."""
        idx = self.modelo.clamped_index() if indice is None else indice
        item = self.modelo.items[idx] if 0 <= idx < len(self.modelo.items) else None
        marcas = self.anotacoes.marcas_de(item) if item is not None else mc.MarcasDoDiagrama()
        return EstadoComMarcas(self.modelo.state_at(idx), marcas)

    # ---------------------------------------------------------------------------- edição

    def _tabuleiro_mudou(self, placement: str) -> None:
        """Toda edição no tabuleiro guarda no editor e entra na pilha.

        **Menos a peça que uma marca tirou**: ela entra junto com a marca, em `_marcas_mudaram`,
        que vem logo depois -- um clique, um passo do `Ctrl+Z`.
        """
        linha = self.modelo.clamped_index()
        if not self.modelo.items:
            return
        self.modelo.apply_placement(placement, linha)
        if not self.tabuleiro.esvaziando_por_marca():
            self.historico.registrar(self._estado_de(linha))
        # O contador que decide o `Ctrl+Z` quando o foco não está em desfazível nenhum (S-243).
        self._edicao += 1
        self._atualizar_tudo()

    def _casa_selecionada(self, indice: object) -> None:
        """O sinal traz `object` porque `None` -- "nada selecionado" -- é resposta legítima."""
        if not isinstance(indice, int):
            return
        self.estado.emit(f"Casa {square_name(indice)} selecionada.")

    # ------------------------------------------------------------------- marcas impressas

    def _pincel_mudou(self, simbolo: object) -> None:
        """Pegar uma peça larga a marca: só uma das duas paletas tem algo na mão."""
        if simbolo is not None and self.paleta_de_marcas.escolhido is not None:
            self.paleta_de_marcas.largar()

    def _ferramenta_mudou(self, tipo: object) -> None:
        """Pegar uma marca larga a peça, e a linha das marcas aparece para dizer o que há."""
        if tipo is not None and self.paleta.escolhido is not None:
            self.paleta.largar()
        self._mostrar_marcas()

    def _marcas_mudaram(self, marcas: mc.MarcasDoDiagrama) -> None:
        """Uma anotação no tabuleiro: guarda no diagrama, no disco se a amostra já existe, e na pilha."""
        item = self.modelo.current
        if item is None:
            return
        self._guardar_marcas(item, marcas)
        self.historico.registrar(self._estado_de())
        self._edicao += 1
        self.recorte.definir_marcas(marcas)
        self._mostrar_marcas()
        self._atualizar_botoes(False)

    def _guardar_marcas(self, item: RecognizedDiagram, marcas: mc.MarcasDoDiagrama) -> None:
        """As marcas do diagrama, no disco se a amostra já existe. A falha é dita, e a marca fica."""
        if marcas == self.anotacoes.marcas_de(item):
            return
        if self.modelo.page_key is not None and self.modelo.binding is EditorBinding.PAGE:
            self.anotou_marcas.emit(*self.modelo.page_key, self.modelo.clamped_index(), marcas)
        try:
            self.anotacoes.mudar(item, marcas)
        except (OSError, ValueError) as exc:
            logger.warning("Marcas não gravadas: %s", exc)
            self.estado.emit(f"As marcas não foram gravadas: {exc}")

    def definir_opinioes(self, livro: object, pagina: int, opinioes: object) -> None:
        """O que os leitores de marcas viram na página, de `marcas_da_leitura`. Slot: não levanta (qFatal no PyQt6)."""
        if not isinstance(opinioes, list) or livro != chave_do_livro(self._documento()):
            return
        self._opinioes[chave_do_livro(self._documento()), int(pagina)] = tuple(opinioes)
        self._sugerir_marcas()
        self._mostrar_marcas()

    def _sugerir_marcas(self) -> None:
        """Põe no tabuleiro a sugestão do diagrama aberto, ou tira a do anterior."""
        opiniao: om.Opiniao | None = None
        if self.modelo.page_key is not None and self.modelo.binding is EditorBinding.PAGE and not self.anotacoes.erro:
            documento, pagina = self.modelo.page_key
            lidas = self._opinioes.get((chave_do_livro(documento), int(pagina)), ())
            # Outra contagem é outra leitura da página, e a sugestão do diagrama 2 seria a de outro.
            if len(lidas) == len(self.modelo.items):
                opiniao = lidas[self.modelo.clamped_index()] if lidas else None
        opiniao = opiniao or om.Opiniao()
        self.tabuleiro.definir_sugestao(opiniao.casas, opiniao.tracos)

    def _mostrar_marcas(self) -> None:
        """A frase das marcas do diagrama aberto, a da sugestão, e se a linha delas aparece."""
        item = self.modelo.current
        marcas = self.anotacoes.marcas_de(item) if item is not None else mc.MarcasDoDiagrama()
        frase = mc.descrever(marcas)
        if not frase:
            texto = "Nenhuma marca neste diagrama."
        elif self.anotacoes.no_disco(item):
            texto = f"Marcas: {frase}."
        else:
            texto = f"Marcas: {frase} — vão para o dataset de marcas quando o diagrama for salvo."
        sugeridas = mc.MarcasDoDiagrama(casas=self.tabuleiro.sugestao_pendente(), tracos=self.tabuleiro.tracos_pendentes())
        if not sugeridas.vazia:
            sugestao = f"Sugestão, ainda não anotada: {mc.descrever(sugeridas)}."
            texto = f"{texto}\n{sugestao}" if frase else sugestao
        self.lbl_marcas.setText(texto)
        self.btn_sugestao.setVisible(not sugeridas.vazia)
        com_mao = self.paleta_de_marcas.escolhido is not None
        self.linha_de_marcas.setVisible(item is not None and (com_mao or not marcas.vazia or not sugeridas.vazia))

    def _gravar_marcas_da_amostra(self, indice: int, caminho: Path) -> str:
        """A amostra foi gravada: as marcas do diagrama vão com ela. Devolve o fim da frase do rodapé.

        **Depois da amostra, e fora do `try` dela** (S-318): a amostra está no disco, e uma falha
        aqui é dita como falha das marcas -- dizer "falha ao salvar" faria a pessoa gravar de novo.
        """
        origem = self.modelo.origin
        livro = Path(origem.document).name if origem is not None and origem.document else ""
        try:
            gravou = self.anotacoes.gravou_amostra(self.modelo.items[indice], caminho, livro=livro)
        except (OSError, ValueError) as exc:
            logger.warning("Marcas da amostra %s não gravadas: %s", caminho, exc)
            self._marcas_que_falharam += 1
            return f", mas as marcas não: {exc}"
        return ", com as marcas." if gravou else ""

    def aplicar_fen(self) -> None:
        """`Ctrl+Enter`: lê o campo de texto e põe no tabuleiro. É a quarta origem da S-229.

        FEN inválida **avisa e não muda nada**: aceitar um campo de peças malformado daria 64
        casas inventadas, e quem digitou não saberia que o que está na tela não é o que escreveu.

        **A vez digitada também se aplica** (S-893): o campo mostra a FEN inteira, e ler só as
        peças descartava o `b` digitado e reescrevia o campo com o `w` de antes. Peças e vez são
        um gesto só, então um `Ctrl+Z` desfaz os dois; a vez que não é `w` nem `b` recusa tudo.
        """
        if not self.modelo.items:
            return
        texto = self.campo_fen.text().strip()
        placement = board_edit.placement_of(texto)
        if not board_edit.is_valid_placement(placement):
            self.estado.emit("A FEN digitada não descreve um tabuleiro: nada foi aplicado.")
            return
        try:
            lado = board_edit.side_of(texto)
        except ValueError:
            self.estado.emit("A vez da FEN digitada não é w nem b: nada foi aplicado.")
            return
        indice = self.modelo.clamped_index()
        if placement != self.modelo.fen_at(indice):
            self.modelo.apply_placement(placement, indice)
            self._edicao += 1
        if lado is not None and lado != self.modelo.side_at(indice):
            self.modelo.set_side(lado, indice)
            self._edicao += 1
        self.historico.registrar(self._estado_de(indice))
        self._atualizar_tudo()

    # ---------------------------------------------------------------- número do lance (S-71)

    def _alvo_do_lance_atual(self) -> tuple[int, int] | None:
        """(página, diagrama) do que está no editor, ou `None` se não é resultado de página.

        Item da fila e amostra do dataset não têm par: a anotação é do diagrama **daquele livro
        naquela página**, e uma amostra solta do `labels.csv` não sabe mais de onde veio com essa
        precisão. Ali o campo fica cinza, em vez de gravar no diagrama errado.
        """
        if self.modelo.page_key is None or not self.modelo.items:
            return None
        return (int(self.modelo.page_key[1]), self.modelo.clamped_index())

    def sincronizar_lance(self) -> None:
        """Traz para o campo o lance do diagrama selecionado, como a galeria o tem agora.

        Público porque a Galeria edita o mesmo número: a janela chama isto quando a anotação do
        livro muda, e o `showEvent` chama ao voltar para este modo.
        """
        # Guarda e devolve `_montando` em vez de zerá-lo: `_atualizar_tudo` chama isto de dentro
        # do próprio bloco de montagem, e zerar aqui abriria o laço que ele fecha.
        montando = self._montando
        self._montando = True
        try:
            self._alvo_do_lance = self._alvo_do_lance_atual()
            if self._alvo_do_lance is None:
                self.campo_lance.setText("")
                self.campo_lance.setEnabled(False)
                return
            self.campo_lance.setEnabled(True)
            numero = self.lance_de(*self._alvo_do_lance)
            self.campo_lance.setText("" if numero is None else str(numero))
        finally:
            self._montando = montando

    def _gravar_lance(self) -> None:
        """Grava o que está no campo. Em branco **apaga** a declaração.

        Só grava quando o valor muda de fato: o campo confirma no `editingFinished`, que dispara
        a cada passagem do foco, e regravar o mesmo número reescreveria o JSON do livro inteiro a
        cada clique fora do campo.
        """
        alvo = self._alvo_do_lance
        if self._montando or alvo is None:
            return
        digitado = self.campo_lance.text().strip()
        atual = self.lance_de(*alvo)
        if not digitado:
            if atual is not None:
                self.gravar_lance(alvo[0], alvo[1], None)
                self.estado.emit(f"Diagrama {alvo[1] + 1}: número do lance apagado.")
            return
        try:
            numero = int(digitado)
        except ValueError:
            numero = 0
        if numero <= 0:
            # Devolver o campo ao valor gravado e não abrir caixa: digitar e apagar é normal,
            # e um diálogo por tecla errada tornaria o painel insuportável.
            self.estado.emit(f"Número de lance inválido: {digitado!r}. Use um inteiro positivo.")
            self.campo_lance.setText("" if atual is None else str(atual))
            return
        if numero == atual:
            return
        self.gravar_lance(alvo[0], alvo[1], numero)
        self.estado.emit(f"Diagrama {alvo[1] + 1}: lance {numero}.")

    def showEvent(self, evento: Any) -> None:  # noqa: N802 - nome do Qt
        """Ao voltar a este modo, o campo relê a galeria: ela pode ter editado o mesmo lance."""
        super().showEvent(evento)
        self.sincronizar_lance()

    def _trocou_o_lado(self) -> None:
        if self._montando:
            return
        botao = self._lados.checkedButton()
        if botao is None or not self.modelo.set_side(str(botao.property("lado"))):
            return
        # **A troca entra na pilha** (A7): era a única das sete origens de mudança fora do
        # `Ctrl+Z`, e um clique no rádio errado se desfazia pela peça de trás, não pelo lado.
        self.historico.registrar(self._estado_de())
        self._edicao += 1
        # A legalidade depende de quem joga: trocar a vez pode resolver o "xeque invertido" sem
        # mexer em nenhuma peça (S-17).
        self._atualizar_tudo()
        self.estado.emit(f"Diagrama {self.modelo.clamped_index() + 1}: lado a jogar definido.")

    def contem(self, widget: object) -> bool:
        """Este widget está dentro deste painel? É o que decide de quem é o `Ctrl+Z` (S-243)."""
        return qt_atalhos.contem(self, widget)

    @property
    def edicao(self) -> int:
        """Contador que só cresce, como manda `ui/desfazivel.Desfazivel`. Zero = nunca editado."""
        return self._edicao

    def desfazer(self) -> None:
        """`Ctrl+Z`: devolve a posição anterior deste diagrama."""
        self._voltar(self.historico.desfazer(), MOTIVO_SEM_DESFAZER)

    def refazer(self) -> None:
        """`Ctrl+Y`: repõe o que o desfazer tirou."""
        self._voltar(self.historico.refazer(), MOTIVO_SEM_REFAZER)

    def _voltar(self, estado: EstadoComMarcas | None, motivo: str) -> None:
        """Repõe um estado da pilha inteiro -- posição, vez, procedência (S-888) e marcas.

        A marca desfeita depois do Salvar sai do disco também: o `anotacoes.json` diz o que está
        no diagrama agora, como a anotação feita depois do Salvar já dizia.
        """
        if estado is None:
            self.estado.emit(motivo)
            return
        self.modelo.restore(estado.diagrama, self.modelo.clamped_index())
        item = self.modelo.current
        if item is not None:
            self._guardar_marcas(item, estado.marcas)
        self._atualizar_tudo()

    def limpar_tabuleiro(self) -> None:
        """Esvazia as 64 casas -- e a pilha guarda a posição de antes, então é desfazível."""
        if not self.modelo.items:
            return
        self.modelo.apply_placement(board_edit.EMPTY_PLACEMENT, self.modelo.clamped_index())
        self.historico.registrar(self._estado_de())
        self._edicao += 1
        self._atualizar_tudo()
        self.estado.emit("Tabuleiro esvaziado. Ctrl+Z devolve a posição.")

    # ------------------------------------------------------- os estados com ação (C1/X5)

    def _alternar_reparadas(self) -> None:
        """Pinta (ou despinta) as casas que o decodificador trocou, e seleciona a primeira."""
        if not self.modelo.items:
            return
        self._mostrando_reparadas = not self._mostrando_reparadas
        item = self.modelo.items[self.modelo.clamped_index()]
        casas = [int(c) for c in item.changed_squares]
        self._atualizar_tudo()
        # Depois da repintura: `mostrar` zera a seleção, e a casa selecionada é o que o recorte
        # ao lado espelha -- é assim que a pessoa acha a primeira reparada no diagrama impresso.
        if self._mostrando_reparadas and casas:
            self.tabuleiro.selecionar_casa(casas[0])
        nomes = ", ".join(square_name(c) for c in casas)
        self.estado.emit(
            f"Casas reparadas pelo decodificador: {nomes}."
            if self._mostrando_reparadas
            else "Casas reparadas escondidas."
        )

    def trancar_gravacao(self, trancado: bool) -> None:
        """Só o gravar desligado durante uma leitura (passo C2): a lista, o tabuleiro e a
        paleta continuam usáveis. Gravar no meio de uma leitura escreveria a amostra de uma
        página que está sendo substituída -- é a única condição que a janela conhece."""
        self._gravacao_trancada = bool(trancado)
        vazio = not self.modelo.items
        for botao in (self.btn_salvar, self.btn_salvar_todos):
            botao.setEnabled(not trancado and not vazio)
            if trancado and not vazio:
                self._explicar(botao, "salvar", MOTIVO_LEITURA_EM_CURSO)

    def mostrar_vazio_sem_modelo(self) -> None:
        """O estado vazio quando o `.pt` falta (passo C2): a lista limpa e a frase dizendo
        onde apontar o modelo, em vez de uma caixa de aviso que só nomeia o arquivo."""
        self.modelo.clear()
        self._atualizar_tudo()
        self.estado.emit("Sem modelo de casas: aponte o arquivo .pt em Ferramentas ▸ Configurações…")

    # ------------------------------------------------------------------- segunda opinião (C3)

    def leitor_da_segunda_opiniao(self) -> Any:
        """O segundo leitor que a configuração autoriza (`local_reader`), ou `None`."""
        try:
            from chess_diagram_ocr.settings import load_settings
            from chess_diagram_ocr.tsoj_reader import build_local_provider

            return build_local_provider(load_settings().local_reader)
        except Exception:  # noqa: BLE001 - sem configuração legível não há segundo leitor
            logger.exception("A configuração do segundo leitor não pôde ser lida.")
            return None

    def _segunda_opiniao_configurada(self) -> bool:
        try:
            from chess_diagram_ocr.settings import load_settings

            return bool(load_settings().local_reader.is_usable)
        except Exception:  # noqa: BLE001
            return False

    def motivo_sem_segunda_opiniao(self) -> str:
        """Por que o botão está escondido: sem diagrama, ou sem leitor configurado (com o caminho)."""
        if not self.modelo.items:
            return MOTIVO_SEM_DIAGRAMA
        try:
            from chess_diagram_ocr.settings import load_settings

            return load_settings().local_reader.disabled_reason()
        except Exception:  # noqa: BLE001
            return "Segunda opinião indisponível: a configuração não pôde ser lida."

    def segunda_opiniao(self) -> None:
        """Lê o diagrama selecionado com o segundo leitor, de **outra família** que o de produção
        (C3, S-66): as casas em que os dois discordam ficam marcadas (`DIVERGENTE`) e o `Tab`
        as percorre; a posição passa a ser a do segundo leitor, como edição desfazível, e a
        amostra gravada leva `corrected_by=segunda-opiniao`. Um leitor que é cópia do primeiro
        cobriria zero casas erradas -- é a sabotagem de `benchmarks/second_opinion_gate.py`."""
        if not self.modelo.items:
            return
        leitor = self.leitor_da_segunda_opiniao()
        if leitor is None:
            self.estado.emit(self.motivo_sem_segunda_opiniao()
                             or "Segunda opinião indisponível: o leitor configurado não pôde ser carregado.")
            return
        indice = self.modelo.clamped_index()
        item = self.modelo.items[indice]
        recorte = getattr(item, "board_rgb", None)
        if recorte is None:
            self.estado.emit("Este diagrama não tem recorte para o segundo leitor ler.")
            return
        if self._segunda_em_curso is not None:
            self.estado.emit("A segunda opinião já está sendo lida.")
            return
        from chess_diagram_ocr.qt.trabalho import Tarefa, manter_viva

        # **Sem pai, e viva até acabar** (`manter_viva`, F9-C2): uma `Tarefa` filha do painel é
        # destruída com ele, e o destrutor de `QThread` aborta o processo se a thread ainda
        # corre -- fechar a janela nos ~7 s da primeira carga do leitor era esse caso. Os slots
        # abaixo perguntam se o painel ainda existe antes de o tocar, pelo mesmo motivo.
        tarefa = manter_viva(Tarefa(lambda: leitor.predict(recorte), nome="segunda opinião"))
        painel = weakref.ref(self)
        item_lido = item   # o parecer é **deste** diagrama: se a página mudou, ele não vale mais
        nome = leitor.name

        def chegou(placement: object) -> None:
            vivo = painel()
            if vivo is not None and not sip.isdeleted(vivo):
                vivo._chegou_a_segunda(indice, item_lido, str(placement), nome)

        def falhou(mensagem: str, _excecao: object) -> None:
            vivo = painel()
            if vivo is not None and not sip.isdeleted(vivo):
                vivo.estado.emit(f"A segunda opinião falhou: {mensagem}")

        def terminou() -> None:
            vivo = painel()
            if vivo is not None and not sip.isdeleted(vivo):
                vivo._terminou_a_segunda()

        tarefa.pronto.connect(chegou)
        tarefa.falhou.connect(falhou)
        tarefa.finished.connect(terminou)
        self._segunda_em_curso = tarefa
        self.btn_segunda.setEnabled(False)
        self.estado.emit(f"Lendo o diagrama com {leitor.name}…")
        tarefa.start()

    def _terminou_a_segunda(self) -> None:
        self._segunda_em_curso = None
        self.btn_segunda.setEnabled(True)

    def _chegou_a_segunda(self, indice: int, item_lido: object, placement: str, nome: str) -> None:
        # A página (ou a leitura) mudou no meio: o parecer é de um diagrama que não está mais
        # aqui -- o índice sozinho não chega, porque outra página tem um diagrama nesse índice.
        if not (0 <= indice < len(self.modelo.items)) or self.modelo.items[indice] is not item_lido:
            self.estado.emit("A segunda opinião chegou depois de a página mudar e foi descartada.")
            return
        try:
            parecer = self.modelo.mark_second_opinion(indice, placement, reader=nome)
        except ValueError as exc:
            self.estado.emit(f"A segunda opinião veio malformada: {exc}")
            return
        if parecer is None:
            return
        self._registrar_se_selecionado(indice)
        self._edicao += 1
        self._atualizar_tudo()
        self.estado.emit(parecer.describe())

    def adotar_do_livro(self, indice: int, item_lido: object, placement: str, lado: str, nota: str) -> bool:
        """A posição e o lado a jogar do nó do PGN do livro no lugar da leitura (S-590).

        Mesma guarda da segunda opinião: o livro casa em segundo plano, e um índice de outra
        página não é este diagrama. Desfazível como qualquer edição **quando o diagrama é o
        selecionado**; nos outros da página a adoção não entra na pilha (S-887, ver
        `_registrar_se_selecionado`).
        """
        if not (0 <= indice < len(self.modelo.items)) or self.modelo.items[indice] is not item_lido:
            return False
        if not self.modelo.mark_from_book(indice, placement, lado, note=nota):
            return False
        self._registrar_se_selecionado(indice)
        self._edicao += 1
        self._atualizar_tudo()
        return True

    def _registrar_se_selecionado(self, indice: int) -> None:
        """Põe na pilha a mudança que chegou de segundo plano, se ela é do diagrama selecionado.

        **A pilha é do selecionado** (S-229), e o que chega em segundo plano -- o parecer da
        segunda opinião, o PGN do livro adotado em cada diagrama da página -- pode ser de outro.
        Registrar o estado do diagrama 1 na pilha do 0 fazia o `Ctrl+Z` seguinte pôr no 0 a
        posição e a vez do 1, sem aviso, e o `Ctrl+S` gravá-las com o rótulo do 0 (S-887). A
        mudança num índice não selecionado fica sem desfazer: a pilha zera ao trocar de diagrama,
        então não haveria como desfazê-la de qualquer modo.
        """
        if indice == self.modelo.clamped_index():
            self.historico.registrar(self._estado_de(indice))

    def _girar_180(self) -> None:
        """A outra leitura possível: a posição girada de 180°, como edição desfazível."""
        if not self.modelo.items:
            return
        indice = self.modelo.clamped_index()
        girada = _girar_180(self.modelo.fen_at(indice))
        self.modelo.apply_placement(girada, indice)
        self.historico.registrar(self._estado_de(indice))
        self._edicao += 1
        self._atualizar_tudo()
        self.estado.emit("Posição girada de 180°. Ctrl+Z desfaz.")

    def _trocar_o_lado_do_conflito(self) -> None:
        """O rótulo «texto e posição discordam» ganha ação: trocar a vez, desfazível."""
        if not self.modelo.items:
            return
        indice = self.modelo.clamped_index()
        outro = "b" if self.modelo.side_at(indice) != "b" else "w"
        self.modelo.set_side(outro, indice)
        self.historico.registrar(self._estado_de(indice))
        self._edicao += 1
        self._atualizar_tudo()
        self.estado.emit(f"Diagrama {indice + 1}: lado a jogar definido. Ctrl+Z desfaz.")

    # -------------------------------------------------------------------------- gravação

    def _gravacao_recusada(self) -> bool:
        """A tranca vale para o comando, e não só para o botão: o menu e o `Ctrl+S` chegam por fora dele."""
        if not (self._gravacao_trancada or not self.isEnabled()):
            return False
        self.estado.emit(MOTIVO_LEITURA_EM_CURSO if self._gravacao_trancada else MOTIVO_PAINEL_TRANCADO)
        return True

    def salvar_atual(self) -> None:
        """Grava a posição corrigida. **O que "salvar" significa é decisão do modelo** (S-49)."""
        if self._gravacao_recusada():
            return
        if not self.modelo.items:
            self.estado.emit("Não há diagrama lido para salvar: leia uma página antes.")
            return
        alvo = self.modelo.save_target()
        if not self._gravar_alvo(alvo):
            return
        self.modelo.settled()
        self._atualizar_tudo()

    def salvar_todos(self) -> None:
        """Grava os diagramas da página, um a um, e **conta o que deu certo** (S-318).

        Parar no primeiro erro deixaria metade da página gravada sem dizer quantos; seguir em
        silêncio esconderia a falha. O laço grava o que dá e a frase final diz os dois números.
        """
        if self._gravacao_recusada():
            return
        if not self.modelo.items:
            self.estado.emit("Não há diagrama lido para salvar: leia uma página antes.")
            return
        indices = list(range(len(self.modelo.items)))
        repetidos = self._ja_salvos(indices)
        if repetidos and not self._confirmar_repetidos(repetidos, len(indices)):
            indices = [i for i in indices if i not in repetidos]
            if not indices:
                self.estado.emit(
                    f"Salvar todos: nada a gravar, os {len(repetidos)} diagrama(s) desta "
                    "página já estavam salvos."
                )
                return

        gravados = 0
        self._marcas_que_falharam = 0
        for indice in indices:
            if self._gravar_alvo(self.modelo.save_target(indice), silencioso=True):
                gravados += 1
        self.modelo.settled()
        self._atualizar_tudo()
        falhas = self._marcas_que_falharam
        self.estado.emit(
            f"Salvos {gravados} de {len(indices)} diagramas da página."
            + (f" As marcas de {falhas} não foram gravadas (ver o log)." if falhas else "")
        )

    def _ja_salvos(self, indices: Sequence[int]) -> set[int]:
        """Quais destas posições já têm amostra gravada. Devolve a **posição**, não o nº do diagrama.

        A posição é o índice na lista do editor, que é por onde o laço filtra; o número do
        diagrama (`items[i].index`) é o que a janela conta e o que o CSV grava. Os dois coincidem
        quase sempre, e não é seguro contar com isso -- a conversão fica aqui.

        Vazio quando não há procedência de página -- imagem solta, recorte, item da fila: sem ela
        não há como saber o que já foi salvo, e perguntar sem saber é pior que não perguntar.
        """
        chave = self.modelo.page_key
        if chave is None:
            return set()
        documento, pagina = chave
        salvos = set(self.diagramas_salvos(documento, int(pagina)))
        if not salvos:
            return set()
        return {
            i for i in indices if 0 <= i < len(self.modelo.items) and self.modelo.items[i].index in salvos
        }

    def _confirmar_repetidos(self, repetidos: set[int], total: int) -> bool:
        """A pergunta da S-451, **uma para a página** e não uma por diagrama.

        Uma página de capítulo sobre estrutura tem oito diagramas: perguntar oito vezes a mesma
        coisa treina a pessoa a clicar "sim" sem ler, que é o oposto do que a confirmação existe
        para conseguir.
        """
        numeros = ", ".join(str(self.modelo.items[i].index + 1) for i in sorted(repetidos))
        todos = len(repetidos) == total
        fim = "Salvar novamente?" if todos else 'Salvar novamente? Responder "não" salva apenas os outros.'
        resposta = QMessageBox.question(
            self,
            "Diagramas já salvos",
            f"{len(repetidos)} de {total} diagramas desta página já têm amostra no dataset: "
            f"{numeros}.\n\n"
            "Salvar de novo grava uma segunda linha e uma segunda imagem do mesmo diagrama -- o "
            "que vale a pena se você acabou de corrigir a leitura, e é duplicata se não.\n\n" + fim,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return resposta == QMessageBox.StandardButton.Yes

    def _gravar_alvo(self, alvo: SaveTarget, *, silencioso: bool = False) -> bool:
        """Executa uma gravação. Devolve se ela aconteceu.

        `silencioso` é para o "salvar todos": ali a caixa de erro por diagrama viraria nove
        caixas numa página cheia, e o que quem grava a página inteira precisa é do total.
        """
        fen = compose_fen(alvo.fen.split(" ")[0], alvo.side != "b")
        if not is_valid_fen(fen):
            if not silencioso:
                QMessageBox.critical(self, "Salvar a posição", "A FEN atual é inválida.")
            return False

        confirmada = None if silencioso else self._confirmar_ilegal(alvo)
        if confirmada is False:
            self.estado.emit("Gravação cancelada: posição ilegal não confirmada.")
            return False
        if alvo.kind is SaveKind.REWRITE_ROW:
            # **Regravar, e não gravar de novo** (S-23): quem chegou aqui abriu uma amostra do
            # dataset, e criar uma segunda linha da mesma imagem é o defeito que aquele item
            # fechou. Quem decide qual dos dois é `save_target()`, e ele já decidiu.
            return self._regravar_linha(alvo, permitir_ilegal=confirmada is True)

        # **O `try` cobre a gravação, e só ela** (S-318): um erro no que vem depois produziria
        # "falha ao salvar" sobre uma amostra que **está no disco**, e a pessoa refaria -- uma
        # linha e um PNG duplicados no `labels.csv`.
        try:
            caminho = self._servico.save_sample(
                self.modelo.items[alvo.index],
                alvo.fen,
                csv_path=self._csv_de_rotulos,
                samples_dir=self._csv_de_rotulos.parent / "samples",
                origin=self.modelo.origin,
                side_to_move=alvo.side,
                corrected_by=alvo.route,
                allow_illegal=confirmada is True,
            )
        except Exception as exc:  # noqa: BLE001 - a caixa precisa da mensagem, e o log do rastro
            logger.exception("Falha ao gravar a amostra corrigida.")
            if not silencioso:
                QMessageBox.critical(self, "Erro ao salvar a amostra", f"Falha ao salvar:\n{exc}")
            return False

        self.modelo.mark_saved(alvo.index)  # deixa de ser «não gravado» (A7)
        sobre_as_marcas = self._gravar_marcas_da_amostra(alvo.index, Path(caminho))
        self.salvou.emit(alvo.index)
        self._registrar_decisao(alvo)
        # **Fechar o item da fila vem depois da gravação, e só quando ela aconteceu** (S-22): um
        # item marcado como revisado sobre uma amostra que não entrou no CSV é a fila mentindo
        # sobre o trabalho feito.
        if alvo.settle_position is not None:
            self.revisou.emit(int(alvo.settle_position), alvo.fen, alvo.side)
            self.modelo.settled()
        if not silencioso:
            self.estado.emit(f"Amostra gravada: {Path(caminho).name}{sobre_as_marcas}")
        return True

    def _registrar_decisao(self, alvo: SaveTarget) -> None:
        """A posição gravada vira decisão do diagrama **no livro** (OCR_UI C2, A3; análise §6.2).

        Só com procedência de página: item da fila, amostra do dataset e recorte de área não
        têm retângulo na página, e sem retângulo não há com que a importação casar a decisão.
        Depois do `salvou`, e nunca antes: a amostra é o que a gravação promete; a decisão é o
        que ela passa a fazer a mais, e quem a lê é `qt/decisoes_de_diagrama.py`.
        """
        chave = self.modelo.page_key
        if chave is None or not (0 <= alvo.index < len(self.modelo.items)):
            return
        # O DPI é o da leitura desta página (o cache sabe), não o de Configurações… agora:
        # com o `quad` em pixels do render, um DPI trocado depois daria um retângulo que
        # nunca casa. `bbox_pdf` (pontos) é a via normal e não depende disto.
        lidos = self.paginas.params_of(chave[0], int(chave[1]))
        caminho = decisoes_de_diagrama.gravar_decisao(
            chave[0],
            page_index=int(chave[1]),
            item=self.modelo.items[alvo.index],
            placement=alvo.fen,
            side=alvo.side,
            dpi=(lidos.dpi if lidos is not None else self._parametros().dpi),
        )
        if caminho is None:
            # Dito, não engolido: a amostra entrou no dataset, mas o EPUB deste livro não vai
            # trazer esta correção (sem retângulo na página, sem a suíte, ou a gravação falhou).
            self.estado.emit(
                "Amostra gravada, mas a correção não foi registrada para a exportação do livro "
                "(ver o log)."
            )

    def _confirmar_ilegal(self, alvo: SaveTarget) -> bool | None:
        """`None` quando a posição é legal, senão a resposta da pessoa.

        Três valores e não dois: legal segue sem caixa nenhuma, "sim" grava com a marca de
        ilegal confirmada, "não" cancela. Colapsar legal com "sim" faria toda amostra normal
        ser gravada como ilegal.
        """
        pergunta = illegal_save_question(compose_fen(alvo.fen.split(" ")[0], alvo.side != "b"))
        if pergunta is None:
            return None
        resposta = QMessageBox.warning(
            self,
            ILLEGAL_SAVE_TITLE,
            pergunta,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return resposta == QMessageBox.StandardButton.Yes

    # -------------------------------------------------------------------------- a pintura

    def _atualizar_tudo(self) -> None:
        """Repõe tudo o que depende do estado. Um lugar só, e é de propósito.

        Cinco widgets dependem do mesmo estado -- tabuleiro, FEN, lado, legalidade e os botões --
        e atualizá-los de dentro de cada gesto foi o que fez `update_views`, `update_legality` e
        `sync_side_widgets` existirem separados no Tk e serem esquecidos um de cada vez.
        """
        vazio = not self.modelo.items
        self._montando = True
        try:
            if vazio:
                self.tabuleiro.mostrar(board_edit.EMPTY_PLACEMENT)
                self.tabuleiro.definir_probabilidades(None)
                self.tabuleiro.definir_marcas(mc.MarcasDoDiagrama())
                self.recorte.limpar()
                self.campo_fen.setText("")
                self.legalidade.setText(MENSAGEM_VAZIA)
                self.material.setText("")
                self.detalhes.setText("")
                self._mostrando_reparadas = False
                self._pintar_estados(None)
            else:
                self._pintar_diagrama()
            # O lance vem da galeria e não do modelo, mas depende do mesmo estado: qual
            # diagrama de qual página está aberto. Cinza nas outras três origens (S-71).
            self.sincronizar_lance()
        finally:
            self._montando = False
        self._atualizar_botoes(vazio)
        self._sugerir_marcas()
        self._mostrar_marcas()
        self.mudou.emit()
        self.posicao_mudou.emit()

    def _pintar_diagrama(self) -> None:
        indice = self.modelo.clamped_index()
        item = self.modelo.items[indice]
        corrigida = self.modelo.fen_at(indice)
        lado = self.modelo.side_at(indice)

        # **A tinta é por margem quando há matriz** (passo 13, tarefa 3), e a mesma `Tinta` vai ao
        # tabuleiro e ao recorte -- decidida uma vez, em `ui/recorte_do_diagrama`.
        lidas_diferente = board_edit.differing_squares(item.placement, corrigida)
        tinta = regra_do_recorte.tinta_do_diagrama(
            item.probs,
            casas_incertas=item.uncertain_squares,
            confiancas=item.square_confidences,
            corrigidas=lidas_diferente,
        )
        # Passo C10: impresso do ponto de vista das pretas, o tabuleiro é desenhado virado
        # para bater com o recorte ao lado -- a posição continua canônica; só a vista gira.
        # Vale também quando a orientação escolheu a leitura de cabeça para baixo
        # (`rotation == 180`): o impresso é o mesmo, visto do outro lado, e é como o recorte
        # já o mapeia (`virado`). Tabuleiro e recorte na mesma vista é o que deixa corrigir
        # olhando para o livro (pedido do usuário, 2026-09-21).
        pretas = bool(getattr(item, "black_point_of_view", False)) or int(item.rotation or 0) == 180
        self.tabuleiro.mostrar(corrigida, incertas=tinta.casas, confiancas=tinta.valores,
                               limiar=tinta.limiar, virado=pretas)
        self.tabuleiro.definir_probabilidades(item.probs)
        # O recorte vira pelo **mesmo** critério: no ponto de vista das pretas a casa canônica
        # `i` está impressa em `63 - i`, exatamente como na leitura de cabeça para baixo -- com
        # `virado` só pela rotação, a tinta, o apontar e o clique no recorte caíam na casa
        # espelhada (achado da revisão antes da crítica, 2026-09-21).
        self.recorte.mostrar(
            getattr(item, "board_rgb", None),
            virado=pretas,
            tinta=tinta,
            leituras=item.probs,
        )
        # As marcas são do diagrama, e não do widget: trocar de diagrama troca as marcas. Só repõe
        # quando diferem, porque `definir_marcas` larga o traço que está sendo arrastado.
        marcas = self.anotacoes.marcas_de(item)
        if self.tabuleiro.marcas() != marcas:
            self.tabuleiro.definir_marcas(marcas)
        self.recorte.definir_marcas(marcas)
        corrigidas: set[int] = set(lidas_diferente)
        if self._mostrando_reparadas:
            # As casas reparadas usam o mesmo anel tracejado do «corrigido» (C1/X5): nos dois
            # casos a casa difere da leitura crua do classificador -- ali pela pessoa, aqui pelo
            # decodificador -- e é o que a pessoa quer conferir.
            corrigidas |= {int(c) for c in item.changed_squares}
        self.tabuleiro.definir_casas_corrigidas(sorted(corrigidas))
        # Passo C8: o `Tab` no tabuleiro percorre as casas que a pessoa ia conferir, a que mais
        # merece o olho primeiro: as âmbar (a tinta por margem, da menor margem para a maior);
        # sem elas, as incertas da leitura; sem elas, as ocupadas da menor confiança para a maior.
        self.tabuleiro.definir_duvidosas(_casas_a_conferir(item, tinta, corrigida))
        # C3: as casas em que a segunda opinião discorda, quando ela já leu este diagrama.
        self.tabuleiro.definir_casas_disputadas(self.modelo.disputed_squares(indice))
        explicacao = explain_position(compose_fen(corrigida, lado != "b"))
        self.tabuleiro.definir_casas_problematicas(explicacao.highlight_squares)
        self.legalidade.setText(explicacao.summary())
        self.material.setText(explicacao.material_line())
        self.campo_fen.setText(compose_fen(corrigida, lado != "b"))
        # Ver `painel_de_estudo._mostrar_fen_do_comeco`: o `setText` deixa o cursor no
        # fim e o campo passa a mostrar o fim. A 1280x800 isso come as tres primeiras casas.
        # O começo da FEN é o que se confere -- mesma razão da sala de estudo (S-552, quinta rodada).
        self.campo_fen.setCursorPosition(0)
        self.detalhes.setText(self._detalhes_do_item(item))
        self._pintar_estados(item, lado=lado, corrigida=corrigida)
        self.seletor.setValue(indice + 1)
        for botao in self._lados.buttons():
            botao.setChecked(str(botao.property("lado")) == lado)

    def _pintar_estados(self, item: RecognizedDiagram | None, *, lado: str = "w", corrigida: str = "") -> None:
        """Mostra os botões dos estados que este diagrama tem, e esconde os outros (C1/X5)."""
        reparadas = [int(c) for c in item.changed_squares] if item is not None else []
        self.btn_reparadas.setVisible(bool(reparadas))
        if reparadas:
            self.btn_reparadas.setText(
                strings.REPARADAS_ESCONDER if self._mostrando_reparadas else strings.REPARADAS_MOSTRAR
            )
            dica_em(self.btn_reparadas, strings.reparadas_em_casas([square_name(c) for c in reparadas]))
        ambigua = item is not None and bool(item.orientation_ambiguous)
        self.btn_orientacao.setVisible(ambigua)
        if ambigua and item is not None:
            girada = corrigida == _girar_180(item.placement)
            self.btn_orientacao.setText(strings.ORIENTACAO_VOLTAR if girada else strings.ORIENTACAO_COMPARAR)
            dica_em(self.btn_orientacao, strings.orientacao_ambigua(item.orientation_reason))
        conflito = item is not None and bool(item.side_conflicting)
        self.btn_lado.setVisible(conflito)
        # C3: o botão existe quando há diagrama com recorte **e** um segundo leitor configurado;
        # sem leitor ele some (um estado que não se aplica não é botão cinza), e o comando do
        # catálogo diz o motivo pelo rodapé.
        com_recorte = item is not None and getattr(item, "board_rgb", None) is not None
        self.btn_segunda.setVisible(bool(com_recorte and self._segunda_opiniao_configurada()))
        if item is not None and self.modelo.disputed_squares(self.modelo.clamped_index()):
            dica_em(self.btn_segunda, "As casas marcadas são as em que o segundo leitor discorda; Tab as percorre.")
        else:
            dica_em(self.btn_segunda, strings.SEGUNDA_OPINIAO_DICA)
        if conflito and item is not None:
            self.btn_lado.setText(strings.trocar_o_lado_para("b" if lado != "b" else "w"))
            motivo = item.side_to_move_reason or strings.SIDE_SOURCE_CONFLICT
            legenda = f"\nLegenda: {strings.resumo_da_legenda(item.caption)}" if item.caption else ""
            dica_em(self.btn_lado, f"{strings.SIDE_SOURCE_CONFLICT}: {motivo}{legenda}")

    def _atualizar_botoes(self, vazio: bool) -> None:
        """Acende, apaga e **diz por quê** -- a regra da S-165, que achou treze botões cinzas."""
        for botao in (self.btn_salvar, self.btn_salvar_todos, self.btn_limpar, self.btn_aplicar, self.copiar):
            botao.setEnabled(not vazio)
        if self._gravacao_trancada:
            for botao in (self.btn_salvar, self.btn_salvar_todos):   # passo C2: lendo, não se grava
                botao.setEnabled(False)
        self.campo_fen.setEnabled(not vazio)
        self.anterior.setEnabled(not vazio and self.modelo.clamped_index() > 0)
        self.proximo.setEnabled(not vazio and self.modelo.clamped_index() < len(self.modelo.items) - 1)
        self.seletor.setEnabled(not vazio)
        self.seletor.setSuffix(barra_do_resultado.sufixo_de_diagramas(len(self.modelo.items)))
        self.paleta.habilitar(not vazio, motivo=MOTIVO_SEM_DIAGRAMA)
        # Arquivo de marcas ilegível desliga só a anotação, e a dica diz por quê: a anotação é
        # trabalho manual, e o arquivo estragado fica como está (`marcas_de_casa.ArquivoDeMarcas`).
        erro = self.anotacoes.erro
        self.paleta_de_marcas.habilitar(not vazio and not erro, motivo=erro or MOTIVO_SEM_DIAGRAMA)

        for botao, acao, pode, sem in (
            (self.btn_desfazer, "desfazer", self.historico.pode_desfazer, MOTIVO_SEM_DESFAZER),
            (self.btn_refazer, "refazer", self.historico.pode_refazer, MOTIVO_SEM_REFAZER),
        ):
            ligado = (not vazio) and pode
            botao.setEnabled(ligado)
            self._explicar(botao, acao, comandos.rotulo(acao) if ligado else (sem if not vazio else MOTIVO_SEM_DIAGRAMA))
        for botao, acao in (
            (self.btn_salvar, "salvar"),
            (self.btn_salvar_todos, "salvar_todos"),
            (self.btn_limpar, "limpar_tabuleiro"),
        ):
            self._explicar(botao, acao, comandos.rotulo(acao) if not vazio else MOTIVO_SEM_DIAGRAMA)

    # ------------------------------------------------------------------------------ texto
    #
    # Os três vieram de `qt/janela.py` na S-503: eles descrevem o **diagrama selecionado**,
    # que é o assunto deste painel. Na janela eles obrigavam-na a conhecer o que um
    # `RecognizedDiagram` tem dentro para escrever uma linha de lista.

    def _texto_do_item(self, item: RecognizedDiagram, posicao: int) -> str:
        """A linha da lista: número, legalidade, confiança e de quem é a vez."""
        explicacao = explain_position(compose_fen(item.placement, item.side_is_white))
        vez = "brancas" if item.side_is_white else "pretas"
        return f"{posicao + 1} · {explicacao.label} · conf. mín. {formato.confianca(item.min_confidence)} · {vez}"

    def _detalhes_do_item(self, item: RecognizedDiagram) -> str:
        """O parágrafo abaixo do tabuleiro: o que se sabe, e **de onde** se sabe.

        A procedência do lado a jogar não é enfeite (S-16/S-17): "pretas jogam" lido de uma
        legenda e "pretas jogam" assumido pelo padrão têm o mesmo texto e valores completamente
        diferentes para quem vai conferir. O rótulo vem de `ui/strings.py`, que existe para que
        as duas telas do projeto não digam isso de dois jeitos.

        **A legalidade e o material saíam daqui também, e o crítico fotografou o resultado**
        (S-551, segunda rodada): "Posição legal." e a contagem de peças apareciam **duas vezes**
        na mesma coluna, uma nos rótulos `legalidade` e `material` -- que ficam logo acima, e cuja
        única razão de existir é essa -- e outra na primeira metade deste parágrafo. Uma frase
        repetida a dois centímetros de distância não é redundância inofensiva: ela faz procurar a
        diferença entre as duas. Este parágrafo ficou com o que **só** ele diz: procedência,
        confiança, detecção e legenda.
        """
        linhas = [
            f"Lado a jogar: {'brancas' if item.side_is_white else 'pretas'}"
            f" — {strings.side_source_label(item.side_to_move_source, conflicting=item.side_conflicting)}",
            f"Confiança: mínima {formato.confianca(item.min_confidence)} · média {formato.confianca(item.mean_confidence)}"
            f" · {len(item.uncertain_squares)} casa(s) incerta(s)",
        ]
        if item.changed_squares:
            linhas.append(strings.reparadas_em_casas([square_name(int(c)) for c in item.changed_squares]))
        if item.orientation_ambiguous:
            linhas.append(strings.orientacao_ambigua(item.orientation_reason))
        if item.stipulation:
            linhas.append(strings.estipulacao_conferida(item.stipulation, item.stipulation_closes, item.stipulation_reason))
        if item.detection_source:
            linhas.append(f"Localizado por: {strings.detection_source_label(item.detection_source)}")
        if item.caption:
            # Uma linha, e não o parágrafo inteiro: ver `strings.LIMITE_DA_LEGENDA`.
            linhas.append(f"Legenda: {strings.resumo_da_legenda(item.caption)}")
        indice = next((k for k, x in enumerate(self.modelo.items) if x is item), -1)
        if indice in self.modelo.from_book:
            linhas.append(f"PGN do livro: {self.modelo.from_book[indice]}")
        return "\n".join(linhas)

    def copiar_fen_lida(self) -> None:
        """A FEN que o modelo leu, já com as correções feitas aqui, na área de transferência.

        **Não é `copiar_fen` do catálogo**, e a distinção é real: aquele copia a posição da sala de
        estudo, com os lances jogados por cima. Ver `barra_do_resultado.COPIAR_FEN_LIDA`.
        """
        texto = self.campo_fen.text().strip()
        if not texto:
            return
        area = QApplication.clipboard()
        if area is not None:
            area.setText(texto)
            self.estado.emit("FEN copiada.")

    # ---------------------------------------------------------------------------- teclado

    def acoes_proprias(self) -> frozenset[str]:
        """As ações da tabela que este painel atende enquanto tem o foco (S-244).

        `atalhos.destino` consulta a cadeia de widgets antes de cair no comando global, e é isto
        que faz `Ctrl+S` gravar a posição quando o foco está aqui.
        """
        return frozenset(
            {"salvar", "salvar_todos", "desfazer", "refazer", "aplicar_fen", "diagrama_anterior", "proximo_diagrama"}
        )

    def atender(self, acao: str):  # noqa: ANN201 - assinatura do protocolo `DonoDeAcoes`
        """A função desta ação, ou `None`. O par de `acoes_proprias`."""
        return {
            "salvar": self.salvar_atual,
            "salvar_todos": self.salvar_todos,
            "desfazer": self.desfazer,
            "refazer": self.refazer,
            "aplicar_fen": self.aplicar_fen,
            "diagrama_anterior": self.diagrama_anterior,
            "proximo_diagrama": self.proximo_diagrama,
        }.get(acao)
