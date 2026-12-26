"""O que muda quando o programa é um `.exe` em vez de um checkout (S-55).

Um único defeito de empacotamento é caro de um jeito diferente dos outros: ele só aparece
na máquina de outra pessoa, e o sintoma é uma janela que some. Estes testes cobrem a parte
que **pode** ser verificada aqui — para onde o programa aponta quando `sys.frozen` está
posto — e o resto o `--selftest` responde na máquina de destino.
"""

from __future__ import annotations

import importlib
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import varredura
from ambiente_de_teste import pasta_temporaria
from subprocesso import rodar_roteiro

PROJETO = Path(__file__).resolve().parents[1]


class FrozenRootTests(unittest.TestCase):
    """`data/`, `models/`, `PDF/` e `PGN/` ficam **ao lado** do executável, não dentro dele."""

    def _config_congelado(self, executavel: str, meipass: str | None):
        """Reimporta `config` fingindo um bundle. É a única forma de exercitar o ramo.

        Sem as variáveis de pasta que o `conftest` põe: com elas, `data/` congelado apontaria para
        a pasta temporária da suíte, e não para o lado do `.exe` que estes testes conferem.
        """
        import chess_diagram_ocr.config as config

        patches = {"frozen": True, "executable": executavel}
        if meipass is not None:
            patches["_MEIPASS"] = meipass
        with patch.multiple(sys, create=True, **patches), patch.dict("os.environ"):
            os.environ.pop(config.ENV_DATA_DIR, None)
            os.environ.pop(config.ENV_PGN_DATABASE_DIR, None)
            return importlib.reload(config)

    def tearDown(self) -> None:
        # Sem isto o modulo fica com a raiz falsa para todo teste que rodar depois.
        import chess_diagram_ocr.config as config

        importlib.reload(config)

    def test_a_raiz_gravavel_e_a_pasta_do_executavel(self) -> None:
        """O `labels.csv` é trabalho humano acumulado: dentro do bundle, reinstalar o apaga."""
        pasta = Path(PROJETO / "dist" / "ChessVisionOFF")
        config = self._config_congelado(str(pasta / "ChessVisionOFF.exe"), str(pasta / "_internal"))

        self.assertEqual(config.PROJECT_ROOT, pasta)
        self.assertEqual(config.DEFAULT_DATASET_CSV, pasta / "data" / "labels.csv")
        self.assertEqual(config.DEFAULT_MODEL_PATH, pasta / "models" / "piece_classifier.pt")
        self.assertEqual(config.DEFAULT_PDF_DIR, pasta / "PDF")

    def test_os_recursos_do_programa_ficam_dentro_do_bundle(self) -> None:
        """Imagem de peça é dado do programa; rótulo é dado do usuário. Não é o mesmo lugar."""
        pasta = Path(PROJETO / "dist" / "ChessVisionOFF")
        config = self._config_congelado(str(pasta / "ChessVisionOFF.exe"), str(pasta / "_internal"))

        self.assertEqual(config.BUNDLE_ROOT, pasta / "_internal")
        self.assertNotEqual(config.BUNDLE_ROOT, config.PROJECT_ROOT)

    def test_num_checkout_as_duas_raizes_coincidem(self) -> None:
        import chess_diagram_ocr.config as config

        self.assertEqual(config.PROJECT_ROOT, PROJETO)
        self.assertEqual(config.BUNDLE_ROOT, PROJETO)


class FrozenLogFileTests(unittest.TestCase):
    """Congelado, o programa tem para onde escrever quando algo falha (S-127).

    O `console=False` da spec troca o terminal pelo arquivo. Enquanto `default_log_file()`
    devolvia `None` sem `CVOFF_LOG_DIR` -- e nada no bundle a definia --, a troca era por nada:
    uma janela que não abria não deixava rastro em lugar nenhum.
    """

    PASTA = PROJETO / "dist" / "ChessVisionOFF"

    def setUp(self) -> None:
        import chess_diagram_ocr.config as config

        self.config = config
        # `CVOFF_LOG_DIR` do ambiente de quem roda a suite mascararia o ramo congelado.
        self.env = patch.dict("os.environ", {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        import os

        os.environ.pop("CVOFF_LOG_DIR", None)
        # Sem isto o modulo fica com a raiz falsa para todo teste que rodar depois.
        self.addCleanup(importlib.reload, config)

    def _congelado(self):
        patches = {
            "frozen": True,
            "executable": str(self.PASTA / "ChessVisionOFF.exe"),
            "_MEIPASS": str(self.PASTA / "_internal"),
        }
        return patch.multiple(sys, create=True, **patches)

    def test_congelado_o_log_fica_ao_lado_do_executavel(self) -> None:
        from chess_diagram_ocr.logging_setup import default_log_file

        with self._congelado():
            importlib.reload(self.config)
            self.assertEqual(default_log_file(), self.PASTA / "logs" / "chessvisionoff.log")

    def test_o_log_nao_vai_para_dentro_do_bundle(self) -> None:
        """`_MEIPASS` some a cada reinstalação — a pior propriedade para um rastro de falha."""
        from chess_diagram_ocr.logging_setup import default_log_file

        with self._congelado():
            importlib.reload(self.config)
            caminho = default_log_file()

        assert caminho is not None
        self.assertNotIn("_internal", caminho.parts)

    def test_num_checkout_continua_sem_arquivo_sem_pedir(self) -> None:
        """O terminal já é o rastro. Um `.log` que ninguém pediu só suja o repositório."""
        from chess_diagram_ocr.logging_setup import default_log_file

        self.assertIsNone(default_log_file())

    def test_a_variavel_de_ambiente_continua_mandando(self) -> None:
        from chess_diagram_ocr.logging_setup import default_log_file

        with patch.dict("os.environ", {"CVOFF_LOG_DIR": str(PROJETO / "outro")}):
            with self._congelado():
                importlib.reload(self.config)
                self.assertEqual(default_log_file(), PROJETO / "outro" / "chessvisionoff.log")

    def test_a_pasta_de_log_nasce_junto_com_as_do_usuario(self) -> None:
        """Uma pasta que só existe depois do problema é uma instrução que não se pode seguir."""
        if str(PROJETO / "packaging") not in sys.path:
            sys.path.insert(0, str(PROJETO / "packaging"))
        import build_windows

        self.assertIn("logs", build_windows.PASTAS_DO_USUARIO)

class LogQueNaoCresceParaSempreTests(unittest.TestCase):
    """O arquivo de log rotaciona, e sem console não há handler de console (S-389).

    O arquivo grava em DEBUG por decisão da S-126, e DEBUG num programa que lê 402 páginas são
    dezenas de MB por sessão. E no bundle da S-55 o `.exe` é montado com `console=False`: aí
    `sys.stderr` é `None`, o `StreamHandler` nasce sem fluxo e **falha a cada registro**.
    """

    def setUp(self) -> None:
        import shutil

        import chess_diagram_ocr.logging_setup as setup

        # A pasta some **depois** de os handlers fecharem: no Windows um arquivo aberto não é
        # apagável, e o `addCleanup` roda na ordem inversa do registro.
        self.pasta = pasta_temporaria(self)
        self.addCleanup(shutil.rmtree, self.pasta, True)
        self.setup = setup
        self.raiz = logging.getLogger()
        self.handlers_antes = list(self.raiz.handlers)
        self.configurado_antes = setup._configured

        def restaurar() -> None:
            for handler in list(self.raiz.handlers):
                if handler not in self.handlers_antes:
                    self.raiz.removeHandler(handler)
                    handler.close()
            for handler in self.handlers_antes:
                if handler not in self.raiz.handlers:
                    self.raiz.addHandler(handler)
            setup._configured = self.configurado_antes

        self.addCleanup(restaurar)
        setup._configured = False
        # `basicConfig` não faz nada com a raiz já povoada, e o pytest põe os dele lá:
        # sem esvaziar, o teste afirmaria sobre os handlers do runner.
        for handler in list(self.raiz.handlers):
            self.raiz.removeHandler(handler)

    def test_o_arquivo_de_log_rotaciona(self) -> None:
        from logging.handlers import RotatingFileHandler

        self.setup.configure_logging(log_file=self.pasta / "cvoff.log")

        rotativos = [h for h in self.raiz.handlers if isinstance(h, RotatingFileHandler)]

        self.assertEqual(len(rotativos), 1)
        self.assertGreater(rotativos[0].maxBytes, 0)
        self.assertGreater(rotativos[0].backupCount, 0)

    def test_sem_stderr_nao_ha_handler_de_console(self) -> None:
        with patch.object(sys, "stderr", None):
            self.setup.configure_logging(log_file=self.pasta / "cvoff.log")

        de_fluxo = [
            h
            for h in self.raiz.handlers
            if type(h) is logging.StreamHandler  # noqa: E721 - o de arquivo herda dele
        ]

        self.assertEqual(de_fluxo, [])
        logging.getLogger(__name__).info("um registro que não pode levantar")

    def test_com_stderr_o_console_continua_la(self) -> None:
        self.setup.configure_logging(log_file=self.pasta / "cvoff.log")

        de_fluxo = [h for h in self.raiz.handlers if type(h) is logging.StreamHandler]  # noqa: E721

        self.assertEqual(len(de_fluxo), 1)

    def test_sem_destino_o_padrao_e_o_de_default_log_file(self) -> None:
        """Vinte e três dos 41 comandos não passavam `log_file`, e o `.exe` ficava sem rastro."""
        with patch.dict("os.environ", {"CVOFF_LOG_DIR": str(self.pasta)}):
            self.setup.configure_logging()

        arquivos = [h for h in self.raiz.handlers if hasattr(h, "baseFilename")]

        self.assertEqual(len(arquivos), 1)
        self.assertTrue(str(arquivos[0].baseFilename).startswith(str(self.pasta)))

    def _gravado(self) -> str:
        """O texto do arquivo de log, depois de esvaziar o buffer dos handlers."""
        for handler in self.raiz.handlers:
            handler.flush()
        return (self.pasta / "cvoff.log").read_text(encoding="utf-8")

    def test_caminho_na_pasta_do_usuario_sai_com_til_no_arquivo(self) -> None:
        """A mensagem de erro diz onde está o log, e isso convida a anexá-lo a um relato (S-909)."""
        livro = Path.home() / "Livros" / "Nunn.pdf"
        self.setup.configure_logging(log_file=self.pasta / "cvoff.log")

        logging.getLogger("teste.s909").warning("Não abriu %s nem %s", livro, livro.as_posix())

        gravado = self._gravado()
        self.assertIn(str(Path("~") / "Livros" / "Nunn.pdf"), gravado)
        self.assertIn("~/Livros/Nunn.pdf", gravado)
        self.assertNotIn(str(Path.home()), gravado)
        self.assertNotIn(Path.home().as_posix(), gravado)

    def test_o_rastro_de_excecao_tambem_sai_com_til(self) -> None:
        """O traceback traz o caminho de cada quadro, e o programa instalado mora na pasta do usuário."""
        self.setup.configure_logging(log_file=self.pasta / "cvoff.log")

        try:
            raise OSError(f"sem acesso a {Path.home() / 'Livros'}")
        except OSError:
            logging.getLogger("teste.s909").exception("falhou")

        gravado = self._gravado()
        self.assertIn("OSError: sem acesso a ~", gravado)
        self.assertNotIn(str(Path.home()), gravado)

    def test_sem_verboso_o_arquivo_fica_sem_debug_mas_com_o_rastro(self) -> None:
        """Texto do livro e FEN só em DEBUG, que deixa de ser o padrão do arquivo (S-909).

        O traceback que o `cli.run_main` manda em DEBUG para não sujar a tela continua indo
        ao arquivo: é para ele que o arquivo existe (S-126).
        """
        self.setup.configure_logging(log_file=self.pasta / "cvoff.log")
        teste = logging.getLogger("teste.s909")

        teste.debug("FEN lida: rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR")
        try:
            raise ValueError("o comando quebrou")
        except ValueError:
            teste.debug("O comando falhou.", exc_info=True)

        gravado = self._gravado()
        self.assertNotIn("rnbqkbnr", gravado)
        self.assertIn("ValueError: o comando quebrou", gravado)

    def test_com_verboso_o_arquivo_recebe_debug(self) -> None:
        self.setup.configure_logging(verbose=True, log_file=self.pasta / "cvoff.log")

        logging.getLogger("teste.s909").debug("FEN lida: 8/8/8/8/8/8/8/8")

        self.assertIn("FEN lida: 8/8/8/8/8/8/8/8", self._gravado())


class TamanhoDaJanelaTests(unittest.TestCase):
    """`qt/janela.py` não volta a crescer sem alguém decidir (S-136/S-506).

    **A catraca mudou de arquivo no corte do Tk, e o número caiu junto.** Ela vigiava o
    `app_tkinter.py`, que fechou em 2.327 linhas; a janela do Qt faz o mesmo em 1.196, e a
    diferença não é código omitido -- é a camada pura de `ui/` sendo chamada em vez de reescrita.
    Herdar o corte antigo seria dar 1.100 linhas de folga a um arquivo que ninguém decidiu que
    podia dobrar, que é exatamente o acidente que este teste existe para impedir.

    O texto abaixo é o histórico do arquivo que saiu, e fica porque o critério é o mesmo.


    **O número original era 600**, e é o critério de aceite da S-31 (`SPEC.md`). Ele não é
    arbitrário: a S-31 quebrou uma janela de 2.388 linhas porque "o que dá para testar não fica
    na janela", e 600 era onde o que sobrava era layout puro. Fechou em **651**, com a decisão
    escrita de que os ~50 restantes não valiam a pena — o que era honesto a 651.

    Hoje são **1.440**: 2.388 → 651 → 703 → 1.153 → 1.302 → 1.440. O arquivo **dobrou depois da
    decomposição** e nenhum documento registrava. O custo tem nome: a S-95 — a decisão de onde
    vem a verdade de referência do conjunto de campo mora nessas linhas, gravou a leitura do
    próprio modelo por três meses, e não tinha teste porque não dava para testar sem janela.

    **Este teste é uma catraca, não uma meta.** O corte é o valor de hoje. Baixá-lo é a S-31
    reaberta; subi-lo exige vir aqui e editar o número, que é o ponto: passa a ser uma decisão
    em vez de um acidente, que é o que o `CONTRIBUTING.md` pede de um teste.

    Registrar em vez de extrair foi escolha de data e não de princípio — há uma avaliação de
    interface em curso (`docs/ROADMAP_UI.md`) que vai reorganizar este arquivo, e decidir a
    decomposição antes de lê-la seria colidir com ela.
    """

    LIMITE = 1865
    """Linhas de `qt/janela.py`. Ver o docstring da classe antes de mudar.

    **1.864 -> 1.865 em 2026-12-26**: a linha que liga a aba Texto ao Resultado nas marcas dos diagramas. Os dois fios
    estão em `PainelDeTexto.ligar_ao_resultado`; a janela só apresenta um painel ao outro.

    **1.856 -> 1.864 em 2026-12-19**: a janela pergunta antes de uma leitura nova passar por cima da correção, lembra
    os diagramas da página restaurada e carimba «salvo» na página do editor. Quem decide é o painel
    (`pode_trocar`, `selecionar_da_pagina`); aqui ficam as chamadas.

    **1.850 e 2.299 -> 1.856 na integração com a Solidez (2026-11-11)**: as três fatias da S-31 deste ramo tiraram da
    janela a sessão, a montagem e a tabela de comandos; a `main` mexeu nos mesmos métodos (S-800, S-826, S-867,
    S-906). O que ela mudou neles foi para `qt/sessao_da_janela.py`, e na classe ficaram o relógio da gravação
    adiada e o prazo dele, que são fiação da janela.

    **1.937 -> 1.850 com a tabela de comandos fora da janela (S-31, fatia 3, 2026-11-06)**:
    `_comandos` virou `montagem_da_janela.tabela_de_comandos`, e a classe segue respondendo por
    `_comandos`, delegando. Extração pura, com a janela idêntica em offscreen antes e depois.
    **O alvo de 600 continua aberto**, e o que sobrou está contado na S-136
    (`docs/SPEC_FASE14.md`).

    **2.086 -> 1.937 com a montagem dos painéis fora da janela (S-31, fatia 2, 2026-11-06)**:
    `_montar_paineis` foi para `qt/montagem_da_janela.py`, extração pura e com a janela idêntica
    em offscreen antes e depois. A classe ganhou 21 linhas: os atributos que a função preenche,
    declarados porque o mypy só deduz de `self.x = ...` dentro dela.

    **2.293 -> 2.086 com a sessão fora da janela (S-31, fatia 1, 2026-11-06)**: `_aplicar_estado`,
    `_restaurar_arranjo`, `_anotar_arranjo`, `_gravar_estado`, `closeEvent` e
    `_confirmar_fechamento` foram para `qt/sessao_da_janela.py`, e as quatro larguras, que a sessão
    também lê, para `ui/geometria.py` (a janela as reexporta). Extração pura, com a janela idêntica
    em offscreen antes e depois. Na classe ficaram os três delegados que o Qt e os testes chamam.

    **2.304 -> 2.299 com a resposta da leitura decidida em `ui/` (S-867, 2026-11-09)**: a guarda de
    tela, o que selecionar, o duplo clique pendente e a frase do cancelamento viraram
    `page_results.responder_a_leitura`; `_chegaram_itens` só aplica, e o ramo de cancelamento de
    `_falhou` virou uma chamada a ele. As caixas da chegada reusam `_caixas_sem_desaprender`.

    **2.313 -> 2.304 com a tarefa sem pai em todos os painéis (S-826, 2026-11-09)**: o `_se_viva`
    da janela virou `trabalho.slot_se_vivo`, que os painéis usam também, e a espera do `closeEvent`
    passou a ser `trabalho.esperar_as_tarefas` -- a de todas, e não só a da janela e do aquecimento.

    **2.312 -> 2.313 com a identidade do livro numa função só (S-827, 2026-11-08)**: o nome
    `livros` na importação de `ui`; a decisão em si mora em `ui/livros.py`.

    **2.311 -> 2.312 com o processo de trabalho encerrado no fechamento (S-906, 2026-11-08)**:
    uma linha no `closeEvent`, `processo_de_trabalho().encerrar(matar=True)`; sem ela, uma página
    que pendura o MuPDF deixa o processo vivo e sem janela.

    **2.293 -> 2.311 com o estado gravado antes da queda (S-800, 2026-11-08)**: o relógio de
    disparo único (seis linhas), o prazo dele (três), `_gravar_em_breve` (seis), as duas chamadas
    (abrir livro e virar página) e a parada no começo de `_gravar_estado`, que é o que faz o
    fechamento concluir o pendente. Não há decisão a baixar para `ui/`: é ligar sinal a relógio.

    **2.287 -> 2.293 com o campo «Lance» de volta ao Resultado (S-71, 2026-11-05)**: o Tk tinha
    o campo e o porte do Qt não o trouxe. Seis linhas: a janela entrega ao painel os dois
    ganchos da Galeria (`move_number_at`, `set_move_number`), que é a dona da anotação, e manda
    o painel reler quando a Galeria escreve. A lógica do campo mora em `qt/painel_de_resultado`.

    **2.286 -> 2.287 no R7 de volta (2026-10-29)**: a aba Texto traz ao caderno as folhas editadas
    na Revisão de texto da suíte, e reaproveita a importação do livro que a janela tem
    (`definir_importacao`, uma linha). O resto mora em `qt/revisao_para_o_caderno.py`, no painel e
    em `text/caderno_na_suite.py`.

    **2.285 -> 2.286 com o PGN do livro lido quando o livro abre (S-590, 2026-10-29)**: uma chamada
    em `_abriu_livro`. Começar a leitura na primeira página lida deixava essa página sem o livro --
    medido na janela real, o índice chegava ~6 s depois dela.

    **2.279 -> 2.285 com o PGN do livro (S-590, 2026-10-29)**: o fio mora em `qt/livro_com_pgn.py`,
    e a janela segura seis linhas -- a importação, as três da montagem (são onze dependências, todas
    funções da janela), a chamada em `_chegaram_itens` e a parte da tabela de comandos.

    **2.278 -> 2.279 no merge da sexta e da sétima entregas da mesa (2026-10-29)**: a mesa
    andou de 2.123 para 2.124 com a «Mesa sempre» (o comando do segundo interruptor; quem
    marca os dois juntos é `DisposicaoDeMesa`, que recebe o `menu.marcar`). O `folhas_para`
    da Rotulagem (R7) entra na mesma linha do `montar`, sem linha nova.

    **2.278 no merge da mesa de texto com o `claude/religa-com-main` (2026-10-28)**: os dois lados
    partiram do `646c84f` (2.077). A mesa de texto e o religa chegaram a 2.123 (+46, a conta
    deles logo abaixo) e o `main`, pelo merge de 2026-10-01, a 2.226 (+149, a conta dele mais
    abaixo). Uma das 46 cai: o `adicionar_modo` da aba Texto, que o `main` faz no laço que lê
    `abas.MODOS` (S-511) -- com as duas, a janela levantava «modo repetido» na montagem. 2.077 + 45
    + 149 = 2.271. As sete linhas restantes são do próprio merge, e são a costura de duas regras que se cruzam no mesmo divisor: a S-552 (a fração só é gravada quando é
    escolha, e o `resizeEvent` reaplica a de fábrica) e a S-640 (na mesa os lados trocam). Na mesa
    o `resizeEvent` não reparte, arrastar a alça do PDF não decide a do trabalho, e
    `DisposicaoDeMesa.anotar(escolhida=)` só grava a do trabalho quando ela é escolha.

    **2.123 no merge da mesa de texto com o ramo de integração (2026-10-25)**: os dois lados
    partiram de 2.093. A CI do ramo de integração abriu o bloco de imports (+18, sem código, a nota
    logo abaixo), e a mesa de texto pôs 12 linhas de código (S-640, Fases 92 e 95, S-646, cada uma
    com a conta dela mais abaixo). 2.093 + 18 + 12 = 2.123.

    **2.093 -> 2.111 na CI do ramo de integração (2026-10-25), e nenhuma linha é código.** O
    `ruff check` (I001) parava a CI pelo menos desde 2026-10-08 sem que ninguém o rodasse, e o conserto dele
    juntou as três linhas de `from chess_diagram_ocr.qt import ...` -- que passavam das 120
    colunas -- num bloco entre parênteses com um nome por linha, e partiu em duas a importação de
    `ui.configuracoes`. São as 18 linhas. Encolhê-las pedia mudar como a janela nomeia os módulos
    de `qt/`, que é refatoração e não formatação.

    **2.100 -> 2.105 na S-646 (2026-10-25)**: a mesa numa janela própria. Tudo dela mora em
    `qt/mesa_destacada.py`; aqui ficaram o import, a construção, o comando do menu, a pergunta do
    `_focar_aba` («a mesa destacada é quem traz o texto?») e a linha que a fecha junto com a janela.

    **2.099 -> 2.100 na Fase 95 (2026-10-24)**: a fita da aba Texto pede à janela os comandos que
    são dela (a mesa, por exemplo) pelo menu -- `definir_executor`, uma linha. O resto da fita mora
    em `qt/fita_do_texto.py`, `qt/painel_de_navegacao.py` e no painel.

    **2.104 -> 2.099 na Fase 92 (2026-10-24)**: a vista da aba Texto -- zoom, quebra, motor, modo
    bloco, e agora os diagramas e a miniatura -- passou a ir e voltar do estado por
    `PainelDeTexto.aplicar_estado`/`anotar_estado`, oito linhas a menos aqui, e uma a mais para
    marcar o interruptor «Diagramas no texto à esquerda».

    **2.093 -> 2.104 na S-640 (2026-10-24)**: a mesa de texto -- o PDF à esquerda com a aba Texto
    à frente. A troca de lados, as duas alças e o interruptor moram em `qt/disposicao_de_mesa.py`;
    aqui ficaram a construção dela, as duas ligações de troca de área, a chamada na primeira
    aparição, a anotação da alça e a linha do comando no menu.

    **2.092 -> 2.093 no item 28 da aba Texto (2026-10-09)**: a folha que o visualizador já
    rasterizou serve à leitura do texto (`definir_fornecedor_de_folha`), uma ligação.

    **2.088 -> 2.092 no item 17 da aba Texto (2026-10-09)**: o motor de leitura e o modo bloco
    da aba Texto voltam na abertura seguinte -- duas linhas para repor e duas para gravar, ao
    lado do zoom e da quebra da S-291.

    **2.087 -> 2.088 no item 9 da aba Texto (2026-10-08)**: a ligação `folha_pedida` →
    `ir_para_pagina` -- o `.cvtxt` aberto na aba Texto leva o visualizador à folha dele.

    **2.079 -> 2.087 no item 8 da aba Texto (2026-10-08)**: o duplo clique numa miniatura da aba
    Texto leva o diagrama à sala de estudo pelo mesmo caminho do duplo clique na caixa do
    visualizador (`_estudar_do_texto`, que confere se a folha é a da tela e senão diz qual é
    qual) -- a ligação do sinal e o método de seis linhas.

    **2.078 -> 2.079 no item 6 da aba Texto (2026-10-08)**: uma linha em `_chegaram_itens` leva
    o campo de peças de cada diagrama lido à aba Texto (`definir_posicoes`), que até aqui só
    sabia onde o diagrama está -- é o que põe a FEN no `.cvtxt`, no `.md` e no `.html`.

    **2.077 -> 2.078 no porte dos diagramas da aba Texto (2026-10-08)**: uma linha em
    `_pagina_apareceu` -- a aba Texto só sabia a página do visualizador na abertura do livro, e
    «Ler folha» lia a folha 1 com a folha 14 na tela; agora cada página desenhada chega à aba.

    **2.077 -> 2.226 no merge do `religa-as-decisoes-orfas` com o `main` (2026-10-01)**: os dois
    ramos cresceram o arquivo em paralelo desde o `cde8ea5` (1.862) -- o religa a 2.077 (o trilho
    de páginas, os modos da aba Livro, as abas da suíte, o ciclo 2 da OCR_UI), o `main` a 2.017 (o
    motor das preferências, a ordem das abas lida da tupla, o duplo clique para a sala, a detecção
    ao virar a página) -- e o merge soma as duas contas: +215 e +155, menos as linhas que os dois
    escreveram iguais. Nenhuma linha é nova do merge; subir é a decisão que a revisão do PR toma, e
    baixar é o de sempre: levar a `ui/` o que for decisão.

    **2.058 -> 2.077 na crítica da fase 2 (Codex, ciclo 1)**: a tarefa de `_rodar` deixa de ser
    filha da janela (`manter_viva`) -- destruída a correr, o `QThread` abortava o processo se a
    leitura passasse dos 15 s de espera do `closeEvent` -- e os três slots dela passam por
    `_se_viva`, que pergunta se a janela ainda existe; e o `closeEvent` cancela o aquecimento
    agendado (o relógio de uma janela fechada disparava numa janela morta). Dezenove linhas,
    comentário, o guarda e uma chamada; a mecânica continua em `qt/trabalho.py` e `qt/leitura.py`.

    **1.998 -> 2.058 com os passos C2, C3 e C8 do OCR_UI ciclo 2** (ler a página com progresso, cancelamento
    entre diagramas, tranca só do gravar, modelo aquecido ao abrir o livro, `.pt` ausente dito
    com o caminho): a mecânica -- a ficha do rodapé, o gancho de cancelar, o aquecimento, as
    frases -- foi para `qt/leitura.py`; o que ficou aqui são as chamadas, o fecho da leitura com
    os dois ganchos, os dois ramos de `_falhou` (cancelada, sem modelo) e os dois parâmetros
    novos de `_rodar`. C8: duas linhas da tabela de comandos (próxima/anterior duvidosa) e o
    `atualizar_trilho` da ponte chamado depois de gravar (a lógica está em `caissa.ui.trilho` e
    em `qt/importador_de_livro.py`).

    **1.992 -> 1.998 na integração da fase 1**: cancelar a importação em curso ao abrir outro livro
    (C7; o crítico provou que o resultado de A virava trilho e fila de B) e a contagem de páginas
    passada às abas da suíte (`bloqueio`). Sete linhas de chamada; a lógica está na ponte.

    **1.972 -> 1.992 com a fase 1 do OCR_UI ciclo 2** (A7 perguntas de estado sujo, A10 caixa de
    falha com detalhe, C7 tranca seletiva e as abas da suíte avisadas, A3 `documento_para` na
    exportação, C1/X5 estados com ação): a lógica nova foi para `qt/decisoes_de_diagrama.py`,
    `qt/dialogos.py`, `ui/historico.py`, `ui/estado_do_rodape.py`; sobraram na janela as chamadas.

    **1.979 -> 1.972 com a janela de configurações (Ferramentas ▸ Configurações…).** O pedido de
    treino deixou de carregar três números escritos aqui (`epochs=8, batch_size=16, lr=1e-3`) e
    passou a vir de `ui/pedido_de_treino.pedido_de_treino`, que lê `data/settings.json`; o DPI e o
    teto de diagramas passaram a `ui/configuracoes.dpi/max_boards` (relidos quando o arquivo muda).
    A janela nova mora em `qt/dialogo_de_configuracoes.py` e custou aqui uma linha de tabela.

    **1.967 -> 1.979 com o estado «corrigido» das caixas da página (OCR_UI passo 13, tarefa 4), e
    as doze linhas são um carimbo e um religamento.** `_publicar_caixas` passa a carimbar
    `mark_edited` com o que o editor diz estar corrigido **nesta** página
    (`DiagramEditorModel.hand_edited_indices`, regra pura), e `_recarimbar_caixas` republica as
    caixas quando o painel avisa que mudou (`PainelDeResultado.mudou`). O recorte, a sincronia e
    a tinta por margem moram no painel (`qt/painel_de_recorte.py`, `ui/recorte_do_diagrama.py`)
    e não custaram linha aqui.

    **1.984 -> 1.967 com a tarefa 3 do passo 17 (as abas do diagrama viram modos), e a catraca
    desce junto.** A faixa de abas deixou de ser um `QTabWidget` cru montado aqui e passou a ser
    `qt/areas_de_trabalho.AreasDeTrabalho`: quem sabe se um nome é aba ou modo, onde cada área
    mora, o que está à frente e como pôr a contagem no rótulo é ela. Saíram daqui o
    `_indice_da_aba`, o laço das contagens e o `indexOf` do `_focar_aba`; a janela só monta cada
    painel e diz se ele é modo (`principal.adicionar_modo`) ou aba (`addTab`). Os quatro modos
    moram em `qt/painel_principal.py`.

    **1.944 -> 1.984 com o trilho de páginas (OCR_UI passo 17, ramo `passo-17-trilho`), e as 40
    linhas são o trilho montado à esquerda do visor, a ponte da importação
    (`qt/importador_de_livro.montar`, que liga o importador da suíte ao trilho e guarda o
    resultado -- fora daqui de propósito) e quatro comandos no dicionário.

    **1.905 -> 1.944 com o passo 15 da OCR_UI (2026-09-16), e as 39 linhas são a bandeira e os
    fios dela.** `rasterizar_ao_fundo` entra pelo construtor e é repassada a três painéis
    (`PainelDoPdf`, `PainelDoDataset`, `LeitorDeMarcas`); a detecção de fundo ganha o ramo que a
    manda ao processo de trabalho (`detect_diagrams_rendering_page`) em vez da thread, com o
    motivo medido ao lado; `_aviso_de_treino` passa a ler só a resposta guardada e
    `_marcas_chegaram` manda o campo escrever de novo quando ela vem. Nenhuma decisão nova de
    tela: são ligações, e a conta que elas ligam mora em `processo_de_trabalho.py`.

    **1.902 -> 1.905 com a aba Revisão de texto (2026-09-15), e as três linhas são a montagem
    de uma aba que não é deste repositório.** O painel é da suíte
    (`caissa.ui.views.revisao_de_texto`, OCR_UI_ROADMAP passo 14); a guarda mora em
    `qt/painel_de_revisao_de_texto.py`. Aqui ficam a chamada e o `addTab` sob a guarda, na
    ordem da S-162 -- depois da Rotulagem, antes da Configuração.

    **1.887 -> 1.902 com *Exportar o livro para EPUB/DOCX* (2026-09-14), e as quinze linhas são
    a montagem de um exportador que não é deste repositório.** O diálogo, a thread e a regra do
    intervalo de páginas são da suíte (`caissa.ui.views.exportacao`, `caissa.export.book`); a
    pergunta "a suíte está ao alcance?" e o motivo de ela não estar moram em
    `qt/exportador_de_livro.py`. Aqui ficam o `import`, a montagem ligada ao rodapé e à tranca,
    o `impedir` dos dois itens quando ela falta, as duas linhas da tabela de comandos e
    `_exportar_livro` -- o slot que sabe qual PDF está aberto e em que página, que é estado da
    janela.

    **1.883 -> 1.887 com a aba Rotulagem (2026-09-14), e as quatro linhas são a montagem de uma
    aba que não é deste repositório.** O painel é da suíte (`caissa.ui.views.rotulagem`); a
    pergunta "a suíte está ao alcance?" e o motivo de ela não estar moram em
    `qt/painel_de_rotulagem.py`. Aqui ficam o `import`, a chamada e o `addTab` sob a guarda --
    a janela é quem sabe onde a sétima aba entra na ordem da S-162.

    **1.882 -> 1.883 no F9-C8, e a linha é uma só** -- o bloqueante do ciclo 7. `MENSAGEM_VAZIA`
    manda apertar *"OCR todos diagramas"*, e a pele clássica, que é a padrão, desenhava esse nome
    em **zero** controles visíveis nas três larguras, com `OCR melhor diagrama` -- outro comando
    -- em azul a 40 px. Quem decide isso é a janela, porque é ela que monta o cromo de cada pele e
    é ela quem sabe o que a fila ou a fita acabaram de escrever: a linha entrega o **contêiner do
    cromo** ao painel do PDF, que responde se o botão de `ler_pagina` mostra o nome ou fica só com
    o ícone. A regra inteira -- quais botões entram, por que a dica do ciclo 6 não bastava, e por
    que dois controles com o mesmo rótulo é o defeito oposto -- está em
    `qt/painel_do_pdf.nomear_o_que_o_cromo_nao_desenha`, que é onde ela pode ser testada sem abrir
    janela. A primeira forma deste conserto punha 24 linhas aqui (um método com o docstring); esta
    catraca as achou, e o que sobrou foi uma chamada. A segunda chamada mora em
    `_esvaziar_o_cromo`, na linha que já existia para esvaziar o contêiner.

    **1.863 -> 1.882 no F9-C2, e as 19 linhas são de três itens do §7 da crítica.** A catraca pede
    que subir seja uma decisão escrita, então aqui está o que entrou e por que não coube em `ui/`:

    - **duas linhas** de escala tipográfica (item 9): `escala.aplicar_escala(self)` no fim da
      montagem, mais o `import`. Mesma forma da linha de `nomear_tudo` logo abaixo, e pela mesma
      razão -- a decisão de que degrau cada widget ocupa está em `ui/tipografia.PAPEL_POR_CLASSE`,
      a varredura em `qt/escala.py`, e aqui fica só o momento em que a montagem acabou;
    - **quatro linhas** para o leitor de marcas (item 5): o objeto, o docstring dele e a ligação do
      sinal. O trabalho inteiro -- ler o `labels.csv` fora da thread da janela e descartar a
      resposta atrasada quando a pessoa troca de livro -- está em `qt/marcas.py`, que é novo;
    - **as demais** são `_marcas_chegaram`, o slot que recebe aquela resposta. Ele mora aqui porque
      ele mexe em `self._salvos` e chama `_atualizar_abas`, que são estado e desenho **da janela**;
      pô-lo em `qt/marcas.py` faria aquele módulo conhecer o rótulo das abas.

    O que saiu no mesmo item compensa parte: `_carregar_marcas_salvas` era um corpo de sete linhas
    com `try/except` e agora são três, porque a leitura e a degradação dela mudaram de arquivo.

    **1.862 → 1.863 com o nome acessível da janela inteira (F9)**, e a linha é uma só:
    `acessibilidade.nomear_tudo(self)`, no fim da montagem. O arnês `caissa.ui.audit.teclado`
    mediu, por aba, entre 4 e 15 controles chegando ao leitor de tela **sem nome nenhum** -- doze
    campos de texto, seis réguas de zoom, cinco caixas de escolha --; depois dela são zero nas
    seis abas. A decisão de como um controle sem rótulo é anunciado está em
    `ui/nomes_acessiveis.py` e a varredura em `qt/acessibilidade.py`: aqui fica só a chamada,
    porque é a janela que sabe quando a montagem acabou.

    **2.009 → 2.017 ao mesclar a `suite-de-treino` na `main`**, e as oito são o
    `caminho_do_cache` da S-415, que a `main` acrescentou enquanto as sete fases corriam. Os dois
    lados são aditivos e nenhuma linha foi escrita para a junção: a soma é a soma.

    **1.227 → 1.235 na S-415**. e as oito são o `caminho_do_cache` atravessando a janela até a
    Galeria e a sala de estudo. Não é recurso: é a válvula que mantém a suíte fora do `data/` de
    quem a roda. na mesma família do `pasta_da_galeria` e do `caminho_do_estado`. Abrir um livro
    abre o cache de posições. então **qualquer** teste que abrisse um PDF criava o
    `games_positions.sqlite` no checkout — e foi a CI que cobrou. porque aqui o arquivo já existe
    de uso normal e a guarda não tinha o que reportar.

    **1.956 → 2.009 na quinta rodada da S-552**, e as 53 são a repartição preferida deixando de
    valer só na abertura. Trinta e duas são docstring: `resizeEvent` precisa registrar por que
    reaplicar o preferido **não** sobrescreve escolha nenhuma (a alça arrastada e a fração do disco
    desligam a regra), e `_anotar_arranjo` por que gravar uma fração que ninguém escolheu era a
    mesma família do defeito da S-322. As outras vinte e uma são o atributo `_divisor_de_fabrica`,
    o `connect` de `splitterMoved`, o slot de duas linhas que ele chama, o corpo do `resizeEvent` e
    a condição acrescentada à gravação.

    A decisão continua não estando aqui: quem responde "quanto o lado esquerdo prefere nesta
    largura" é `geometria.divisor_da_primeira_abertura`, a mesma função pura que o `showEvent` já
    chamava. O que a janela ganhou foi um segundo chamador dela e a memória de quem escolheu.

    **1.905 → 1.956 na segunda rodada da S-552**, e as 51 são a janela cabendo em 1024 px. Vinte e
    sete são docstring: os dois literais de piso passaram a ter um **par** de larguras preferidas
    ao lado, e a distinção entre "onde a janela para de encolher" e "o que o lado pede quando há
    espaço" é justamente o que a primeira rodada não tinha -- baixar o piso sem ela encolhia a aba
    de trabalho em 135 px a 1400x950, medido. As outras vinte e quatro são o `REPARTICAO_INICIAL`
    que virou o par de preferidas, o `if` do `showEvent` que separa fração guardada de repartição
    de fábrica, e o `__all__` de uma linha que virou cinco.

    A decisão em si **não** ficou aqui: `geometria.divisor_da_primeira_abertura` é pura e é quem
    arbitra os dois preferidos -- o que sobrou na janela são os dois números e a chamada.

    **1.891 → 1.905 na S-546**, e as catorze são a única coisa que só a janela podia fazer: a fila
    de livros passou a ter chamador. Duas são o `import` e a entrada `"varrer_fila"` na tabela de
    comandos; as outras doze são o método `abrir_fila_de_livros`, que empresta ao diálogo o
    serviço (o modelo sob o lock da S-31), o `BusyRegistry` e a pasta de livros -- os três objetos
    que a janela tem e o módulo da fila não conhece. Baixar isso para `ui/` não era opção: não há
    decisão aqui, há três atributos da janela sendo passados adiante. A alternativa era a `lambda`
    de uma linha na tabela, e ela custaria o teste: um `lambda` não tem nome para o critério de
    aceite citar, e o docstring que diz **por que** o diálogo não é guardado em atributo não teria
    onde morar.

    **1.862 → 1.891 ao juntar as duas pilhas de PRs (#31 sobre o #27)**: os dois lados cresceram
    sozinhos -- a S-523 (motor das preferências) de um lado, o duplo clique e a detecção ao virar a
    página (S-68) do outro -- e a soma é a soma; nenhuma linha foi escrita para a junção além do
    `closeEvent` que agora fecha o motor **e** para o detector.

    **1.832 → 1.862 com a detecção ao virar a página (S-68)**, que o porte tinha deixado no
    botão "Marcar diagramas": sem caixa, o duplo clique não acha nada. As trinta são o pedido ao
    `DeteccaoDeFundo` de `qt/trabalho.py` (`_detectar_ao_fundo`) e a chegada do resultado
    (`_chegou_a_deteccao_de_fundo`), que cai no mesmo `_chegaram_candidatos` do botão. A fila de
    um pedido, a thread e a falha silenciosa ficaram lá, e não aqui.

    **1.776 → 1.832 com o duplo clique no diagrama**, que o leva à sala de estudo. As cinquenta
    e seis são um `connect`, o método que decide (`_estudar_a_caixa`, pela mesma
    `decide_box_click` do clique simples), o que traz a aba (`_levar_ao_estudo`), o pedido
    anotado para quando a página ainda não foi lida (`_estudar_ao_ler`, atendido em
    `_chegaram_itens`) e a espera do clique simples pelo intervalo do duplo (`_leitura_adiada`):
    a leitura tranca o visor, e um segundo aperto num widget desabilitado não chega a ninguém.
    O gesto em si está em `qt/visor.py`, e a decisão de qual caixa ele acerta continua sendo
    `page_overlay.index_at`; o que ficou aqui é o que só a janela sabe -- se a página já foi
    lida, e se há leitura em curso.


    **1.788 → 1.805 na S-523**, e o que subiu é fiação: o motor das preferências chega à sala
    (`analyzer=`), é fechado no `closeEvent` -- um processo, não um widget --, e o serviço nasce com o
    OCR de legenda que as preferências autorizam. A leitura das preferências e a montagem dos dois
    objetos **não** ficaram aqui: moram em `qt/preferencias.py`, sem widget, afirmáveis sem
    `QApplication`. O que sobrou na janela é passar o que ela recebeu a quem o usa, que é o que só
    ela pode fazer.

    **1.776 → 1.780 na S-512**, e as quatro são **uma** linha de fiação mais três de comentário: o
    `connect` entre `painel.posicao_mudou` e `estudo.sync_with_ocr`, que é o fio que o porte do Tk
    cortou. Não há o que baixar para `ui/` aqui -- a decisão de *se* a sala deve seguir é pura e
    mora em `sala_declarada.decidir_sincronia`; o que ficou nesta janela é ligar um painel ao
    outro, que é precisamente o que só ela pode fazer.

    A subida foi cortada pela metade ao escrevê-la: o comentário tinha sete linhas explicando a
    armadilha da pilha de desfazer, e o argumento inteiro mora na `SPEC_ESTUDO_QT.md`. Três linhas
    dizem o que quem lê este arquivo precisa saber e apontam para onde está o resto.

    **1.780 -> 1.788 nas S-518 e S-519**, e as oito são estado indo e voltando do disco: três
    linhas em `_aplicar_estado` (o divisor vertical da sala, e o `board_zoom` que nunca teve
    leitor) e cinco em `_gravar_estado`. **Extrair não era opção** pela mesma razão dos cinco
    blocos acima: as duas metades leem e escrevem `self.estudo`, e a decisão de *quanto* vale cada
    fração já é pura -- `ui/geometria.fracao_de_divisor` e
    `ui/sala_declarada.FRACAO_PADRAO_DO_TABULEIRO`. O que sobra aqui é a ponte entre o `AppState` e
    o widget, que é o que só a janela pode fazer.

    **1.227 → 1.776 na S-506**, e as 549 são o que o corte do Tk tinha deixado sem chamador. Elas
    são a maior subida da história desta catraca, e a razão de ela não ser um acidente é que cada
    bloco tem um dono do outro lado -- nenhum deles é decisão reescrita aqui:

    - **~180 linhas de estado** (`_ler_estado`, `_aplicar_estado`, `_restaurar_arranjo`,
      `_anotar_arranjo`, `_gravar_estado`, `showEvent`): a decisão inteira é de `ui/state.py` e de
      `ui/geometria.py`, que já existiam e não tinham quem os chamasse. O que está aqui é ler
      widget e escrever widget, que é o que não dá para testar fora da janela;
    - **~150 de aparência** (`_pele_atual`, `_densidade_atual`, `_montar_o_cromo`,
      `_remontar_cromo`, `provar_as_peles` e os dois `_escolher_*`): `Ver ▸ Aparência` e
      `Ver ▸ Densidade` eram `lambda: None`, e o cromo que elas montam mora em `qt/fila.py` e
      `qt/fita.py`;
    - **~55 do conjunto de peças**, cuja metade pura é `ui/conjuntos.py` mais `ui/pecas.py`;
    - **~35 do árbitro do `Ctrl+Z`**, cuja regra é `ui/desfazivel.alvo_de_desfazer`;
    - **~35 dos livros recentes**, que saem de `AppState.recentes`.

    O resto é docstring. **Extrair não era opção para nenhum deles**: os cinco blocos leem e
    escrevem widget desta janela -- `self.pdf`, `self.texto`, `self.estudo`, `self.divisor`,
    `self.abas` --, e um módulo que recebesse a janela por parâmetro seria a mesma classe com um
    salto de indireção no meio. É a fronteira que a S-31 fixou, e ela continua onde estava.

    **1.196 → 1.227 na S-506**, e as trinta e uma são a fiação dos cinco botões que voltaram ao
    visualizador: três `connect`, os dois métodos que os atendem (`_leitura_pedida` e
    `_exportacao_mudou`), o `ler_melhor` e o parâmetro de teto em `_opcoes`.

    **Nenhuma delas é widget** -- os cinco botões foram para `qt/painel_do_pdf.py`, que é o painel
    que os desenha. O que ficou aqui é o que só a janela pode fazer: ligar um painel ao serviço e
    ao exportador. `ler_melhor` são duas linhas e não podiam sair: elas são a diferença entre "um
    diagrama" e "todos", que o porte tinha perdido ao apontar os dois comandos para o mesmo
    método.

    **2.317 → 2.327 na S-448**, e as dez são a grade do formulário de Configuração. O saldo é
    melhor do que parece: `_spin_row` **saiu** desta janela -- ele era a segunda implementação de
    uma linha de formulário e virou `campos.linha_de_giro` --, e os dez rótulos que decidem a
    largura da coluna foram para `ui/strings.py`, que é onde mora texto que a pessoa lê. O que
    sobrou aqui são as chamadas, agora com `largura_do_rotulo=coluna` e quebradas em 120 colunas.

    **2.296 → 2.317 na S-445**, e as vinte e uma não decidem nada: são **quatro** botões desta
    janela declarando o papel que já tinham de fato. "Recarregar modelo", "Treinar modelo",
    "Enviar" e "Cancelar" são `NEUTRO`, e passar a escrevê-lo é o que torna a regra cobrável --
    `test_ui_estilos.TodoBotaoDeclaraPapelTests` reprova o próximo botão que nascer sem papel.

    O custo por botão é de cinco linhas porque a chamada não cabe em 120 colunas com o `style=`
    junto, e quebrar é preferível a uma linha de 150. **Extrair não era opção aqui**: os quatro
    são montagem de widget, que é exatamente o que a S-31 deixou nesta janela de propósito.

    **2.090 → 2.092 na Fase 39**, e as onze são as quatro linhas de exportação (`.md`, `.html`,
    `.rtf` e o PDF pesquisável) mais as sete da Fase 38 -- todas entradas em `_comandos`, uma por
    comando do catálogo. A janela continua sem decidir nada sobre texto: ela liga nome a função.

    **2.000 → 2.090 na Fase 37**, e as 109 são o editor de texto chegando à janela. Nenhuma delas
    decide coisa nenhuma sobre texto:

    - **dezessete** são entradas em `_comandos`, uma por comando novo do catálogo (S-240). Elas são
      a amarração nome → função, que é a única coisa deste assunto que precisa dos widgets;
    - **quinze** são `_on_texto` e `_desfazivel`/`_desfaziveis`/`_foco`: o molde de `_on_result`, e
      a escolha de quem desfaz -- que **não** é decidida aqui: a regra mora em `ui/desfazivel.py`, e
      esta janela só pergunta quem tem o foco (S-243);
    - **catorze** são `_interruptores`, que junta a marca de vista do PDF com a de modo bloco da aba
      de texto -- um item de menu sem a marca desenharia estado como se fosse ação;
    - as demais são docstring e comentário, inclusive o da conferência de `conferir_dono` no
      `_bind_shortcuts` (S-244), que é o que faz "declarei e não atendo" levantar na montagem.

    **1.972 → 2.000 na S-234**, e as vinte e oito são o auto-teste passando pelo cromo. Quinze são
    `_provar_as_peles` -- criar a raiz retirada, desistir em silêncio numa máquina sem display, e
    destruí-la no `finally` --, seis são o passo novo no fim do `selftest` com o código de saída
    **5**, e as outras sete são o `import` e o comentário que diz por que o auto-teste é o lugar
    disto: ele já é o roteiro headless que o `CONTRIBUTING` manda usar para dirigir a interface sem
    clicar, e o cromo é justamente onde a Fase 35 acrescentou modos de falha.

    **O laço não está aqui**, e é o que torna a afirmação testável: `degradacao.provar_as_peles`
    recebe uma raiz, então a suíte faz a mesma pergunta com a raiz compartilhada do processo em vez
    de criar uma segunda -- que é o que `tests/tk_root.py` documenta como não confiável no Windows.

    **1.930 → 1.972 na S-232**, e as quarenta e duas são o eixo de densidade chegando à janela.
    Nenhuma delas decide o que "compacta" significa:

    - **catorze** são `_escolher_densidade`, que é a amarração que só este objeto pode fazer -- ele
      tem o `AppState` e o `StringVar`, e é onde mora a diferença entre *não decidi* e *decidi o
      que a pele sugeria*, que é o item inteiro;
    - **nove** estão no `remontar_cromo`: resolver a densidade, sincronizar a variável, passá-la ao
      tema e à fita, e trocar o `padx=10, pady=6` cravados pelo que `tipografia.folgas` devolve;
    - **doze** são a variável e o docstring que explica por que ela guarda a densidade **resolvida**
      enquanto o estado guarda a **escolhida** -- `radiobutton` não sabe marcar "vazio";
    - as **sete** restantes são o `import`, a entrada em `_comandos`, o `escolhas=` do menu, o
      `set` da restauração e o `apply_theme` da abertura, que passou a caber em cinco linhas para
      levar a densidade da pele antes de o disco ser lido.

    **A escala não está aqui**, e é o que faz a subida ser de quarenta e duas e não de duzentas:
    quanto vale cada folga, como ela deriva da fonte do sistema, o fator de cada densidade e o piso
    da altura de linha são de `ui/tipografia.py`, que não importa `tkinter` -- e a resolução
    "ambiente, senão escolha, senão sugestão da pele" é de `ui/pele.py`.

    **1.919 → 1.930 na S-231**, e as onze são a paleta de comandos ligada à janela: o `import`, a
    entrada em `_comandos` e o método de sete linhas que abre a paleta passando o **mesmo** mapa
    que o menu e os atalhos recebem -- que é o que faz "a paleta cobre o catálogo inteiro" ser
    consequência da amarração, e não uma segunda lista.

    **A paleta em si não está aqui**, e é o que faz a subida ser de onze e não de duzentas: o
    filtro, a ordem, o motivo da linha cinza e a janela são `ui/paleta_de_comandos.py`, que não
    conhece esta classe. O filtro é puro e tem os testes dele sem abrir janela nenhuma.

    **1.868 → 1.919 na Fase 34**, e as cinquenta e uma se dividem em três e quarenta e oito.

    As **três** são a S-229: `desfazer`, `refazer` e `limpar_tabuleiro` entrando em `_comandos`,
    uma linha cada, ligando o nome ao `ResultPanel`. A pilha, o teto de cem estados, as sete
    origens de mudança, os dois botões e o motivo de cada um estar cinza são `ui/historico.py` e
    `ui/result_panel.py` -- a janela só amarra os nomes, que é o que o catálogo da S-324 comprou.

    As **quarenta e oito** são a S-230, e elas se pagam por não existirem em outro lugar: a linha
    de escolha do conjunto na Configuração (`_build_piece_set_row`, com os três `Radiobutton` e o
    campo de pasta que `ui/campos.py` valida), a troca em execução (`_escolher_conjunto`, que
    redesenha e grava) e as três linhas que restauram do disco o que estava guardado. **O registro
    de conjuntos e o desenho não estão aqui**: `ui/conjuntos.py` declara os três e `PieceImages`
    os desenha, e nenhum dos dois conhece a janela.

    É a linha do meio do argumento da S-31, e ela continua valendo: o que fica aqui é a **ligação**
    -- qual widget, em que aba, chamando qual nome --, e o que decide alguma coisa desce para
    `ui/`. Quarenta e oito linhas de widget de Configuração são caras, e são a parte deste arquivo
    que a decomposição do `ROADMAP_UI` ainda vai alcançar.

    **1.865 → 1.868 na S-227**, e as três são a terceira pele entrando: o `import`, e o `elif` que
    manda montar a fita na mesma faixa em que a "Foco" monta a fila. A fita inteira -- os quatro
    grupos, o cabeçalho, o botão de ícone com rótulo e a quebra por grupo -- é `ui/fita.py`, que
    não conhece a janela.

    **É a medida do que as S-324 a S-222 compraram**: a primeira pele custou dezesseis linhas
    aqui; a terceira custou três.

    **1.862 → 1.865 na S-226**, e as três são a faixa de abas trocando de peso na pele "Foco":
    o `if` do painel, a linha que aplica o estilo e o comentário que diz por que as sete abas
    continuam lá. Os sete rótulos **não** custaram linha nenhuma: eles já estavam escritos, e o
    que a S-226 fez foi movê-los para `ui/abas.py` e referenciá-los no lugar do literal.

    **1.859 → 1.862 na S-224**, e as três são o cromo escuro chegando à janela: a linha que
    pergunta à pele qual tema aplicar na abertura, e as duas que fazem a mesma pergunta na troca.
    `registrar_estilos` saiu daqui e virou `apply_theme`, que escolhe o tema, reaplica os estilos
    nomeados **e** repinta o que foi pintado fora do `Style`. A paleta inteira -- nove papéis de
    cromo escuro, a fronteira do documento e a separação de `PROBLEMA_TEXTO` -- é `ui/tokens.py`.

    **1.843 → 1.859 na S-223**, e as dezesseis são a pele "Foco" entrando na janela. Três são a faixa
    onde a fila mora -- um `Frame` vazio acima do divisor, que na pele clássica não custa altura
    nenhuma. Seis estão no `remontar_cromo`: descobrir a montagem da pele, esvaziar a faixa,
    desenhar a fila quando for o caso, e passar a montagem adiante. As quatro últimas remontam o
    cromo depois de o disco ser lido -- a janela sobe na clássica porque o menu é montado antes
    de haver estado, e sem isso quem fechou na "Foco" reabriria na clássica.

    As três últimas amarram os comandos que até aqui só existiam como botão -- cancelar
    exportação e os dois de zoom --, e é a trava de `menu.montar` que as cobrou: declarar o item
    sem amarrar a função levanta, e foi o que aconteceu na primeira tentativa.

    **A fila em si é `ui/fila.py`**, que não conhece a janela: ela recebe um pai e o mapa de
    comandos, e sai do catálogo.

    **1.821 → 1.843 na S-222**, e as vinte e duas são o `remontar_cromo` com o docstring que
    explica **o que ele não faz** -- que é a metade cara do item. As quatro linhas de código são
    quatro chamadas: reaplicar os estilos nomeados, esvaziar o cache de ícones, mandar o painel
    de PDF refazer as barras, e refazer a barra de menus. As outras duas são a comparação em
    `_escolher_pele` que evita remontar quando a pele escolhida já é a que está valendo.

    **O trabalho de verdade não está aqui**, e por isso a subida foi de vinte e duas e não de
    duzentas: destruir e refazer as duas barras, devolver o `state` dos seis botões e
    ressincronizar o nome do livro, o zoom e o rótulo de quem estava ligado são tudo de
    `ui/pdf_panel.remontar_cromo`, junto dos widgets que ele mesmo criou.

    **1.808 → 1.821 na S-221**, e as treze são a pele virando estado da janela. Seis são o
    `_escolher_pele`, que é a amarração que só este objeto pode fazer -- ele tem o `AppState` e o
    `StringVar`; três são a variável e o docstring que explica por que ela nasce do ambiente (o
    menu é montado **antes** de o estado ser lido, e é a linha do `_restore_state` que a corrige);
    as quatro restantes são o `import`, a entrada em `_comandos`, o `escolhas=` do menu e o
    `set` da restauração.

    **O registro em si não está aqui**, e é o que faz esta subida ser de treze e não de cinquenta:
    quais peles existem, qual é a padrão, o que fazer com um nome inválido e de onde vem a
    variável de ambiente são todos de `ui/pele.py`, que não importa `tkinter` e tem os seus
    dezesseis testes sem abrir janela.

    **1.800 → 1.808 na S-324**, e as oito são o preço de a linha do conjunto de campo passar a
    tirar o rótulo do catálogo. Nenhuma é lógica: `comandos.rotulo_de_botao("tirar_do_campo")` é
    mais largo que `"Tirar o selecionado"`, e dois botões que cabiam numa linha e em três passaram
    a caber em seis cada. **O import não cresceu** -- `estilos` saiu e `comandos` entrou no lugar,
    porque a ênfase do "Anotar página" também vem do registro agora.

    É uma troca, e ela está registrada dos dois lados: a janela ficou 8 linhas maior e o programa
    ficou com **um** lugar onde se lê o que cada comando é. Enquanto eram três lugares, o mesmo
    `ler_pagina` se chamava "Ler esta página" no menu e "OCR todos diagramas" no botão -- e nada
    comparava os dois. O que deve encolher aqui é `_build_field_row` inteira, que é layout de um
    painel dentro da janela; a S-31 continua sendo esse alvo, e a S-324 não era a hora.

    **1.788 → 1.800 na S-211**, e as 12 são a aba de texto entrando. Nenhuma delas decide nada: o
    `import`, o campo do painel, a chamada do construtor com seis argumentos -- os mesmos seis que
    as outras abas recebem -- e o `tabs.add`. **O que dava para extrair já nasceu extraído**: a aba
    inteira é `ui/texto_panel.py`, e o que ela decide (onde o diagrama entra no texto, o que merece
    destaque, o que vai para o arquivo) é `text/documento.py`, que não importa `tkinter`. Até o
    comentário que explicava a **posição** da aba na barra saiu daqui para o docstring do painel,
    que é onde ele continua verdadeiro se alguém reordenar as abas.


    **1.440 → 1.457 em 2026-08-17**, e a catraca funcionou: ela pegou o próprio crescimento.
    As 17 linhas são da S-144 (o botão "Anotar página" quebrado em cinco linhas para receber
    `style=`) e da S-150 (as duas constantes de largura mínima, com docstring, e a chamada de
    `minsize`). Nenhuma é lógica nova -- são as que a Fase 20 precisava pôr aqui.

    **1.457 → 1.461 na S-148**, e as quatro são as menores que o item admite: duas chamadas de
    `ui/plataforma.py` e o comentário de duas linhas que explica **por que uma vem antes de
    `tk.Tk()`** — que é a decisão inteira do item, e a que se perde primeiro se ninguém a
    escrever aqui. A lógica de DPI e ícone toda mora no módulo novo; o que ficou nesta janela é
    a ordem, e ordem não dá para extrair.

    **1.461 → 1.500 na S-156**, e este é o maior salto desde que a catraca existe. O item é
    "lembrar o arranjo da janela", e arranjo de janela é, por definição, do objeto que **é** a
    janela: a geometria do `root`, a alça do `PanedWindow` e a aba selecionada do `Notebook` não
    existem em lugar nenhum de `ui/`.

    O que dava para extrair foi extraído, e é a maior parte do item: `geometria_de_texto`,
    `geometria_corrigida`, `geometria_a_aplicar`, `geometria_gravavel`, `visivel_em` e
    `fracao_de_divisor` em `ui/geometria.py`, `monitores` em `ui/plataforma.py`, `selecionar_aba`
    em `ui/rolagem.py`, e os três campos em `ui/state.py` -- **nove funções puras contra as 39
    linhas que sobraram aqui**, e as 39 são leitura e escrita de widget, sem decisão nenhuma.

    **1.500 → 1.501 na S-154**, e a linha é a frase que diz por que `LARGURA_MINIMA_ESQUERDA`
    deixou de ser 420. O número em si **encolheu** de responsabilidade: era cravado aqui e agora
    deriva de `gallery_panel.LARGURA_MINIMA_DA_GALERIA`.

    **1.501 → 1.525 na S-167 + S-168**, e as 24 são de duas naturezas. A S-167 põe
    `_atualizar_titulo` -- nove linhas que leem o painel de PDF e chamam
    `strings.titulo_da_janela`; a decisão inteira (o corte pelo meio, a página fora de faixa) é
    de `ui/strings.py`. A S-168 troca `_entry_row` -- que **saiu daqui**, com as cinco linhas
    dele -- por `ui/campos.py`, e deixa `_train_lr`, que é a conversão do texto do campo em
    número. Nenhuma das duas decide nada: quem decide se um caminho existe, se um texto é
    número e onde o nome do livro é cortado são funções puras dos módulos de `ui/`.

    **1.525 → 1.533 na S-163**, e as oito são o rodapé entrando e a barra de status saindo. O
    saldo é enganosamente pequeno: o `ttk.Label` do painel esquerdo saiu (−1), e o que entrou são
    quatro linhas de construção e empacotamento -- as três zonas, a severidade, a expiração e a
    projeção do `BusyRegistry` moram em `ui/rodape.py`, com 11 funções puras. O que ficou aqui é
    **a ordem do `pack`**: o rodapé antes do `PanedWindow`. Ordem de empacotamento é do objeto
    que é a janela, e não dá para extrair -- é a mesma razão da S-148 e da S-156.

    **1.533 → 1.536 na S-164**, e as três são as duas linhas de comentário que dizem por que o
    "nenhum diagrama nesta página" deixou de abrir caixa e a frase que junta a dica à mensagem. O
    item inteiro -- progresso numérico no registro, projeção para a barra, 22 caixas convertidas --
    aconteceu em `ui/busy.py`, `ui/rodape.py` e nos seis painéis; aqui só passou o que o
    `_on_ocr_empty` desta janela dizia.

    **1.536 → 1.595 na S-161**, e é o maior salto desde que a catraca existe -- maior que o da
    S-156. Cinquenta e nove linhas, e 30 delas são **uma tabela**: `_comandos`, o mapa de 26 nomes
    de comando para os métodos desta janela. Ela não decide nada; ela amarra. Quem declara **qual
    tecla** faz o quê é `ui/atalhos.py` (10 linhas de tabela, sem `tkinter`), e quem declara **onde
    cada comando aparece** é `ui/menu.py` (cinco menus, também sem widget). O que não dá para tirar
    daqui é a amarração em si: só este objeto tem os painéis.

    As 29 restantes são `_build_menu` (7), `_livros_recentes` (3), `_abrir_log` (11, com o caso de
    não haver log num checkout) e `_sobre` (3), menos o dicionário literal de atalhos que **saiu**
    (`_bind_shortcuts` tinha 18 linhas e tem 3). Contra isso, a janela ganhou 26 comandos
    alcançáveis por menu e os 10 atalhos escritos num lugar onde alguém os encontra.

    **1.595 → 1.597 na S-165**, e as duas são o import de `ui/legenda.py` e a linha que amarra o
    item "Atalhos de teclado" do menu Ajuda à janela dela. A legenda inteira -- as dez linhas, a
    tipografia monoespaçada da tecla, a nota sobre a guarda de foco -- é do módulo novo, e ela se
    escreve sozinha: percorre `ATALHOS`.

    **1.597 → 1.606 na S-165 (2ª metade)**, e as nove são o tooltip do "Treinar modelo" -- o único
    controle desabilitável que mora nesta janela -- mais `_abrir_legenda`. O motivo escrito é o
    conteúdo do item: sem ele, o botão fica cinza durante o treino e não diz que é por isso.

    **1.606 → 1.642 na S-162**, e as 32 são quase todas `_atualizar_abas`: as contagens das três
    abas que têm uma, lidas dos painéis que as guardam, mais os comentários que explicam por que a
    atualização acontece em três pontos e não num relógio. As outras oito são o
    `enable_traversal()`, a aba inicial e o comentário da nova ordem das abas. A decisão -- o que
    o rótulo mostra, o zero que não vira "(0)", o milhar em pt-BR, o nome sem a contagem -- é de
    `ui/abas.py`, com teste próprio.

    **1.642 → 1.646 na S-119**, e as quatro são a ligação entre as duas abas que passaram a
    dividir uma varredura: `review_sink` na Galeria, `on_scan_book` e `on_cancel_book` na
    Revisão -- mais um comando do menu que **saiu**, porque virou o mesmo gesto do outro. É o
    tipo de linha que só pode morar aqui: nenhuma das duas abas conhece a outra, e quem as liga
    é a janela.

    **1.646 → 1.677 na S-116 (corte 2)**, e as 31 são de dois tipos. `_reload_dataset_panel`
    passou a receber o que foi gravado e a marcá-lo (a aritmética é de `labels.note_saved_diagram`,
    com teste sem janela); e `_reload_confirmed_diagrams` nasceu porque o violeta das caixas
    vinha de carona no `Ctrl+S` — que agora não lê mais nada. As duas são leitura e escrita de
    estado da janela, que é o que não dá para extrair. O que **saiu** desta janela foram 65 ms
    por amostra salva.

    **1.677 → 1.712 na Fase 18**. e elas são as duas guardas do `--selftest` mais o comentário
    que diz por que existem: exercitar o `.exe` recém-construído mostrou que um `.pt` truncado e
    um PDF corrompido saíam os dois com **1 e um traceback em inglês**. onde 1 quer dizer "o
    programa falhou" e quem falhou era um arquivo. Carregar o modelo e abrir o PDF viraram passos
    próprios -- e passo próprio é o que dá para classificar.

    **1.712 → 1.776 na S-177**, e o que ficou aqui é o mínimo do gesto de tirar uma caixa da
    página. O que **saiu**: a regra da remoção é `page_overlay.DroppedBoxes` (casar caixa com
    caixa por IoU, não renumerar o que sobra, ser por página e por livro), as duas frases da
    barra de status são `page_overlay.frase_de_caixa_tirada` e `frase_de_caixas_devolvidas`, e o
    gesto -- botão, botão direito, ausência de seleção -- é `pdf_panel`. O que sobrou são
    `_drop_box` e `restore_dropped_boxes`, que leem o painel, escrevem no registro da sessão e
    mandam repintar: as três coisas que **são** a janela, pela mesma razão que
    `_reload_dataset_panel` ficou na S-116.

    **1.776 → 1.788 na Etapa 1 do `PLANO_OCR_TEXTO`**, e as 12 são o segundo modelo torch da
    janela (S-182). O que **saiu**: a pergunta inteira -- em que dispositivo cada modelo está,
    e por que às vezes não há classificador de caracteres -- é `ui/dispositivos.py`, e o texto
    que o rodapé mostra é `ui/rodape.descricao_dos_dispositivos`. O que ficou são três linhas de
    `acompanhar`, um `import` e a linha do `--selftest` que diz se o `.pt` de caracteres veio
    junto: ler o serviço e a configuração desta janela é o que **é** a janela, pela mesma razão
    que `_reload_dataset_panel` ficou na S-116.

    **2.098 → 2.173 nas Fases 46 a 48**, e as 66 são a sala de estudo chegando ao resto do
    programa (S-280 a S-287). O que **saiu**: os vinte e quatro comandos moram em
    `study_panel.COMANDOS_DA_ABA` e a janela os liga por tabela, como já fazia com os do editor --
    não há um `lambda p: p.promover_variante()` sequer aqui. O que **ficou** são as quatro portas
    por onde o livro entra na sala, e cada uma é a janela sendo a janela: qual recorte a aba
    Resultado tem na memória, o que a aba Texto leu ao lado daquele diagrama, para que página o
    visualizador deve ir, e onde estão os `.pgn` do usuário. Ligar painel a painel é o que só quem
    montou os dois pode fazer, pela mesma razão que `_reload_dataset_panel` ficou na S-116.

    **2.173 → 2.195 nas Fases 49 e 50**, e as 22 são as duas pontas que faltavam à sala: a linha do
    estudo indo para a aba de texto (S-289) e a aba que ela alcança vindo para a frente. O que
    **saiu**: a conversão do estudo em documento é `estudo_saida.py`, o que cada formato faz continua
    sendo de `text/exportacao.py`, e os sete comandos novos chegam pela tabela de sempre. O que
    **ficou** é ligar dois painéis -- que é o que só quem montou os dois pode fazer.

    **2.195 → 2.261 nas Fases 53 a 55**, e as 66 são seis defeitos de perda de trabalho humano sendo
    consertados na única camada que podia consertá-los. O que **saiu**: a leitura do conjunto de
    campo virou `field_draft.diagramas_ja_anotados`, e é lá que mora o docstring que explica por
    que a guarda pergunta ao arquivo e não ao rascunho da tela (S-301); a resposta a "qual
    retângulo está selecionado" virou `pdf_panel.selected_box`, com a explicação junto (S-306).
    O que **ficou** aqui são as duas perguntas que só a janela pode fazer -- ela é quem tem o
    `messagebox` e quem sabe que folha está aberta --, e ligar o visualizador ao conjunto de
    campo, que é o mesmo tipo de costura entre painéis que a S-116 já tinha deixado. As oito
    últimas são a guarda de mapeamento da S-311, o consentimento por endereço da S-319 e o
    sinalizador de ordem da S-322 -- e as três **têm** de morar aqui: quem grava o estado da
    janela é a janela, quem marca o consentimento é quem mostrou a caixa que o pediu, e quem
    sabe se o estado lido já chegou aos widgets é quem os montou. A S-322 é a que mais custa em
    linhas e a que mais paga: sem ela, **nada** do que a S-156, a S-221 e a S-291 prometem
    lembrar sobrevivia a fechar a janela -- o arquivo em disco era reescrito com os padrões de
    fábrica antes de a primeira linha de restauração rodar.

    **2.261 → 2.274 na Fase 57**, e as treze são de dois itens que só a janela podia costurar. A
    S-329 liga o campo de DPI ao visualizador -- **três linhas**, porque a espera pelo fim da
    digitação e a re-rasterização foram para `pdf_panel.observar_dpi`, que é quem sabe que a
    imagem em memória envelheceu. A S-347 guarda a chave do estudo que a sessão anterior deixou
    aberto e a entrega ao painel quando o livro dela abre: quem lê o `AppState` é a janela, e o
    campo `estudo_aberto` existia desde a S-271 sendo gravado e nunca lido.

    **2.274 → 2.291 na Fase 63**, e as dezessete são de cinco itens da janela: o `Esc` do
    diálogo de correção remota (S-395); o docstring de `_focus_result_tab`, que passou a
    explicar por que a seleção é pelo **rótulo** da aba e não pelo painel -- o painel nunca foi
    aba, e o `TclError` disso morria num `logger.debug` (S-397); a contagem das abas refeita
    depois de varrer o livro, que é o gesto que a muda (S-398); e o `StringVar` do conjunto de
    campo, que subiu para o `__init__` porque a linha que o hospedava é refeita a cada troca
    de pele e a escolha do usuário voltava ao primeiro regime da lista (S-399); e a Galeria
    entrando na conferência de `atalhos.conferir_dono`, que é uma linha e é onde ela tinha de
    entrar -- quem confere os donos de ação é quem liga os atalhos (S-400).

    **2.291 → 2.292 na S-421**, e a linha é um comentário: a caixa de erro do OCR passou a
    perguntar **onde** o rastro está em vez de prometer um log que num checkout não existe.

    **2.292 → 2.296 na S-451**, e as quatro ligam o índice de "já salvo" à aba Resultado: uma no
    `import` e três na `lambda` que responde à pergunta que o "Salvar todos" passou a fazer antes
    de gravar a segunda cópia de uma página inteira. A regra é `labels.saved_on_page`, ao lado das
    outras duas funções que leem esse índice; aqui fica só o `self.` de que ela precisa, porque o
    índice é da janela.

    Subir o número é o gesto que o teste existe para exigir: ele não impede crescer, impede
    crescer **sem decidir**."""

    ALVO_ORIGINAL = 600
    """O critério de aceite da S-31, em `docs/SPEC.md`. Fica aqui para não se perder."""

    def _linhas(self) -> int:
        return len(
            (PROJETO / "src" / "chess_diagram_ocr" / "qt" / "janela.py")
            .read_text(encoding="utf-8")
            .splitlines()
        )

    def test_a_janela_nao_volta_a_crescer(self) -> None:
        atual = self._linhas()
        self.assertLessEqual(
            atual,
            self.LIMITE,
            f"`qt/janela.py` passou de {self.LIMITE} para {atual} linhas. O alvo da S-31 é "
            f"{self.ALVO_ORIGINAL}; se o crescimento for deliberado, baixe o que for possível "
            "para `ui/` ou registre o novo placar aqui e no ROADMAP, com o motivo.",
        )

    def test_o_limite_registrado_nao_esta_defasado_para_baixo(self) -> None:
        """Uma catraca que não aperta não é catraca: se o arquivo encolheu, o corte desce junto.

        Sem isto, extrair 400 linhas para `ui/` deixaria a folga de volta e o próximo
        crescimento passaria sem ninguém ver.
        """
        atual = self._linhas()
        self.assertGreater(
            atual + 40,
            self.LIMITE,
            f"`qt/janela.py` caiu para {atual} linhas e o corte ainda é {self.LIMITE}. "
            "Baixe `LIMITE` para o novo valor.",
        )

    def test_o_alvo_original_continua_escrito_na_spec(self) -> None:
        """Se a S-31 for reaberta, é este número que ela persegue -- e ele não pode sumir."""
        spec = (PROJETO / "docs" / "SPEC.md").read_text(encoding="utf-8")
        self.assertIn(f"abaixo de {self.ALVO_ORIGINAL} linhas", spec)


class MetricasDoBundleTests(unittest.TestCase):
    """O numero do bundle e funcao da venv, e o `bundle.json` passou a dizer de qual (S-438).

    **O laco nao fechava.** `packaging/build_windows.py` sobrescreve `docs/metrics/bundle.json`,
    e `tests/test_docs.py` compara esse arquivo com o numero que o README publica -- entao rodar
    o comando que o README manda rodar deixava a arvore suja e a suite vermelha, com um
    `AssertionError: (570, 4039) != (684, 4275)` que nao dizia o que fazer.

    E o par nem era comparavel: o PyInstaller coleta o que esta **instalado**, e os 114 MB de
    diferenca entre aqueles dois builds do mesmo commit eram os extras `onnx` e `ocr` presentes
    numa venv e ausentes na outra.
    """

    @staticmethod
    def _modulo():
        if str(PROJETO / "packaging") not in sys.path:
            sys.path.insert(0, str(PROJETO / "packaging"))
        import build_windows

        return build_windows

    def test_os_extras_declarados_saem_com_os_pacotes_de_cada_um(self) -> None:
        b = self._modulo()
        extras = b._extras_declarados()
        self.assertIn("onnx", extras, "o leitor de vinte linhas perdeu a secao de extras")
        self.assertIn("onnxruntime", extras["onnx"])
        self.assertIn("pyinstaller", extras["packaging"])
        self.assertEqual([], [e for e, pedidos in extras.items() if not pedidos], "extra vazio")

    def test_extras_instalados_e_subconjunto_dos_declarados(self) -> None:
        b = self._modulo()
        declarados = set(b._extras_declarados())
        instalados = set(b.extras_instalados())
        self.assertLessEqual(instalados, declarados)
        self.assertIn("dev", instalados, "a suite roda com o extra `dev`, por definicao")

    def test_o_build_avisa_quando_acabou_de_envelhecer_o_readme(self) -> None:
        b = self._modulo()
        with self.assertLogs(b.logger, level="WARNING") as registro:
            b.conferir_o_readme(1, 1, ["dev", "packaging"])
        mensagem = chr(10).join(registro.output)
        self.assertIn("README.md", mensagem, "o aviso tem de nomear o arquivo a corrigir")
        self.assertIn("dev, packaging", mensagem, "e dizer de que ambiente saiu o numero")

    def test_quando_o_numero_bate_o_build_nao_avisa_nada(self) -> None:
        """Aviso que aparece sempre e ruido, e ruido nao se le."""
        import re as _re

        b = self._modulo()
        texto = (PROJETO / "README.md").read_text(encoding="utf-8")
        achado = _re.search(r"\*\*([\d.]+) MB, ([\d.]+) arquivos\*\*", texto)
        assert achado is not None, "o README perdeu a frase do tamanho do bundle"
        mb = int(achado.group(1).replace(".", ""))
        arquivos = int(achado.group(2).replace(".", ""))

        with patch.object(b.logger, "warning") as aviso:
            b.conferir_o_readme(mb, arquivos, ["dev"])
        aviso.assert_not_called()

    def test_o_campo_extras_entra_no_bundle_json_que_o_build_grava(self) -> None:
        """O arquivo gravado, e nao o texto do modulo.

        `commit` diz de que codigo o bundle saiu, `extras` diz de que ambiente, e sao os dois
        juntos que tornam dois numeros comparaveis. O teste mede o JSON: uma guarda que so
        procura a linha no fonte continua verde se a linha mudar de lugar e parar de rodar.

        `PROJETO` e `SAIDA` vao para uma pasta temporaria -- com copia do `pyproject.toml`,
        de que o leitor de extras depende --, porque o alvo real e `docs/metrics/bundle.json`,
        que o repositorio versiona: um teste nao pode sobrescrever o numero publicado.
        """
        import json
        import shutil

        b = self._modulo()
        with tempfile.TemporaryDirectory() as tmp:
            falso = Path(tmp)
            shutil.copy(PROJETO / "pyproject.toml", falso / "pyproject.toml")
            saida = falso / "dist" / "ChessVisionOFF"
            saida.mkdir(parents=True)
            (saida / "a.bin").write_bytes(b"x" * 16)
            (saida / "b.bin").write_bytes(b"y" * 16)

            with patch.object(b, "PROJETO", falso), patch.object(b, "SAIDA", saida):
                b.gravar_metricas()
                gravado = json.loads((falso / "docs" / "metrics" / "bundle.json").read_text(encoding="utf-8"))

        self.assertEqual(2, gravado["arquivos"])
        self.assertIn("extras", gravado, "o build parou de registrar de que ambiente saiu o numero")
        self.assertIn("dev", gravado["extras"], "a suite roda com o extra `dev`, por definicao")
        self.assertIn("commit", gravado)


class SpecTests(unittest.TestCase):
    """A spec é código que ninguém importa; sem teste, ela apodrece em silêncio."""

    def setUp(self) -> None:
        self.spec = PROJETO / "packaging" / "cvoff.spec"
        if not self.spec.exists():
            self.skipTest("packaging/cvoff.spec não existe neste checkout")
        self.texto = self.spec.read_text(encoding="utf-8")

    def test_o_ponto_de_entrada_e_a_janela(self) -> None:
        """**A linha do `Analysis`, e não o arquivo inteiro.** A prosa deste `.spec` registra o
        que saiu e por quê, e uma busca pelo texto todo acusaria a própria nota do corte."""
        entrada = self.texto.split("Analysis(", 1)[1].split("]", 1)[0]
        self.assertIn("app_pyqt.py", entrada)
        self.assertNotIn("app_tkinter.py", entrada, "o ponto de entrada antigo ficou no `Analysis`")

    def test_o_tema_do_tk_nao_e_mais_coletado(self) -> None:
        """`collect_data_files("ttkbootstrap")` viajava os temas de `ttk`, e não há mais `ttk`.

        Ele saiu do `pyproject.toml` no mesmo corte: um `datas` que colete pacote não declarado
        quebra o build na máquina limpa, e passa na de quem ainda o tem instalado."""
        self.assertNotIn("collect_data_files", self.texto.split("ICONE =", 1)[0])

    def test_o_streamlit_nao_entra_no_bundle(self) -> None:
        """Desde a S-54 ele é exemplo. Empacotar um servidor web num app de desktop, não."""
        excludes = self.texto.split("excludes = [", 1)[1].split("]", 1)[0]
        self.assertIn('"streamlit"', excludes)

    def test_os_dados_do_usuario_nao_viajam_dentro_do_pacote(self) -> None:
        datas = self.texto.split("datas = [", 1)[1].split("]", 1)[0]
        for pasta in ("data", "models", "PDF", "PGN"):
            with self.subTest(pasta=pasta):
                self.assertNotIn(f'"{pasta}"', datas)

    def test_o_comentario_do_console_desligado_nomeia_o_arquivo_que_existe(self) -> None:
        """O comentário já esteve aqui sem ser verdade (S-127). Travá-lo é o que impede repetir."""
        self.assertIn("console=False", self.texto)
        self.assertIn("logs/chessvisionoff.log", self.texto)

    def test_o_modo_e_onedir(self) -> None:
        """`--onefile` extrairia ~700 MB para o temp a cada execução."""
        self.assertIn("COLLECT(", self.texto)
        self.assertIn("exclude_binaries=True", self.texto)

    def test_o_que_nao_e_dependencia_nao_entra_no_bundle(self) -> None:
        """`scipy` e `scikit-image` vêm no ambiente pelo clone da segunda opinião local, e o
        PyInstaller coleta o que **está instalado** -- 95 MB que ninguém declarou (S-387).

        `PyQt6` entrou na lista pela mesma regra (S-500): ele é o extra `qt`, a versão de teste
        da janela, e na máquina de quem o instalou seriam ~150 MB de Qt no `.zip` de quem não
        pediu segunda janela nenhuma."""
        excludes = self.texto.split("excludes = [", 1)[1].split("\n]", 1)[0]
        for pacote in ("scipy", "skimage", "pyarrow"):
            with self.subTest(pacote=pacote):
                self.assertIn(f'"{pacote}"', excludes)

    def test_o_pacote_da_janela_entra_no_varrimento(self) -> None:
        """O inverso do que este teste cobrava até o corte (S-500 → S-506).

        Enquanto a janela era o `app_tkinter.py`, o `collect_submodules` **filtrava**
        `chess_diagram_ocr.qt` para não puxar ~150 MB de Qt para dentro do bundle. Agora `qt/` é
        a janela: um filtro aqui empacotaria um executável sem o pacote que ele importa na
        primeira linha, e a falha só apareceria na máquina do usuário.
        """
        varrimento = self.texto.split("collect_submodules(", 1)[1].split(")", 1)[0]
        self.assertNotIn("chess_diagram_ocr.qt", varrimento)
        self.assertNotIn("filter=", varrimento)

    def test_o_spec_e_lintado(self) -> None:
        """O arquivo tem `# noqa` espalhado, que só faz sentido se alguém estiver lintando --
        e até a S-391 nem `ruff` nem `mypy` o viam, porque os dois olham `.py`."""
        pyproject = (PROJETO / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('extend-include = ["*.spec"]', pyproject)


class DependenciasDoBundleTests(unittest.TestCase):
    """O que é obrigatório viaja dentro do `.exe`; o que só o teste usa, não (S-386)."""

    def setUp(self) -> None:
        self.pyproject = (PROJETO / "pyproject.toml").read_text(encoding="utf-8")
        self.obrigatorias = self.pyproject.split("dependencies = [", 1)[1].split("\n]", 1)[0]

    def test_o_pandas_nao_e_dependencia_obrigatoria(self) -> None:
        self.assertNotIn('"pandas', self.obrigatorias)

    def test_o_pandas_continua_disponivel_para_o_teste(self) -> None:
        """Quatro arquivos de teste o usam como segunda régua do CSV de rótulos."""
        dev = self.pyproject.split("dev = [", 1)[1].split("\n]", 1)[0]
        self.assertIn('"pandas', dev)

    def test_nenhum_modulo_de_producao_importa_pandas(self) -> None:
        """A guarda que impede a dependência de voltar por uma linha de import."""
        raiz = PROJETO / "src" / "chess_diagram_ocr"
        culpados = [
            caminho.relative_to(PROJETO).as_posix()
            for caminho in varredura.fontes(raiz, recursivo=True, piso=300)
            if "import pandas" in caminho.read_text(encoding="utf-8")
        ]
        self.assertEqual(culpados, [])


class ModelosAoLadoDoExecutavelTests(unittest.TestCase):
    """O build leva os três modelos para `models/`, e diz o que falta sem cada um (S-388).

    O motor `glifo` precisa dos pesos **e** do `char_meta.json` -- `carregar_classificador` acha
    o `.pt` ao lado do metadado --, e o build copiava só o de peças: no `.exe`, a aba Texto
    oferecia um motor que nunca subia.
    """

    def test_os_tres_modelos_estao_declarados(self) -> None:
        import importlib.util

        caminho = PROJETO / "packaging" / "build_windows.py"
        spec = importlib.util.spec_from_file_location("build_windows_teste", caminho)
        assert spec is not None and spec.loader is not None
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)

        nomes = [nome for nome, _motivo in modulo.MODELOS_QUE_ACOMPANHAM]

        self.assertEqual(nomes, ["piece_classifier.pt", "char_classifier.pt", "char_meta.json"])
        for _nome, motivo in modulo.MODELOS_QUE_ACOMPANHAM:
            self.assertGreater(len(motivo), 20, "cada ausência diz a consequência dela")


class FilhoLeveTests(unittest.TestCase):
    """O processo-filho da varredura não reexecuta o programa que o criou (S-141).

    **O que estava em jogo, medido nesta máquina:** reimportar `app_tkinter.py` como
    `__mp_main__` custa **3,14 s e 2.212 módulos** -- `torch`, `cv2`, `PIL` e os seis painéis
    da interface --, e o filho não usa nenhum deles: ele lê PGN e reproduz lances. Com dez
    processos são ~31 s de CPU e ~2,3 GB jogados fora no arranque de cada varredura.

    O teste roda um script de verdade em subprocesso porque **é o único jeito de ver o que o
    filho faz**: dentro do pytest o `__main__` é o do pytest, e a pergunta desapareceria.
    """

    ROTEIRO = '''
import multiprocessing as mp, os, sys, pathlib
sys.path.insert(0, {src!r})

# O rastro: cada execucao deste arquivo acrescenta uma linha. O pai poe uma; um filho que
# reimporte o `__main__` poe outra. E o **peso**: o que a janela de verdade importa.
pathlib.Path({rastro!r}).open("a", encoding="utf-8").write("uma\\n")
import numpy, chess  # noqa: F401  -- os dois mais caros que este ambiente tem sempre

def main():
    mp.freeze_support()
    from chess_diagram_ocr.games_db import scan_by_positions
    tabuleiro = chess.Board()
    for lance in ("e4", "e5", "f4"):
        tabuleiro.push_san(lance)
    achado = scan_by_positions([pathlib.Path({base!r})], {{tabuleiro.board_fen()}}, workers=2)
    print("casamentos:", achado.counts.get(tabuleiro.board_fen(), 0))

if __name__ == "__main__":
    main()
'''

    def _roda(self, pasta: Path) -> tuple[int, str]:

        base = pasta / "base.pgn"
        base.write_text(
            '[Event "x"]\n[White "Anderssen"]\n[Black "Kieseritzky"]\n\n1. e4 e5 2. f4 *\n' * 400,
            encoding="utf-8",
        )
        rastro = pasta / "rastro.txt"
        roteiro = pasta / "varre.py"
        roteiro.write_text(
            self.ROTEIRO.format(
                src=str(PROJETO / "src"), rastro=str(rastro), base=str(base)
            ),
            encoding="utf-8",
        )
        # O ambiente é o de `tests/subprocesso.py`, e não o `sys.path` escrito dentro do
        # roteiro (S-419): quatro testes lançavam subprocesso de quatro jeitos, e num
        # worktree três deles importavam o pacote do checkout errado.
        concluido = rodar_roteiro(roteiro)
        self.assertEqual(concluido.returncode, 0, concluido.stderr)
        return len(rastro.read_text(encoding="utf-8").splitlines()), concluido.stdout

    def test_o_filho_nao_reexecuta_o_script_do_pai(self) -> None:
        """**O item.** Uma linha no rastro é o pai; três seriam o pai mais os dois filhos."""

        with tempfile.TemporaryDirectory() as pasta:
            execucoes, saida = self._roda(Path(pasta))
        self.assertEqual(execucoes, 1, "só o pai executou o script; os filhos arrancaram nus")
        # As 400 copias da mesma partida, achadas pelos dois processos e fundidas: a economia
        # nao pode ter custado resposta, que e a outra metade do criterio de aceite.
        self.assertIn("casamentos: 400", saida, "e a varredura respondeu a mesma coisa")

    def test_a_supressao_diz_se_aconteceu_e_devolve_o_main_no_fim(self) -> None:
        """Um `pass` silencioso passaria por uma economia que não existiu."""
        from chess_diagram_ocr.games_db import _filho_sem_o_main_do_pai

        principal = sys.modules["__main__"]
        antes = getattr(principal, "__file__", None)
        with _filho_sem_o_main_do_pai() as suprimiu:
            self.assertEqual(suprimiu, antes is not None)
            self.assertFalse(hasattr(principal, "__file__"))
        self.assertEqual(getattr(principal, "__file__", None), antes, "o pai fica como estava")

    def test_num_bundle_congelado_a_supressao_nao_roda(self) -> None:
        """Ali quem intercepta o filho é o `freeze_support` (S-55), e o caminho é outro."""
        from chess_diagram_ocr.games_db import _filho_sem_o_main_do_pai

        with patch.object(sys, "frozen", True, create=True):
            with _filho_sem_o_main_do_pai() as suprimiu:
                self.assertFalse(suprimiu)
                self.assertTrue(hasattr(sys.modules["__main__"], "__file__"))


if __name__ == "__main__":
    unittest.main()
