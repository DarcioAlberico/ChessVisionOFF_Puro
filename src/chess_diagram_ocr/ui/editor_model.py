"""O estado do editor de diagramas, fora do widget (S-49).

**Por que isto saiu do `ResultPanel`.** As quatro origens -- OCR de página, imagem local,
item da fila de revisão e amostra do dataset -- abrem o **mesmo** editor, e o que distingue
uma da outra é um de três vínculos mutuamente exclusivos. Distingui-los é o que faz `Ctrl+S`
gravar uma amostra nova num caso e **regravar a linha existente** no outro; errar isso cria
uma segunda amostra da mesma imagem e deixa o rótulo errado no arquivo (S-23).

É a regra de negócio mais delicada da interface, e ela morava dentro de um `ttk.Frame`.
Testá-la exigia dirigir a janela -- que é o que o roteiro headless faz, e foi ele que pegou
o defeito de navegação que 509 testes verdes não pegaram. Um teste que precisa de janela é
um teste que quase não se escreve, e o resultado prático é que quase não se escreveu.

Aqui não há `import tkinter`. `save_target()` responde "o que acontece se eu salvar agora?"
em duas linhas de teste, e `load()` é o **ponto único** de troca de vínculo -- antes eram
quatro caminhos que zeravam dois campos e escreviam o terceiro, cada um por conta própria.

**Por que as listas continuam paralelas.** `fen_edits[i]` é o que o usuário está editando
*agora*; `items[i].placement` é o que o modelo leu. Fundi-los perderia a leitura original,
que é o que o heatmap e a comparação com o rótulo precisam.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from chess_diagram_ocr.labels import DATASET_RECORRIGIDO, label_route
from chess_diagram_ocr.second_opinion import SecondOpinion, compare
from chess_diagram_ocr.service import RecognitionOrigin, RecognizedDiagram

__all__ = [
    "DiagramEditorModel",
    "DiagramState",
    "EditorBinding",
    "OutrosLeitores",
    "SaveKind",
    "SaveTarget",
]


class EditorBinding(str, Enum):
    """A que o conteúdo do editor está preso. Os quatro estados são exclusivos."""

    NONE = "none"
    """Imagem local ou recorte de área: não há nada para onde voltar."""

    PAGE = "page"
    """Resultado de uma página inteira de PDF. Vai para o cache por página."""

    REVIEW = "review"
    """Item da fila de revisão. Salvar também fecha o item na fila (S-22)."""

    SAMPLE = "sample"
    """Linha da aba Dataset. Salvar **regrava** o rótulo em vez de criar amostra (S-23)."""


class SaveKind(str, Enum):
    NOTHING = "nothing"
    """Não há o que salvar, ou a FEN não é válida."""

    NEW_SAMPLE = "new_sample"
    """Grava uma amostra nova no `labels.csv` e a imagem em `data/samples/`."""

    REWRITE_ROW = "rewrite_row"
    """Regrava a linha que já existe. Nunca cria imagem nem linha nova."""


@dataclass(frozen=True)
class SaveTarget:
    """O que acontece ao salvar o diagrama selecionado. Uma resposta, não uma ação.

    O modelo decide **o quê**; quem executa continua sendo o painel, porque gravar arquivo
    e mostrar caixa de erro são assuntos dele. A separação é o que torna a regra testável:
    conferir que abrir um item da fila e salvar não cria amostra nova passa a ser comparar
    um `SaveKind`.
    """

    kind: SaveKind
    index: int = -1
    fen: str = ""
    side: str = "w"

    filename: str | None = None
    """Só em `REWRITE_ROW`: a linha do `labels.csv` a regravar."""

    settle_position: int | None = None
    """Só quando o vínculo é `REVIEW`: a posição a fechar na fila depois de salvar."""

    route: str = ""
    """Valor de `corrected_by` (S-52): **como** a amostra chegou ao rótulo."""


@dataclass(frozen=True)
class DiagramState:
    """Tudo o que uma edição muda num diagrama: a posição, a vez **e a procedência** (S-888).

    É o estado que a pilha de desfazer do Resultado guarda. Ela guardava `(placement, side)`, e a
    procedência morava fora: desfazer a segunda opinião devolvia a leitura e deixava a rota
    `segunda-opiniao` e as casas roxas; desfazer o livro deixava a nota «PGN do livro»; e
    desfazer até a leitura passava por `apply_placement` e `set_side`, que marcam edição à mão
    -- a página ficava com uma pendência que ninguém fez, presa no cache e perguntada ao fechar.

    **`edited_by_hand` e `side_source` voltam junto**, e por isso continuam honestos depois de
    um `Ctrl+Z`: «a pessoa mexeu neste diagrama?» é `edited_by_hand or side_source == "manual"`
    ou a posição diferente da leitura, sem histórico a consultar. É a pergunta de quem adota
    algo em segundo plano por cima do editor (o PGN do livro que chega atrasado, S-894).

    O padrão (`DiagramState()`) é o de um editor vazio.
    """

    placement: str = ""
    side: str = "w"
    side_source: str = "default"
    side_conflicting: bool = False
    edited_by_hand: bool = False
    second_opinion: tuple[int, ...] | None = None
    """As casas disputadas pelo segundo leitor, ou `None` se ele não leu. `()` é «leu e concorda»
    -- conta para a rota de rótulo do mesmo jeito."""
    from_book: str | None = None
    book_squares: tuple[int, ...] | None = None
    net_corrected: bool = False


def touched(item: RecognizedDiagram, fen: str) -> bool:
    """Se o que está no editor já não é a leitura deste diagrama tal como chegou. Pura.

    Uma peça arrastada, uma FEN diferente da lida (à mão ou adotada de outro leitor) ou a vez
    escolhida pela pessoa. Não consulta a pilha: desde a S-888 desfazer devolve também
    `edited_by_hand` e a procedência da vez, e a correção desfeita deixa de contar.
    """
    return item.edited_by_hand or fen != item.placement or item.side_to_move_source == "manual"


def unsaved_hand_edit(item: RecognizedDiagram, fen: str, side: str) -> bool:
    """Se este diagrama tem correção à mão que ainda não foi gravada (A7). Pura."""
    if not touched(item, fen):
        return False
    return item.saved_placement != fen or (item.saved_side is not None and item.saved_side != side)


@dataclass
class OutrosLeitores:
    """O que disseram desta página os leitores que não são o modelo. As chaves são índices de diagrama."""

    net_corrected: set[int] = field(default_factory=set)
    second_opinion: dict[int, tuple[int, ...]] = field(default_factory=dict)
    from_book: dict[int, str] = field(default_factory=dict)
    book_squares: dict[int, tuple[int, ...]] = field(default_factory=dict)


@dataclass
class DiagramEditorModel:
    """As três listas paralelas, o índice selecionado e o vínculo -- sem Tk."""

    items: list[RecognizedDiagram] = field(default_factory=list)
    fen_edits: list[str] = field(default_factory=list)
    side_edits: list[str] = field(default_factory=list)
    selected: int = 0

    binding: EditorBinding = EditorBinding.NONE
    page_key: tuple[str, int] | None = None
    """De que página de PDF vem o que está no editor. `None` = não veio de uma página
    inteira: imagem local, recorte de área, item da fila ou amostra do dataset."""

    review_position: int | None = None
    editing_sample: str | None = None
    origin: RecognitionOrigin | None = None

    net_corrected: set[int] = field(default_factory=set)
    """Índices cuja FEN veio do serviço externo da S-32. Alimenta `label_route`."""

    second_opinion: dict[int, tuple[int, ...]] = field(default_factory=dict)
    """Por índice, as casas em que o segundo leitor discordou do primeiro (S-66).

    Guardado por diagrama, e não no widget, pela mesma razão de `fen_edits`: o usuário anda
    pelos diagramas da página e volta, e uma marca que morresse na troca obrigaria a rodar a
    segunda leitura de novo -- 0,3 s de máquina, mas a lista do que ainda falta conferir
    perdida."""

    from_book: dict[int, str] = field(default_factory=dict)
    """Por índice, o que o PGN do livro disse deste diagrama (S-590): «Chapter 1 · Game 3 · 5.dxc5
    -- confere». A FEN do livro já está em `fen_edits`; esta frase diz de onde ela veio."""

    book_squares: dict[int, tuple[int, ...]] = field(default_factory=dict)
    """As casas em que o PGN do livro corrigiu a leitura do modelo -- roxas no tabuleiro, como as da
    segunda opinião, para o olho ir direto nelas. Guardadas à parte de `second_opinion` porque a
    rota de rótulo (`labels.label_route`) contaria a correção do livro como um segundo leitor."""

    # ------------------------------------------------------------------- troca de vínculo

    def load(
        self,
        items: list[RecognizedDiagram],
        fens: list[str] | None = None,
        sides: list[str] | None = None,
        *,
        binding: EditorBinding,
        page_key: tuple[str, int] | None = None,
        review_position: int | None = None,
        editing_sample: str | None = None,
        origin: RecognitionOrigin | None = None,
    ) -> None:
        """Ponto único de troca de vínculo. Antes havia quatro caminhos que faziam isso.

        Cada um zerava dois campos e escrevia o terceiro por conta própria, e o defeito
        possível era sempre o mesmo: esquecer de zerar um. Um editor com `editing_sample` e
        `review_position` ao mesmo tempo grava a linha do dataset **e** fecha um item da fila
        que não foi corrigido.
        """
        expected = {
            EditorBinding.PAGE: page_key,
            EditorBinding.REVIEW: review_position,
            EditorBinding.SAMPLE: editing_sample,
        }
        ancora = expected.get(binding)
        if binding is not EditorBinding.NONE and ancora is None:
            raise ValueError(f"O vínculo {binding.value!r} exige a âncora correspondente, e ela não veio.")
        for outro, valor in expected.items():
            if outro is not binding and valor is not None:
                raise ValueError(
                    f"Vínculo {binding.value!r} com âncora de {outro.value!r}: os três são mutuamente exclusivos."
                )

        self.items = items
        self.fen_edits = list(fens) if fens is not None else [d.placement for d in items]
        self.side_edits = list(sides) if sides is not None else [d.side_to_move for d in items]
        self.binding = binding
        self.page_key = page_key
        self.review_position = review_position
        self.editing_sample = editing_sample
        self.origin = origin
        # Os indices sao por carregamento: o diagrama 2 desta pagina nao e o diagrama 2 da
        # anterior, e herdar a marca de "veio da Net" gravaria a procedencia errada.
        self._trocar_de_leitores(OutrosLeitores())
        self.selected = 0

    def adopt(
        self,
        items: list[RecognizedDiagram],
        fens: list[str],
        sides: list[str],
        *,
        page_key: tuple[str, int],
        origin: RecognitionOrigin | None = None,
        selected: int = 0,
        leitores: OutrosLeitores | None = None,
    ) -> None:
        """Restaura um resultado de página vindo do cache, **por referência**.

        Correção feita durante a edição anterior já está nas listas guardadas; copiá-las
        aqui desfaria a edição. É o único caminho que não passa por `load`, e é por isso
        que ele tem nome próprio em vez de um parâmetro a mais.

        **A procedência entra junto com as listas (S-451).** Ela não entrava, e o campo ficava
        com o da *última página lida* -- ou `None`, depois de uma passagem pela fila de revisão
        ou pela aba Dataset, que carregam sem origem. `page_key` dizia a página certa e `origin`
        dizia outra, e quem grava amostra lê `origin`: voltar a uma página guardada e salvar
        escrevia no `labels.csv` o `source_page` da página errada, ou nenhum. O diagrama nunca
        ficava verde, porque o verde é esse mesmo `source_page` lido de volta -- e reabrir o
        livro não consertava, porque o defeito estava na linha gravada e não na tela.

        **E o que os outros leitores disseram (`leitores`) também**, pela mesma razão: virar a página
        e voltar trocava a rota do rótulo de `pgn-do-livro` para `ocr-corrigido`.
        """
        self.items = items
        self.fen_edits = fens
        self.side_edits = sides
        self.binding = EditorBinding.PAGE
        self.page_key = page_key
        self.origin = origin
        self.review_position = None
        self.editing_sample = None
        self._trocar_de_leitores(leitores or OutrosLeitores())
        self.selected = max(0, min(selected, len(items) - 1)) if items else 0

    def outros_leitores(self) -> OutrosLeitores:
        """As coleções vivas, **por referência**, para o cache da página as devolver em `adopt`."""
        return OutrosLeitores(self.net_corrected, self.second_opinion, self.from_book, self.book_squares)

    def _trocar_de_leitores(self, leitores: OutrosLeitores) -> None:
        """Troca as coleções, e não as esvazia: as de antes podem estar no cache da página delas."""
        self.net_corrected = leitores.net_corrected
        self.second_opinion = leitores.second_opinion
        self.from_book = leitores.from_book
        self.book_squares = leitores.book_squares

    def clear(self) -> None:
        self.items = []
        self.fen_edits = []
        self.side_edits = []
        self.selected = 0
        self.binding = EditorBinding.NONE
        self.page_key = None
        self.review_position = None
        self.editing_sample = None
        self.origin = None
        self._trocar_de_leitores(OutrosLeitores())

    def unbind_page(self) -> None:
        """Solta o vínculo com a página sem apagar o conteúdo do editor.

        Trocar de PDF invalida o cache, cuja chave é (documento, página); o que está na tela
        continua sendo editável, só não pertence mais a página nenhuma.
        """
        self.page_key = None
        if self.binding is EditorBinding.PAGE:
            self.binding = EditorBinding.NONE

    # ------------------------------------------------------------------------- navegação

    @property
    def count(self) -> int:
        return len(self.items)

    def clamped_index(self) -> int:
        if not self.items:
            return 0
        return max(0, min(self.selected, len(self.items) - 1))

    def select(self, index: int) -> int:
        """Seleciona, limitando à faixa válida. Devolve o índice que de fato ficou."""
        self.selected = self.clamped_index() if not self.items else max(0, min(index, len(self.items) - 1))
        return self.selected

    def step(self, delta: int) -> int:
        """Anterior/próximo, sem dar a volta: nas pontas fica onde está."""
        return self.select(self.selected + delta)

    @property
    def current(self) -> RecognizedDiagram | None:
        return self.items[self.clamped_index()] if self.items else None

    def fen_at(self, index: int | None = None) -> str:
        idx = self.clamped_index() if index is None else index
        return self.fen_edits[idx] if 0 <= idx < len(self.fen_edits) else ""

    def side_at(self, index: int | None = None) -> str:
        idx = self.clamped_index() if index is None else index
        return self.side_edits[idx] if 0 <= idx < len(self.side_edits) else "w"

    def state_at(self, index: int | None = None) -> DiagramState:
        """O estado completo do diagrama, para a pilha de desfazer (S-888). Fora da faixa, o vazio."""
        idx = self.clamped_index() if index is None else index
        if not (0 <= idx < len(self.items) and idx < len(self.fen_edits)):
            return DiagramState()
        item = self.items[idx]
        return DiagramState(
            placement=self.fen_edits[idx],
            side=self.side_at(idx),
            side_source=item.side_to_move_source,
            side_conflicting=item.side_conflicting,
            edited_by_hand=item.edited_by_hand,
            second_opinion=self.second_opinion.get(idx),
            from_book=self.from_book.get(idx),
            book_squares=self.book_squares.get(idx),
            net_corrected=idx in self.net_corrected,
        )

    def touched_at(self, index: int) -> bool:
        """Se o diagrama `index` já não está como foi lido (`touched`). Fora da faixa, `False`.

        É a pergunta de quem adota algo em segundo plano por cima do editor: o PGN do livro que
        chega depois de a pessoa ter corrigido o diagrama não pode trocar a correção (S-894).
        """
        if not (0 <= index < len(self.items) and index < len(self.fen_edits)):
            return False
        return touched(self.items[index], self.fen_edits[index])

    def restore(self, state: DiagramState, index: int | None = None) -> bool:
        """Repõe um estado da pilha, procedência inclusive. Devolve se o índice existe.

        **Não passa por `apply_placement` nem por `set_side`**, que marcam edição à mão: voltar
        à leitura é voltar a não ter edição nenhuma (S-888).
        """
        idx = self.clamped_index() if index is None else index
        if not (0 <= idx < len(self.items) and idx < len(self.fen_edits) and idx < len(self.side_edits)):
            return False
        item = self.items[idx]
        self.fen_edits[idx] = state.placement
        self.side_edits[idx] = state.side
        item.set_side_to_move(state.side, source=state.side_source)
        item.side_conflicting = state.side_conflicting
        item.edited_by_hand = state.edited_by_hand
        for marcas, valor in ((self.second_opinion, state.second_opinion),
                              (self.book_squares, state.book_squares)):
            if valor is None:
                marcas.pop(idx, None)
            else:
                marcas[idx] = valor
        if state.from_book is None:
            self.from_book.pop(idx, None)
        else:
            self.from_book[idx] = state.from_book
        if state.net_corrected:
            self.net_corrected.add(idx)
        else:
            self.net_corrected.discard(idx)
        return True

    # ----------------------------------------------------------------------------- edição

    def set_fen(self, fen: str, index: int | None = None) -> None:
        """O que o campo de texto tem agora. Não marca edição à mão: digitar não é corrigir
        o tabuleiro, e o campo é sincronizado a cada navegação."""
        idx = self.clamped_index() if index is None else index
        if 0 <= idx < len(self.fen_edits):
            self.fen_edits[idx] = fen.strip()

    def apply_placement(self, placement: str, index: int | None = None) -> bool:
        """Uma peça mudou no tabuleiro. Devolve se algo foi de fato registrado."""
        idx = self.clamped_index() if index is None else index
        if not (0 <= idx < len(self.fen_edits)):
            return False
        self.fen_edits[idx] = placement
        self.items[idx].edited_by_hand = True
        return True

    def set_side(self, side: str, index: int | None = None) -> bool:
        """Troca o lado a jogar. A legalidade depende dele: pode resolver o "xeque
        invertido" sem mexer em nenhuma peça (S-17)."""
        idx = self.clamped_index() if index is None else index
        if not (0 <= idx < len(self.side_edits)):
            return False
        self.side_edits[idx] = side
        self.items[idx].set_side_to_move(side)
        return True

    def mark_net_corrected(self, index: int, fen: str) -> bool:
        """Registra que esta FEN veio do serviço externo da S-32.

        Sem isto ela seria gravada como `ocr-corrigido`, e a pergunta que a coluna existe
        para responder -- amostra corrigida à mão treina melhor? -- passaria a contar leitura
        de terceiro como trabalho humano.
        """
        if not (0 <= index < len(self.fen_edits)):
            return False
        self.fen_edits[index] = fen
        self.net_corrected.add(index)
        return True

    def mark_second_opinion(self, index: int, placement: str, *, reader: str) -> SecondOpinion | None:
        """Adota a leitura do segundo leitor local e guarda onde ela contradiz a primeira.

        Devolve o parecer, ou `None` se o índice não existe mais -- o mesmo contrato de
        `mark_net_corrected`, e pelo mesmo motivo: a leitura roda em thread e a página pode
        ter mudado no meio.

        **Por que adota em vez de só marcar.** Marcar sem adotar deixaria o usuário
        corrigindo casa por casa à mão, que é exatamente o custo que a S-66 existe para
        cortar. Adotar sem marcar trocaria um leitor por outro em silêncio. As duas coisas
        juntas é o que dá o ganho medido: a posição já vem trocada e a marca roxa diz quais
        casas mudaram, para o olho ir direto nelas.

        O que **não** se perde: `items[index].placement` continua sendo a leitura do modelo
        local, então o heatmap, o `label_route` e a comparação com o rótulo seguem falando
        do modelo principal. Aqui só muda `fen_edits`.
        """
        if not (0 <= index < len(self.fen_edits)):
            return None
        parecer = compare(self.fen_edits[index], placement, reader=reader)
        self.fen_edits[index] = parecer.placement
        self.second_opinion[index] = parecer.disputed
        return parecer

    def mark_from_book(self, index: int, placement: str, side: str, *, note: str) -> bool:
        """Adota a posição do nó do PGN do livro, com o lado a jogar dele (S-590).

        O contrato de `mark_second_opinion`: `False` se o índice não existe mais. O lado a jogar
        entra com a procedência `pgn` e não `manual` -- não foi a pessoa que decidiu, e
        `unsaved_hand_edit` só conta a vez como edição quando é `manual`.
        """
        if not (0 <= index < len(self.fen_edits)):
            return False
        from chess_diagram_ocr.livro_com_pgn import casas_diferentes

        trocadas = casas_diferentes(self.items[index].placement, placement)
        self.fen_edits[index] = placement
        self.side_edits[index] = side
        self.items[index].set_side_to_move(side, source="pgn")
        self.from_book[index] = note
        if trocadas:
            self.book_squares[index] = trocadas
        else:
            self.book_squares.pop(index, None)
        return True

    def disputed_squares(self, index: int) -> tuple[int, ...]:
        """As casas em disputa deste diagrama -- do segundo leitor ou do PGN do livro --, ou vazio."""
        return self.second_opinion.get(index) or self.book_squares.get(index, ())

    @property
    def has_hand_edits(self) -> bool:
        """Alguma FEN difere do que o modelo leu, ou alguma peça foi arrastada."""
        return any(item.edited_by_hand for item in self.items) or any(
            fen != item.placement for item, fen in zip(self.items, self.fen_edits, strict=False)
        )

    def mark_saved(self, index: int) -> None:
        """O item `index` foi gravado com o que está no editor agora (A7).

        A partir daqui ele deixa de contar como «não gravado» até ser editado de novo; a
        marca vive no item, que vai por referência ao cache da página junto com as listas.
        """
        if 0 <= index < len(self.items):
            self.items[index].saved_placement = self.fen_edits[index]
            self.items[index].saved_side = self.side_edits[index] if index < len(self.side_edits) else None

    @property
    def has_unsaved_hand_edits(self) -> bool:
        """Alguma correção à mão que ainda não foi gravada -- a pergunta honesta antes de
        fechar ou trocar de livro (A7): uma correção gravada (Ctrl+S) está no dataset e não
        se perde; a que difere do último gravado, sim."""
        return any(unsaved_hand_edit(item, fen, side) for item, fen, side in zip(
            self.items, self.fen_edits, self.side_edits, strict=False))

    def por_gravar_da_pessoa(self) -> bool:
        """Como `has_unsaved_hand_edits`, sem o que a Net, a segunda opinião ou o PGN do livro puseram: isso
        uma releitura põe de novo."""
        return any(
            (item.edited_by_hand or item.side_to_move_source == "manual") and unsaved_hand_edit(item, fen, side)
            for item, fen, side in zip(self.items, self.fen_edits, self.side_edits, strict=False)
        )

    def hand_edited_indices(self) -> frozenset[int]:
        """Os diagramas cuja posição na tela difere da leitura (OCR_UI passo 13).

        É o «corrigido» das caixas da página: a diferença entre o que o modelo leu e o que está no
        editor **agora**, e não a marca `edited_by_hand` -- uma correção desfeita com `Ctrl+Z`
        volta a ser a leitura, e a caixa volta a «lido». Gravar não muda esta resposta; muda a
        cor, porque salvo tem precedência sobre corrigido em `page_overlay.estado_da_caixa`.
        """
        return frozenset(
            indice
            for indice, (item, fen) in enumerate(zip(self.items, self.fen_edits, strict=False))
            if fen != item.placement
        )

    # --------------------------------------------------------------------------- gravação

    def label_route(self, index: int, fen: str) -> str:
        """O que o editor sabe sobre a procedência, traduzido para `labels.label_route`."""
        return label_route(
            from_net=index in self.net_corrected,
            from_second_opinion=index in self.second_opinion,
            from_book=index in self.from_book,
            from_queue=self.binding is EditorBinding.REVIEW,
            read_placement=self.items[index].placement if 0 <= index < len(self.items) else "",
            saved_placement=fen,
        )

    def save_target(self, index: int | None = None) -> SaveTarget:
        """O que salvar agora significa, dado o vínculo.

        Três respostas, e a diferença entre elas é o defeito que a S-23 fechou:

        - vínculo `SAMPLE` → **regravar** a linha do `labels.csv`. Criar amostra nova aqui
          duplicaria a imagem e deixaria o rótulo errado no arquivo.
        - vínculo `REVIEW` → amostra nova **e** fechar o item na fila.
        - qualquer outro → amostra nova.
        """
        if not self.items:
            return SaveTarget(kind=SaveKind.NOTHING)

        idx = self.clamped_index() if index is None else index
        if not (0 <= idx < len(self.fen_edits)):
            return SaveTarget(kind=SaveKind.NOTHING)

        fen = self.fen_edits[idx]
        side = self.side_at(idx)

        if self.binding is EditorBinding.SAMPLE:
            return SaveTarget(
                kind=SaveKind.REWRITE_ROW,
                index=idx,
                fen=fen,
                side=side,
                filename=self.editing_sample,
                route=DATASET_RECORRIGIDO,
            )

        return SaveTarget(
            kind=SaveKind.NEW_SAMPLE,
            index=idx,
            fen=fen,
            side=side,
            settle_position=self.review_position if self.binding is EditorBinding.REVIEW else None,
            route=self.label_route(idx, fen),
        )

    def settled(self) -> None:
        """O item da fila foi fechado: o vínculo com ela acabou."""
        self.review_position = None
        if self.binding is EditorBinding.REVIEW:
            self.binding = EditorBinding.NONE
