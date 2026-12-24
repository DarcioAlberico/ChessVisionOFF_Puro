"""A janela do segundo frontend: as sete abas e a fiação entre elas (S-505).

**O que estes testes cobrem, e o que não.** Cada painel tem o seu `tests/test_qt_*.py`, e o que
ele decide sozinho é medido lá. Aqui se mede o que **nenhum painel pode medir**: que ele está
ligado ao outro. Uma ligação que falta não quebra teste de painel nenhum -- os dois continuam
verdes, cada um sabendo a sua parte, e o programa é que deixa de funcionar.

É a mesma razão de o `app_tkinter` ter os testes de aba dele: um `connect` esquecido é silencioso
por construção.
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path
from typing import TYPE_CHECKING
from unittest import mock

import pytest
from ambiente_de_teste import pasta_temporaria
from qt_app import MOTIVO, TEM_PYQT, aplicacao, descartar, esperar, esperar_ate

from chess_diagram_ocr.qt import (
    exportador_de_livro,
    importador_de_livro,
    painel_de_revisao_de_texto,
    painel_de_rotulagem,
)
from chess_diagram_ocr.ui import abas, estado_do_rodape, geometria, pele, strings
from chess_diagram_ocr.ui.ancora_da_tela import AncoraDaTela
from chess_diagram_ocr.ui.sala_declarada import COMANDOS_DA_ABA as COMANDOS_DA_SALA
from chess_diagram_ocr.ui.texto_declarado import COMANDOS_DA_ABA as COMANDOS_DO_TEXTO

if TYPE_CHECKING:
    from chess_diagram_ocr.service import RecognizedDiagram

if TEM_PYQT:
    from chess_diagram_ocr.qt import janela as janela_mod
    from chess_diagram_ocr.qt.janela import JanelaPrincipal


class _ServicoFalso:
    """O `OcrService` visto de fora, com o que a janela lhe pede na montagem.

    Um objeto de cinco atributos e não um `MagicMock`: o que a janela pergunta ao serviço é
    justamente o que este teste quer poder afirmar, e um mock responderia a tudo.
    """

    device = None
    device_label = ""
    caption_reader = None

    def invalidate_model(self, caminho: object = None) -> None:
        self.invalidado = True

    def model_session(self, caminho: object) -> None:  # pragma: no cover - a varredura não roda
        return None


def _livro(pasta: Path, nome: str = "livro.pdf", paginas: int = 3) -> Path:
    import fitz

    caminho = pasta / nome
    doc = fitz.open()
    for _ in range(paginas):
        doc.new_page(width=300, height=400)
    doc.save(caminho)
    doc.close()
    return caminho


_FONTE_DA_MONTAGEM = Path(__file__).resolve().parents[1] / "src" / "chess_diagram_ocr" / "qt" / "montagem_da_janela.py"


def _comandos_inertes(fonte: str) -> list[str]:
    """As acoes que `tabela_de_comandos` amarra a um `lambda: None`, lidas do texto do modulo (PR #25).

    **Sobre a fonte e nao sobre o objeto, e a diferenca custou uma guarda vacua.** A primeira
    versao disto pedia `inspect.getsource` da funcao amarrada, que para um `lambda` dentro de um
    dicionario devolve a **linha inteira** (`"abrir_recente": lambda: None,`) -- texto que nao
    parseia como expressao, cai num `except SyntaxError` e faz a guarda passar em verde sobre o
    caso que ela existe para pegar.

    Devolve os nomes na ordem em que aparecem, para a mensagem de falha ser estavel.
    """
    metodo = next(
        no
        for no in ast.walk(ast.parse(fonte))
        if isinstance(no, ast.FunctionDef) and no.name == "tabela_de_comandos"
    )
    return [
        chave.value
        for dicionario in ast.walk(metodo)
        if isinstance(dicionario, ast.Dict)
        for chave, valor in zip(dicionario.keys, dicionario.values, strict=True)
        if isinstance(chave, ast.Constant)
        and isinstance(valor, ast.Lambda)
        and isinstance(valor.body, ast.Constant)
        and valor.body.value is None
    ]


def _fracao(janela: JanelaPrincipal) -> float:
    """Onde a alca do divisor esta, como fracao da largura. Lida da tela, e nao do estado."""
    tamanhos = janela.divisor.sizes()
    return tamanhos[0] / sum(tamanhos)


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class MontagemTests(unittest.TestCase):
    """A janela montada, sem livro."""

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.addCleanup(self.app.processEvents)

    def janela(self) -> JanelaPrincipal:
        montada = JanelaPrincipal(
            motor=None,  # a suíte não procura binário na máquina de quem a roda (S-523)
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            pasta_da_galeria=self.pasta,
            caminho_do_cache=self.pasta / "posicoes.sqlite",
            caminho_do_estado=self.pasta / "janela.json",
        )
        self.addCleanup(descartar, montada)
        montada.resize(1400, 900)
        return montada

    def test_as_abas_estao_na_ordem_da_spec(self) -> None:
        """**A ordem é o item** (S-162): o livro em trabalho primeiro, o acervo depois. Desde o
        passo 17 da OCR_UI o corte entre os dois grupos é estrutura: os quatro painéis do diagrama
        são **modos** da aba `Livro`, e a faixa só tem o livro e o acervo.

        **Contra a tupla declarada, e não contra uma cópia dela** (S-511): comparando com a cópia,
        `abas.ABAS` seguiu declarando a Configuração por um mês depois de ela sair no porte, e
        nada acusou. A janela agora lê a tupla; o que se afirma aqui é que ela a lê inteira."""
        janela = self.janela()
        nomes = [abas.nome_base(janela.abas.tabText(i)) for i in range(janela.abas.count())]
        esperadas = [abas.LIVRO, abas.DATASET, abas.GALERIA]
        # As duas últimas são da suíte e só existem quando ela está ao alcance
        # (`qt/painel_de_rotulagem.py`, `qt/painel_de_revisao_de_texto.py`).
        if painel_de_rotulagem.disponivel():
            esperadas.append(abas.ROTULAGEM)
        if painel_de_revisao_de_texto.disponivel():
            esperadas.append(abas.REVISAO_DE_TEXTO)
        self.assertEqual(nomes, esperadas)
        # E é a tupla declarada, lida inteira (S-511): fora dela só as da suíte, quando ela falta.
        ausentes = {abas.ROTULAGEM, abas.REVISAO_DE_TEXTO} - set(esperadas)
        self.assertEqual(nomes, [nome for nome in abas.ABAS if nome not in ausentes])

    def test_os_quatro_paineis_do_diagrama_sao_modos_da_aba_livro(self) -> None:
        """Resultado, Estudo, Revisão e Texto falam do mesmo diagrama; trocar entre eles é olhar o
        mesmo trabalho de outro ângulo, e não ir a outro lugar (OCR_UI passo 17, tarefa 3). Um
        botão marcável por modo, exclusivos entre si, na ordem de `ui/abas.MODOS`."""
        janela = self.janela()
        principal = janela.principal
        self.assertEqual(principal.modos(), list(abas.MODOS))
        self.assertEqual(
            [principal.widget_do_modo(nome) for nome in abas.MODOS],
            [janela.painel, janela.estudo, janela.revisao, janela.texto],
        )
        self.assertEqual(principal.modo_atual(), abas.MODO_DE_TRABALHO)
        self.assertTrue(principal.botao(abas.RESULTADO).isChecked())
        principal.botao(abas.TEXTO).click()
        self.assertIs(janela.abas.area_atual(), janela.texto)
        self.assertFalse(principal.botao(abas.RESULTADO).isChecked(), "exclusivos")

    def test_toda_area_de_trabalho_e_alcancada_pelo_nome(self) -> None:
        """`areas()` lista os modos e depois as abas do acervo -- a ordem que as oito abas tinham
        -- e `mostrar_area` abre cada uma sem que quem chama saiba se é aba ou modo. É o laço que
        os portões da suíte e as réguas dos testes fazem quando precisam de cada painel à frente."""
        janela = self.janela()
        self.assertEqual(janela.abas.areas()[:6], [*abas.MODOS, abas.DATASET, abas.GALERIA])
        for nome in janela.abas.areas():
            with self.subTest(nome=nome):
                self.assertTrue(janela.abas.mostrar_area(nome))
                aba = abas.nome_base(janela.abas.tabText(janela.abas.currentIndex()))
                self.assertEqual(aba, abas.LIVRO if abas.e_modo(nome) else nome)
                self.assertEqual(janela.abas.nome_da_area_atual(), nome)
        self.assertFalse(janela.abas.mostrar_area("Inexistente"))
        self.assertTrue(janela.abas.mostrar_area("Revisão (12)"), "o nome com contagem também serve")
        self.assertIs(janela.abas.area_atual(), janela.revisao)

    def test_exportar_epub_e_docx_so_prometem_o_que_a_suite_entrega(self) -> None:
        """**Um menu não promete o que o produto não faz** (`menu.impedir`). Os dois itens de
        Arquivo são da suíte (`qt/exportador_de_livro.py`): com ela ao alcance a janela tem o
        exportador montado e o item chama o diálogo; sem ela os itens ficam cinza com o motivo na
        dica, e o comando, se alcançado pela paleta, responde no rodapé em vez de levantar."""
        janela = self.janela()
        tabela = janela._comandos()
        for acao in exportador_de_livro.COMANDOS:
            with self.subTest(acao=acao):
                self.assertIn(acao, tabela)
                self.assertIn(acao, janela.menu.acoes)
        if exportador_de_livro.disponivel():
            self.assertIsNotNone(janela.exportador_de_livro)
            for acao in exportador_de_livro.COMANDOS:
                self.assertTrue(janela.menu.acoes[acao].isEnabled())
            # Sem livro aberto o exportador responde no rodapé, sem abrir diálogo.
            tabela["exportar_epub"]()
            self.assertIn("Abra um PDF", janela.rodape.mensagem())
            return
        self.assertIsNone(janela.exportador_de_livro)
        for acao in exportador_de_livro.COMANDOS:
            with self.subTest(acao=acao):
                self.assertFalse(janela.menu.acoes[acao].isEnabled())
                self.assertEqual(janela.menu.acoes[acao].toolTip(), exportador_de_livro.MOTIVO_AUSENTE)
        tabela["exportar_docx"]()
        self.assertIn("suíte", janela.rodape.mensagem())

    def test_o_divisor_abre_na_fracao_declarada_quando_nada_foi_guardado(self) -> None:
        """`geometria.FRACAO_PADRAO_DO_DIVISOR` é o padrão da primeira execução (S-156), e a
        janela do Qt não a lia: o padrão era um par de pixels da montagem (S-511). A largura fica
        acima do piso das abas de propósito -- abaixo dele o `QSplitter` grampeia, e o teste
        mediria o piso em vez da fração."""
        janela = self.janela()
        janela.resize(2200, 900)
        janela.show()
        self.app.processEvents()
        tamanhos = janela.divisor.sizes()
        self.assertAlmostEqual(tamanhos[0] / sum(tamanhos), geometria.FRACAO_PADRAO_DO_DIVISOR, delta=0.02)

    def test_o_rodape_diz_por_que_nao_ha_classificador_de_caracteres(self) -> None:
        """A regra de `dispositivos_da_janela` (S-182): motivo não vazio é "os pesos não estão no
        disco", vazio é "o motor é outro", e a palavra do rodapé acompanha. A janela do Qt cravava
        `motivo=""` e dizia os dois estados com a mesma palavra (S-511)."""
        from chess_diagram_ocr.ui.estado_do_rodape import DESLIGADO, SEM_PESOS

        janela = self.janela()
        lidos = janela._dispositivos()
        self.assertEqual(lidos.ausencia, SEM_PESOS if lidos.motivo else DESLIGADO)

    def test_o_visualizador_fica_ao_lado_das_abas_e_nao_dentro_delas(self) -> None:
        """É a repartição do produto: a página do livro à direita, o trabalho à esquerda.

        Pô-lo como sétima aba faria conferir um diagrama exigir trocar de aba a cada olhada --
        que é exatamente o gesto que a janela existe para não cobrar.
        """
        janela = self.janela()
        self.assertEqual(janela.divisor.count(), 2)
        self.assertIs(janela.divisor.widget(0), janela.abas)
        self.assertIs(janela.divisor.widget(1), janela.lado_do_livro)
        # À direita são dois, empilhados: a página e a anotação de campo sob ela (S-95).
        self.assertIs(janela.pdf.parent(), janela.lado_do_livro)
        self.assertIs(janela.campo.parent(), janela.lado_do_livro)

    def test_o_titulo_diz_o_produto_e_nao_o_toolkit(self) -> None:
        """A marca do Alt-Tab era `"PyQt"`, de quando havia duas janelas escrevendo no mesmo
        `labels.csv`. O corte aconteceu (S-506) e a barra ainda dizia "— ChessVisionOFF — PyQt"
        (OCR_UI C2, A10; análise §6.8). O título é o de `strings.titulo_da_janela`, inteiro."""
        from chess_diagram_ocr.qt.janela import TITULO_DA_JANELA

        janela = self.janela()
        self.assertIn(TITULO_DA_JANELA, janela.windowTitle())
        self.assertTrue(janela.windowTitle().endswith(strings.PRODUTO), janela.windowTitle())
        for toolkit in ("PyQt", "Qt", "Tk"):
            self.assertNotRegex(janela.windowTitle(), rf"\b{toolkit}\b")

    def test_a_tabela_de_comandos_e_a_soma_de_tres(self) -> None:
        """A desta janela mais as duas `COMANDOS_DA_ABA`. Uma segunda tabela seria o lugar onde
        um comando some sem ninguém notar (S-240/S-280)."""
        janela = self.janela()
        tabela = janela._comandos()
        for acao in COMANDOS_DA_SALA:
            with self.subTest(acao=acao):
                self.assertIn(acao, tabela)
        for acao in COMANDOS_DO_TEXTO:
            with self.subTest(acao=acao):
                self.assertIn(acao, tabela)

    INERTES_DECLARADOS: dict[str, str] = {}
    """Os comandos que **podem** nao fazer nada, e por que -- uma linha cada.

    **Vazia, e e o estado certo.** O PR #25, que atacou a troca de pele em paralelo a este
    trabalho, declarava `abrir_recente` aqui: *"e o pai de um submenu, e nao uma linha clicavel; e
    hoje ele esta vazio porque a janela do Qt nao persiste `AppState.pdf_history`"*. As duas metades
    da isencao caducaram no mesmo commit -- o estado passou a ser persistido, e o comando ganhou
    dono em `_abrir_o_mais_recente`, que abre o livro anterior a este.

    A lista fica: sem ela, `lambda: None` volta a ser a saida facil para um comando que o catalogo
    declara e ninguem implementou. E `test_a_lista_de_inertes_nao_guarda_quem_ja_faz_algo` cobra o
    outro sentido, que e como uma lista de excecao envelhece."""

    def test_nenhum_comando_do_menu_e_inerte(self) -> None:
        """**A guarda de cobertura e satisfeita por um `lambda: None`, e foi** (PR #25).

        `test_todo_item_de_menu_tem_comando` pergunta se a acao tem entrada na tabela; um comando
        que nao faz nada **tem**. Foi assim que `aparencia`, `densidade` e `abrir_recente` ficaram
        parados desde a montagem da janela com todas as guardas do menu verdes -- e e a mesma
        fenda que a conta do catalogo deixa aberta, porque ela pergunta se o dono e chamavel.

        A varredura e sobre a **fonte** do arquivo, e nao sobre o objeto: ver `_comandos_inertes`.
        """
        inertes = _comandos_inertes(_FONTE_DA_MONTAGEM.read_text(encoding="utf-8"))
        self.assertEqual(
            sorted(set(inertes) - set(self.INERTES_DECLARADOS)),
            [],
            "comando de menu que nao faz nada. Implemente-o, ou declare o motivo em "
            "INERTES_DECLARADOS.",
        )

    def test_a_lista_de_inertes_nao_guarda_quem_ja_faz_algo(self) -> None:
        """Isencao que sobra e isencao que esconde: o proximo `lambda: None` daquela acao entraria
        sem ninguem assinar.

        **Nao mede nada enquanto a lista esta vazia, e isso esta dito de proposito.** O trabalho
        dela comeca no dia em que alguem acrescentar uma entrada; ate la quem cobra e a de cima,
        que e absoluta justamente por nao haver isencao nenhuma.
        """
        inertes = set(_comandos_inertes(_FONTE_DA_MONTAGEM.read_text(encoding="utf-8")))
        self.assertEqual(sorted(set(self.INERTES_DECLARADOS) - inertes), [])

    def test_a_varredura_de_inertes_acha_um_comando_inerte(self) -> None:
        """**A anti-vacuidade, e ela existe porque a primeira versao da guarda era vacua** (#25).

        Aquela versao pedia `inspect.getsource` do `lambda`, que devolve a **linha do dicionario**
        (`"abrir_recente": lambda: None,`). Isso nao parseia como expressao, caia num
        `except SyntaxError`, e o teste passava em verde com um comando inerte ainda no arquivo --
        engolindo em silencio exatamente o caso que existe para pegar.

        Uma guarda que so olha um arquivo limpo nao prova que **sabe olhar**. Esta afirma o
        detector contra uma fonte de mentira, e e a diferenca entre "nao achou" e "nao procura".
        """
        fonte = (
            "def tabela_de_comandos(janela):\n"
            "    return {\n"
            '        "faz_algo": janela.metodo,\n'
            '        "nao_faz": lambda: None,\n'
            '        "chama": lambda: outra(janela),\n'
            "    }\n"
        )
        self.assertEqual(_comandos_inertes(fonte), ["nao_faz"])

    def test_todo_item_de_menu_tem_comando(self) -> None:
        """**É a trava que torna o menu confiável** (S-161): um menu que desenha uma linha inerte
        é pior que um menu sem ela -- a pessoa conclui que a função existe e está quebrada.

        `qt/menu.montar` levanta nomeando o que falta, então a janela ter montado já é a
        afirmação; o que este teste acrescenta é medi-la sem depender de a montagem estar aqui.
        """
        from chess_diagram_ocr.ui import menu as declaracao

        janela = self.janela()
        tabela = janela._comandos()
        faltando = [
            item.acao
            for declarado in declaracao.MENUS
            for item in declarado.itens
            if item.acao and item.acao not in tabela
        ]
        self.assertEqual(faltando, [])

    def test_todo_comando_das_abas_aponta_para_um_metodo_que_existe(self) -> None:
        """A tabela nomeia métodos por texto: um nome errado só aparece ao clicar."""
        janela = self.janela()
        tabela = janela._comandos()
        for acao in list(COMANDOS_DA_SALA) + list(COMANDOS_DO_TEXTO):
            with self.subTest(acao=acao):
                self.assertTrue(callable(tabela[acao]))

    def test_todo_comando_do_catalogo_tem_dono_nesta_janela(self) -> None:
        """**A outra metade da conta do catálogo**, e a que só esta janela pode fechar.

        A guarda pura (`test_ui_comandos.CoberturaDoCatalogoTests`) cobra que toda ação do
        catálogo esteja **declarada**: no menu, ou numa das duas listas de exceção. Ela roda sem
        abrir janela, e por isso não sabe se a declaração tem dono. Esta cobra a outra metade --
        que o dono exista e seja chamável --, e as duas juntas são a conta inteira:

            123 no catálogo = 119 na tabela da janela + 3 na linha de campo + 1 na janela de busca

        Cada exceção é cobrada **pelo dono que ela declara**, e não por um `getattr` solto: um
        `substituir_todos` que passasse a ser atendido por qualquer painel com um método de mesmo
        nome é justamente o acidente que a lista existe para impedir.

        O dono da janela de busca é a **classe** e não um atributo da janela: `JanelaDeBusca` é um
        `QDialog` criado na hora de achar, e a lista de ocorrências que o `substituir_todos` troca
        só existe enquanto ele está aberto. É por isso que o comando não está na tabela.
        """
        from chess_diagram_ocr.qt import campo as painel_de_campo
        from chess_diagram_ocr.qt.painel_de_texto import JanelaDeBusca
        from chess_diagram_ocr.ui import comandos

        janela = self.janela()
        tabela = janela._comandos()
        sem_dono: list[str] = []
        for registro in comandos.CATALOGO:
            acao = registro.acao
            dono = tabela.get(acao)
            if dono is None and acao in painel_de_campo.ACOES_PROPRIAS:
                dono = janela.campo.atender(acao)
            if dono is None and acao in comandos.NA_JANELA_DE_BUSCA:
                dono = getattr(JanelaDeBusca, acao, None)
            if not callable(dono):
                sem_dono.append(acao)
        self.assertEqual([], sem_dono, "ação do catálogo que nenhum painel desta janela atende")

    def test_as_tres_acoes_da_linha_de_campo_sao_as_do_catalogo(self) -> None:
        """Uma lista declarada e uma cópia dela divergem no primeiro nome que entra numa só.

        `qt/campo.py` atende as ações por um `dict` escrito à mão em `atender`. Se
        `comandos.NA_LINHA_DE_CAMPO` ganhar uma quarta, `ACOES_PROPRIAS` a acompanha de graça e o
        `dict` **não** -- e é o teste de cima que acusa, porque o dono some. Este aqui cobra o
        elo mais barato dos dois: que a lista do painel seja a do catálogo, e não uma segunda.
        """
        from chess_diagram_ocr.qt import campo as painel_de_campo
        from chess_diagram_ocr.ui import comandos

        self.assertEqual(painel_de_campo.ACOES_PROPRIAS, frozenset(comandos.NA_LINHA_DE_CAMPO))

    def test_a_frase_de_todo_painel_chega_ao_rodape(self) -> None:
        """Nenhum painel sabe que o rodapé existe, e é a janela que os liga."""
        janela = self.janela()
        for painel, frase in (
            (janela.painel, "do Resultado"),
            (janela.pdf, "do visualizador"),
            (janela.galeria, "da Galeria"),
            (janela.revisao, "da Revisão"),
            (janela.estudo, "do Estudo"),
            (janela.dataset, "do Dataset"),
            (janela.texto, "do Texto"),
        ):
            with self.subTest(painel=frase):
                painel.estado.emit(f"uma frase {frase}")
                self.assertEqual(janela.rodape.mensagem(), f"uma frase {frase}")

    def test_as_abas_dizem_quanto_trabalho_carregam(self) -> None:
        """A contagem no rótulo (S-162), e ela só muda quando alguém a muda."""
        janela = self.janela()
        janela.revisao.queue.items = []
        janela._atualizar_abas()
        rotulos = {abas.nome_base(janela.abas.tabText(i)): janela.abas.tabText(i) for i in range(janela.abas.count())}
        self.assertEqual(rotulos[abas.GALERIA], abas.rotulo(abas.GALERIA, 0))
        self.assertEqual(rotulos[abas.LIVRO], abas.LIVRO, "aba sem contagem não ganha número")
        # A fila de revisão é um modo: a contagem vai ao botão dela, pela mesma regra.
        self.assertEqual(janela.principal.rotulo_do_modo(abas.REVISAO), abas.rotulo(abas.REVISAO, 0))
        self.assertEqual(janela.principal.rotulo_do_modo(abas.RESULTADO), abas.RESULTADO)


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class _JanelaComLivro(unittest.TestCase):
    """A base: a janela com um livro de três páginas em branco e o detector de fundo mudo.

    Sem teste próprio de propósito -- as classes que herdam dela são as que afirmam, e uma
    classe de teste que herdasse de `FiacaoTests` rodaria os testes de fiação de novo.
    """

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.livro = _livro(self.pasta)
        self.addCleanup(self.app.processEvents)
        # **O detector de fundo é trocado por um que não acha nada** (S-68): a página que aparece o
        # dispara sozinha, e o de verdade percorreria uma folha em branco a cada teste. Quem quer
        # caixas põe candidatos em `self.detector.return_value` antes de montar a janela.
        self.detector = mock.patch("chess_diagram_ocr.qt.janela.detect_diagrams_in_pdf_page", return_value=[]).start()
        self.addCleanup(mock.patch.stopall)

    def _esperar_o_detector(self, janela: JanelaPrincipal, ate_ms: int = 3000) -> None:
        esperar_ate(lambda: not janela._detector.ocupado, limite_s=ate_ms / 1000, o_que="o fim do detector")

    def _esperar_o_cache(self, janela: JanelaPrincipal, ate_ms: int = 15_000) -> None:
        """Espera a abertura do cache de posições que o livro aberto subiu ao fundo.

        **O detector não é a única thread que `abrir_pdf` sobe.** `PainelDaGaleria.load_pdf` abre o
        SQLite numa `Tarefa` («cache de posições», OCR_UI passo 15), e esperar o detector não a vê.
        Nesta máquina ela acaba em milissegundos; no job `caminho-com-acento` da corrida 43691977508
        ela passou do fim de `test_abrir_outro_livro_e_responder_sim_descarta` e dos 2 s que
        `sem_thread_vazada` concede, e o teste reprovou no teardown sem defeito no produto.

        A condição é a do painel, e não `isRunning`: `_abrindo_o_cache` só volta a `None` quando o
        `pronto` (ou o `falhou`) chega à thread da janela, e aí a loja já está trocada. A thread
        termina logo depois de emitir, dentro da folga da guarda.
        """
        esperar_ate(
            lambda: janela.galeria._abrindo_o_cache is None,
            limite_s=ate_ms / 1000,
            o_que="a abertura do cache de posições",
        )

    def _candidato(self, indice: int = 0) -> mock.Mock:
        return mock.Mock(bbox_pdf=(10.0 + 60 * indice, 10.0, 60.0 + 60 * indice, 60.0), source="contour")

    def janela(self, *, com_livro: bool = True) -> JanelaPrincipal:
        montada = JanelaPrincipal(
            motor=None,  # a suíte não procura binário na máquina de quem a roda (S-523)
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            caminho_do_estado=self.pasta / "janela.json",
            # **Sem isto o teste lê e grava em `data/gallery/` de verdade** -- o mesmo defeito que
            # o painel da galeria já tinha, agora fechado na ponta da janela.
            pasta_da_galeria=self.pasta,
            caminho_do_cache=self.pasta / "posicoes.sqlite",
        )
        self.addCleanup(descartar, montada)
        montada.resize(1400, 900)
        if com_livro:
            montada.abrir_pdf(self.livro)
            self.app.processEvents()
            self._esperar_o_detector(montada)
            self._esperar_o_cache(montada)
        return montada

    def _varrido(self, *paginas: int) -> None:
        """Deixa o livro com um índice de galeria já varrido, um diagrama por página."""
        from chess_diagram_ocr.gallery_scan import GalleryEntry, GalleryIndex, save_index

        save_index(
            self.livro,
            GalleryIndex(
                source_pdf=str(self.livro),
                entries=[
                    GalleryEntry(
                        page_index=pagina,
                        diagram_index=0,
                        placement="8/8/8/8/8/8/8/K6k",
                        side_to_move="w",
                        image_path="",
                        caption="",
                    )
                    for pagina in paginas
                ],
                complete=True,
            ),
            directory=self.pasta,
        )

    def _diagrama(self, indice: int = 0) -> RecognizedDiagram:
        import numpy as np

        from chess_diagram_ocr.service import RecognizedDiagram

        return RecognizedDiagram(
            index=indice,
            board_rgb=np.full((64, 64, 3), 200, np.uint8),
            placement="8/8/8/8/8/8/8/K6k",
            min_confidence=0.93,
            square_confidences=[0.99] * 64,
            side_to_move="w",
        )



@unittest.skipUnless(TEM_PYQT, MOTIVO)
class FiacaoTests(_JanelaComLivro):
    """As setas entre painéis. **Uma ligação que falta não quebra teste de painel nenhum.**"""

    def test_devolver_sem_nada_tirado_diz_a_frase_declarada(self) -> None:
        """As frases de tirar e devolver caixa são de `page_overlay` desde a S-177, e puras; a
        janela do Qt as reescrevia inline, com outro texto (S-511)."""
        from chess_diagram_ocr.ui.page_overlay import frase_de_caixas_devolvidas

        janela = self.janela()
        janela.devolver_caixas()
        # `mensagem()` e nao `_lbl_mensagem.text()`: desde a quinta rodada da S-552 o que esta na
        # tela pode estar elidido, e comparar com a tela mediria a largura do rodape.
        self.assertEqual(janela.rodape.mensagem(), frase_de_caixas_devolvidas(0, janela.pdf.page_index + 1))

    def test_abrir_o_livro_chega_a_galeria_ao_estudo_e_ao_texto(self) -> None:
        """**As três precisam do livro antes de qualquer varredura.**

        Sem isto a Galeria só conheceria o livro depois de varrer -- e o número do lance digitado
        na aba Resultado (S-71) seria gravado num modelo sem `pdf_path`, que descarta em silêncio.
        """
        janela = self.janela()
        self.assertEqual(janela.galeria.model.pdf_path, self.livro)
        self.assertEqual(janela.estudo.sala.documento, str(self.livro))
        self.assertEqual(janela.texto._pdf, self.livro)
        self.assertIn("livro.pdf", janela.windowTitle())

    def test_um_pdf_que_nao_abre_nao_troca_o_livro_de_ninguem(self) -> None:
        """**Abrir antes de trocar** (S-123): com o aviso antes da abertura, um PDF quebrado já
        tinha apontado a Galeria para ele -- e o `Ctrl+S` seguinte gravava sob o nome errado."""
        janela = self.janela()
        quebrado = self.pasta / "quebrado.pdf"
        quebrado.write_bytes(b"isto nao e um PDF")
        with mock.patch("chess_diagram_ocr.qt.painel_do_pdf.QMessageBox.critical") as caixa:
            janela.abrir_pdf(quebrado)
        self.assertTrue(caixa.called)
        self.assertEqual(janela.galeria.model.pdf_path, self.livro, "a Galeria seguiu o que não abriu")
        self.assertEqual(janela._pdf, self.livro)

    def test_a_galeria_vira_a_pagina_do_visualizador(self) -> None:
        """A galeria navega por diagrama e arrasta o visualizador junto (S-67)."""
        janela = self.janela()
        janela.pdf.ir_para_pagina(2)
        self.assertEqual(janela.pdf.page_index, 2)
        janela.galeria.pediu_pagina.emit(0)
        self.assertEqual(janela.pdf.page_index, 0)

    def test_virar_a_pagina_chega_a_aba_texto(self) -> None:
        """«Ler folha» lê a folha que o visualizador mostra. A aba só sabia a página da abertura
        do livro: com a folha 14 na tela, lia a 1 -- e a pessoa via o texto da capa."""
        janela = self.janela()
        janela.pdf.ir_para_pagina(2)
        self.assertEqual(janela.texto._pagina_indice, 2)
        self.assertEqual(janela.texto.leitura.campo_de_folha.value(), 3)
        janela.pdf.ir_para_pagina(0)
        self.assertEqual(janela.texto.leitura.campo_de_folha.value(), 1)

    def test_o_duplo_clique_na_miniatura_da_aba_texto_leva_o_diagrama_a_sala(self) -> None:
        """O mesmo destino do duplo clique na caixa do visualizador (item 8)."""
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0), self._diagrama(1)], None)
        janela.texto.diagrama_ativado.emit(0, 1)
        self.assertIs(janela.abas.area_atual(), janela.estudo)
        self.assertEqual(janela.painel.lista.currentRow(), 1)

    def test_a_miniatura_de_outra_folha_nao_estuda_nada_e_diz_por_que(self) -> None:
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        with mock.patch.object(janela, "_estudar_a_caixa") as estudar:
            janela.texto.diagrama_ativado.emit(2, 0)
        estudar.assert_not_called()
        self.assertIn("folha da aba Texto é a 3", janela.rodape.mensagem())

    def test_abrir_um_cvtxt_do_livro_leva_o_visualizador_a_folha_dele(self) -> None:
        """O texto da folha 3 na tela com o visualizador na folha 1 fazia a pessoa procurar a
        página à mão (item 9)."""
        from PyQt6.QtWidgets import QFileDialog

        from chess_diagram_ocr.text import arquivo, rico
        from chess_diagram_ocr.text.pagina import BlocoDeTexto, Coluna, LinhaLida, PaginaLida

        janela = self.janela()
        self.assertEqual(janela.pdf.page_index, 0)
        bloco = BlocoDeTexto.de_linhas([LinhaLida("uma folha", (0.0, 0.0, 100.0, 9.0), 1.0, "camada")])  # type: ignore[arg-type]
        pagina = PaginaLida(documento=str(self.livro), pagina=2, colunas=(Coluna(indice=0, blocos=(bloco,)),))
        cvtxt = arquivo.gravar(self.pasta / "folha3.cvtxt", rico.de_pagina(pagina))
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(cvtxt), "")):
            janela.texto.abrir_documento()
        self.assertEqual(janela.pdf.page_index, 2)
        self.assertEqual(janela.texto.leitura.campo_de_folha.value(), 3)

    def test_o_visualizador_empresta_a_folha_rasterizada_a_aba_texto(self) -> None:
        """A página aberta já custou a rasterização; a aba Texto a reaproveita (item 28)."""
        janela = self.janela()
        fornecedor = janela.texto.leitura.fornecedor_de_folha
        assert fornecedor is not None
        self.assertIs(getattr(fornecedor, "__self__", None), janela.pdf)
        self.assertEqual(getattr(fornecedor, "__name__", ""), "folha_renderizada")
        pronta = janela.pdf.folha_renderizada(janela.pdf.page_index)
        self.assertIsNotNone(pronta, "a página desenhada não está disponível")
        assert pronta is not None
        self.assertEqual(pronta[0].ndim, 3)
        self.assertGreater(pronta[1], 0)
        self.assertIsNone(janela.pdf.folha_renderizada(janela.pdf.page_index + 1), "outra folha não é esta")

    def test_a_aba_texto_sabe_quantas_folhas_o_livro_tem(self) -> None:
        """O campo «Folha a ler» grampeia no número de folhas do livro (item 15)."""
        janela = self.janela()
        self.assertEqual(janela.texto.leitura.campo_de_folha.maximum(), 3)

    def test_a_posicao_de_cada_diagrama_lido_chega_a_aba_texto(self) -> None:
        """A aba Livro lê a posição; a aba Texto só sabia onde o diagrama está (item 6)."""
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0), self._diagrama(1)], None)
        from chess_diagram_ocr.ui.livros import chave_do_livro

        chave = (chave_do_livro(self.livro), 0)  # por livro e folha (item 11)
        self.assertEqual(janela.texto._posicoes[chave], ("8/8/8/8/8/8/8/K6k", "8/8/8/8/8/8/8/K6k"))

    def test_virar_a_pagina_avisa_a_galeria_e_guarda_o_que_estava_no_editor(self) -> None:
        """As duas pontas da virada: o editor guarda **antes**, a galeria acompanha **depois**.

        **A afirmação é sobre o efeito, e não sobre a chamada.** Um `patch.object` sobre método já
        ligado a sinal não intercepta nada -- nem na instância nem na classe: o `connect` guardou o
        método ligado, e o Qt chama aquele. Ver [[patch-nao-intercepta-slot-ligado]].
        """
        self._varrido(0, 1)
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama()], None)

        janela.pdf.proxima_pagina()

        guardada = janela.painel.paginas.get(str(self.livro), 0, janela._parametros_de_ocr())
        self.assertIsNotNone(guardada, "o editor não guardou a página antes de ela virar")
        self.assertEqual(janela.galeria.model.page_index, 1, "a galeria não acompanhou a virada")

    def test_a_revisao_manda_varrer_e_quem_varre_e_a_galeria(self) -> None:
        """**Uma varredura por livro** (S-119): duas passadas custavam 338 s + 299 s.

        **O espião entra na escolha do escopo, e não no método.** Um `patch.object` sobre
        `galeria.varrer` não intercepta nada: o `connect` guardou o método **ligado** no momento
        da montagem, e trocar o atributo da instância depois não troca o que o sinal chama. O
        sintoma foi a suíte parada -- o `varrer` de verdade rodou e abriu o diálogo do escopo, que
        sob `offscreen` espera para sempre por um clique que ninguém vai dar.
        """
        janela = self.janela()
        pedidos: list[object] = []

        def _desistindo(aberto: object) -> None:
            pedidos.append(aberto)
            return None  # "desistiu no diálogo": a varredura não começa

        janela.galeria._perguntar_escopo = _desistindo
        janela.revisao.pediu_varredura.emit()
        self.assertEqual(pedidos, [self.livro], "a varredura não chegou à Galeria")

    def test_a_galeria_recebe_o_coletor_da_fila(self) -> None:
        """A fila de revisão sai da mesma passada, e nenhuma das duas abas conhece a outra.

        A afirmação é sobre **de quem** é o coletor que a Galeria vai pedir, e não sobre uma
        chamada: pedi-lo de verdade abriria uma varredura. `==` e não `is` porque um método ligado
        é criado a cada acesso.
        """
        janela = self.janela()
        self.assertEqual(janela.galeria._sumidouro_de_revisao, janela.revisao.sumidouro)

    def test_a_caixa_da_pagina_diz_corrigido_enquanto_a_correcao_esta_so_na_tela(self) -> None:
        """O estado «corrigido» das caixas (OCR_UI passo 13, tarefa 4): a correção feita no editor
        recarimba a caixa na hora; desfazer a devolve a «lido»; gravar a leva a «pronto»."""
        from chess_diagram_ocr.ui.page_overlay import estado_da_caixa

        janela = self.janela()
        item = self._diagrama(0)
        item.bbox_pdf = (10.0, 10.0, 110.0, 110.0)
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [item], None)

        def estado() -> str:
            caixas = janela.pdf.boxes
            assert caixas is not None and caixas.boxes
            return estado_da_caixa(caixas.boxes[0])

        self.assertEqual(estado(), "lido")
        janela.painel.paleta._botoes["Q"].click()
        janela.painel.recorte.casa_clicada.emit(27)
        self.assertEqual(estado(), "corrigido")
        janela.painel.desfazer()
        self.assertEqual(estado(), "lido")
        janela.painel.recorte.casa_clicada.emit(27)
        self.assertEqual(estado(), "corrigido")
        with mock.patch.object(janela.dataset, "reload"):
            janela.painel.salvou.emit(0)
        self.assertEqual(estado(), "pronto", "salvo vence corrigido")

    def test_gravar_uma_amostra_pinta_a_caixa_e_reconta_as_abas(self) -> None:
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        with mock.patch.object(janela.dataset, "reload") as releu, mock.patch.object(
            janela, "_atualizar_abas"
        ) as recontou:
            janela.painel.salvou.emit(0)
        self.assertIn(0, janela._salvos.get(janela.pdf.page_index, set()))
        self.assertTrue(releu.called, "o Dataset não foi avisado da amostra nova")
        self.assertTrue(recontou.called)

    def test_a_janela_liga_o_rodape_ao_aviso_do_registro_e_nao_so_ao_relogio(self) -> None:
        """A barra e o `Cancelar` acendem no mesmo turno da frase (F9-C4).

        **A ligação é a metade que não tem teste de painel.** `RodapeDaJanela.assinar_ocupacao`
        é afirmado em `test_qt_rodape.py`, e um rodapé que sabe assinar mas que ninguém assina
        deixa o mesmo defeito na tela: o relógio de `acompanhar` é de 400 ms e a zona de mensagem
        é escrita por sinal, então nesses 400 ms o rodapé diz "Lendo o dataset…" com a barra
        escondida e o `Cancelar` cinzento -- fotografado em
        `benchmarks/reports/ui/c4/c4_claro_1280x800_dataset.png`, 1 das 36 capturas.
        """
        janela = self.janela(com_livro=False)
        self.assertFalse(janela.rodape._barra.isVisible(), "a barra apareceu sem operação")
        ficha = janela.busy.register("leitura do dataset", loses_work=False, cancellable=True, cancel=lambda: None)
        self.addCleanup(ficha.release)
        # Sem `processEvents` e sem esperar tique nenhum: o aviso tem de bastar.
        self.assertTrue(janela.rodape._btn_cancelar.isEnabled(), "o Cancelar ficou cinzento com operação viva")
        self.assertEqual(janela.rodape._modo_da_barra, estado_do_rodape.INDETERMINADO)

    def test_salvar_um_item_da_fila_fecha_o_item(self) -> None:
        """`Ctrl+S` sobre um item da fila também o fecha (S-22), e quem fecha é a aba de Revisão."""
        janela = self.janela()
        with mock.patch.object(janela.revisao, "aplicar_correcao") as fechou:
            janela.painel.revisou.emit(4, "8/8/8/8/8/8/8/K6k", "b")
        fechou.assert_called_with(4, "8/8/8/8/8/8/8/K6k", "b")

    def test_regravar_a_linha_avisa_o_dataset_e_nao_pinta_caixa(self) -> None:
        """Regravar a linha de uma amostra que já existia não faz diagrama nenhum ficar verde --
        ele já estava. O que mudou foi o rótulo (S-23)."""
        janela = self.janela()
        antes = dict(janela._salvos)
        with mock.patch.object(janela.dataset, "reload") as releu:
            janela.painel.regravou.emit()
        self.assertTrue(releu.called)
        self.assertEqual(janela._salvos, antes)

    def test_o_dataset_manda_editar_e_a_aba_resultado_vem_para_a_frente(self) -> None:
        """Abrir a amostra numa aba que ninguém está vendo é a mesma classe de silêncio que a
        S-161 registra: a ação acontece e nada na tela diz que aconteceu."""
        janela = self.janela()
        janela.abas.mostrar(janela.dataset)
        with mock.patch.object(janela.painel, "carregar_amostra", return_value=True) as abriu:
            janela.dataset.editar.emit(object())
        self.assertTrue(abriu.called)
        self.assertIs(janela.abas.area_atual(), janela.painel)

    def test_a_revisao_manda_corrigir_e_a_aba_resultado_vem_para_a_frente(self) -> None:
        janela = self.janela()
        janela.abas.mostrar(janela.revisao)
        with mock.patch.object(janela.painel, "carregar_item_de_revisao", return_value=True) as abriu:
            janela.revisao.abriu.emit(object(), 2)
        abriu.assert_called_with(mock.ANY, 2)
        self.assertIs(janela.abas.area_atual(), janela.painel)

    def test_a_aba_que_falhou_em_abrir_nao_e_trazida_para_a_frente(self) -> None:
        """A miniatura pode ter sumido do disco. Trazer a aba mostraria o diagrama anterior como
        se fosse o item pedido."""
        janela = self.janela()
        janela.abas.mostrar(janela.revisao)
        with mock.patch.object(janela.painel, "carregar_item_de_revisao", return_value=False):
            janela.revisao.abriu.emit(object(), 2)
        self.assertIs(janela.abas.area_atual(), janela.revisao)

    def test_o_estudo_pergunta_a_posicao_ao_resultado_e_o_lance_a_galeria(self) -> None:
        """O vínculo é de mão única: o estudo **lê** o diagrama selecionado e nunca escreve de
        volta -- um lance jogado no estudo não é uma correção do OCR (S-269)."""
        janela = self.janela()
        with mock.patch.object(janela.painel, "posicao_de_estudo", return_value=None) as perguntou:
            self.assertIsNone(janela._posicao_de_estudo())
        self.assertEqual(perguntou.call_args.kwargs["lance_de"], janela.galeria.move_number_at)

    def test_a_linha_do_estudo_vai_para_o_texto_e_traz_a_aba(self) -> None:
        janela = self.janela()
        self.assertTrue(janela._linha_para_o_texto("1. e4 e5"))
        self.assertIn("e4", janela.texto.texto())
        self.assertIs(janela.abas.area_atual(), janela.texto)

    def test_a_linha_impressa_do_estudo_vem_da_aba_de_texto(self) -> None:
        """Lá o parágrafo do livro vira variante; aqui a aba de Texto é quem o leu (S-283)."""
        janela = self.janela()
        with mock.patch.object(janela.texto, "notacao_do_diagrama", return_value="1. e4") as leu:
            self.assertEqual(janela._linha_impressa(mock.Mock(pagina=2, diagrama=1)), "1. e4")
        leu.assert_called_with(2, 1)

    def test_o_estudo_leva_o_visualizador_a_pagina_da_ancora(self) -> None:
        """`False` quando o livro não é este -- e aí a sala diz isso no rodapé (S-284)."""
        janela = self.janela()
        self.assertTrue(janela._abrir_pagina_do_estudo(mock.Mock(documento=str(self.livro), pagina=2)))
        self.assertEqual(janela.pdf.page_index, 2)
        self.assertFalse(janela._abrir_pagina_do_estudo(mock.Mock(documento="outro.pdf", pagina=1)))

    # ------------------------------------------ a página que aparece se marca sozinha (S-68)

    def test_a_pagina_que_aparece_manda_detectar_ao_fundo_sem_trancar_a_janela(self) -> None:
        """O critério de aceite da S-68: os retângulos aparecem **antes de qualquer OCR**. O porte
        só os pedia pelo botão "Marcar diagramas", e sem ele o duplo clique na página não achava
        caixa nenhuma -- medido na janela de verdade em 2026-09-03."""
        self.detector.return_value = [self._candidato()]
        janela = self.janela()
        self.assertEqual(len(janela.pdf.boxes.boxes if janela.pdf.boxes else ()), 1)
        self.assertTrue(janela.abas.isEnabled(), "a detecção de fundo não tranca nada")
        self.assertIsNone(janela._tarefa)
        self.assertEqual((janela._candidatos or (None,))[0], 0, "a leitura reaproveita os candidatos")
        self.detector.assert_called_once()

    def test_a_pagina_ja_visitada_nao_e_detectada_de_novo(self) -> None:
        """Uma página de prosa guarda a resposta vazia: voltar a ela não manda o detector de novo."""
        janela = self.janela()
        for pagina in (1, 0):
            janela.pdf.ir_para_pagina(pagina)
            self.app.processEvents()
            self._esperar_o_detector(janela)
        self.assertEqual([chamada.args[1] for chamada in self.detector.call_args_list], [0, 1])

    def test_a_deteccao_de_outro_livro_ou_de_outra_pagina_nao_vai_para_a_tela(self) -> None:
        janela = self.janela()
        candidatos_da_pagina_0 = janela._candidatos
        janela._chegaram_candidatos(AncoraDaTela.de("outro.pdf", 0), [self._candidato()])
        self.assertEqual(len(janela.pdf.boxes.boxes if janela.pdf.boxes else ()), 0)

        janela._chegaram_candidatos(AncoraDaTela.de(self.livro, 2), [self._candidato()])
        self.assertEqual(len(janela.pdf.boxes.boxes if janela.pdf.boxes else ()), 0, "página 2 não está na tela")
        self.assertEqual(janela._candidatos, candidatos_da_pagina_0, "candidatos de outra página não são os desta")
        guardadas = janela._caixas_por_pagina.get(str(self.livro), 2, janela._parametros())
        self.assertEqual(len(guardadas.boxes if guardadas else ()), 1, "mas ficam no cache para quando ela aparecer")

    def test_o_duplo_clique_sem_ocr_previo_acha_a_caixa_que_o_detector_marcou(self) -> None:
        """O relato: "preciso clicar em OCR todos os diagramas primeiro". Não precisa mais."""
        self.detector.return_value = [self._candidato()]
        janela = self.janela()
        caixas = janela.pdf.boxes
        assert caixas is not None
        x0, y0, x1, y1 = caixas.rect_of(caixas.boxes[0], janela.pdf.visor.zoom)
        with mock.patch.object(janela, "ler_pagina") as leu:
            janela.pdf.visor.estudar_em((x0 + x1) / 2, (y0 + y1) / 2)
        leu.assert_called_once_with(selecionar_depois=0)
        self.assertEqual(janela._estudar_ao_ler, (0, 0))

    def test_o_duplo_clique_na_caixa_lida_abre_o_diagrama_na_sala_de_estudo(self) -> None:
        """O clique simples abre o diagrama no editor (S-68); o duplo o leva à sala, e a aba vem
        para a frente. A posição é a do Resultado, ancorada no livro, na página e no diagrama."""
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0), self._diagrama(1)], None)
        self.assertIsNot(janela.abas.area_atual(), janela.estudo)

        janela.pdf.caixa_para_estudo.emit(1)

        self.assertIs(janela.abas.area_atual(), janela.estudo)
        self.assertEqual(janela.painel.lista.currentRow(), 1)
        ancora = janela.estudo.estudo.ancora
        self.assertEqual((ancora.documento, ancora.pagina, ancora.diagrama), (str(self.livro), 0, 1))

    def test_o_duplo_clique_na_caixa_ainda_nao_lida_le_a_pagina_e_so_entao_abre_a_sala(self) -> None:
        """Antes da leitura não há posição para estudar: a página é lida, e a sala recebe o
        diagrama quando os itens chegarem -- não antes."""
        janela = self.janela()
        with mock.patch.object(janela, "ler_pagina") as leu:
            janela.pdf.caixa_para_estudo.emit(0)
        leu.assert_called_once_with(selecionar_depois=0)
        self.assertIsNot(janela.abas.area_atual(), janela.estudo)

        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], 0)
        self.assertIs(janela.abas.area_atual(), janela.estudo)
        self.assertEqual(janela.estudo.estudo.ancora.diagrama, 0)

    def test_o_clique_simples_na_caixa_nao_lida_espera_o_intervalo_do_duplo_clique(self) -> None:
        """A leitura tranca o visor, e um segundo aperto num widget desabilitado não chega a
        ninguém: sem a espera, o duplo clique numa página não lida era engolido pelo próprio
        primeiro clique. Medido na janela de verdade em 2026-09-03."""
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QApplication

        janela = self.janela()
        with mock.patch.object(janela, "ler_pagina") as leu:
            janela.pdf.caixa_clicada.emit(0)
            leu.assert_not_called()
            self.assertTrue(janela._leitura_adiada.isActive())
            QTest.qWait(QApplication.doubleClickInterval() + 100)
        leu.assert_called_once_with(selecionar_depois=0)

    def test_o_clique_na_caixa_ja_lida_nao_espera_nada(self) -> None:
        """Selecionar não tranca o visor, então não há por que adiar -- e a espera seria lentidão."""
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0), self._diagrama(1)], None)
        janela.pdf.caixa_clicada.emit(1)
        self.assertFalse(janela._leitura_adiada.isActive())
        self.assertEqual(janela.painel.lista.currentRow(), 1)
        self.assertIs(janela.abas.area_atual(), janela.painel)

    def test_o_duplo_clique_cancela_a_leitura_que_o_primeiro_clique_adiou_e_le_ele_mesmo(self) -> None:
        janela = self.janela()
        with mock.patch.object(janela, "ler_pagina") as leu:
            janela.pdf.caixa_clicada.emit(0)
            janela.pdf.caixa_para_estudo.emit(0)
        self.assertFalse(janela._leitura_adiada.isActive(), "a leitura adiada do clique foi cancelada")
        leu.assert_called_once_with(selecionar_depois=0)
        self.assertEqual(janela._estudar_ao_ler, (0, 0))

    def test_virar_a_pagina_cancela_a_leitura_adiada(self) -> None:
        """Senão a leitura leria a página nova, com o índice da caixa da antiga."""
        janela = self.janela()
        with mock.patch.object(janela, "ler_pagina"):
            janela.pdf.caixa_clicada.emit(0)
            self.assertTrue(janela._leitura_adiada.isActive())
            janela.pdf.ir_para_pagina(1)
            self.app.processEvents()
        self.assertFalse(janela._leitura_adiada.isActive())

    def test_o_duplo_clique_nao_pede_uma_segunda_leitura_enquanto_outra_corre(self) -> None:
        """Uma leitura já em curso (a página, por botão) é aproveitada: o duplo só anota o
        pedido, e uma leitura que termina sem itens desta página o descarta -- ele não sobrevive
        à tarefa."""
        janela = self.janela()
        janela._tarefa = mock.Mock()  # uma leitura ainda corre
        with mock.patch.object(janela, "ler_pagina") as leu:
            janela.pdf.caixa_para_estudo.emit(0)
        leu.assert_not_called()
        self.assertEqual(janela._estudar_ao_ler, (0, 0))

        janela._terminou()
        self.assertIsNone(janela._tarefa)
        self.assertIsNone(janela._estudar_ao_ler, "o pedido morre com a tarefa")
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        self.assertIsNot(janela.abas.area_atual(), janela.estudo)

    def test_a_caixa_tirada_some_da_pagina_e_volta_com_o_comando(self) -> None:
        """A remoção é da pessoa e por (livro, página): ela não apaga nada no disco, e é isso que
        a torna reversível (S-177)."""
        from chess_diagram_ocr.ui.page_overlay import DiagramBox, PageBoxes

        janela = self.janela()
        # **Os parâmetros são os da janela, e não uns quaisquer**: eles fazem parte da chave do
        # cache -- é assim que uma leitura feita com outro DPI deixa de responder por esta página
        # --, e caixas guardadas com outros nunca voltam.
        caixas = PageBoxes(
            page_index=0,
            params=janela._parametros(),
            boxes=(DiagramBox(index=0, bbox_pdf=(10.0, 10.0, 60.0, 60.0)),),
        )
        janela._guardar(caixas)
        janela._publicar_caixas(caixas)
        self.assertEqual(len(janela.pdf.boxes or ()), 1)

        janela.pdf.caixa_dispensada.emit(0)
        self.assertEqual(len(janela.pdf.boxes or ()), 0)
        janela.devolver_caixas()
        self.assertEqual(len(janela.pdf.boxes or ()), 1)

    # ------------------------------------------- os cinco botões que voltaram ao visualizador

    def test_os_dois_botoes_de_ocr_do_visualizador_chegam_a_janela(self) -> None:
        """A ligação é afirmada **pelo efeito**, e não trocando o método por um espião.

        Depois do `connect`, trocar `janela.ler_pagina` não troca quem o sinal chama -- o `connect`
        guardou o objeto ligado. Um teste que patchasse o método passaria em verde com o fio
        cortado. Aqui a janela está sem página rasterizada, e a pré-condição no rodapé é a prova de
        que o pedido chegou.
        """
        janela = self.janela(com_livro=False)
        janela.pdf.leitura_pedida.emit(False)
        self.assertEqual("Abra um PDF antes de ler a página.", janela.rodape.mensagem())

    def test_exportar_pelo_visualizador_chega_ao_exportador(self) -> None:
        """Mesma régua: sem livro, a pré-condição do exportador é o que prova o fio."""
        janela = self.janela(com_livro=False)
        janela.pdf.exportacao_pedida.emit()
        self.assertEqual("Abra um PDF antes de exportar o PGN.", janela.rodape.mensagem())

    def test_a_exportacao_acende_o_cancelar_do_visualizador(self) -> None:
        """O `controles` do exportador chega ao painel, e não só ao trancamento da janela."""
        janela = self.janela()
        self.assertFalse(janela.pdf.btn_cancelar_exportacao.isEnabled())

        janela.exportador.controles.emit(False)

        self.assertTrue(janela.pdf.btn_cancelar_exportacao.isEnabled())
        # **`Exportar PDF → PGN` saiu da barra para o menu `Arquivo`** (F9-C2, §7 item 11), e o
        # bloco do cancelar entra em cena no lugar dele. O que este teste afirma é o fio do
        # exportador até o painel, e ele continua igual.
        self.assertTrue(janela.pdf._bloco_exportacao.isVisibleTo(janela.pdf))
        # **A tranca é seletiva desde C7** (OCR_UI C2; análise §6.4): só quem disputa o modelo ou
        # o `labels.csv` fica cinza. As abas continuam vivas; o estudo e o texto, editáveis.
        self.assertTrue(janela.abas.isEnabled(), "a janela inteira trancou")
        self.assertFalse(janela.painel.isEnabled(), "o Resultado grava amostra: tranca")
        self.assertFalse(janela.dataset.isEnabled())
        self.assertFalse(janela.galeria.isEnabled())
        self.assertTrue(janela.estudo.isEnabled())
        self.assertTrue(janela.texto.isEnabled())
        janela.exportador.controles.emit(True)
        self.assertTrue(janela.painel.isEnabled())

    def test_ler_melhor_e_ler_pagina_deixaram_de_ser_o_mesmo_comando(self) -> None:
        """**A regressão que o porte tinha deixado passar** (S-506).

        Os dois nomes do catálogo apontavam para `ler_pagina`, então "OCR melhor diagrama" lia a
        página inteira. Nenhuma guarda acusava: os dois comandos tinham dono e o dono era chamável
        -- a conta do catálogo pergunta se **há** dono, não se ele é o certo.
        """
        janela = self.janela(com_livro=False)
        tabela = janela._comandos()
        self.assertIsNot(tabela["ler_melhor"], tabela["ler_pagina"])

    def test_o_teto_de_diagramas_e_o_que_separa_os_dois(self) -> None:
        """`ocr_best` era `max_boards=1` e `ocr_all` era a preferência inteira, no Tk.

        A preferência inteira vem de `data/settings.json` desde a janela de configurações
        (`ui/configuracoes.max_boards`), e não mais da constante de `config`.
        """
        from chess_diagram_ocr.ui.configuracoes import max_boards

        janela = self.janela(com_livro=False)
        self.assertEqual(1, janela._opcoes(1).max_boards)
        self.assertEqual(max_boards(), janela._opcoes().max_boards)

    # ------------------------------------------------------------ o trilho de páginas (passo 17)

    def test_o_trilho_acompanha_o_livro_e_a_pagina_e_manda_o_visor(self) -> None:
        """Abrir o livro dá uma linha por página; virar a página marca a linha; clicar vira."""
        janela = self.janela()
        self.assertEqual(3, janela.trilho.paginas)
        self.assertEqual(janela.pdf.page_index, janela.trilho.lista.currentRow())
        janela.pdf.ir_para_pagina(2)
        self.assertEqual(2, janela.trilho.lista.currentRow())
        janela.trilho.lista.setCurrentRow(1)
        self.assertEqual(1, janela.pdf.page_index)

    def test_o_trilho_e_um_interruptor_do_menu_ver(self) -> None:
        janela = self.janela(com_livro=False)
        self.assertTrue(janela.trilho.isVisibleTo(janela))
        self.assertEqual(True, janela.menu.acoes["trilho"].isChecked())
        janela._alternar_trilho()
        self.assertFalse(janela.trilho.isVisibleTo(janela))
        self.assertEqual(False, janela.menu.acoes["trilho"].isChecked())

    def test_sem_a_suite_os_comandos_de_importacao_ficam_impedidos_com_motivo(self) -> None:
        from chess_diagram_ocr.qt import importador_de_livro

        janela = self.janela(com_livro=False)
        for acao in importador_de_livro.COMANDOS:
            with self.subTest(acao=acao):
                item = janela.menu.acoes[acao]
                if janela.livro is None:
                    self.assertFalse(item.isEnabled())
                    self.assertIn("suíte", item.toolTip())
                else:
                    self.assertTrue(item.isEnabled())


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class EstadoEntreSessoesTests(unittest.TestCase):
    """O que a janela lembra de uma abertura para a seguinte (S-25/S-156/S-322).

    **Duas janelas por teste, e é o desenho.** Afirmar que a primeira gravou o arquivo mede o
    formato, não a promessa: o que a pessoa sente é a *segunda* abrir onde a primeira parou. Cada
    teste aqui fecha uma janela e monta outra sobre o mesmo arquivo.
    """

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.livro = _livro(self.pasta, paginas=6)
        self.estado = self.pasta / "janela.json"
        self.addCleanup(self.app.processEvents)

    def janela(self, *, tamanho: tuple[int, int] | None = (1400, 900)) -> JanelaPrincipal:
        """`tamanho=None` deixa a janela com a geometria que ela mesma restaurou do estado."""
        montada = JanelaPrincipal(
            motor=None,  # a suíte não procura binário na máquina de quem a roda (S-523)
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            pasta_da_galeria=self.pasta,
            caminho_do_estado=self.estado,
        )
        self.addCleanup(descartar, montada)
        if tamanho is not None:
            montada.resize(*tamanho)
        return montada

    def test_o_livro_e_a_pagina_voltam_na_sessao_seguinte(self) -> None:
        """A promessa inteira num teste: fechar na página 4 do livro e reabrir ali."""
        primeira = self.janela()
        primeira.abrir_pdf(self.livro)
        self.app.processEvents()
        primeira.pdf.ir_para_pagina(3)
        self.app.processEvents()
        primeira.close()

        self.assertTrue(self.estado.exists(), "fechar a janela não gravou o estado")
        segunda = self.janela()
        self.assertTrue(segunda.abrir_livro_da_sessao())
        self.app.processEvents()
        self.assertEqual(self.livro, segunda.pdf.source)
        self.assertEqual(3, segunda.pdf.page_index)

    def _esperar_o_estado(self, ate_ms: int = 6000) -> None:
        esperar_ate(self.estado.exists, limite_s=ate_ms / 1000, o_que="virar a página agendar a gravação")

    def test_virar_paginas_grava_o_livro_e_a_ultima_pagina_sem_fechar(self) -> None:
        """A queda não espera o `closeEvent` (S-800): o estado vai ao disco ~2 s depois da virada.

        Não a cada virada -- quem folheia dez páginas não grava dez vezes --, e a página gravada é
        a última: a gravação lê a tela na hora em que roda, e não na virada que a agendou.
        """
        from chess_diagram_ocr.ui.state import load_state

        primeira = self.janela()
        primeira.abrir_pdf(self.livro)
        self.app.processEvents()
        primeira.pdf.ir_para_pagina(2)
        self.app.processEvents()
        primeira.pdf.ir_para_pagina(4)
        self.app.processEvents()
        self.assertFalse(self.estado.exists(), "gravou na hora da virada, e não adiado")

        self._esperar_o_estado()
        guardado = load_state(self.estado)
        self.assertEqual(str(self.livro), guardado.last_pdf)
        self.assertEqual(4, guardado.last_page)

    def test_fechar_grava_o_pendente_na_hora_e_ele_nao_volta_depois(self) -> None:
        """Sempre concluída: o fechamento grava o que estava pendente, e o relógio para com ele."""
        from PyQt6.QtTest import QTest

        from chess_diagram_ocr.ui.state import load_state

        primeira = self.janela()
        primeira.abrir_pdf(self.livro)
        self.app.processEvents()
        primeira.pdf.ir_para_pagina(3)
        self.app.processEvents()
        primeira.close()
        self.assertEqual(3, load_state(self.estado).last_page)

        self.estado.unlink()
        QTest.qWait(janela_mod.ADIAMENTO_DA_GRAVACAO_MS + 500)
        self.assertFalse(self.estado.exists(), "a gravação adiada rodou de novo depois do fechamento")

    def test_a_pagina_e_de_cada_livro_e_nao_so_a_do_ultimo(self) -> None:
        """O histórico guarda 50 livros, e a pergunta que ele responde é "onde eu parei **neste**?"

        A anotação é na virada da página e não no fechamento: sem isso, trocar de livro no meio da
        sessão perderia a página do primeiro, que é o gesto mais comum de quem compara dois livros.
        """
        outro = _livro(self.pasta, nome="outro.pdf", paginas=6)
        primeira = self.janela()
        primeira.abrir_pdf(self.livro)
        self.app.processEvents()
        primeira.pdf.ir_para_pagina(2)
        self.app.processEvents()
        primeira.abrir_pdf(outro)
        self.app.processEvents()
        primeira.pdf.ir_para_pagina(4)
        self.app.processEvents()
        primeira.close()

        segunda = self.janela()
        segunda.abrir_pdf(self.livro)
        self.app.processEvents()
        self.assertEqual(2, segunda.pdf.page_index, "o livro anterior perdeu a página")
        segunda.abrir_pdf(outro)
        self.app.processEvents()
        self.assertEqual(4, segunda.pdf.page_index)

    def test_os_interruptores_do_visualizador_sobrevivem_ao_fechamento(self) -> None:
        """Escolha de visualização que se perde a cada abertura vira tarefa a refazer toda vez."""
        primeira = self.janela()
        primeira.pdf.marcar_diagramas.setChecked(False)
        primeira.pdf.roda_vira_pagina.setChecked(False)
        primeira.close()

        segunda = self.janela()
        self.assertFalse(segunda.pdf.marcar_diagramas.isChecked())
        self.assertFalse(segunda.pdf.roda_vira_pagina.isChecked())

    def test_o_mapa_de_incerteza_desligado_continua_desligado(self) -> None:
        """Ele existia no painel do Tk e o porte nao o trouxe: a tinta ficava ligada para sempre.

        Quem confere uma pagina ja revista trabalhava com todas as casas duvidosas pintadas por
        baixo das pecas -- e nao havia como desligar.
        """
        primeira = self.janela()
        self.assertTrue(primeira.painel.mostrar_incerteza, "nasce ligado, que e como se descobre")
        self.assertFalse(primeira.painel.heatmap.isChecked(), "a caixa e «Esconder incerteza»: nasce desmarcada")
        primeira.painel.heatmap.setChecked(True)
        self.assertFalse(primeira.painel.tabuleiro._heatmap, "a caixa nao alcancou o tabuleiro")
        primeira.close()

        segunda = self.janela()
        self.assertFalse(segunda.painel.mostrar_incerteza)
        self.assertTrue(segunda.painel.heatmap.isChecked())
        self.assertFalse(segunda.painel.tabuleiro._heatmap)

    def test_o_zoom_e_a_quebra_da_aba_de_texto_voltam(self) -> None:
        """O terceiro zoom do programa (S-291), e a quebra que quem lê notação desliga."""
        primeira = self.janela()
        primeira.texto.vista.aplicar_zoom(2, avisar=False)
        primeira.texto.vista.definir_quebra(False)
        primeira.close()

        segunda = self.janela()
        self.assertEqual(2, segunda.texto.vista.zoom_da_vista)
        self.assertFalse(segunda.texto.vista.quebra)

    def test_o_motor_da_aba_de_texto_volta(self) -> None:
        """Quem escolheu o motor não quer escolhê-lo de novo a cada abertura (item 17)."""
        from chess_diagram_ocr.ui.texto_declarado import MOTORES

        primeira = self.janela()
        primeira.texto.leitura.definir_motor(MOTORES[-1])
        primeira.close()

        segunda = self.janela()
        self.assertEqual(MOTORES[-1], segunda.texto.leitura.motor)
        self.assertEqual(MOTORES[-1], segunda.texto.leitura.escolha_de_motor.currentData())

    def test_a_aba_aberta_volta_pelo_nome_e_nao_pelo_indice(self) -> None:
        """Índice não sobrevive a reordenar as abas, e a S-162 é reordená-las."""
        primeira = self.janela()
        self.assertTrue(primeira.abas.mostrar_area(abas.DATASET))
        primeira.close()

        self.assertEqual(abas.DATASET, primeira._estado.active_tab)
        segunda = self.janela()
        self.assertEqual(abas.DATASET, abas.nome_base(segunda.abas.tabText(segunda.abas.currentIndex())))

    def test_o_modo_aberto_volta_e_e_o_que_o_estado_guarda(self) -> None:
        """O estado guarda o **modo** (`Revisão`), e não `Livro`: é o nome que toda sessão anterior
        ao passo 17 já guardava, e reabri-lo é abrir a `Livro` naquele modo -- o mesmo lugar, com
        outra casa (OCR_UI passo 17, tarefa 3)."""
        primeira = self.janela()
        primeira.abas.mostrar(primeira.revisao)
        primeira.close()

        self.assertEqual(abas.REVISAO, primeira._estado.active_tab)
        segunda = self.janela()
        self.assertEqual(abas.LIVRO, abas.nome_base(segunda.abas.tabText(segunda.abas.currentIndex())))
        self.assertIs(segunda.abas.area_atual(), segunda.revisao)

    def test_a_primeira_abertura_cai_na_aba_de_trabalho(self) -> None:
        """Sem nada guardado, a `Livro` no modo Resultado -- e não a primeira que o `QTabWidget`
        mostrar nem o primeiro modo que a pilha tiver."""
        janela = self.janela()
        self.assertEqual(
            abas.ABA_DE_TRABALHO, abas.nome_base(janela.abas.tabText(janela.abas.currentIndex()))
        )
        self.assertEqual(abas.MODO_DE_TRABALHO, janela.principal.modo_atual())

    def test_nada_e_gravado_antes_de_o_estado_chegar_aos_widgets(self) -> None:
        """A guarda da S-322, e o defeito que ela impede é o pior de todos aqui.

        Gravar antes de aplicar lê os widgets **nos padrões de fábrica** e os escreve por cima do
        que estava no disco -- e aí nada do que este arquivo promete lembrar sobrevive a fechar a
        janela, sem que nenhum teste de valor individual acuse.
        """
        janela = self.janela()
        janela._estado_aplicado = False
        janela._gravar_estado()
        self.assertFalse(self.estado.exists(), "gravou com o estado ainda não aplicado")

    def test_o_divisor_nao_e_medido_antes_de_a_janela_aparecer(self) -> None:
        """**Divisor não mapeado não é divisor medido** (S-311).

        Antes do `show()` o `QSplitter` devolve os tamanhos declarados na montagem, que são do
        leiaute e não de ninguém: anotá-los apagaria a alça da sessão anterior antes de a pessoa
        tocar em nada.
        """
        janela = self.janela()
        janela._estado.sash_fraction = 0.66
        janela._anotar_arranjo()
        self.assertEqual(0.66, janela._estado.sash_fraction)

    def test_o_divisor_arrastado_volta_no_lugar(self) -> None:
        """`_set_initial_sashes` do outro frontend repunha o divisor a **cada** abertura: quem
        trabalha com o PDF grande o arrastava e o perdia toda sessao (S-156).

        A fracao e lida da tela e nao cravada no teste: os dois lados tem largura minima, e o
        `QSplitter` grampeia o que se pede a elas -- cravar um numero mediria o grampo.

        **A area de trabalho e declarada** (S-552, quarta rodada): desde ela a geometria restaurada
        e grampeada no que os monitores comportam, e sob `offscreen` a tela virtual tem 800x800. Sem
        declarar um desktop que comporte os 2200 px, o que este teste mediria seria o grampo -- que
        e assunto de `tests/test_ui_geometria.py` -- em vez do divisor arrastado.
        """
        mock.patch(
            "chess_diagram_ocr.qt.janela.plataforma.monitores", return_value=((0, 0, 3840, 1600),)
        ).start()
        self.addCleanup(mock.patch.stopall)
        primeira = self.janela()
        # **2200 e nao os 1400 das outras**, e o numero e medido: com 1534 px a janela esta no
        # piso dos dois lados -- `[720, 810]` -- e o divisor nao tem folga nenhuma para arrastar.
        primeira.resize(2200, 1000)
        primeira.show()
        self.app.processEvents()
        padrao = _fracao(primeira)
        largura = sum(primeira.divisor.sizes())
        primeira.divisor.setSizes([int(largura * 0.6), largura - int(largura * 0.6)])
        # **O sinal vai junto, e desde a quinta rodada ele e a metade que importa** (S-552):
        # `setSizes` nao emite `splitterMoved` -- so o gesto do mouse emite --, e e por esse sinal
        # que a janela distingue "alguem escolheu" de "o programa repartiu". Sem ele, o que este
        # teste simula nao e um arrasto: e a janela repartindo sozinha, que e o caso em que a
        # fracao **nao** e gravada.
        primeira.divisor.splitterMoved.emit(int(largura * 0.6), 1)
        self.app.processEvents()
        arrastado = _fracao(primeira)
        self.assertNotAlmostEqual(padrao, arrastado, places=2, msg="o arrasto nao moveu nada")
        primeira.close()

        self.assertAlmostEqual(arrastado, primeira._estado.sash_fraction, places=2)
        # Sem `tamanho`: a segunda janela abre com a geometria que ela restaurou, e e dentro dela
        # que a fracao do divisor tem de caber. Encolhe-la aqui mediria de novo o grampo.
        segunda = self.janela(tamanho=None)
        segunda.show()
        self.app.processEvents()
        self.assertAlmostEqual(arrastado, _fracao(segunda), places=2)
        self.assertGreater(segunda.width(), 2000, "a geometria da sessao anterior nao voltou")
        # **E ela continua ali depois do primeiro redimensionamento** (S-552, sexta rodada). Ate
        # esta rodada o teste parava na linha de cima, e ali a fracao guardada ainda esta viva mesmo
        # sem a fiacao: quem a poe e o `showEvent`, que roda de qualquer jeito. O que a fiacao
        # (`_divisor_de_fabrica = not self._estado.sash_fraction`) decide e o **resize** seguinte --
        # trocada por `True`, a escolha da sessao anterior era substituida pelos 720 px preferidos
        # no primeiro arrasto de borda, e a suite inteira ficava verde.
        segunda.resize(2600, 1000)
        self.app.processEvents()
        self.assertAlmostEqual(
            arrastado,
            _fracao(segunda),
            places=2,
            msg="a fracao arrastada morreu no primeiro redimensionamento da sessao seguinte",
        )

    def test_a_geometria_guardada_e_a_de_fora_do_maximizado(self) -> None:
        """`normalGeometry` é o que substitui a recusa do `1x1+-32000+-32000` do Tk (S-156)."""
        from chess_diagram_ocr.ui import geometria

        janela = self.janela()
        janela.show()
        self.app.processEvents()
        janela._anotar_arranjo()
        lida = geometria.geometria_de_texto(janela._estado.window_geometry)
        self.assertIsNotNone(lida, f"não é geometria: {janela._estado.window_geometry!r}")
        assert lida is not None
        self.assertGreater(lida.largura, 1)
        self.assertGreater(lida.altura, 1)

    def test_a_geometria_de_um_monitor_que_sumiu_e_corrigida(self) -> None:
        """Trocar de monitor entre duas sessões abria a janela fora da tela, sem erro nenhum.

        A decisão é a pura de `ui/geometria.py`, a mesma dos dois frontends; o que se afirma aqui
        é que esta janela **passa por ela** em vez de aplicar o texto guardado como veio.
        """
        from chess_diagram_ocr.qt.janela import plataforma

        self.estado.write_text(
            '{"version": 6, "window_geometry": "1400x900+9000+9000"}', encoding="utf-8"
        )
        with mock.patch.object(plataforma, "monitores", lambda: ((0, 0, 1920, 1040),)):
            janela = self.janela()
        self.assertLess(janela.x(), 1920, "a janela abriu no monitor que não existe mais")

    def test_o_ultimo_livro_que_sumiu_do_disco_e_dito_e_nao_engolido(self) -> None:
        """Antes isto era um `return` silencioso, e a pessoa só via outro livro abrir."""
        self.estado.write_text(
            '{"version": 6, "last_pdf": "' + str(self.pasta / "sumiu.pdf").replace("\\", "/") + '"}',
            encoding="utf-8",
        )
        janela = self.janela()
        recados: list[str] = []
        janela.rodape.mostrar = lambda texto, **_: recados.append(texto)  # type: ignore[assignment]
        janela.abrir_livro_da_sessao()
        self.app.processEvents()
        self.assertTrue(any("não encontrado" in recado for recado in recados), recados)

    def test_o_estado_do_tk_e_herdado_uma_vez_e_nao_reescrito(self) -> None:
        """O arquivo mudou de nome com o corte, e o histórico de 50 livros não pode ir junto."""
        from chess_diagram_ocr.qt import janela as modulo

        herdado = self.pasta / "app_tkinter_state.json"
        herdado.write_text('{"version": 6, "texto_zoom": 3}', encoding="utf-8")
        novo = self.pasta / "novo.json"
        with (
            mock.patch.object(modulo, "CAMINHO_DO_ESTADO", novo),
            mock.patch.object(modulo, "CAMINHO_HERDADO_DO_ESTADO", herdado),
        ):
            montada = JanelaPrincipal(
                motor=None,  # a suíte não procura binário na máquina de quem a roda (S-523)
                servico=_ServicoFalso(),  # type: ignore[arg-type]
                csv_de_rotulos=self.pasta / "labels.csv",
                pasta_de_estudos=self.pasta,
                pasta_da_galeria=self.pasta,
            )
            self.addCleanup(descartar, montada)
            self.assertEqual(3, montada.texto.vista.zoom_da_vista, "o estado antigo não foi lido")
            montada.close()

        self.assertTrue(novo.exists(), "gravou de volta no nome antigo")
        self.assertIn('"texto_zoom": 3', herdado.read_text(encoding="utf-8"))


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class AparenciaTests(unittest.TestCase):
    """`Ver ▸ Aparência` e `Ver ▸ Densidade`, que ate o corte marcavam e nao faziam nada (S-506).

    **O defeito que estes testes fecham passava na conta do catalogo.** Os dois comandos tinham
    dono e o dono era chamavel -- um `lambda: None` --, e a guarda pergunta se **ha** dono, nao se
    ele faz alguma coisa. O menu desenhava as tres peles e as duas densidades, marcava a escolhida,
    e a janela continuava exatamente a mesma.
    """

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.estado = self.pasta / "janela.json"
        self.addCleanup(self.app.processEvents)
        # A folha de estilo e da **aplicacao**, e um teste que a deixa escura contamina o vizinho.
        from chess_diagram_ocr.qt import tema

        self.addCleanup(tema.aplicar_tema)

    def janela(self) -> JanelaPrincipal:
        montada = JanelaPrincipal(
            motor=None,  # a suíte não procura binário na máquina de quem a roda (S-523)
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            pasta_da_galeria=self.pasta,
            caminho_do_estado=self.estado,
        )
        self.addCleanup(descartar, montada)
        montada.resize(1400, 900)
        return montada

    @staticmethod
    def _cromo(janela: JanelaPrincipal) -> list[str]:
        """O que esta desenhado no conteiner do cromo, por nome de classe."""
        pilha = janela._pilha_do_cromo
        nomes = []
        for indice in range(pilha.count()):
            item = pilha.itemAt(indice)
            widget = item.widget() if item is not None else None
            if widget is not None:
                nomes.append(type(widget).__name__)
        return nomes

    @staticmethod
    def _trocar(janela: JanelaPrincipal, pele_nova: str) -> None:
        """O que o clique no item de menu faz: marca o valor e dispara o comando."""
        janela.menu.escolher("aparencia", pele_nova)
        janela._comandos()["aparencia"]()

    def test_a_classica_nao_desenha_cromo_nenhum(self) -> None:
        """A fundacao se prova quando ela nao muda nada: a classica e a janela de sempre (S-221).

        Desde o passo 16 da OCR_UI ela nao e mais o padrao (Q3: a Foco e), entao o teste a pede
        por nome -- a regra que ele afirma e da pele, nao da abertura."""
        janela = self.janela()
        self._trocar(janela, pele.CLASSICA)
        self.assertEqual([], self._cromo(janela))
        self.assertTrue(janela.cromo.isHidden())

    def test_a_fita_e_a_fila_entram_no_lugar_do_cromo(self) -> None:
        """As duas peles das imagens, e o modulo que cada uma monta."""
        janela = self.janela()
        self._trocar(janela, pele.FITA)
        self.assertEqual(["Fita"], self._cromo(janela))
        self.assertFalse(janela.cromo.isHidden())
        self._trocar(janela, pele.FOCO)
        self.assertEqual(["Fila"], self._cromo(janela))
        self._trocar(janela, pele.CLASSICA)
        self.assertEqual([], self._cromo(janela))

    def test_o_menu_abre_com_a_pele_e_a_densidade_em_vigor_marcadas(self) -> None:
        """Submenu sem marca e o mesmo que dizer "nenhuma delas esta em uso"."""
        janela = self.janela()
        self.assertEqual(pele.PADRAO, janela.menu.escolhido("aparencia"))
        self.assertEqual(pele.CONFORTAVEL, janela.menu.escolhido("densidade"))

    def test_a_pele_escolhida_sobrevive_ao_fechamento(self) -> None:
        primeira = self.janela()
        self._trocar(primeira, pele.FITA)
        primeira.close()

        segunda = self.janela()
        self.assertEqual(pele.FITA, segunda._pele_atual().nome)
        self.assertEqual(["Fita"], self._cromo(segunda))
        self.assertEqual(pele.FITA, segunda.menu.escolhido("aparencia"))

    def test_a_pele_sugere_a_densidade_e_a_escolha_explicita_ganha(self) -> None:
        """O criterio de aceite da S-232: a escolha sobrepoe a sugestao **e** sobrevive a troca.

        A fita sugere compacta porque e a pele que gasta altura com cromo. Quem nunca abriu o menu
        recebe a sugestao; quem escolheu confortavel continua confortavel tambem na fita.
        """
        janela = self.janela()
        self._trocar(janela, pele.FITA)
        self.assertEqual(pele.COMPACTA, janela._densidade_atual(), "a fita nao sugeriu compacta")

        janela.menu.escolher("densidade", pele.CONFORTAVEL)
        janela._comandos()["densidade"]()
        self.assertEqual(pele.CONFORTAVEL, janela._densidade_atual())

        self._trocar(janela, pele.CLASSICA)
        self._trocar(janela, pele.FITA)
        self.assertEqual(
            pele.CONFORTAVEL, janela._densidade_atual(), "a sugestao da pele desfez a escolha"
        )

    def test_o_cromo_escuro_da_pele_chega_a_folha_de_estilo(self) -> None:
        """A pele "Foco" e escura (S-224), e ate aqui esse `bool` nao saia de `ui/pele.py`.

        **Afirma o efeito e nao a chamada** (PR #25). A primeira versao deste teste punha um
        `mock` em `aplicar_tema` e conferia o `cromo_escuro` que ela recebeu -- o que continua
        verde no dia em que ela receber o argumento e nao fizer nada com ele.
        `tema.cromo_escuro_em_vigor()` existe para essa pergunta.
        """
        from chess_diagram_ocr.qt import tema

        janela = self.janela()
        self._trocar(janela, pele.CLASSICA)
        self.assertFalse(tema.cromo_escuro_em_vigor(), "a classica nao e escura")

        self._trocar(janela, pele.FOCO)
        self.assertTrue(tema.cromo_escuro_em_vigor(), "a pele escura nao chegou ao tema")

        self._trocar(janela, pele.FITA)
        self.assertFalse(tema.cromo_escuro_em_vigor(), "a fita e clara: o escuro nao saiu")

    def test_a_variavel_de_ambiente_ganha_da_guardada(self) -> None:
        """`CVOFF_SKIN` existe para abrir o programa numa aparencia a partir de um roteiro."""
        self.estado.write_text('{"version": 6, "skin": "classica"}', encoding="utf-8")
        with mock.patch.dict("os.environ", {pele.PELE_ENV: pele.FITA}):
            janela = self.janela()
            self.assertEqual(pele.FITA, janela._pele_atual().nome)
        # E o efeito sobrevive a variavel: o cromo montado na abertura e o da fita.
        self.assertEqual(["Fita"], self._cromo(janela))

    def test_uma_pele_escrita_errada_no_disco_nao_impede_a_janela_de_abrir(self) -> None:
        """O contrato de degradacao: `pele.valida` nomeia a invalida no log e cai no padrao."""
        self.estado.write_text('{"version": 6, "skin": "roxa"}', encoding="utf-8")
        self.assertEqual(pele.PADRAO, self.janela()._pele_atual().nome)

    def test_o_conjunto_de_pecas_e_o_terceiro_eixo_e_e_trocavel(self) -> None:
        """Ate o corte ele era um controle da aba Configuracao, que esta janela nao tem (S-230)."""
        from chess_diagram_ocr.qt import tabuleiro as qt_tabuleiro
        from chess_diagram_ocr.ui import conjuntos

        self.addCleanup(qt_tabuleiro.definir_conjunto, conjuntos.PADRAO)
        janela = self.janela()
        self.assertEqual(conjuntos.PADRAO, janela.menu.escolhido("conjunto_de_pecas"))

        janela.menu.escolher("conjunto_de_pecas", conjuntos.TRACO)
        janela._comandos()["conjunto_de_pecas"]()
        self.assertEqual(conjuntos.TRACO, qt_tabuleiro.conjunto_em_vigor())
        self.assertEqual(conjuntos.TRACO, janela._estado.piece_set)

    def test_o_conjunto_escolhido_sobrevive_ao_fechamento(self) -> None:
        from chess_diagram_ocr.qt import tabuleiro as qt_tabuleiro
        from chess_diagram_ocr.ui import conjuntos

        self.addCleanup(qt_tabuleiro.definir_conjunto, conjuntos.PADRAO)
        primeira = self.janela()
        primeira.menu.escolher("conjunto_de_pecas", conjuntos.TRACO)
        primeira._comandos()["conjunto_de_pecas"]()
        primeira.close()

        qt_tabuleiro.definir_conjunto(conjuntos.PADRAO)
        segunda = self.janela()
        self.assertEqual(conjuntos.TRACO, qt_tabuleiro.conjunto_em_vigor())
        self.assertEqual(conjuntos.TRACO, segunda.menu.escolhido("conjunto_de_pecas"))

    def test_desistir_da_pasta_do_usuario_repoe_a_marca(self) -> None:
        """Um submenu marcado num conjunto que nao entrou em vigor e a mesma mentira de antes."""
        from chess_diagram_ocr.qt import janela as modulo
        from chess_diagram_ocr.qt import tabuleiro as qt_tabuleiro
        from chess_diagram_ocr.ui import conjuntos

        self.addCleanup(qt_tabuleiro.definir_conjunto, conjuntos.PADRAO)
        janela = self.janela()
        janela.menu.escolher("conjunto_de_pecas", conjuntos.PASTA)
        with mock.patch.object(modulo.QFileDialog, "getExistingDirectory", lambda *a, **k: ""):
            janela._comandos()["conjunto_de_pecas"]()
        self.assertEqual(conjuntos.PADRAO, janela.menu.escolhido("conjunto_de_pecas"))
        self.assertEqual(conjuntos.PADRAO, qt_tabuleiro.conjunto_em_vigor())

    def test_a_pasta_escolhida_entra_em_vigor_e_e_guardada(self) -> None:
        from chess_diagram_ocr.qt import janela as modulo
        from chess_diagram_ocr.qt import tabuleiro as qt_tabuleiro
        from chess_diagram_ocr.ui import conjuntos

        self.addCleanup(qt_tabuleiro.definir_conjunto, conjuntos.PADRAO)
        minhas = self.pasta / "minhas-pecas"
        minhas.mkdir()
        janela = self.janela()
        janela.menu.escolher("conjunto_de_pecas", conjuntos.PASTA)
        with mock.patch.object(modulo.QFileDialog, "getExistingDirectory", lambda *a, **k: str(minhas)):
            janela._comandos()["conjunto_de_pecas"]()
        self.assertEqual(conjuntos.PASTA, qt_tabuleiro.conjunto_em_vigor())
        self.assertEqual(str(minhas), janela._estado.piece_dir)
        self.assertEqual(minhas, qt_tabuleiro.pasta_do_conjunto())


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class DesfazerTests(unittest.TestCase):
    """Quem desfaz quando se aperta `Ctrl+Z`: o foco decide, e a regra e pura (S-243/S-506).

    **A declaracao de acoes da S-244 ja cobria o caso 1**, e e por isso que o defeito sobreviveu ao
    porte: com o cursor dentro do texto a tecla ia para o texto. O que faltava era o caso 2 -- foco
    em lugar nenhum dos dois, que e onde ele fica depois de qualquer clique num botao --, e ali a
    tecla ia direto para o tabuleiro.
    """

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.addCleanup(self.app.processEvents)

    def janela(self) -> JanelaPrincipal:
        montada = JanelaPrincipal(
            motor=None,  # a suíte não procura binário na máquina de quem a roda (S-523)
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            pasta_da_galeria=self.pasta,
            caminho_do_estado=self.pasta / "janela.json",
        )
        self.addCleanup(descartar, montada)
        montada.resize(1400, 900)
        return montada

    def test_os_tres_paineis_disputam_a_tecla(self) -> None:
        """Resultado, Texto e Sala, nessa ordem -- que e a de construcao e a que desempata."""
        from chess_diagram_ocr.ui import desfazivel

        janela = self.janela()
        disputam = janela._desfaziveis()
        self.assertEqual([janela.painel, janela.texto, janela.estudo], disputam)
        for painel in disputam:
            with self.subTest(painel=type(painel).__name__):
                self.assertIsInstance(painel, desfazivel.Desfazivel)

    def test_sem_edicao_nenhuma_a_tecla_diz_que_nao_ha_o_que_desfazer(self) -> None:
        janela = self.janela()
        recados: list[str] = []
        janela.rodape.mostrar = lambda texto, **_: recados.append(texto)  # type: ignore[assignment]
        with mock.patch.object(janela, "_foco", lambda: None):
            janela._comandos()["desfazer"]()
        self.assertEqual(["Não há nada para desfazer."], recados)

    def test_o_ultimo_editado_ganha_quando_o_foco_nao_esta_em_nenhum(self) -> None:
        """**O caso 2, e o defeito que este item conserta.**

        Digitar no texto e depois clicar num botao da barra deixa o foco fora dos dois
        desfaziveis. Antes daqui a tecla desfazia a ultima peca arrastada no tabuleiro.
        """
        janela = self.janela()
        janela.texto.espelho._edicao = 7
        janela.painel._edicao = 3
        with (
            mock.patch.object(janela, "_foco", lambda: None),
            mock.patch.object(janela.texto, "desfazer") as do_texto,
            mock.patch.object(janela.painel, "desfazer") as do_tabuleiro,
        ):
            janela._comandos()["desfazer"]()
        do_texto.assert_called_once_with()
        do_tabuleiro.assert_not_called()

    def test_o_foco_dentro_de_um_painel_ganha_do_ultimo_editado(self) -> None:
        """O caso 1: quem contem o widget em foco desfaz, mesmo tendo editado antes do outro."""
        janela = self.janela()
        janela.texto.espelho._edicao = 99
        janela.painel._edicao = 1
        with (
            mock.patch.object(janela, "_foco", lambda: janela.painel.tabuleiro),
            mock.patch.object(janela.texto, "desfazer") as do_texto,
            mock.patch.object(janela.painel, "desfazer") as do_tabuleiro,
        ):
            janela._comandos()["desfazer"]()
        do_tabuleiro.assert_called_once_with()
        do_texto.assert_not_called()

    def test_o_refazer_segue_o_mesmo_arbitro(self) -> None:
        janela = self.janela()
        janela.texto.espelho._edicao = 2
        with (
            mock.patch.object(janela, "_foco", lambda: None),
            mock.patch.object(janela.texto, "refazer") as do_texto,
        ):
            janela._comandos()["refazer"]()
        do_texto.assert_called_once_with()

    def test_o_foco_de_verdade_e_lido_da_aplicacao(self) -> None:
        """O controle dos testes acima: `_foco` responde o widget que o Qt diz estar em foco.

        **Sob `offscreen` so ha foco depois de `show` + `activateWindow` + `processEvents`**, e por
        isso os outros testes injetam o foco em vez de encena-lo: o que eles medem e o arbitro.
        """
        janela = self.janela()
        # A aba tem de estar a frente: `setFocus` num widget de aba escondida nao toma o foco, e o
        # Qt o entrega ao primeiro focavel da aba visivel.
        janela.abas.mostrar(janela.texto)
        janela.show()
        janela.activateWindow()
        janela.texto.editor.setFocus()
        self.app.processEvents()
        self.assertIs(janela.texto.editor, janela._foco())
        self.assertTrue(janela.texto.contem(janela._foco()))



class EstadoVazioNaTelaTests(unittest.TestCase):
    """O nome que o estado vazio manda apertar tem de estar **na tela**, e nao so no catalogo.

    **Este e o item 2 do ciclo 5, na sua segunda forma.** O critico mediu que
    `qt/painel_de_resultado.MENSAGEM_VAZIA` mandava usar *"Ler pagina"* -- 0 controles visiveis com
    esse nome nas duas peles -- e o conserto do ciclo 6 trocou o literal por
    `comandos.rotulo("ler_pagina")`, "Ler esta pagina". O teste de cruzamento com o catalogo
    (`tests/test_ui_comandos.EstadoVazioNomeiaControleQueExisteTests`) ficou verde, porque o nome
    esta mesmo no catalogo -- **e a tela continuou sem ele**: na pele Foco a pilula mostra "OCR
    todos diagramas" e na classica o botao e so-de-icone e nao mostra nada. Um catalogo nao e uma
    tela.

    **E ela teve uma terceira forma, que esta guarda deixou passar** (F9-C7, §3). O conserto do
    ciclo 6 pos o nome do botao na **dica** do botao so-de-icone, e a varredura abaixo aceitava
    `toolTip()` como "na tela": o portao ficou verde com **zero** controles desenhando o nome na
    pele padrao, enquanto `OCR melhor diagrama` -- **outro comando** -- estava em azul a 40 px.
    Uma dica nao esta na tela. Ela exige que o ponteiro pouse sobre o icone certo, e quem le a
    frase nao sabe qual e o icone certo -- e' justamente isso que a frase deveria dizer.

    **Hoje a varredura le so o `text()` desenhado**, em **todas** as peles registradas e nas tres
    larguras que o arnes captura. `accessibleName` nao vale, pela mesma razao de sempre -- ele e
    para quem ouve, e a frase que se le manda procurar com os olhos --, e `toolTip()` nao vale
    mais, pela razao de cima. A prova de vida esta em
    `test_apagar_o_texto_do_botao_reprova_este_portao`, e ela reprovava **antes** do conserto:
    com a regua do ciclo 6 apagar o texto do botao deixava a dica em pe, e o portao passava.
    """

    LARGURAS = ((1920, 1080), (1366, 768), (1280, 800))
    """As tres do arnes de captura. Um nome pode caber a 1920 e sumir a 1280 -- o refluxo da
    barra esconde controle, e um portao medido numa largura so nao veria isso."""

    @classmethod
    def setUpClass(cls) -> None:
        if not TEM_PYQT:  # pragma: no cover - venv sem binding
            raise unittest.SkipTest(MOTIVO)

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.addCleanup(self.app.processEvents)
        from chess_diagram_ocr.qt import tema

        self.addCleanup(tema.aplicar_tema)

    def _janela(self, pele_nome: str) -> JanelaPrincipal:
        estado = self.pasta / ("janela_" + pele_nome + ".json")
        estado.write_text('{"version": 6, "skin": "' + pele_nome + '"}', encoding="utf-8")
        montada = JanelaPrincipal(
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            pasta_da_galeria=self.pasta,
            caminho_do_estado=estado,
        )
        self.addCleanup(descartar, montada)
        montada.resize(1400, 900)
        montada.show()
        self.app.processEvents()
        return montada

    @staticmethod
    def _mensagens() -> dict[str, str]:
        from chess_diagram_ocr.qt import painel_de_resultado
        from chess_diagram_ocr.ui import strings

        return {
            "ui/strings.TEXTO_VAZIO_FRASE": strings.TEXTO_VAZIO_FRASE,
            "qt/painel_de_resultado.MENSAGEM_VAZIA": painel_de_resultado.MENSAGEM_VAZIA,
        }

    @staticmethod
    def _lido_na_tela(janela: JanelaPrincipal) -> set[str]:
        """So o que esta **desenhado**: o `text()` de um controle visivel, e mais nada.

        **A dica saiu, e a saida dela e o conserto do ciclo 8** (F9-C7, §3). Ela entrava porque um
        botao so-de-icone nao tinha outro canal visual -- e a consequencia foi que o produto
        respondeu movendo o nome para a dica: a tela continuou sem ele e este portao ficou verde.
        Uma regua que aceita o texto de uma dica como pixel desenhado nao mede a tela; ela mede a
        intencao. O canal visual que faltava passou a existir de verdade, em
        `qt/painel_do_pdf.PainelDoPdf.nomear_o_que_o_cromo_nao_desenha`.

        **O espaco em branco e normalizado, e nao e afrouxamento**: a pele fita quebra o rotulo
        em duas linhas (`ui/medidas_da_fita.quebrar_rotulo`), e "OCR todos" + quebra +
        "diagramas" sao as mesmas palavras desenhadas na mesma pilula. O que continua nao vale
        desenhado.
        """
        from PyQt6.QtWidgets import QAbstractButton

        nomes: set[str] = set()
        for controle in janela.findChildren(QAbstractButton):
            if not controle.isVisible():
                continue
            texto = " ".join((controle.text() or "").replace("&", "").split())
            if texto:
                nomes.add(texto)
        return nomes

    def _ausentes(self, janela: JanelaPrincipal) -> list[tuple[str, str]]:
        """Os `(onde, nome)` citados num estado vazio que nenhum controle visivel desenha.

        **O corpo do portao mora aqui e nao no teste**, para que a prova de vida meça o mesmo
        codigo que o portao mede. Uma prova de vida que reimplementasse a varredura provaria que
        a copia dela reprova.
        """
        # **Os dois pares de aspas** (F9-C8). As três mensagens passaram a usar as tipográficas
        # (`ui/strings.ASPA_ABRE`), e uma regex que só conhecesse a reta devolveria **zero**
        # citações -- e um portão que não acha nada para cobrar passa em verde. Trocar aspas não
        # pode apagar a cobrança; é a forma mais barata do defeito que este ciclo fechou.
        citado = re.compile(r'["“]([^"“”]{3,60})["”]')
        na_tela: set[str] = set()
        for largura, altura in self.LARGURAS:
            janela.resize(largura, altura)
            self.app.processEvents()
            # **Uma area de cada vez, somando.** `isVisible()` e falso para o controle de uma
            # aba que nao esta a frente: varrer uma vez so, depois do laco, leria a ultima aba
            # e nenhuma outra -- e o estado vazio da aba Texto cita botoes da aba Texto. Os
            # modos da aba Livro contam como abas aqui (`areas`): um por vez a frente.
            for nome in janela.abas.areas():
                janela.abas.mostrar_area(nome)
                self.app.processEvents()
                na_tela |= self._lido_na_tela(janela)
        return [
            (onde, nome)
            for onde, texto in self._mensagens().items()
            for nome in citado.findall(texto)
            if nome not in na_tela
        ]

    def test_todo_nome_citado_num_estado_vazio_esta_desenhado_em_toda_pele(self) -> None:
        for registro in pele.PELES:
            with self.subTest(pele=registro.nome):
                ausentes = self._ausentes(self._janela(registro.nome))
                self.assertEqual(
                    [],
                    ausentes,
                    "estado vazio citando nome que nenhum controle visivel DESENHA: "
                    + ", ".join(f"{onde}: {nome!r}" for onde, nome in ausentes),
                )

    def test_apagar_o_texto_do_botao_reprova_este_portao(self) -> None:
        """**A prova de vida**, e ela e a razao de este portao ter mudado (F9-C7, §3).

        Apagar o texto do botao de `ler_pagina` e exatamente o estado do ciclo 7: o nome so na
        dica, e nenhum controle o desenhando. Com a regua de entao -- que aceitava `toolTip()` --
        este teste **passaria em verde**, porque a dica sobrevive ao `setText("")`. Aqui ele tem
        de reprovar, e tem de reprovar nomeando `MENSAGEM_VAZIA` e o nome que sumiu.

        A dica continua de pe de proposito: e o que faz esta sabotagem medir a regua e nao o
        acaso.
        """
        janela = self._janela(pele.CLASSICA)
        botao = janela.pdf.btn_ler_pagina
        self.assertEqual("OCR todos diagramas", botao.text(), "a pele classica parou de nomear")

        # **O estado do ciclo 7, reposto pelo caminho do proprio produto**: mentir que o cromo ja
        # desenha o nome tira o texto do botao **e** repoe a dica de dois nomes. Sabotar so com
        # `setText("")` seria uma sabotagem mais fraca -- ela tambem apagaria o nome da dica, e o
        # portao reprovaria mesmo com a regua velha, provando nada sobre a regua.
        from PyQt6.QtWidgets import QPushButton, QWidget

        mentira = QWidget()
        QPushButton("OCR todos diagramas", mentira)
        janela.pdf.nomear_o_que_o_cromo_nao_desenha(mentira)
        self.assertEqual("", botao.text(), "a sabotagem nao apagou o texto")
        self.assertIn(
            "OCR todos diagramas",
            botao.toolTip(),
            "a dica tem de carregar o nome: e' exatamente ela que a regua do ciclo 7 aceitava",
        )

        ausentes = self._ausentes(janela)

        self.assertEqual(
            [("qt/painel_de_resultado.MENSAGEM_VAZIA", "OCR todos diagramas")],
            ausentes,
            "apagar o texto do botao nao reprovou: a regua voltou a aceitar o que nao esta na tela",
        )

    def test_a_varredura_le_o_texto_desenhado_e_nao_a_dica(self) -> None:
        """O controle da guarda acima -- uma varredura que devolvesse demais passaria por engano.

        Se `_lido_na_tela` devolvesse vazio, o teste anterior falharia e alguem notaria. O risco
        de verdade e o contrario: guardar a dica, ou o `accessibleName`, faz o cruzamento aceitar
        nome que ninguem le. Aqui se afirma o que ela deve conter **e o que nao**.
        """
        janela = self._janela(pele.CLASSICA)
        na_tela = self._lido_na_tela(janela)
        self.assertIn("Abrir PDF", na_tela, "o rotulo visivel mais estavel da janela sumiu")
        self.assertIn("OCR todos diagramas", na_tela, "a barra do visor parou de desenhar o nome")

        botao = janela.pdf.btn_ler_pagina
        dica = botao.toolTip()
        self.assertNotIn(dica, na_tela, "a varredura guardou a dica inteira")
        for pedaco in dica.replace(" — ", chr(10)).splitlines():
            if pedaco.strip() and pedaco.strip() != botao.text():
                self.assertNotIn(
                    pedaco.strip(),
                    na_tela,
                    f"a varredura aceitou {pedaco.strip()!r}, que so existe na dica: uma dica nao "
                    "esta na tela, e foi por aceita-la que o defeito do ciclo 7 passou em verde",
                )
        self.assertNotIn(
            janela.pdf.btn_tirar_caixa.accessibleName(),
            na_tela,
            "a varredura aceitou o nome acessivel: ele e para quem ouve",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()



@unittest.skipUnless(TEM_PYQT, MOTIVO)
class TrancaSeletivaTests(_JanelaComLivro):
    """A tranca por quem tranca (OCR_UI C2, C7; análise §6.4)."""

    def test_duas_operacoes_e_a_que_termina_primeiro_nao_destranca_a_outra(self) -> None:
        janela = self.janela(com_livro=False)
        janela._trancar(False, quem="treino")
        janela._trancar(False, quem="exportação PGN")
        janela._trancar(True, quem="exportação PGN")
        self.assertFalse(janela.painel.isEnabled(), "o treino ainda corre e o Resultado destrancou")
        janela._trancar(True, quem="treino")
        self.assertTrue(janela.painel.isEnabled())
        self.assertTrue(janela.dataset.isEnabled())

    def test_a_importacao_do_livro_nao_tranca_nada(self) -> None:
        """`Ponte` é montada com uma tranca vazia: a importação só lê o PDF. Sem a suíte a ponte
        não existe, e a afirmação é sobre a fonte da montagem -- é ela que o `--sabotar
        trancar_tudo` do `caissa.ui.audit.paralelo` religa."""
        fonte = _FONTE_DA_MONTAGEM.read_text(encoding="utf-8")
        montagem = fonte.split("janela.livro = importador_de_livro.montar(", 1)[1].split(")", 1)[0]
        self.assertIn("trancar=lambda _liberado: None", montagem)
        self.assertIn("revisao_de_texto=janela.revisao_de_texto", montagem)

    @pytest.mark.xfail(strict=True, reason="o comportamento antigo (C7): a exportação trancava as abas")
    def test_sabotagem_a_exportacao_trancava_a_janela_inteira(self) -> None:
        janela = self.janela(com_livro=False)
        janela.exportador.controles.emit(False)
        self.assertFalse(janela.abas.isEnabled())


class _ImportadorFalso:
    """A face de `caissa.ui.views.importacao.ImportadorDoLivro` que a `Ponte` usa."""

    def __init__(self) -> None:
        from PyQt6.QtCore import QObject, pyqtSignal

        class _Sinais(QObject):
            progresso = pyqtSignal(int, int)
            pagina_montada = pyqtSignal(int)
            terminou = pyqtSignal(object)

        self._sinais = _Sinais()
        self.progresso = self._sinais.progresso
        self.pagina_montada = self._sinais.pagina_montada
        self.terminou = self._sinais.terminou
        self.rodando = False
        self.comecos: list[tuple[Path, tuple[int, ...] | None]] = []

    def comecar(self, pdf_path: Path, page_count: int, *, paginas: tuple[int, ...] | None = None) -> bool:
        self.comecos.append((pdf_path, paginas))
        self.rodando = True
        return True

    def cancelar(self) -> None:
        self.rodando = False


class _TrilhoFalso:
    def __init__(self) -> None:
        from PyQt6.QtCore import QObject, pyqtSignal

        class _Sinais(QObject):
            importar_pedido = pyqtSignal(object)
            cancelar_pedido = pyqtSignal()

        self._sinais = _Sinais()
        self.importar_pedido = self._sinais.importar_pedido
        self.cancelar_pedido = self._sinais.cancelar_pedido
        self.estados: list[object] = []

    def importacao_avancou(self, *_a: object) -> None: ...
    def marcar_montada(self, *_a: object) -> None: ...
    def importacao_comecou(self, *_a: object) -> None: ...
    def importacao_terminou(self) -> None: ...
    def definir_estados(self, estados: object, *, resumo: str = "") -> None:
        self.estados.append(estados)


class _AbaDeRevisaoFalsa:
    def __init__(self) -> None:
        self.recebidos: list[tuple[object, object]] = []

    def receber_importacao(self, resultado: object, *, pdf: object = None) -> bool:
        self.recebidos.append((resultado, pdf))
        return True


def _resultado_falso(*paginas: int, cancelado: bool = False) -> mock.Mock:
    relatorio = mock.Mock(pages=[mock.Mock(index=p) for p in paginas], canceled=cancelado)
    return mock.Mock(report=relatorio, document=object())


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class PonteTests(unittest.TestCase):
    """A ponte da importação: um OCR por livro, e o resultado entregue a quem o revisa (C7, A3)."""

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pdf = Path("livro.pdf")
        self.importador = _ImportadorFalso()
        self.trilho = _TrilhoFalso()
        self.aba = _AbaDeRevisaoFalsa()
        self.frases: list[str] = []
        self.ponte = importador_de_livro.Ponte(
            self.importador,
            self.trilho,
            pdf_atual=lambda: self.pdf,
            paginas=lambda: 5,
            dizer=self.frases.append,
            revisao_de_texto=self.aba,
        )

    def _chegar(self, resultado: mock.Mock) -> None:
        self.importador.rodando = False
        with mock.patch.object(importador_de_livro, "estados_do_trilho", return_value=([], "")):
            self.ponte._chegou(resultado)

    def test_o_ocr_do_livro_roda_uma_vez_e_a_aba_de_revisao_recebe_o_resultado(self) -> None:
        self.ponte.comecar((0, 1, 2))
        self.assertEqual(self.ponte.importacoes, 1)
        resultado = _resultado_falso(0, 1, 2)
        self._chegar(resultado)
        self.assertEqual(self.aba.recebidos, [(resultado, self.pdf)], "a aba não recebeu a importação")
        self.assertEqual(self.ponte.importacoes, 1, "a entrega fez o OCR rodar de novo")

    def test_sem_aba_de_revisao_a_ponte_segue(self) -> None:
        ponte = importador_de_livro.Ponte(
            self.importador, self.trilho, pdf_atual=lambda: self.pdf, paginas=lambda: 5, dizer=self.frases.append
        )
        ponte.comecar((0,))  # um resultado só chega de uma importação que começou
        with mock.patch.object(importador_de_livro, "estados_do_trilho", return_value=([], "")):
            ponte._chegou(_resultado_falso(0))
        self.assertEqual(len(self.trilho.estados), 1)

    def test_o_resultado_de_outro_livro_e_descartado(self) -> None:
        """Crítico (fase 1, ciclo 1): importar A, abrir B, A termina -- a fila de A não pode
        virar `labeling/revisao/B.json` nem o trilho de B receber os estados de A."""
        self.ponte.comecar((0,))
        self.pdf = Path("outro.pdf")
        with mock.patch.object(importador_de_livro, "estados_do_trilho", return_value=([], "")):
            self.ponte._chegou(_resultado_falso(0))
        self.assertEqual(self.trilho.estados, [])
        self.assertEqual(self.aba.recebidos, [])
        self.assertIsNone(self.ponte.resultado)
        self.assertTrue(any("descartada" in f for f in self.frases))

    def test_o_parcial_cancelado_nao_vai_a_fila_de_revisao(self) -> None:
        self.ponte.comecar((0, 1, 2))
        with mock.patch.object(importador_de_livro, "estados_do_trilho", return_value=([], "")):
            self.ponte._chegou(_resultado_falso(0, cancelado=True))
        self.assertEqual(self.aba.recebidos, [], "meio livro não substitui a fila do livro")
        self.assertEqual(len(self.trilho.estados), 1, "mas o trilho recebe o parcial")

    def test_o_trilho_e_reavaliado_depois_de_uma_gravacao(self) -> None:
        """C8: `atualizar_trilho` relê as decisões e reavalia as marcas sobre o mesmo resultado;
        um livro que mudou entretanto, ou sem importação, não é reavaliado."""
        self.ponte.comecar((0, 1))
        self._chegar(_resultado_falso(0, 1))
        self.assertEqual(len(self.trilho.estados), 1)
        with mock.patch.object(importador_de_livro, "estados_do_trilho", return_value=([1], "duas")) as relido:
            self.assertTrue(self.ponte.atualizar_trilho())
        relido.assert_called_once()
        self.assertEqual(len(self.trilho.estados), 2, "as marcas novas chegaram ao trilho")
        self.pdf = Path("outro.pdf")
        self.assertFalse(self.ponte.atualizar_trilho(), "o livro mudou: as marcas são de outro")

    def test_o_documento_importado_serve_a_exportacao_quando_e_exatamente_as_paginas(self) -> None:
        """A3: `export_book(document=)` reaproveita o `ImportResult` quando as páginas pedidas
        são **exatamente** as importadas (o crítico provou que um subconjunto saía com o livro
        inteiro) -- e nunca um parcial cancelado."""
        self.ponte.comecar((0, 1, 2))
        resultado = _resultado_falso(0, 1, 2)
        self._chegar(resultado)
        self.assertIsNone(self.ponte.documento_para((0, 1)), "subconjunto: reimporta, não escreve as 3")
        self.assertIs(self.ponte.documento_para((0, 1, 2)), resultado, "o ImportResult inteiro")
        self.assertIsNone(self.ponte.documento_para((0, 3)), "página não importada")
        self.assertIsNone(self.ponte.documento_para(None), "o livro tem 5 páginas e só 3 foram importadas")
        self.ponte.comecar(None)
        self._chegar(_resultado_falso(0, 1, 2, 3, 4))
        self.assertIsNotNone(self.ponte.documento_para(None))

    def test_o_parcial_cancelado_nao_serve_a_exportacao(self) -> None:
        self.ponte.comecar((0, 1, 2))
        self._chegar(_resultado_falso(0, cancelado=True))
        self.assertIsNone(self.ponte.documento_para((0,)))

    def test_o_documento_e_de_outro_livro_nao_serve(self) -> None:
        self.ponte.comecar((0,))
        self._chegar(_resultado_falso(0))
        self.pdf = Path("outro.pdf")
        self.assertIsNone(self.ponte.documento_para((0,)))


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class CorrecoesNaoGravadasTests(_JanelaComLivro):
    """Fechar e trocar de livro perguntam antes de perder correções à mão (OCR_UI C2, A7)."""

    def _editar(self, janela: JanelaPrincipal) -> None:
        from chess_diagram_ocr.ui import board_edit

        item = self._diagrama(0)
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [item], None)
        janela.painel._tabuleiro_mudou(board_edit.set_piece(item.placement, 27, "Q"))

    def _fechar(self, janela: JanelaPrincipal) -> bool:
        """`closeEvent` com um evento de verdade; devolve se o fechamento foi aceito."""
        from PyQt6.QtGui import QCloseEvent

        evento = QCloseEvent()
        evento.ignore()
        janela.closeEvent(evento)
        return evento.isAccepted()

    def test_fechar_com_correcao_nao_gravada_pergunta_e_nao_ignora(self) -> None:
        from PyQt6.QtWidgets import QMessageBox

        from chess_diagram_ocr.qt import dialogos

        janela = self.janela()
        self._editar(janela)
        with mock.patch.object(dialogos, "ha_quem_responda", return_value=True), mock.patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.No
        ) as pergunta:
            self.assertFalse(self._fechar(janela), "respondeu Não e a janela fechou")
        pergunta.assert_called_once()
        self.assertIn("página 1", pergunta.call_args.args[2])
        with mock.patch.object(dialogos, "ha_quem_responda", return_value=True), mock.patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ):
            self.assertTrue(self._fechar(janela))

    def test_gravar_a_correcao_e_fechar_nao_pergunta(self) -> None:
        """Crítico (fase 1, ciclo 1): a pergunta é sobre trabalho que se perde; gravado não se perde."""
        from PyQt6.QtWidgets import QMessageBox

        from chess_diagram_ocr.qt import dialogos
        from chess_diagram_ocr.ui.page_results import paginas_editadas

        janela = self.janela()
        self._editar(janela)
        self.assertEqual(paginas_editadas(janela.painel.paginas, janela.painel.modelo), [0])
        with mock.patch.object(janela.painel, "_gravar_no_dataset", return_value=True, create=True):
            janela.painel.modelo.mark_saved(0)  # o que `_gravar_alvo` faz depois de gravar
        self.assertEqual(paginas_editadas(janela.painel.paginas, janela.painel.modelo), [])
        with mock.patch.object(dialogos, "ha_quem_responda", return_value=True), mock.patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.No
        ) as pergunta:
            self.assertTrue(self._fechar(janela), "gravou: fecha sem perguntar")
        pergunta.assert_not_called()
        # Editar de novo depois de gravar volta a contar.
        from chess_diagram_ocr.ui import board_edit

        janela2 = self.janela()
        self._editar(janela2)
        janela2.painel.modelo.mark_saved(0)
        item = janela2.painel.modelo.items[0]
        janela2.painel._tabuleiro_mudou(board_edit.set_piece(item.placement, 35, "R"))
        self.assertEqual(paginas_editadas(janela2.painel.paginas, janela2.painel.modelo), [0])

    def test_sem_correcao_fechar_nao_pergunta(self) -> None:
        from PyQt6.QtWidgets import QMessageBox

        from chess_diagram_ocr.qt import dialogos

        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        with mock.patch.object(dialogos, "ha_quem_responda", return_value=True), mock.patch.object(
            QMessageBox, "question"
        ) as pergunta:
            self.assertTrue(self._fechar(janela))
        pergunta.assert_not_called()

    def test_sem_tela_nao_ha_pergunta_e_o_fechamento_segue(self) -> None:
        """Os arneses (`caissa.ui.audit.*`) editam e chamam `close()` sob `offscreen`; uma caixa
        modal ali esperaria para sempre. `ha_quem_responda` é o que decide -- e fica no log."""
        from chess_diagram_ocr.qt import dialogos

        janela = self.janela()
        self._editar(janela)
        self.assertFalse(dialogos.ha_quem_responda())
        with self.assertLogs("chess_diagram_ocr.qt.dialogos", level="WARNING"):
            self.assertTrue(self._fechar(janela))

    def test_abrir_outro_livro_pergunta_e_nao_guarda_as_correcoes(self) -> None:
        from chess_diagram_ocr.qt import dialogos

        janela = self.janela()
        self._editar(janela)
        outro = _livro(self.pasta, "outro.pdf")
        with mock.patch.object(dialogos, "perguntar_descarte", return_value=False) as pergunta:
            janela.abrir_pdf(outro)
            self.app.processEvents()
            self._esperar_o_detector(janela)
            self._esperar_o_cache(janela)
        self.assertEqual(pergunta.call_args.args[1], [0])
        self.assertEqual(pergunta.call_args.kwargs["ao_fechar"], False)
        self.assertEqual(janela.painel.paginas.pages_with_hand_edits(str(self.livro)), [0], "a correção sumiu")

    def test_abrir_outro_livro_e_responder_sim_descarta(self) -> None:
        from chess_diagram_ocr.qt import dialogos

        janela = self.janela()
        self._editar(janela)
        outro = _livro(self.pasta, "outro.pdf")
        with mock.patch.object(dialogos, "perguntar_descarte", return_value=True):
            janela.abrir_pdf(outro)
            self.app.processEvents()
            self._esperar_o_detector(janela)
            self._esperar_o_cache(janela)
        self.assertEqual(janela.painel.paginas.pages_with_hand_edits(str(self.livro)), [])
        self.assertEqual(janela.painel.modelo.items, [], "o editor ficou com a página do livro descartado")

    def test_a_janela_montada_ja_entregou_o_cache_de_posicoes(self) -> None:
        """A abertura lenta do cache termina dentro do teste que abriu o livro, e não no teardown.

        É o caso da corrida 43691977508 sob medida: a abertura demora um segundo de propósito, mais
        que o resto de `janela()`. Sem `_esperar_o_cache` o ajudante voltava com a `Tarefa` ainda
        no `sleep`, e a guarda `sem_thread_vazada` reprovava este teste e os da troca de livro.
        """
        import time
        from typing import Any

        from chess_diagram_ocr.qt import painel_da_galeria

        original = painel_da_galeria.open_store

        def lenta(*argumentos: Any, **nomeados: Any) -> Any:
            time.sleep(1.0)
            return original(*argumentos, **nomeados)

        with mock.patch.object(painel_da_galeria, "open_store", side_effect=lenta) as aberturas:
            janela = self.janela()
        self.assertEqual(aberturas.call_count, 1, "o livro aberto não pediu o cache ao fundo")
        self.assertIsNone(janela.galeria._abrindo_o_cache, "a janela voltou com o cache ainda abrindo")
        self.assertIsNotNone(janela.galeria._store, "o cache aberto não chegou à galeria")

    def test_sem_tela_trocar_de_livro_guarda_as_correcoes(self) -> None:
        from chess_diagram_ocr.qt import dialogos

        self.assertFalse(dialogos.perguntar_descarte(None, [0], ao_fechar=False))
        self.assertTrue(dialogos.perguntar_descarte(None, [0], ao_fechar=True))
        self.assertTrue(dialogos.perguntar_descarte(None, [], ao_fechar=False), "sem página não há o que perguntar")

    def _pergunta(self, resposta: bool) -> mock._patch:
        from chess_diagram_ocr.qt import dialogos

        return mock.patch.object(dialogos, "perguntar_substituir", return_value=resposta)

    def _corrigida(self) -> str:
        from chess_diagram_ocr.ui import board_edit

        return board_edit.set_piece(self._diagrama(0).placement, 27, "Q")

    def _amostra(self, nome: str = "a.png") -> object:
        from types import SimpleNamespace

        import numpy as np

        from chess_diagram_ocr.atomic_io import write_image

        amostras = self.pasta / "samples"
        amostras.mkdir(exist_ok=True)
        write_image(amostras / nome, np.full((64, 64, 3), 200, np.uint8))
        return SimpleNamespace(
            filename=nome, placement="8/8/8/8/8/8/8/K6k", side_to_move="w", detection_source="", source_pdf="",
            image_path=lambda pasta: Path(pasta) / nome,
        )

    def test_voltar_a_pagina_e_clicar_na_caixa_seleciona_e_nao_rele(self) -> None:
        """A janela esquecia os diagramas da página restaurada: o clique a lia de novo por cima da correção."""
        janela = self.janela()
        itens = [self._diagrama(0), self._diagrama(1)]
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), itens, None)
        janela.painel._tabuleiro_mudou(self._corrigida())
        for pagina in (1, 0):
            janela.pdf.ir_para_pagina(pagina)
            self.app.processEvents()
            self._esperar_o_detector(janela)
        with mock.patch.object(janela, "ler_pagina") as leitura:
            janela._clicou_na_caixa(1)
            janela._ler_a_caixa_clicada()
        leitura.assert_not_called()
        self.assertEqual(1, janela.painel.lista.currentRow())
        self.assertEqual(self._corrigida(), janela.painel.modelo.fen_at(0))

    def test_reler_a_pagina_corrigida_pergunta_antes_de_trocar(self) -> None:
        janela = self.janela()
        self._editar(janela)
        with self._pergunta(False) as pergunta:
            janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        pergunta.assert_called_once()
        self.assertEqual(self._corrigida(), janela.painel.modelo.fen_at(0), "respondeu Não e a correção sumiu")
        with self._pergunta(True):
            janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        self.assertEqual(self._diagrama(0).placement, janela.painel.modelo.fen_at(0))

    def test_reler_a_pagina_que_so_o_livro_ou_outro_leitor_mudou_nao_pergunta(self) -> None:
        """Com PGN associado quase todo diagrama adota a posição dele: a pergunta falaria de correção que ninguém fez."""
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        janela.painel.modelo.mark_from_book(0, self._corrigida(), "w", note="5.dxc5")
        with self._pergunta(False) as pergunta:
            janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        pergunta.assert_not_called()

    def test_a_amostra_corrigida_e_nao_gravada_pergunta_em_toda_saida(self) -> None:
        """Ela não vai ao cache de página nenhuma: o que a tirasse da tela a perdia calado."""
        janela = self.janela()
        janela._abrir_amostra(self._amostra())
        with self._pergunta(False) as pergunta:
            janela._abrir_amostra(self._amostra("b.png"))
        pergunta.assert_not_called()  # aberta e não mexida: nada a perder
        janela.painel._tabuleiro_mudou(self._corrigida())
        with self._pergunta(False) as pergunta:
            janela._abrir_amostra(self._amostra())
            janela._chegou_a_area([self._diagrama(0)])
            janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
            self.assertFalse(self._fechar(janela))
        self.assertEqual(4, pergunta.call_count)
        self.assertEqual(("b.png", self._corrigida()), (janela.painel.modelo.editing_sample, janela.painel.modelo.fen_at(0)))
        with self._pergunta(True):
            self.assertTrue(self._fechar(janela))

    def test_virar_a_pagina_nao_tira_da_tela_a_amostra_corrigida(self) -> None:
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        janela._abrir_amostra(self._amostra())
        janela.painel._tabuleiro_mudou(self._corrigida())
        for pagina in (1, 0):
            janela.pdf.ir_para_pagina(pagina)
            self.app.processEvents()
            self._esperar_o_detector(janela)
        self.assertEqual("a.png", janela.painel.modelo.editing_sample)
        # A página já lida continua lida: o clique traz os diagramas dela (perguntando), e não roda o OCR de novo.
        with self._pergunta(True), mock.patch.object(janela, "ler_pagina") as leitura:
            janela._clicou_na_caixa(0)
            janela._ler_a_caixa_clicada()
        leitura.assert_not_called()
        self.assertEqual((str(self.livro), 0), janela.painel.modelo.page_key)

    def test_a_marca_impressa_por_gravar_conta_como_trabalho(self) -> None:
        """Até o Salvar a marca só existe na memória, presa ao diagrama: fechar a perdia sem pergunta."""
        from chess_diagram_ocr import marcas_de_casa as mc
        from chess_diagram_ocr.qt import dialogos
        from chess_diagram_ocr.ui.page_results import paginas_editadas

        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        janela.painel._marcas_mudaram(mc.MarcasDoDiagrama().alternar_casa(mc.X, "d4"))
        with mock.patch.object(dialogos, "perguntar_descarte", return_value=False) as pergunta:
            self.assertFalse(self._fechar(janela))
        self.assertEqual([0], pergunta.call_args.args[1])
        janela.painel.lembrar_pagina()
        self.assertEqual([0], janela.painel.paginas.pages_with_hand_edits())
        janela.painel.anotacoes.gravou_amostra(janela.painel.modelo.items[0], self._amostra().image_path(self.pasta / "samples"))
        self.assertEqual([], paginas_editadas(janela.painel.paginas, janela.painel.modelo))

    def test_virar_a_pagina_e_voltar_nao_muda_a_rota_do_rotulo(self) -> None:
        """O segundo leitor e o PGN do livro sumiam na volta, e o `labels.csv` dizia `ocr-corrigido`."""
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0), self._diagrama(1)], None)
        modelo, corrigida = janela.painel.modelo, self._corrigida()
        modelo.mark_second_opinion(0, corrigida, reader="leitor")
        modelo.mark_from_book(1, corrigida, "w", note="5.dxc5")
        antes = [modelo.label_route(i, corrigida) for i in (0, 1)]
        for pagina in (1, 0):
            janela.pdf.ir_para_pagina(pagina)
            self.app.processEvents()
            self._esperar_o_detector(janela)
        self.assertEqual(antes, [modelo.label_route(i, corrigida) for i in (0, 1)])
        self.assertEqual({1: "5.dxc5"}, modelo.from_book)

    def test_gravar_um_recorte_de_area_nao_pinta_o_diagrama_da_pagina(self) -> None:
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        janela._chegou_a_area([self._diagrama(0)])
        janela.painel.salvou.emit(0)
        self.assertEqual({}, janela._salvos)
        janela._clicou_na_caixa(0)
        self.assertEqual((str(self.livro), 0), janela.painel.modelo.page_key, "o clique traz os diagramas da página de volta")
        janela.painel.salvou.emit(0)
        self.assertEqual({0: {0}}, janela._salvos)

    def test_o_menu_nao_grava_com_a_gravacao_trancada(self) -> None:
        """A tranca desligava os botões, e o Ctrl+S do menu gravava assim mesmo."""
        janela = self.janela()
        self._editar(janela)
        servico = janela.painel._servico
        with mock.patch.object(servico, "save_sample", create=True) as gravacao:
            janela.painel.trancar_gravacao(True)
            janela.painel.salvar_atual()
            janela.painel.salvar_todos()
            janela.painel.trancar_gravacao(False)
            janela._trancar(False, quem="treino")
            janela.painel.salvar_atual()
            janela.painel.salvar_todos()
        gravacao.assert_not_called()

    def test_esvaziar_o_tabuleiro_e_desfazivel_pelo_menu(self) -> None:
        """Quem recebe o Ctrl+Z é o painel editado por último, e esvaziar não contava como edição."""
        janela = self.janela()
        janela._chegaram_itens(AncoraDaTela.de(janela._pdf, 0), [self._diagrama(0)], None)
        antes = janela.painel.edicao
        janela.painel.limpar_tabuleiro()
        self.assertGreater(janela.painel.edicao, antes)
        antes = janela.painel.edicao
        janela.painel.campo_fen.setText(self._corrigida())
        janela.painel.aplicar_fen()
        self.assertGreater(janela.painel.edicao, antes)

    def test_abrir_o_mais_recente_abre_o_livro_anterior_e_nao_o_que_ja_esta_aberto(self) -> None:
        janela = self.janela()
        (self.pasta / "sub").mkdir()
        outro = _livro(self.pasta / "sub", self.livro.name)  # o mesmo nome em outra pasta é outro livro
        janela.abrir_pdf(outro)
        self.app.processEvents()
        with mock.patch.object(janela, "abrir_pdf") as abriu:
            janela._abrir_o_mais_recente()
        self._esperar_o_detector(janela)
        self._esperar_o_cache(janela)
        self.assertEqual(self.livro.resolve(), abriu.call_args.args[0].resolve())

    @pytest.mark.xfail(strict=True, reason="o comportamento antigo (A7): fechar não perguntava pelas correções")
    def test_sabotagem_fechar_ignorava_as_correcoes(self) -> None:
        from PyQt6.QtWidgets import QMessageBox

        from chess_diagram_ocr.qt import dialogos

        janela = self.janela()
        self._editar(janela)
        with mock.patch.object(dialogos, "ha_quem_responda", return_value=True), mock.patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.No
        ):
            self.assertTrue(self._fechar(janela))


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class FalhaComRastroTests(_JanelaComLivro):
    """A caixa de erro diz o que fazer: título com a operação, rastro em «Detalhes», «Copiar»
    (OCR_UI C2, A10; análise §6.8)."""

    def test_a_tarefa_que_falha_abre_a_caixa_com_o_rastro(self) -> None:
        from chess_diagram_ocr.qt import dialogos

        janela = self.janela(com_livro=False)

        def _quebra() -> None:
            raise ValueError("o modelo não abriu")

        with mock.patch.object(dialogos, "mostrar_falha") as caixa:
            janela._rodar(_quebra, nome="leitura", aviso="Lendo…", quando_pronto=lambda _r: None)
            esperar(janela)
            self.app.processEvents()
        caixa.assert_called_once()
        _pai, titulo, mensagem, detalhe = caixa.call_args.args
        self.assertEqual(titulo, strings.titulo_de_falha("leitura"))
        self.assertIn("ValueError", detalhe)
        self.assertIn("o modelo não abriu", detalhe)
        self.assertIn("_quebra", detalhe, "o rastro não tem a pilha")
        self.assertEqual(janela.rodape._severidade, estado_do_rodape.ERRO)
        self.assertIn(mensagem, janela.rodape.mensagem())

    def test_a_caixa_tem_detalhes_e_copiar_leva_tudo_a_area_de_transferencia(self) -> None:
        from PyQt6.QtWidgets import QApplication, QMessageBox

        from chess_diagram_ocr.qt import dialogos

        janela = self.janela(com_livro=False)
        caixa = dialogos.caixa_de_falha(janela, "A leitura não terminou", "Falhou.", "Traceback…\nValueError")
        self.addCleanup(caixa.deleteLater)
        self.assertEqual(caixa.detailedText(), "Traceback…\nValueError")
        copiar = next(b for b in caixa.buttons() if b.text() == strings.COPIAR)
        self.assertEqual(caixa.buttonRole(copiar), QMessageBox.ButtonRole.ActionRole)
        copiar.click()
        area = QApplication.clipboard()
        assert area is not None
        self.assertEqual(area.text(), "A leitura não terminou\n\nFalhou.\n\nTraceback…\nValueError")

    def test_nenhum_diagrama_na_pagina_e_informacao_e_nao_caixa(self) -> None:
        from chess_diagram_ocr.board_detection import NoBoardDetectedError
        from chess_diagram_ocr.qt import dialogos

        janela = self.janela(com_livro=False)
        with mock.patch.object(dialogos, "mostrar_falha") as caixa:
            janela._falhou("Nenhum tabuleiro", NoBoardDetectedError("nada"))
        caixa.assert_not_called()
        self.assertEqual(janela.rodape._severidade, estado_do_rodape.INFORMACAO)

    def test_o_rodape_lembra_as_ultimas_mensagens_e_as_mostra_numa_lista(self) -> None:
        from PyQt6.QtWidgets import QListWidget

        janela = self.janela(com_livro=False)
        janela._dizer("Primeira coisa.")
        janela._dizer("Segunda coisa, um aviso.", estado_do_rodape.AVISO)
        textos = [m.texto for m in janela.rodape.mensagens.todas()]
        self.assertEqual(textos[-2:], ["Primeira coisa.", "Segunda coisa, um aviso."])
        popup = janela.rodape.abrir_mensagens()
        self.addCleanup(popup.deleteLater)
        self.assertFalse(popup.isModal())
        lista = popup.findChild(QListWidget)
        assert lista is not None
        self.assertEqual(lista.count(), len(janela.rodape.mensagens))
        self.assertIn("[aviso]  Segunda coisa", lista.item(lista.count() - 1).text())
        janela._dizer("Terceira.")
        self.assertEqual(lista.count(), len(janela.rodape.mensagens), "a lista aberta não acompanhou")

    @pytest.mark.xfail(strict=True, reason="o comportamento antigo (A10): a caixa não tinha detalhe nenhum")
    def test_sabotagem_a_caixa_sem_detalhes(self) -> None:
        from chess_diagram_ocr.qt import dialogos

        janela = self.janela(com_livro=False)
        caixa = dialogos.caixa_de_falha(janela, "A leitura não terminou", "Falhou.", "")
        self.addCleanup(caixa.deleteLater)
        self.assertTrue(caixa.detailedText())


@unittest.skipUnless(TEM_PYQT and painel_de_revisao_de_texto.disponivel(), "precisa das abas da suíte")
class AbasDaSuiteAcompanhamOLivroTests(_JanelaComLivro):
    """Abrir o PDF abre-o também na Revisão de texto e na Rotulagem (OCR_UI C2, C7)."""

    def test_abrir_o_pdf_chega_a_aba_de_revisao_de_texto(self) -> None:
        janela = self.janela()
        assert janela.revisao_de_texto is not None
        self.assertEqual(janela.revisao_de_texto.pdf, janela._pdf)
        self.assertEqual(janela.revisao_de_texto.page_count, janela.pdf.page_count)

    def test_abrir_o_pdf_chega_a_rotulagem_sem_gravar_o_projeto(self) -> None:
        janela = self.janela()
        if janela.rotulagem is None:
            self.skipTest("a aba Rotulagem não montou")
        self.assertEqual(janela.rotulagem.document, self.livro.stem)


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class SincroniaDaSalaTests(unittest.TestCase):
    """O fio que o porte cortou, e o clique que passou a chegar por ele (S-512/S-513).

    **Nenhum teste de painel pega isto**, e é a razão de este arquivo existir: o painel de estudo
    tem `sync_with_ocr`, o de resultado tem o que emitir, e durante um mês ninguém ligou os dois.
    A caixa "Seguir OCR selecionado" nasce marcada, então a aba prometia de fábrica o que não fazia.
    """

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.livro = _livro(self.pasta)
        self.addCleanup(self.app.processEvents)

    def janela(self) -> JanelaPrincipal:
        montada = JanelaPrincipal(
            motor=None,  # a suíte não procura binário na máquina de quem a roda (S-523)
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            caminho_do_estado=self.pasta / "janela.json",
            pasta_da_galeria=self.pasta,
        )
        self.addCleanup(descartar, montada)
        montada.resize(1400, 900)
        montada.abrir_pdf(self.livro)
        self.app.processEvents()
        return montada

    def _diagrama(self, indice: int, placement: str) -> object:
        import numpy as np

        from chess_diagram_ocr.service import RecognizedDiagram

        return RecognizedDiagram(
            index=indice,
            board_rgb=np.full((64, 64, 3), 200, np.uint8),
            placement=placement,
            min_confidence=0.93,
            square_confidences=[0.99] * 64,
            side_to_move="w",
        )

    def test_selecionar_um_diagrama_leva_a_posicao_ao_tabuleiro_de_estudo(self) -> None:
        janela = self.janela()
        janela._chegaram_itens(
            janela._ancora_da_tela(),
            [self._diagrama(0, "8/8/8/8/8/8/8/K6k"), self._diagrama(1, "8/8/8/8/8/8/8/K5nk")],
            None,
        )

        janela.painel.lista.setCurrentRow(0)
        self.app.processEvents()
        self.assertEqual(0, janela.estudo.estudo.ancora.diagrama, "a sala não seguiu o primeiro")

        janela.painel.lista.setCurrentRow(1)
        self.app.processEvents()
        self.assertEqual(1, janela.estudo.estudo.ancora.diagrama, "a sala não trocou de mesa")
        self.assertEqual("8/8/8/8/8/8/8/K5nk", janela.estudo.estudo.tabuleiro.board_fen())

    def test_o_clique_na_caixa_da_pagina_chega_a_sala(self) -> None:
        """**S-513, e ela não precisou de gesto novo.**

        `decide_box_click` continua devolvendo `SELECT`, o `SELECT` continua selecionando o
        diagrama na aba Resultado, e é a seleção que chega à sala pelo fio da S-512. Uma terceira
        resposta ao clique -- duplo-clique, `Ctrl`+clique -- teria cobrado aprendizado por um fio
        que estava cortado.
        """
        janela = self.janela()
        janela._chegaram_itens(
            janela._ancora_da_tela(),
            [self._diagrama(0, "8/8/8/8/8/8/8/K6k"), self._diagrama(1, "8/8/8/8/8/8/8/K5nk")],
            None,
        )

        janela._clicou_na_caixa(1)
        self.app.processEvents()
        self.assertEqual(1, janela.estudo.estudo.ancora.diagrama)
        self.assertEqual("8/8/8/8/8/8/8/K5nk", janela.estudo.estudo.tabuleiro.board_fen())

    def test_a_aba_que_vem_para_a_frente_continua_sendo_a_do_resultado(self) -> None:
        """O clique numa caixa é o gesto de **conferir o que o modelo leu**, e isso não mudou.

        Quem está na aba Estudo vê o tabuleiro trocar, que é o pedido; quem está corrigindo
        continua sendo levado ao editor.
        """
        janela = self.janela()
        janela._chegaram_itens(janela._ancora_da_tela(), [self._diagrama(0, "8/8/8/8/8/8/8/K6k")], None)
        janela._clicou_na_caixa(0)
        self.app.processEvents()
        # Desde o passo 17 o Resultado é um modo da aba `Livro`: o que está à frente é a área.
        self.assertIs(janela.painel, janela.abas.area_atual())


class _MotorFalso:
    """Um `EngineAnalyzer` sem processo: só o que a sala e o fechamento tocam."""

    def __init__(self) -> None:
        self.path = Path("stockfish-falso.exe")
        self.fechado = False

    @property
    def name(self) -> str:
        """O `id name` do UCI, que o título da seção mostra desde a S-529.

        Responde o nome do arquivo porque é o que o `EngineAnalyzer` de verdade responde enquanto o
        processo não subiu -- e este dublê não sobe nenhum.
        """
        return self.path.name

    def close(self) -> None:
        self.fechado = True


@unittest.skipUnless(TEM_PYQT, MOTIVO)
class MotorDasPreferenciasTests(unittest.TestCase):
    """O motor chega à sala pelas preferências, e é fechado com a janela (S-523).

    **O que estava desligado.** `PainelDeEstudo` aceita `analyzer` desde o porte e a janela nunca
    passava um; `None` esconde a seção inteira (S-33), então uma máquina com Stockfish mostrava o que
    uma máquina sem ele mostraria. Nenhum teste de painel podia pegar: cada um sabia a sua parte.
    """

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.addCleanup(self.app.processEvents)

    def _janela(self, **extras: object) -> JanelaPrincipal:
        montada = JanelaPrincipal(
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            caminho_do_estado=self.pasta / "janela.json",
            **extras,  # type: ignore[arg-type]
        )
        self.addCleanup(descartar, montada)
        return montada

    def test_o_motor_injetado_chega_a_sala(self) -> None:
        self.assertTrue(self._janela(motor=_MotorFalso()).estudo.motor.has_engine)

    def test_sem_motor_a_secao_nao_existe(self) -> None:
        self.assertFalse(self._janela(motor=None).estudo.motor.has_engine)

    def test_o_padrao_e_o_motor_das_preferencias(self) -> None:
        """`motor` omitido é o produto: a janela pergunta às preferências, e não a `None`."""
        motor = _MotorFalso()
        with mock.patch.object(janela_mod, "motor_das_preferencias", return_value=motor) as procura:
            janela = self._janela()
        procura.assert_called_once()
        self.assertTrue(janela.estudo.motor.has_engine)

    def test_fechar_a_janela_encerra_o_motor(self) -> None:
        """Um motor é um processo, não um widget: sem isto cada abertura deixaria um `stockfish.exe` vivo."""
        motor = _MotorFalso()
        janela = self._janela(motor=motor)
        janela.close()
        self.app.processEvents()
        self.assertTrue(motor.fechado)

    def test_fechar_a_janela_mata_o_processo_de_trabalho(self) -> None:
        """S-906: o filho pendurado numa página não segura o programa depois que a janela some."""
        trabalho = janela_mod.processo_de_trabalho()
        janela = self._janela(motor=None)
        with mock.patch.object(trabalho, "encerrar") as encerrar:
            janela.close()
            self.app.processEvents()
        encerrar.assert_called_once_with(matar=True)

    def test_o_servico_padrao_vem_das_preferencias(self) -> None:
        """Sem `servico`, o produto: o `OcrService` nasce com o OCR de legenda que as preferências
        autorizam (S-43), e não sem `caption_reader` como desde o porte."""
        servico = _ServicoFalso()
        with mock.patch.object(janela_mod, "servico_das_preferencias", return_value=servico) as monta:
            montada = JanelaPrincipal(
                motor=None,
                csv_de_rotulos=self.pasta / "labels.csv",
                pasta_de_estudos=self.pasta,
                caminho_do_estado=self.pasta / "janela.json",
            )
        self.addCleanup(descartar, montada)
        monta.assert_called_once()
        self.assertIs(servico, montada._servico)


class FilaDeLivrosNaJanelaTests(unittest.TestCase):
    """A fila da S-546 passou a ser alcançável de dentro da janela (S-546, r2).

    **O crítico não achou chamador nenhum.** `abrir_fila_de_livros` estava pronta e nem
    `ui/comandos.py`, nem `ui/menu.py`, nem `qt/janela.py` a citavam -- o item chama-se "na
    janela" e não havia como chegar nela sem escrever código.

    **O teste dispara a ação e olha o efeito**, e não a fiação: depois de um `connect`, trocar o
    método não troca quem o sinal chama, então um `mock.patch.object` sobre
    `abrir_fila_de_livros` mediria uma ligação que não existe mais. O que se afirma é que o
    diálogo **apareceu** filho da janela, com o serviço e o registro de ocupação dela.
    """

    def setUp(self) -> None:
        self.app = aplicacao()
        self.pasta = pasta_temporaria(self)
        self.addCleanup(self.app.processEvents)

    def _janela(self) -> JanelaPrincipal:
        montada = JanelaPrincipal(
            motor=None,
            servico=_ServicoFalso(),  # type: ignore[arg-type]
            csv_de_rotulos=self.pasta / "labels.csv",
            pasta_de_estudos=self.pasta,
            caminho_do_estado=self.pasta / "janela.json",
            pasta_da_galeria=self.pasta,
        )
        self.addCleanup(descartar, montada)
        return montada

    def _filas(self, janela: JanelaPrincipal) -> list[object]:
        from chess_diagram_ocr.qt.fila_de_livros import DialogoDaFila

        return list(janela.findChildren(DialogoDaFila))

    def test_a_acao_do_menu_abre_o_dialogo_da_fila(self) -> None:
        janela = self._janela()
        acao = janela.menu.acoes["varrer_fila"]
        self.assertEqual([], self._filas(janela))

        acao.trigger()
        self.app.processEvents()

        (dialogo,) = self._filas(janela)
        self.addCleanup(descartar, dialogo)
        self.assertIs(janela, dialogo.parent())
        self.assertIs(janela._servico, dialogo.varredura._servico)
        self.assertIs(janela.busy, dialogo.varredura._busy)

    def test_o_comando_esta_no_catalogo_e_tem_dono_na_janela(self) -> None:
        """Um `Comando` sem dono na tabela é um item de menu que não faz nada."""
        janela = self._janela()
        self.assertIn("varrer_fila", janela._comandos())

    def test_o_dialogo_nao_e_guardado_na_janela(self) -> None:
        """Ele não é modal, não é reusado e sabe se fechar: um segundo dono só criaria
        divergência sobre quem o destrói."""
        janela = self._janela()
        janela.menu.acoes["varrer_fila"].trigger()
        self.app.processEvents()
        (dialogo,) = self._filas(janela)
        self.addCleanup(descartar, dialogo)
        self.assertNotIn(dialogo, vars(janela).values())
