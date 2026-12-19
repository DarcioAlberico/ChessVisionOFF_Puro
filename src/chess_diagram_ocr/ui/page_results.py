"""Resultados de OCR guardados por página, para navegar sem perder o reconhecimento.

**O problema.** O estado do OCR na interface é uma lista só (`result_items` e as edições
que a acompanham). Reconhecer a página 17 e ir para a 18 não apaga nada: a lista continua
sendo a da 17, e o seletor "Selecionado" segue apontando para diagramas que não são os da
página na tela. Voltar para a 17 também não traz nada de volta -- é preciso rodar o OCR de
novo, e as correções feitas à mão se vão.

**O que este módulo guarda.** Por página: os itens do OCR, as FENs editadas, os lados a
jogar editados e qual diagrama estava selecionado. As listas são guardadas **por
referência**, então uma correção feita enquanto a página está na tela já entra no cache --
não há um passo de "salvar" que possa ser esquecido.

**Por que com teto.** Cada item carrega o recorte 800×800×3 do tabuleiro, 1,83 MiB. Uma
página de exercícios com 9 diagramas custa ~16,5 MiB, e um livro tem centenas de páginas:
sem teto, navegar por 100 páginas reconhecidas custaria 1,6 GiB. O mesmo raciocínio da
S-26, e o mesmo remédio -- LRU.

**Por que os parâmetros entram na chave.** Reconhecer a página 17 a 220 DPI e voltar a ela
depois de mudar para 300 DPI não pode devolver o recorte antigo: ele foi feito de outra
imagem. Segue a decisão da S-24 ("retomar com parâmetros diferentes não é retomar") --
entrada com parâmetros divergentes é descartada, não adaptada.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any

from chess_diagram_ocr.ui import estado_do_rodape
from chess_diagram_ocr.ui.ancora_da_tela import AncoraDaTela, ainda_vale, frase_do_descarte

__all__ = [
    "DEFAULT_MAX_CACHED_PAGES",
    "PageOcrParams",
    "PageResults",
    "PageResultsCache",
    "PageSwitch",
    "RespostaDaLeitura",
    "colocacoes_conferidas",
    "decide_page_switch",
    "paginas_editadas",
    "responder_a_leitura",
]

if TYPE_CHECKING:  # pragma: no cover - só para os tipos
    from chess_diagram_ocr.service import RecognitionOrigin, RecognizedDiagram
    from chess_diagram_ocr.ui.editor_model import DiagramEditorModel, OutrosLeitores

logger = logging.getLogger(__name__)

DEFAULT_MAX_CACHED_PAGES = 8
"""~130 MiB no pior caso (9 diagramas por página). Cobre o vai-e-vem real entre páginas
vizinhas sem transformar a navegação num vazamento de memória."""


@dataclass(frozen=True)
class PageOcrParams:
    """O que precisa ser igual para um resultado guardado ainda valer.

    Não inclui `reading_order`: ela é global e mudá-la renumera os diagramas sem mudar o
    recorte. Inclui `model_path` porque trocar de modelo muda a FEN lida, e `orientation`
    porque muda qual leitura venceu (S-13).
    """

    dpi: int
    max_boards: int
    orientation: str
    model_path: str

    def describe_difference(self, other: PageOcrParams) -> str:
        """Em que os parâmetros diferem, em pt-BR, para o log dizer o motivo do descarte."""
        rótulos = {
            "dpi": "DPI",
            "max_boards": "máximo de diagramas",
            "orientation": "orientação",
            "model_path": "modelo",
        }
        partes = [
            f"{rótulos[campo]} {getattr(other, campo)!r} → {getattr(self, campo)!r}"
            for campo in rótulos
            if getattr(self, campo) != getattr(other, campo)
        ]
        return "; ".join(partes)


@dataclass
class PageResults:
    """O reconhecimento de uma página e as correções feitas sobre ele."""

    page_index: int
    params: PageOcrParams
    items: list[RecognizedDiagram] = field(default_factory=list)
    fen_edits: list[str] = field(default_factory=list)
    side_edits: list[str] = field(default_factory=list)
    selected_index: int = 0

    origin: RecognitionOrigin | None = None
    """De onde vieram estes itens (S-451). Restaurar a página **é** restaurar a procedência
    dela: sem este campo o editor voltava com os diagramas da página 40 e com a origem da
    última página que tinha sido lida, e a amostra gravada depois declarava a página errada.

    Não é redundante com `page_index`. A chave do cache guarda o **caminho** do documento, e o
    que a amostra grava é o **nome** do arquivo -- ver `RecognitionOrigin.sample_fields`."""

    leitores: OutrosLeitores | None = None
    """O que a segunda opinião, a Net e o PGN do livro disseram destes diagramas. Sem ele, voltar à
    página trocava a rota com que o rótulo é gravado."""

    def __post_init__(self) -> None:
        if not (len(self.items) == len(self.fen_edits) == len(self.side_edits)):
            raise ValueError(
                f"Listas de tamanhos diferentes: {len(self.items)} itens, "
                f"{len(self.fen_edits)} FENs, {len(self.side_edits)} lados a jogar."
            )

    @property
    def count(self) -> int:
        return len(self.items)

    @property
    def has_hand_edits(self) -> bool:
        """Se alguma coisa nesta página foi corrigida à mão.

        Serve para avisar antes de descartar: perder uma leitura do modelo custa rodar o
        OCR de novo, perder uma correção humana custa o trabalho da pessoa.
        """
        return any(
            item.edited_by_hand or item.side_to_move_source == "manual" for item in self.items
        )

    @property
    def has_unsaved_hand_edits(self) -> bool:
        """Correção à mão ainda não gravada nesta página (A7): é o que se perde ao descartar."""
        from chess_diagram_ocr.ui.editor_model import unsaved_hand_edit

        return any(unsaved_hand_edit(item, fen, side) for item, fen, side in zip(
            self.items, self.fen_edits, self.side_edits, strict=False))

    def clamped_index(self) -> int:
        if not self.items:
            return 0
        return max(0, min(self.selected_index, len(self.items) - 1))


class PageResultsCache:
    """Cache LRU de `PageResults`, com chave `(documento, página)`."""

    def __init__(
        self, max_pages: int = DEFAULT_MAX_CACHED_PAGES, *, por_gravar: Callable[[object], bool] = lambda _item: False
    ) -> None:
        """`por_gravar` diz se um diagrama tem trabalho que este módulo não vê: as marcas impressas
        (`ui/marcas_do_editor`), que até o Salvar só existem na memória, presas a ele."""
        self.max_pages = max(1, int(max_pages))
        self.por_gravar = por_gravar
        self._entries: OrderedDict[tuple[str, int], PageResults] = OrderedDict()

    def __len__(self) -> int:
        return len(self._entries)

    def tem_trabalho(self, pagina: PageResults | DiagramEditorModel) -> bool:
        """Correção **ou marca** feita à mão e ainda não gravada, numa página guardada ou no editor."""
        return pagina.has_unsaved_hand_edits or any(self.por_gravar(item) for item in pagina.items)

    def __contains__(self, key: tuple[str, int]) -> bool:
        return key in self._entries

    @property
    def cached_pages(self) -> list[tuple[str, int]]:
        """Da mais antiga para a mais recente, que é a ordem em que serão descartadas."""
        return list(self._entries)

    def put(self, document: str, results: PageResults) -> None:
        """Guarda a página e, passado o teto, descarta a mais antiga **sem correção à mão**.

        **Uma página corrigida à mão nunca sai daqui por causa do teto** (OCR_UI ciclo 2, passo
        A7; análise §6.5). Era o contrário: a 9.ª página lida expulsava a 1.ª com as correções
        dentro e um `logger.warning` que ninguém lê -- "só ficam guardadas quando a amostra é
        salva" era a mesma classe de perda silenciosa da S-76. O teto é de **memória** (cada
        item carrega o recorte 800×800), e a correção humana custa mais que a memória: quem sai
        é a leitura do modelo mais antiga sem edição, que se refaz rodando o OCR de novo. Se
        toda página guardada tem edição, nenhuma sai e o cache passa do teto -- e isso fica no
        log, uma vez por gravação, porque é a situação em que a memória de fato cresce.
        """
        key = (document, results.page_index)
        self._entries[key] = results
        self._entries.move_to_end(key)

        while len(self._entries) > self.max_pages:
            # A recém-guardada nunca é a candidata: é a página de que a pessoa acabou de sair, e
            # descartá-la faria a volta a ela custar um OCR por causa da própria virada.
            candidata = next(
                (
                    chave
                    for chave, guardada in self._entries.items()
                    if chave != key and not self.tem_trabalho(guardada)
                ),
                None,
            )
            if candidata is None:
                logger.warning(
                    "O cache de navegacao passou do teto (%d páginas guardadas, teto %d): todas as "
                    "guardadas têm correção feita à mão e nenhuma é descartada.",
                    len(self._entries),
                    self.max_pages,
                )
                return
            del self._entries[candidata]
            logger.debug("Página %d de %s saiu do cache de navegacao.", candidata[1], candidata[0])

    def pages_with_hand_edits(self, document: str | None = None) -> list[int]:
        """As páginas guardadas com correção à mão -- de um livro, ou de todos (`None`).

        É o que a janela pergunta antes de fechar e antes de descartar um livro (passo A7): a
        pergunta "vai perder trabalho?" só é honesta se alguém souber responder.
        """
        return sorted(
            pagina
            for (documento, pagina), guardada in self._entries.items()
            if (document is None or documento == document) and self.tem_trabalho(guardada)
        )

    def params_of(self, document: str, page_index: int) -> PageOcrParams | None:
        """Com que parâmetros (DPI…) a página guardada foi lida, ou `None` se não está no cache."""
        guardada = self._entries.get((document, page_index))
        return guardada.params if guardada is not None else None

    def get(self, document: str, page_index: int, params: PageOcrParams) -> PageResults | None:
        """Resultado guardado da página, ou `None` se não há ou se os parâmetros mudaram."""
        key = (document, page_index)
        guardado = self._entries.get(key)
        if guardado is None:
            return None

        if guardado.params != params:
            diferenca = params.describe_difference(guardado.params)
            logger.info(
                "Resultado guardado da página %d descartado: %s. Rode o OCR de novo.",
                page_index,
                diferenca,
            )
            del self._entries[key]
            return None

        self._entries.move_to_end(key)
        return guardado

    def discard(self, document: str, page_index: int) -> None:
        self._entries.pop((document, page_index), None)

    def discard_document(self, document: str) -> None:
        """Usado ao abrir outro PDF: resultado de outro documento não serve para nada."""
        for key in [k for k in self._entries if k[0] == document]:
            del self._entries[key]

    def clear(self) -> None:
        self._entries.clear()


def paginas_editadas(cache: PageResultsCache, modelo: DiagramEditorModel, document: str | None = None) -> list[int]:
    """Páginas com correção à mão ainda só na memória: as do cache e a que está no editor (A7).

    O editor guarda a página no cache **ao virar** (`lembrar_pagina`), então a página que está na
    tela pode não estar lá ainda; sem esta segunda pergunta a janela fecharia sobre a única
    correção que ainda não foi copiada para lugar nenhum.
    """
    paginas = set(cache.pages_with_hand_edits(document))
    chave = modelo.page_key
    if chave is not None and cache.tem_trabalho(modelo):
        if document is None or chave[0] == document:
            paginas.add(int(chave[1]))
    return sorted(paginas)


def colocacoes_conferidas(
    itens: Sequence[Any], edicoes: Sequence[str]
) -> dict[int, tuple[str, bool]]:
    """Por diagrama: a colocação **corrigida** e se alguém a conferiu (S-95). Pura.

    **Vem de `fen_edits`, e não de `items[i].placement`.** As duas listas são paralelas de
    propósito -- fundi-las perderia a leitura original --, e a anotação do conjunto de campo já
    esteve lendo o lado errado: gravava o que o modelo leu como verdade **sobre** o modelo.
    Corrigir o tabuleiro e anotar a página descartava a correção e gravava o erro.

    Morava em `qt/janela.py`, onde a única parte que precisava da janela era achar as duas listas
    (F9-C16). Aqui ela é afirmável sem abrir tela.
    """
    return {
        item.index: (
            edicoes[posicao] if posicao < len(edicoes) else item.placement,
            bool(item.edited_by_hand),
        )
        for posicao, item in enumerate(itens)
    }


class PageSwitch(str, Enum):
    """O que fazer com o editor ao trocar de página."""

    RESTORE = "restore"
    """Há reconhecimento guardado desta página: trazer de volta."""

    CLEAR = "clear"
    """Não há, e o que está no editor é de outra página: limpar."""

    KEEP = "keep"
    """Não há, e o que está no editor não veio de página nenhuma: não tocar."""


def decide_page_switch(*, stored: PageResults | None, current_is_page_result: bool) -> PageSwitch:
    """A decisão que evita que navegar destrua trabalho não relacionado.

    O caso que obriga o terceiro valor: o usuário abre uma amostra do dataset (ou um item
    da fila de revisão) no editor e depois mexe na página do PDF ao lado. O conteúdo do
    editor não tem nada a ver com a página exibida, e limpá-lo porque "esta página não tem
    reconhecimento" apagaria o trabalho dele por um motivo que não é dele.

    `CLEAR` só vale quando o que está na tela é, ele mesmo, o resultado de outra página --
    aí ele é enganoso, porque o seletor "Selecionado" aponta para diagramas que não estão
    na página exibida. Era exatamente esse o sintoma relatado.
    """
    if stored is not None:
        return PageSwitch.RESTORE
    return PageSwitch.CLEAR if current_is_page_result else PageSwitch.KEEP



@dataclass(frozen=True)
class RespostaDaLeitura:
    """O que a tela faz com a resposta de uma leitura de página. A janela só aplica (S-867)."""

    pagina: int | None
    """A página em que os itens entram; `None` quando eles não entram em lugar nenhum."""

    selecionar: int | None = None
    """A linha do Resultado a selecionar depois de carregar, se houver."""

    estudar: bool = False
    """Levar a linha selecionada à sala: o duplo clique pedido antes de a página ser lida."""

    frase: str | None = None
    """O que o rodapé diz por último; `None` deixa o resumo da página que o carregar já diz."""

    severidade: str | None = None
    """A severidade da `frase` (`ui/estado_do_rodape`); `None` cai na heurística de lá."""


def _frase_de_cancelamento(lidos: int) -> str:
    return (
        f"Leitura cancelada: {lidos} diagrama(s) lido(s) ficaram na lista."
        if lidos
        else "Leitura cancelada antes do primeiro diagrama."
    )


def responder_a_leitura(
    ancora: AncoraDaTela | None,
    tela: AncoraDaTela,
    *,
    lidos: int,
    selecionar: int | None = None,
    estudar_ao_ler: tuple[int, int] | None = None,
    cancelada: bool = False,
) -> RespostaDaLeitura:
    """Os `lidos` diagramas pedidos em `ancora` chegaram, e a tela está em `tela`: o que ela mostra?

    Era o fim de `_chegaram_itens` e o ramo de cancelamento de `_falhou`, na janela, e as duas
    metades se chamavam uma à outra pelo `bool` de "entrou". As regras, juntas:

    - **Só entra na tela que pediu** (`ainda_vale`, S-823), e quem descarta diz onde a tela está.
    - **Cancelar não é falha** (C2): o parcial entra como uma leitura inteira, e o rodapé diz
      quantos ficaram. Sem parcial não há o que carregar, em tela nenhuma.
    - **Sem âncora não há onde entrar**: só a leitura da página leva a dela.
    - `selecionar` é o diagrama da caixa clicada; o duplo clique anotado em `estudar_ao_ler`
      (`(página, diagrama)`) vence, e só se for desta página e de um diagrama que foi lido.
    """
    if cancelada and not lidos:
        return RespostaDaLeitura(None, frase=_frase_de_cancelamento(0), severidade=estado_do_rodape.INFORMACAO)
    if ancora is None:
        return RespostaDaLeitura(None)
    if not ainda_vale(ancora, tela):
        return RespostaDaLeitura(None, frase=frase_do_descarte(ancora, tela))
    pedido = estudar_ao_ler if estudar_ao_ler and estudar_ao_ler[0] == ancora.pagina and estudar_ao_ler[1] < lidos else None
    linha = pedido[1] if pedido else selecionar if lidos and selecionar is not None and selecionar < lidos else None
    if not cancelada:
        return RespostaDaLeitura(ancora.pagina, linha, pedido is not None)
    return RespostaDaLeitura(
        ancora.pagina, linha, pedido is not None, _frase_de_cancelamento(lidos), estado_do_rodape.INFORMACAO
    )

# `page_index_from_origin` morava aqui e interpretava a origem por manipulação de string.
# Ela virou `service.RecognitionOrigin` na S-31: o formato passou a ter um único lugar que
# o escreve e o lê, em vez de uma f-string montada em três pontos da UI e interpretada em
# dois. A regra que ela guardava -- recorte de área não é resultado de página -- é agora
# `RecognitionOrigin.is_whole_page`, com os mesmos testes.
