# Arquitetura — ChessVisionOFF_Puro

Como uma página de PDF vira uma FEN, e onde cada decisão mora. Para o *porquê* de cada
escolha, [ROADMAP.md](ROADMAP.md); para os números, [BASELINE.md](BASELINE.md) e
[EXPERIMENTS.md](EXPERIMENTS.md).

---

## A regra que organiza tudo

**Nenhuma lógica de reconhecimento vive numa interface.** `app_pyqt.py` é apresentação: lê
widgets, chama o serviço, desenha o resultado. Isso não é gosto arquitetural — é consequência
de um defeito medido. Até a Fase 6 havia **duas** telas, e cada uma implementava o pipeline de
forma independente: cinco entregas das Fases 2 e 3 nunca chegaram ao Streamlit sem que nada
acusasse.

A segunda tela saiu na S-54 e virou exemplo em `examples/`; na S-137 o `streamlit` deixou de
ser dependência obrigatória. **A regra sobreviveu à tela que a motivou**, e é o que permite
testar o pipeline sem abrir janela nenhuma.

O corolário prático: **o que dá para testar não fica na janela.**

---

## O caminho de uma página

```
PDF ──► pdf_io.render_pdf_page ──► imagem RGB da página
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
        detection/embedded.py                      board_detection.py
        (imagem embutida do PDF)                   (contorno, OpenCV)
                    └───────────────────┬───────────────────┘
                                        ▼
                            detection/hybrid.py  (S-12)
                    bbox localiza · contorno alinha · um recorte por candidato
                                        │
                                        ▼
                          inference.predict_with_orientation  (S-13)
                     lê a 0° e a 180°, escolhe por legalidade → confiança → peões
                                        │
                                        ▼
                            inference.board_probabilities
                        64 casas → matriz (64, 13) de probabilidades
                                        │
                                        ▼
                                 decode.py  (S-11)
                  argmax sujeito às regras: 1 rei de cada cor, ≤8 peões,
                  nada na 1ª/8ª fila. Reescreve no máximo 6 casas.
                                        │
                    ┌───────────────────┴───────────────────┐
                    ▼                                       ▼
            pdf_text.py  (S-16)                    semantics.py  (S-17)
       legenda ao lado do diagrama            "quem não joga não pode estar
       → lado a jogar, nº, jogadores           em xeque" → lado a jogar
                    └───────────────────┬───────────────────┘
                                        ▼
                            fen_utils.check_position  (S-05)
                     legal · ilegal por turno · ilegal fatal (três estados)
                                        │
                                        ▼
                     service.RecognizedDiagram  ── o que a UI recebe
```

Da FEN em diante o caminho se divide em três, e todos partem do mesmo `RecognizedDiagram`:

| destino | módulo | gate |
|---|---|---|
| PGN do livro | `pdf_to_pgn.py` | S-15: ilegal ou confiança baixa vai para `.review.pgn` |
| dataset de treino | `service.save_sample` → `dataset.py` | posição fatalmente ilegal é recusada |
| fila de revisão | `review_queue.py` | S-22: ordena por valor de informação |

---

## Os módulos, por responsabilidade

### O pipeline (`src/chess_diagram_ocr/`)

| módulo | responsabilidade |
|---|---|
| `service.py` | **A fachada.** `OcrService` orquestra o pipeline; `RecognizedDiagram` é o que sai. Modelo carregado uma vez, sob lock. |
| `board_detection.py` | Acha tabuleiros por contorno e faz o warp de perspectiva. |
| `detection/` | Detector híbrido: imagem embutida do PDF localiza, contorno alinha. O recorte é aparado pela grade, ou pela **moldura impressa** quando não há grade desenhada (S-64). |
| `inference.py` | Carrega o modelo e prevê as 64 casas, nas duas orientações. Quem **decide** é o `orientation.py`. |
| `orientation.py` | A cascata de regras que escolhe a orientação (S-48). A ordem é a decisão, e `explain()` diz o que cada regra falou. |
| `decode.py` | Decodificação sujeita às regras do xadrez. |
| `semantics.py` | Lado a jogar e direitos de roque, deduzidos da posição. |
| `pdf_io.py` | Abrir, contar e renderizar página. `OpenPdf` é o empréstimo da S-61: uma varredura abre o documento **uma vez** e o passa adiante, em vez de três aberturas por página. |
| `djvu_bzz.py` | O decodificador BZZ, só para ler os nomes do `DIRM`, que a `djvu-rs` não expõe. O conteúdo de página fica com ela. |
| `djvu_io.py` | O livro em DjVu vira um PDF guardado em `data/djvu_convertidos/`, na primeira abertura. `pdf_io` pede o caminho aqui, e quem chamou continua com o do `.djvu`. |
| `pdf_text.py` | Legenda e metadados da camada de texto do PDF. |
| `ocr.py` | Motor de OCR opcional e plugável (S-42). Sem o extra, `build_recognizer` devolve `None`. |
| `ocr_caption.py` | Lê **a faixa em volta do diagrama**, não a página, e devolve a mesma `TextLine` da S-16 (S-43). A faixa de cabeçalho tem altura própria (`SCOPE_BAND`), porque a de descarte cortava a linha ao meio. |
| `side_survey.py` | Conta de onde veio o lado a jogar, livro a livro — o critério de saída da Fase 8, medido por `cvoff-sides`. |
| `detection_census.py` | Conta o que o **detector aceita**, livro a livro, e faz o diff contra a corrida anterior (`cvoff-census`, S-82). Sem modelo e sem rótulo humano: é distribuição, não acurácia. Existe porque `cvoff-eval` e `cvoff-field` medem leitura e são cegos a um recorte que nunca deveria ter existido. |
| `fen_utils.py` | Sintaxe **e** legalidade — duas coisas distintas, ver o README. |
| `pdf_to_pgn.py` | Varredura de um livro, gate de exportação, checkpoint parcial. |
| `batch.py` | Varredura da biblioteca inteira, com relatório consolidado. |
| `review_queue.py` | Fila ordenada por valor de informação. |
| `labels.py` | **A porta única do `labels.csv`** (S-51): esquema, leitura, escrita atômica, transação. |
| `provenance.py` | Recupera de que livro e página veio cada amostra órfã, por hash perceptual (S-52). |
| `dataset.py` · `splits.py` · `audit.py` | Dados de treino: leitura, partição estável, auditoria. |
| `training.py` · `model.py` · `checkpoint.py` | Treino, arquitetura e persistência. `Trainer` roda em etapas nomeadas e `BestEpochPolicy` decide sozinha quando gravar (S-47). `ArchConfig` ganhou os canais de coordenada e a cabeça por tabuleiro (S-62); os dois mudam a `arch_version`, e um checkpoint de um não carrega no outro. |
| `calibration.py` · `evaluation.py` · `experiments.py` | Medição. |
| `engine.py` | Motor UCI opcional (Stockfish). |
| `suite_vizinha.py` | Põe a suíte Caïssa do checkout ao lado no caminho da janela (`CVOFF_SUITE_DIR` aponta outra; vazia desliga). |
| `posicoes_do_livro.py` · `mesmo_lugar.py` | As posições salvas sem a suíte ao alcance, guardadas até a exportação do livro; e quando duas caixas da página são o mesmo diagrama. |
| `net_correction.py` · `settings.py` | Segunda opinião externa, e a configuração que a autoriza. |
| `atomic_io.py` | Escrita que não deixa arquivo pela metade. |

### O texto da página (`src/chess_diagram_ocr/text/`)

**O pacote tinha cinquenta módulos, e este documento não os citava** (S-410). O pacote nasceu na Fase 25 e cresceu
por sete fases; descrever a arquitetura deste projeto sem ele é descrever um terço do código como
se não existisse — e é o mesmo modo de falha que a S-135 mediu nos números: o documento envelhece
onde ninguém o lê contra o disco.

**A fronteira que organiza o pacote é a mesma do resto**: quem lê pixel não sabe o que é uma
palavra, e quem monta parágrafo não sabe o que é um pixel.

| módulo | responsabilidade |
|---|---|
| `leitor.py` | **A fachada.** `ler_pagina` faz a página inteira: linhas, colunas, blocos e a montagem. É quem chama todo o resto, e o único que a interface e os CLIs importam. |
| `boxes.py` · `linhas.py` · `colunas.py` | Da imagem para a geometria: caixas de caractere, a linha que as reúne e a coluna que as linhas formam. |
| `modelo.py` · `classes.py` · `recognizer.py` | O classificador de caractere: os pesos pinados ao `char_meta.json`, as 314 classes e o leitor de faixa. |
| `leitura_de_linha.py` · `colados.py` · `empilhados.py` | Ler a linha em vez do caractere (S-188), separar glifo colado (S-186; o `ch` que sai `c6`, em `par_largo`; o `es` que sai `6`, em `algarismo_largo`) e desempilhar o que a binarização juntou. |
| `dicionario.py` · `lexico.py` | O léxico que **desempata** entre os candidatos do modelo, e nunca aproxima da palavra mais parecida (S-209). |
| `caixa_alta.py` · `traco.py` · `italico.py` · `negrito.py` · `numero.py` · `notacao.py` | As correções que dependem do que a letra **é**: altura, proporção, pendor, peso da fonte, dígito e lance. |
| `paragrafos.py` · `grade.py` · `tabela.py` | O que a página tem além de prosa: parágrafo, grade de exercício e tabela. O texto girado (S-197) não é lido na página: a decisão de ângulo mora no `cli/texto_vertical.py`, que a mede (S-855). |
| `camada.py` · `pdf_pesquisavel.py` | A camada de texto do próprio PDF — como referência (S-194) e como saída invisível sobre a página (S-210). |
| `documento.py` · `exportacao.py` · `rico.py` | O documento do editor: o `.cvtxt`, o HTML e o texto com formato. |
| `busca.py` · `paleta.py` · `semelhanca.py` | Achar no texto, colorir por confiança e "aplicar a todos os semelhantes" (S-213). |
| `treino.py` · `dataset.py` · `coleta.py` · `dedupe.py` · `conflitos.py` · `procedencia.py` | A base de caractere: coletar, inventariar, treinar, e o que fazer com a mesma imagem sob dois rótulos (S-202). |
| `custo.py` · `transcricao.py` · `calibracao.py` | Quanto o texto custa por página (S-215), a transcrição humana de referência (S-183) e a calibração do classificador. |
| `binarizacao.py` | Separar tinta de papel numa página escaneada, decidindo pelo resultado e não pelo histograma (S-184). |
| `trama.py` | Texto sobre trama de meio-tom, e o bloco que engoliu a tabela (S-196, S-199). |
| `negativo.py` | Texto impresso em negativo: branco sobre tarja preta ou colorida (S-195). |
| `faixas.py` | Texto claro sobre faixa preta: achar a faixa e devolvê-la como tinta sobre papel (S-599). |
| `folha_da_camada.py` | A folha do PDF extraída uma vez por leitura, e a vizinha uma vez por varredura (S-851). |
| `moldura.py` | A moldura que envolve a folha, e por que ela apagava a folha inteira (S-711). |
| `gigantes.py` | A caixa alta demais para ser letra, que intercalava a coluna inteira (S-712). |
| `marca_fina.py` | Apóstrofo ou vírgula, decidido pela posição na linha (S-211). |
| `duas_linhas.py` | O box que engoliu duas linhas (S-198). |
| `pagina.py` | A ordem em que a página se lê (S-193). |
| `regioes.py` | Até onde a coluna vale, medido na imagem (S-507). |
| `quadros.py` | O quadro de largura inteira que cruza a calha com muitas bandas (S-583). |
| `lado.py` | O lado a jogar lido pelo classificador deste projeto, e não por motor de fora (S-207). |
| `aumento.py` | O aumento de dados dirigido ao glifo de livro (S-204). |
| `onnx_glifos.py` | O classificador de caractere exportado para ONNX, com o metadado ao lado (a S-30 para o texto). |
| `estilo.py` | O estilo da palavra pela imagem: o conjunto rotulado, o classificador e o portão (S-661 a S-663). |
| `fila.py` | A fila de revisão de caractere, ordenada por valor de informação (S-212). |
| `correcao.py` | A correção humana: o que a pessoa mudou, e sobre que leitura (S-239). |
| `sugestao.py` | As sugestões do léxico para uma palavra marcada, ordenadas pelo que o OCR erra (S-657). |
| `arquivo.py` | O arquivo do editor: o que se grava para poder voltar (S-238). |
| `rascunho.py` | O rascunho automático da aba de texto, e a recuperação depois do fechamento (S-255). |
| `caderno.py` | O caderno do livro: cada folha corrigida num arquivo, guardada sem pergunta e nunca podada (S-610). |
| `caderno_na_suite.py` | O caderno do livro no EPUB/DOCX da suíte: as folhas corrigidas, num formato que a suíte lê (R7). |
| `leitor_de_linha.py` | O contrato do segundo leitor, `LeitorDeLinha`: quem lê as linhas que o glifo achou (S-720). |
| `tesseract.py` | O executor do Tesseract: um processo por folha, sem console, sem órfão e sem calar erro (S-720). |
| `camada_prosa.py` | A prosa da camada, nos livros em que a camada é a tinta (S-716). |
| `fusao.py` | A prosa de um leitor e a notação de outro: o roteador de tokens (S-716 a S-718). |
| `guarda_de_leitura.py` | A folha que saiu vazia avisa: a densidade de leitura (S-710). |
| `admissao.py` | A admissão de folha ao ouro sem rodar OCR nenhum: a camada só é referência quando é a tinta (S-702). |
| `ouro.py` | O ouro da régua da prosa: que livros e que folhas medem, e em que split (S-702). |
| `a_redondo.py` | O `a` de um andar só, lido `o` (`ouf`, `Schworz`): a haste escurece os cantos da direita. |
| `t_reto.py` | O `t` em cruz, lido `f`, `✝` ou `+` (`haf`, `da✝a`): não tem o gancho do `f` no alto. |
| `eszett.py` | O `ß` do alemão, que o modelo não tem entre as classes: `daB`, `läBt`, `Wei0`. |
| `z_dois.py` | O `z` lido `2` (`schwar2e`, `2um`): tem a altura do `x`, e o algarismo é mais alto. |
| `pedaco_cortado.py` | O `ch` ligado que sai `di` sem pingo (`Sdiwarz`, `dodi`) e a minúscula que ficou com a altura da maiúscula vizinha (`SChwan`): o vazio em cima do pedaço cortado. |
| `n_largo.py` | O `rz`, o `rs`, o `ra` e o `m` lidos `n` (`Schwan`, `joueun`, `un`): caixa de uma altura-de-x e meia não é `n`. |
| `s_oito.py` | O `s`, o `a` e o `S` lidos `8` (`8ich`, `h8t`, `8f3`): a altura do `x`, ou a hesitação do modelo no começo da palavra. |
| `algarismo_descido.py` | O `g` lido `8` ou `9`, e o `o` com a perna do vizinho (`Krie8e`, `imp9rtant`): algarismo não desce da linha. |
| `casa_baixa.py` | O par colado que sai casa do tabuleiro (`dif8er` por `dieser`, `Schwaf2`): tem a altura do `x`, e a casa, a do algarismo. |
| `trema.py` | O trema do alemão contado na imagem: dois pontos em cima da vogal (`Kõnig`, `K6nig`, `wahrend`). |
| `acento.py` | Til contra trema, circunflexo contra agudo: a letra certa com o acento errado (S-735). |
| `arbitro.py` | O árbitro de notação: a gramática, a continuidade e a legalidade decidem o lance disputado (S-729, S-743). |
| `bancada_prosa.py` | A bancada da régua da prosa: uma folha, a referência montada, e cada motor lendo a mesma imagem (S-706, S-713). |
| `cache_texto.py` | A leitura do Tesseract guardada: quem relê uma folha não paga o processo de novo (S-725). |
| `confianca_palavra.py` | Quanto vale cada palavra da linha fundida: a confiança calibrada por domínio (S-760). |
| `correcao_no_livro.py` | Corrigir uma vez, corrigir no livro inteiro: as palavras do livro e a troca em todas as folhas do caderno (S-766). |
| `dado_corrigido.py` | A correção humana como dado, sem contaminar nada (S-762). |
| `degradacao.py` | Escaneamento simulado de uma folha digital, sem mexer na geometria (S-704). |
| `espacado.py` | O texto espaçado (*gesperrt*), que é ênfase e não são letras soltas (S-744). |
| `figurina_em_palavra.py` | As letras coladas que saíam figurina dentro de palavra: `s♔warz` por `schwarz`, `♔ith` por `with`. |
| `fronteira.py` | O espaço que o vão entre as caixas não mostra, e o léxico como árbitro dele (S-732). |
| `ligadura.py` | A ligadura sem o `1` a mais (S-733): `first` saía `fi1rst`, `flee` saía `f1ee`, e `This`, `TThis`. |
| `lingua.py` | A língua do livro: detectada pelas palavras funcionais das primeiras folhas lidas, e a escolhida à mão vence (S-723). |
| `monitor_prosa.py` | O monitor da prosa sem referência: os sinais, o alarme que a medição deixou, e a folha-canário (S-763). |
| `palavras_curtas.py` | As palavras curtas que o léxico não tem de propósito, para quem precisa delas (S-732, S-735). |
| `poeira.py` | A poeira que estica a linha (S-714). |
| `vizinhas.py` | O recorte da linha sem a letra da margem e sem o pedaço das linhas vizinhas (S-773). |
| `prata.py` | A prata da régua da prosa: scans reais com camada de terceiro, que **só ordenam** motores (S-705). |
| `regua_prosa.py` | A régua da prosa: quanto um leitor erra no texto que não é lance nem avaliação (S-700, S-701). |
| `relatorio_prosa.py` | O relatório da régua da prosa: agrega os registros de folha, sem texto de livro nenhum (S-706, S-705, S-713). |
| `scan_ouro.py` | O scan-ouro: que folhas escaneadas recebem verdade humana, e em que split (S-703). |
| `traco_vertical.py` | Traço vertical contra ponto, decidido pela **geometria da caixa** (S-730). |
| `transcricao_scan.py` | A transcrição do scan-ouro: a verdade humana, às cegas, fora do repositório (S-703). |

A tabela tem todo módulo de `text/`, e `tests/test_docs.py` reprova o que entrar sem linha (S-832):
a prosa dizia "os outros doze" e não dizia o que cada um faz, e a primeira entrega das Fases 100 a
107 inteira -- `fusao`, `tesseract`, `leitor_de_linha`, `guarda_de_leitura`, `admissao`, `camada_prosa`,
`caderno_na_suite` -- entrou sem ser citada.

### A interface (`src/chess_diagram_ocr/qt/`)

A janela é PyQt6 desde 2026-08-31 (S-506). `app_pyqt.py` é a entrada; `qt/janela.py` monta as abas
ao lado do visualizador, liga sinal a sinal e traduz widget em parâmetro do serviço -- e **nada
mais**. O que um painel decide sozinho mora em `ui/`, que não importa toolkit nenhum, e é essa
divisão, não o toolkit, que este documento descreve.

| módulo (`qt/`) | responsabilidade |
|---|---|
| `janela.py` | Monta as abas, liga uma à outra, soma as três tabelas de comandos e lembra a sessão por `ui/state.py`. Está na catraca de linhas de `tests/test_packaging.py`. |
| `preferencias.py` | O que a janela monta de `data/settings.json` antes de existir: o serviço com o OCR de legenda, e o motor de análise (S-523). Sem widget. |
| `painel_do_pdf.py` · `visor.py` | O lado direito: o PDF, a navegação, a seleção, e a página com os diagramas marcados por cima. A roda e o zoom são de `ui/viewport.py`; onde as caixas estão e o que um clique nelas significa, de `ui/page_overlay.py`. |
| `painel_de_resultado.py` · `tabuleiro_editavel.py` · `tabuleiro.py` | O editor de diagramas reconhecidos: o tabuleiro que se corrige por clique, arrasto e pincel, a FEN, a legalidade e a gravação. O estado é de `ui/editor_model.py` e `ui/board_model.py`; o desenho puro, de `ui/desenho_do_tabuleiro.py`. |
| `painel_de_estudo.py` · `tabuleiro_de_jogo.py` | A sala de estudo: um estudo por diagrama, árvore de variantes, anotação, motor, e o tabuleiro em que se joga (Fases 43 a 50 e 73 a 77). |
| `sala_motor.py` · `sala_partidas.py` · `sala_treino.py` · `sala_leiaute.py` | As partes da sala de estudo com estado próprio (S-866): o motor (avaliação, partida inteira, opções), as perguntas à base de partidas e o índice, o treino com o placar, as táticas e a agenda, e a repartição das alças com a régua do tabuleiro (S-551). O painel as compõe e delega os comandos do catálogo. |
| `sala_lista.py` · `sala_cabecalho.py` · `sala_coluna.py` · `sala_arquivos.py` | Os widgets e as funções da sala de estudo (S-866): a lista de lances com as variantes dobráveis, o cabeçalho da partida e o formulário dele, a faixa de navegação e a miniatura do diagrama, e o estudo que entra e sai -- colar, abrir e salvar PGN, exportar e imprimir. |
| `painel_de_revisao.py` · `painel_do_dataset.py` · `painel_da_galeria.py` · `painel_de_texto.py` | As abas de Revisão, Dataset, Galeria e Texto. |
| `texto_espelho.py` · `texto_leitura.py` · `texto_caderno.py` · `texto_miniaturas.py` | As partes da aba Texto com estado próprio (S-865): o documento desenhado no editor com a digitação de volta e a pilha do desfazer, as tarefas (a leitura da folha, as exportações, a volta da Revisão e a folha rasterizada ao fundo), o caderno do livro com o rascunho, o `.cvtxt` e a mesa, e os diagramas no texto com a miniatura, a dica e o menu. O painel as compõe e delega os comandos do catálogo. |
| `texto_correcao.py` · `texto_vista.py` · `texto_ferramentas.py` | As outras três partes da aba Texto (S-865): o léxico, o pincel, a busca (`JanelaDeBusca`), a paleta de símbolos e o painel de navegação; o zoom, a letra, o modo foco e a barra de estado; e o formato do trecho com os controles da fita que o aplicam. |
| `menu.py` · `fita.py` · `fila.py` · `barra.py` · `paleta.py` · `atalhos.py` | O menu, as duas peles de cromo (fita e fila), a barra que quebra em vez de cortar, a paleta de comandos e os atalhos -- gerados de `ui/comandos.py` e `ui/atalhos.py`, nunca reescritos. |
| `tema.py` · `icones.py` · `dica.py` · `legenda.py` | A folha de estilo (os papéis de `ui/tokens.py` virando QSS), os ícones vetoriais, a dica do controle desabilitado e a legenda de atalhos. |
| `exportador.py` · `dialogos.py` · `trabalho.py` · `campo.py` | A exportação do livro para PGN, os quatro diálogos, o trabalho pesado fora da linha de eventos, e a anotação do conjunto de campo. |
| `rodape.py` · `tabela.py` · `imagens.py` · `texto_formato.py` · `plataforma.py` | O rodapé, a tabela das mesmas `Coluna`, a ponte `numpy` → `QImage`, os atributos do texto rico virando formato do Qt, e o DPI antes de a janela existir. |
| `abas_da_suite.py` | As abas emprestadas da suíte (Rotulagem, Revisão de texto) como donas de comandos (OCR_UI ciclo 2, C8). |
| `acessibilidade.py` | Dá nome acessível a todo controle que ainda não tem um (F9); as regras são de `ui/nomes_acessiveis.py`. |
| `analise_da_partida.py` | A partida inteira pelo motor, com barra, Cancelar e o gráfico do resultado (S-537). |
| `areas_de_trabalho.py` | A faixa de abas: a aba `Livro` e as do acervo (OCR_UI passo 17). |
| `arvore_de_aberturas.py` | A janela da árvore de aberturas: a tabela, a barra de resultado e o clique que anda (S-535). |
| `barra_da_sala.py` | A barra da sala de estudo: a fila de `qt/barra.py` com a tabela de `ui/barra_da_sala.py` (S-527). |
| `busca_de_partidas.py` | O diálogo que pergunta à base por jogador, torneio, ano, Elo, resultado e ECO (S-533). |
| `decisoes_de_diagrama.py` | O gancho que leva a correção feita na janela ao livro, gravando a decisão (OCR_UI ciclo 2, A3). |
| `desenho_de_marcas.py` | Como uma marca de diagrama aparece: no tabuleiro, no ícone da paleta e sobre o recorte. |
| `dialogo_de_configuracoes.py` | *Ferramentas ▸ Configurações…*: a janela que grava `data/settings.json`, sobre `ui/configuracoes.py`. |
| `disposicao_de_mesa.py` | A disposição de mesa: o divisor com os lados trocados (S-640/S-645). |
| `escala.py` | Aplica a escala tipográfica de `ui/tipografia.py` à janela inteira (F9-C2). |
| `exportador_de_livro.py` | *Exportar o livro para EPUB…* / *…para DOCX…*: a exportação da suíte, nesta janela. |
| `fila_de_livros.py` | A fila de PDFs varrida de dentro da janela, com barra por livro e Cancelar (S-546). |
| `fita_do_texto.py` | A fita da aba Texto: as abas e os grupos de `ui/fita_do_texto.py`, desenhados (S-650, S-652). |
| `foco_a_vista.py` | O controle que recebe o foco numa rolagem fica à vista inteiro, também quando o foco vem de fora. |
| `importador_de_imagens.py` | *Importar imagens*: diagramas de fora do programa para o dataset de treino. |
| `importador_de_livro.py` | *Importar o livro*: a importação da suíte nesta janela, com o trilho de páginas como destino. |
| `impressao_do_estudo.py` | O estudo impresso e em PDF: a folha desenhada, o diagrama em vetor e a prévia (S-545). |
| `indice_da_base.py` | O índice por nome construído de dentro da janela, com barra e Cancelar (S-532). |
| `indice_do_caderno.py` | O índice das folhas do caderno: quanto do livro já foi lido, corrigido e conferido (S-613). |
| `leitura.py` | A leitura da página como operação com progresso, cancelamento e aquecimento (OCR_UI ciclo 2, C2). |
| `livro_com_pgn.py` | *Carregar PGN do livro…*: o `.pgn` que vem com o PDF digital, ligado à janela (S-590 a S-595). |
| `lote_de_diagramas.py` | O diálogo do lote de diagramas: as escolhas, a prévia, a pasta e a thread (S-544). |
| `marcas.py` | Quais diagramas de um livro já têm amostra gravada, lido fora da thread da janela (F9-C2). |
| `marcas_da_leitura.py` | As marcas impressas nos diagramas da página, lidas do recorte numa thread pelo detector e pelo modelo de marcas; a folha da aba Texto guarda o que os dois disseram juntos. |
| `mesa_destacada.py` | A mesa numa janela própria, o editor e uma vista da folha, para quem tem dois monitores (S-646). |
| `motor.py` | O painel do motor: a barra vertical ao lado do tabuleiro e as linhas candidatas (S-529). |
| `painel_de_navegacao.py` | O painel de navegação da aba Texto: títulos, folhas, resultados e correções (S-654). |
| `painel_de_recorte.py` | O recorte do diagrama, ampliado ao lado do tabuleiro editável (OCR_UI passo 13); a geometria é de `ui/recorte_do_diagrama.py`. |
| `painel_de_revisao_de_texto.py` | A aba Revisão de texto: a janela de revisão dos trechos duvidosos da suíte (SOL-11). |
| `painel_de_rotulagem.py` | A aba Rotulagem: a bancada de rotulagem e treino por livro da suíte, dentro desta janela. |
| `painel_de_treino.py` | A tela de treino: a agenda do dia, o exercício e o placar (S-539 a S-541); a decisão é de `ui/treino_declarado.py`. |
| `painel_principal.py` | O painel principal: os quatro painéis do diagrama como modos da aba `Livro`, e não como abas (OCR_UI passo 17). |
| `paleta_de_marcas.py` | A paleta de marcas da conferência de importação e do Resultado: o que o próximo gesto põe no tabuleiro. |
| `paleta_de_pecas.py` | A paleta de peças da aba Resultado: doze peças, apagar e o pincel visível (S-65/S-506). |
| `revisao_para_o_caderno.py` | *Trazer as correções da Revisão de texto*: o R7 de volta, do lado do tronco. |
| `rolagem.py` | A aba que rola quando não cabe na tela (S-552). |
| `rotulo.py` | O rótulo que encolhe em vez de empurrar a janela, e o separador de bloco (F9-C2). |
| `tabuleiro_de_marcas.py` | O tabuleiro da conferência de importação e do Resultado: corrige peças e anota as marcas impressas. |
| `treino_de_marcas.py` | *Treinar o modelo de marcas…*: congela as anotações novas no teste, treina um modelo novo numa thread, mede o novo, o instalado e o detector clássico na mesma régua (`medicao_de_marcas`), e só instala a pedido, com cópia do anterior. |
| `trilho.py` | O trilho de páginas: uma miniatura por página, com estado, ao lado do visor (OCR_UI passo 17); o que cada uma diz é de `ui/trilho.py`. |
| `vazio.py` | O estado vazio: título, frase e o botão que resolve, dentro do vazio (F9-C2). |
| `correcao_no_livro.py` | A janela de «Corrigir em todas as folhas» (S-766): quem decide é `text/correcao_no_livro.py`, e aqui só se mostra a prévia. |
| `modo_transcricao.py` | O modo transcrição da aba Texto: a folha do scan-ouro, linha a linha, às cegas (S-703). |
| `montagem_da_janela.py` | A montagem da janela: o que existe na tela, e o que cada comando do catálogo faz nela (S-31). |
| `sessao_da_janela.py` | A sessão da janela: o que ela lembra entre execuções, e como ela fecha (S-31). |

A tabela tem todo módulo de `qt/`, e `tests/test_docs.py` reprova o que entrar sem linha (S-832).

### A camada pura da interface (`src/chess_diagram_ocr/ui/`)

**`ui/` é a camada pura, e é onde mora a regra.** Os módulos sem toolkit
estão todos na tabela abaixo, e cada decisão ali tem teste sem janela. `tests/` tem uma
varredura de importação em cada um: se um toolkit voltar a entrar ali, a suíte reprova. E
`tests/test_ui_orfaos.py` cobra a segunda pergunta, a que o corte do Tk deixou sem resposta por um
mês: **de cada decisão pura, quem a chama?** (S-511). Um módulo órfão não quebra teste nenhum,
porque o teste dele continua verde medindo a decisão sozinha.

| módulo (`ui/`) | responsabilidade |
|---|---|
| `state.py` | O estado persistido da aplicação: tipado, versionado e gravado de forma atômica (S-25). |
| `livros.py` | A identidade de um livro pelo caminho: `ChaveDoLivro`, `chave_do_livro`, `mesmo_livro` (S-827). |
| `ancora_da_tela.py` | De onde veio um resultado que chega depois: `AncoraDaTela(documento, pagina)` e se ele ainda vale para a tela (S-823). |
| `ocr_que_falta.py` | A frase de abertura da janela quando o OCR de legenda foi pedido e não subiu, no checkout e no `.exe` (S-884). |
| `busy.py` | O que está rodando agora, e o que se perde ao fechar a janela (S-60). |
| `strings.py` | O vocabulário compartilhado da interface: as frases que os painéis repetem (S-04). |
| `formato.py` | Como um número vira texto na tela, e a precisão que ele não tem (S-169, S-910). |
| `dispositivos.py` | Em que dispositivo cada um dos dois modelos torch está rodando (S-182). |
| `plataforma.py` | O que o Windows precisa saber antes de a janela existir: DPI e ícone (S-148). |
| `geometria.py` | O piso da janela, calculado do que os painéis pedem (S-150). |
| `degradacao.py` | O contrato de degradação da aparência: cair um degrau, registrar uma vez, nunca levantar (S-234). |
| `comandos.py` | O catálogo de comandos da janela, declarado como dado (S-324). |
| `atalhos.py` | Os atalhos de teclado, declarados uma vez (S-161/S-165). |
| `menu.py` | A barra de menus da janela, declarada como dado (S-161). |
| `filtro_de_comandos.py` | O que a paleta de comandos decide: o filtro e a ordem (S-231/S-503). |
| `barra.py` | As duas formas de barra de ferramentas, a que quebra (S-151) e a que enfileira (S-527/S-528); `qt/barra.py` as executa. |
| `barra_da_sala.py` | A barra da sala de estudo como dado: grupos por tarefa, e o que vai para "Mais" (S-527). |
| `barra_do_pdf.py` | A barra do painel do PDF como dado: grupos por tarefa, e o que vai para "Mais" (S-528). |
| `barra_do_resultado.py` | A barra do painel de Resultado como dado: grupos por tarefa, e o que vai para "Mais" (S-528). |
| `medidas_da_fita.py` | O que a fita é e quanta altura ela custa (S-227/S-228/S-503). |
| `fita_do_texto.py` | A fita da aba Texto como dado: abas, grupos e os comandos de cada um (S-650). |
| `abas.py` | O rótulo de uma aba, e quanto trabalho ela carrega (S-162). |
| `pele.py` | A pele da janela: qual aparência, declarada como dado e guardada no estado (S-221). |
| `tokens.py` | A paleta do produto num lugar só: papéis semânticos, não hexadecimais (S-145). |
| `tipografia.py` | A escala de fontes do produto num lugar só: papéis, não números (S-149). |
| `espaco.py` | As folgas da escala de `tipografia.py` já resolvidas para a densidade da janela (S-447). |
| `estilos.py` | O papel do botão -- primário, destrutivo ou neutro -- como nome de estilo (S-144). |
| `folha.py` | O acabamento de base dos controles, herdado da folha do `ttk` (S-441, S-442), que `folha_de_estilo.py` leva ao Qt. |
| `folha_de_estilo.py` | A folha de estilo do cromo, e a paleta que ela não alcança, sem importar Qt (F9). |
| `icones.py` | O ícone como traço declarado, desenhado na cor que o token resolve (S-220). |
| `nomes_acessiveis.py` | Como um controle sem rótulo é anunciado por um leitor de tela (F9). |
| `estado_do_rodape.py` | O que o rodapé decide e mostra (S-163/S-501). |
| `tabela.py` | As colunas de uma tabela: o que cada uma é, e o que isso decide (S-153). |
| `leitura_do_pdf.py` | O que o visualizador de PDF decide fora do widget (S-31/S-69/S-330/S-503). |
| `viewport.py` | A vista da página: o que a roda faz, para onde o zoom puxa, quanto cabe (S-70). |
| `page_overlay.py` | Onde estão os diagramas da página exibida, para desenhá-los e para clicá-los (S-68). |
| `page_results.py` | Os resultados de OCR guardados por página, para navegar sem perder o reconhecimento, e o que a tela faz com a resposta de uma leitura (`responder_a_leitura`, S-867). |
| `marcas_do_editor.py` | As marcas impressas dos diagramas abertos no Resultado: presas ao diagrama até o Salvar, e depois no `anotacoes.json` pela imagem da amostra; e o passo da pilha de desfazer com elas (`EstadoComMarcas`). |
| `cortina.py` | A cortina de comparação: onde fica a divisa entre o antes e o depois (F9). |
| `trilho.py` | O que o trilho de páginas diz de cada página (OCR_UI passo 17). |
| `mesa.py` | A mesa de texto: o PDF à esquerda e o editor à direita, na própria janela (S-640/S-645). |
| `editor_model.py` | O estado do editor de diagramas, fora do widget (S-49). |
| `board_model.py` | O estado e as regras do tabuleiro (S-50). |
| `board_edit.py` | A edição de posição sem regra de lance: mover, pôr e tirar peça (S-20). |
| `historico.py` | Desfazer e refazer a edição do tabuleiro: uma pilha de posições (S-229). |
| `desfazivel.py` | Quem desfaz quando se aperta `Ctrl+Z`: o foco decide (S-243). |
| `teclado_do_tabuleiro.py` | O que cada tecla faz no tabuleiro editável (OCR_UI ciclo 2, C8). |
| `desenho_do_tabuleiro.py` | Onde o tabuleiro fica e de que cor a casa fala, sem imagem (S-155/S-501). |
| `conjuntos.py` | O conjunto de peças do tabuleiro, declarado como dado e escolhível (S-230). |
| `pecas.py` | O desenho derivado do conjunto "traço grosso", em PIL (S-230/S-506). |
| `recorte_do_diagrama.py` | O recorte do diagrama ao lado do tabuleiro: casa ↔ pixel, as três leituras e a margem. |
| `legality.py` | O painel de legalidade: o problema em pt-BR e onde ele está (S-21). |
| `exportacao_de_pgn.py` | O que a exportação do livro inteiro decide fora da janela (S-24/S-31/S-505). |
| `lote_de_diagramas.py` | O lote de diagramas: o que sai, com que nome, em que formato e de que tamanho (S-544). |
| `biblioteca.py` | O acervo inteiro como uma decisão só: busca, facetas e a janela que se realiza. |
| `gallery_model.py` | O estado da galeria: onde estou, o que edito e o que isso grava (S-67). |
| `galeria_declarada.py` | O que a aba Galeria mede, oferece e relata (S-67/S-120/S-154/S-503). |
| `resumo_do_dataset.py` | O que a aba Dataset mostra (S-23/S-118/S-149/S-503). |
| `pedido_de_treino.py` | Os parâmetros do treino e como uma época é lida (S-27/S-310/S-503). |
| `varredura_de_revisao.py` | Os parâmetros da varredura e o acumulador da fila de revisão (S-116/S-119/S-503). |
| `escopo_da_varredura.py` | Quais livros a varredura percorre, e a única regra que isso tem (S-119/S-503). |
| `fila_de_livros.py` | A fila de livros a varrer: estado por livro, transições legais e as frases (S-546). |
| `field_draft.py` | A anotação de uma página do conjunto de campo, montada na tela (S-77). |
| `configuracoes.py` | O que a janela *Configurações…* mostra, declarado uma vez. |
| `escolha_de_bases.py` | Contra quais `.pgn` perguntar, onde mora o cache disso, e o que se perde ao trocar (S-503). |
| `lista_de_partidas.py` | A partida candidata como linha de tabela: colunas, filtro e o travessão (S-86/S-503). |
| `busca_de_partidas.py` | O que a busca de partidas pergunta à base, e como ela conta o que achou (S-533). |
| `indice_da_base.py` | O que a barra do índice da base diz, e quanto ela anda (S-532). |
| `sala_declarada.py` | O que a sala de estudo declara fora do widget (S-244/S-279/S-280/S-307/S-503). |
| `estudo_lista.py` | A lista de lances como dado: trechos com papel, nível e caminho (S-273). |
| `estudo_dobra.py` | Dobrar variantes na lista de lances: o que se esconde, e o que não pode se esconder (S-516). |
| `cabecalho_da_partida.py` | O cabeçalho da partida na sala: quais campos, como se lê, e o que a edição grava (S-530). |
| `motor_declarado.py` | O motor como a sala o declara: as opções que se pode mudar e o que o painel mostra (S-529/S-536). |
| `analise_da_partida.py` | A partida inteira analisada: quanto cada lance custou, e onde o gráfico o desenha (S-537). |
| `arvore_de_aberturas.py` | O que a árvore de aberturas mostra, em que ordem, e o que ela se recusa a afirmar (S-535). |
| `finais.py` | O final resolvido por tabela, e não por busca: quando perguntar e o que dizer (S-538). |
| `impressao_do_estudo.py` | A paginação do estudo impresso: que pedaço de que bloco cai em que página (S-545). |
| `treino_declarado.py` | O que a tela de treino decide (S-539/S-540/S-541). |
| `texto_declarado.py` | O que a aba de texto declara fora do widget (S-240/S-262/S-264/S-266/S-423/S-504). |
| `texto_cores.py` | A cor do autor, e o canal que ela não pode usar (S-242). |

A tabela tem todo módulo de `ui/`, e `tests/test_docs.py` reprova o que entrar sem linha (S-832); ela
dizia "meia centena" quando eram 78.

**O que saiu: a substituição de diagrama no PDF (retirada na S-881, decisão D7 da solidez).** A F9
absorveu em 2026-09-07 três módulos para trocar um diagrama impresso por um desenhado dentro do
próprio PDF do livro: `pdf_substituicao.py` (917 linhas, na raiz do pacote: apagar retângulos,
carimbar o diagrama novo, inserir o link do Lichess, achar as coordenadas impressas em volta do
tabuleiro e gravar o PDF de saída), `ui/substituicao.py` (o que é uma substituição, um
apagamento, o espaço de escrita da página, a assinatura da prévia e a pilha de desfazer) e
`ui/selecao_de_area.py` (o retângulo vivo sobre a página: alças, arrasto, ajuste fino e
grampeamento). O painel do Qt que os chamaria nunca veio: nenhum dos três tinha chamador nem
teste (0% de cobertura em 626 instruções), `pdf_substituicao.achar_coordenadas` era o maior CRAP
do programa (870), e o código gravava no arquivo do usuário sem recusar `saida == entrada`. Os
três foram apagados em vez de ligados; quem retomar a funcionalidade os acha no histórico do git,
no commit anterior ao da S-881. `desenho_de_diagrama.py` ficou, porque a aba Texto e o livro com
PGN desenham com ele, mas só a saída em PNG: o PDF vetorial e o SVG, que só a substituição pedia,
saíram com ela.

---

## A escolha de framework, e como ela mudou

Até 2026-08-31 a interface foi Tkinter + `ttk` + `ttkbootstrap`, e a recomendação escrita aqui era
ficar no Tk, com a saída amarrada a dois gatilhos mensuráveis e não a gosto (S-53): a Fase 8 exigir
sobreposição editável sobre a página renderizada, ou o `labels.csv` passar de 10 mil linhas. Em
2026-09-01 ele tinha 5.321 linhas, e nenhum dos dois tinha disparado. Hoje
o `labels.csv` tem **23.421** linhas (medido em 2026-11-22; o número é conferido por
`tests/test_docs.py`, S-135): o segundo gatilho disparou depois da troca de toolkit, não antes.

**O que disparou foi outra coisa: a fronteira da S-31 pôde ser testada.** O pacote `qt/` nasceu
como versão de teste (S-500), uma segunda janela sobre o mesmo `service.py`, para responder com
código que roda se a interface era mesmo só apresentação. Era: nenhum módulo que já existia
precisou mudar para a janela nova nascer, e `page_overlay`, `viewport`, `editor_model`,
`board_model`, `atalhos` e `comandos` foram reusados inteiros. Com a paridade painel a painel
fechada (S-503 a S-505), o dono decidiu a migração, e o corte (S-506) saiu no mesmo dia: 2.327
linhas de janela Tk, 28 módulos de `ui/` acoplados ao toolkit e 46 arquivos de teste. O
`ttkbootstrap` saiu do `pyproject.toml`; o PyQt6 deixou de ser extra e virou dependência de base,
porque o programa não abre sem ele.

**O que o corte custou, e é a lição que este documento guarda.** Apagar uma camada não apaga
código: apaga o **chamador** de decisões que ficaram. Sete delas voltaram um mês depois (o estado da
sessão, os recentes, as peles, o conjunto de peças, o árbitro do `Ctrl+Z`, os códigos do
`--selftest`), mais onze na triagem da S-511, mais o motor e o OCR de legenda na S-523 -- e nenhuma
quebrava teste, porque o teste de cada uma seguia verde medindo a decisão sozinha. A guarda que
faltava é `tests/test_ui_orfaos.py`.

**O que continua Tk, de propósito:** `cvoff-texto-transcrever`, a janela que transcreve as 123
faixas de referência da S-183. É ferramenta de desenvolvimento com entrada própria, não abre pelo
`.exe`, e por isso o `tkinter` não entra no `excludes` do `cvoff.spec`.

`CustomTkinter` foi considerado e recusado na época, e a razão vale para qualquer casca sobre o Tk:
sem um equivalente decente de `Treeview`, a aba Dataset ficaria em `ttk` e a tela com dois visuais.

---

## As fontes de verdade sobre o lado a jogar

É a decisão de projeto mais consequente do produto, porque até a Fase 3 **100% dos
exercícios saíam como "brancas jogam"** e em livro de tática cerca de metade está errada.

| fonte | `[SideToMoveSource]` | quando responde | alcance medido |
|---|---|---|---|
| legenda na camada de texto (S-16) | `text` | há legenda ao lado do diagrama | 41 de 645 diagramas amostrados |
| legenda lida por motor de terceiros (S-43) | `ocr` | a camada calou **naquele diagrama** e há motor | 25 de 645 |
| legenda lida pelo classificador de casa (S-207) | `glifo` | idem, com `--ocr-engine glifo` | 3 de 146 assumidos, em 10 livros (2026-08-26) |
| cabeçalho da página, camada de texto (S-43) | `text-page-scope` | a legenda calou e a faixa de margem declara | 9 de 645 |
| cabeçalho da página, por motor de terceiros (S-43) | `ocr-page-scope` | idem, sem camada de texto | **45 de 645** — quase todos do `Reinfeld` |
| cabeçalho da página, pelo classificador de casa (S-207) | `glifo-page-scope` | idem, com `--ocr-engine glifo` | 0 na amostra de 2026-08-26 |
| legalidade (S-17) | `legality` | quem não joga está em xeque | 27 de 645 |
| padrão "brancas" | `default` | nenhuma das anteriores | 498 de 645 (77,2%) |

Os números vêm de `cvoff-sides`, 12 páginas por livro nos 32 livros do acervo, em 2026-08-11.
Sem motor de OCR o `default` fica em **87,8%**; com ele, em **77,2%**. Reproduzir:
`cvoff-sides --ocr rapidocr`.

As duas linhas do `glifo` são de outra medição, e a coluna diz qual: `cvoff-texto-lado`, 10 livros
e 8 páginas com diagrama de cada, em 2026-08-26 (`docs/metrics/texto_lado.json`). **Ele acrescenta
2,1% dos diagramas que saíam `default`**, e o motivo de não ser mais está na tabela e não no motor:
os livros que declaram o lado por diagrama já têm camada de texto, e ali o motor nem é chamado.

O PGN grava `[SideToMoveSource]` **sempre**. A maioria do acervo cai no padrão, e um palpite
precisa parecer um palpite — é essa a diferença entre um dado e uma suposição herdada. As
quatro procedências textuais existem separadas pelo mesmo motivo: "está escrito na legenda
deste diagrama, no arquivo" e "um motor leu com 0,62 de confiança num cabeçalho que vale
para a página inteira" não são o mesmo dado. Quando quem decide é o OCR, o header
`[SideToMoveConfidence]` acompanha.

Duas regras de precedência, e as duas foram escolhidas para que ligar o OCR não possa
piorar um livro que já funciona:

- **Por diagrama, e só onde a camada calou.** O motor não roda para um diagrama que já tem
  linha de texto por perto — o que também é a economia que o custo medido na S-61 exige.
- **A legenda vence o cabeçalho.** A declaração de escopo de página só preenche o diagrama
  que ficou sem resposta.

---

## Threads

**40** threads rodam fora da thread da interface, e todas voltam por **sinal** -- que é o
`root.after` do lado que saiu: um `QThread` que tocasse widget direto derruba o processo sem
exceção. Vinte e três são operações longas e estão no `BusyRegistry`; as outras dezessete são declaradas
em `ui/busy.py::FORA_DO_REGISTRO`, com o motivo de cada uma (S-112).

**A última é o treino do modelo de marcas (2026-11-22, `qt/treino_de_marcas.py`).** Congela as anotações
novas no teste, treina um modelo novo, mede o novo, o instalado e o detector, e não grava nada no lugar do
instalado: registra-se, com «Cancelar» entre lotes e `loses_work`, porque uma época em CPU passa de dez
minutos e o que se perde é o progresso desde a última época terminada.

**A anterior é a das marcas dos diagramas (2026-11-22, `qt/marcas_da_leitura.py`).** Quando a leitura dos
diagramas da página chega à aba Texto, cada recorte passa pelo detector clássico e pelo modelo de marcas, e
a folha guarda o que os dois disseram juntos, que vai com ela ao livro da suíte. São ~50 ms por diagrama e
nada é gravado: fica declarada.

**A anterior é a volta do R7 (2026-10-29, `qt/texto_leitura.py` desde a S-865).** *Trazer as correções da
Revisão de texto* pergunta à suíte que folhas o revisor editou, e quando a importação do livro em
mãos não serve a suíte importa de novo essas páginas, com OCR: registra-se, com «Cancelar» e sem
`loses_work`, porque nada é gravado no caderno antes de a resposta chegar.

**As três últimas são do caderno do livro (2026-10-24, `qt/texto_leitura.py` desde a S-865).** A folha aberta
do caderno é rasterizada ao fundo para as miniaturas (S-612), décimos de segundo com o texto já na
tela, e fica declarada. A exportação do caderno (S-614) renderiza de novo cada folha com diagrama
para tirar as miniaturas, e num livro de centenas de folhas isso é minuto: registra-se como a
exportação de uma folha, com «Cancelar» entre duas folhas e `loses_work`, porque o arquivo de
destino ficaria pela metade. O PDF pesquisável do caderno (a camada do caderno sobre o livro
inteiro) é a terceira, e registra-se pelo mesmo motivo.

**As duas últimas são da importação de imagens (2026-10-23, `qt/importador_de_imagens.py`).** O
lote que grava os diagramas do relatório do ChessMeridaOCR confirmados pelo modelo (~0,55 s por
imagem, 5.600 imagens) registra-se, com total e «Cancelar», e grava o andamento a cada 25; a
leitura da imagem que está na tela da conferência é meio segundo, não grava nada e fica declarada.

**As duas últimas são do ciclo 2 da OCR_UI, fase 2 (2026-09-21).** O aquecimento do modelo
(`qt/leitura.py::Aquecimento.iniciar`) carrega o `.pt` numa `Tarefa` própria **3 s de ócio
depois de abrir o livro** -- e não ao abrir: a carga é C que segura o GIL, e disparada na hora
custava 28–84 ms de bloqueio na abertura e na primeira virada (`bloqueio` VIOLA); adiada, 3/3
PASSOU e o primeiro «Ler» cai de 2 s para 0,6 s. A segunda opinião
(`qt/painel_de_resultado.py::segunda_opiniao`) roda o leitor de outra família sobre o recorte
e não empresta o modelo do serviço. A leitura da página (`_rodar`) **saiu de
`FORA_DO_REGISTRO`**: registrada com total e Cancelar, o cancelamento chega entre diagramas e
o que foi lido fica na lista.

**As três últimas são do passo 15 da OCR_UI (2026-09-16), e nenhuma delas é uma thread que
trabalha: são threads que esperam.** Abrir o livro e rasterizar a página (`qt/painel_do_pdf.py`),
reduzir a página ao zoom novo (`qt/visor.py`) e abrir o SQLite do cache de posições
(`qt/painel_da_galeria.py`) rodam numa `Tarefa`; a rasterização, a leitura do `labels.csv` e a
detecção de fundo **atravessam dela para um processo filho** (`processo_de_trabalho.py`), porque o
`get_pixmap` do PyMuPDF e a legalidade de 5.431 FENs em Python seguram o GIL, e uma thread que
segura o GIL trava a janela do mesmo jeito -- medido: 51 ms por página numa thread, 3–6 ms com o
filho. O intervalo de troca do interpretador cai para 0,1 ms na primeira `Tarefa`
(`qt/trabalho.ceder_a_interface`), pela mesma medição.

**As duas últimas entraram no F9-C2, e as duas são leitura de CSV que estava na thread da
janela**: `qt/marcas.py` (250 ms na abertura de cada livro) e `qt/painel_do_dataset._reler_agora`
(1.302 ms no primeiro clique da aba Dataset, medidos na execução fria). Nenhuma das duas grava
nada, e por isso nenhuma entra no registro -- ver o motivo escrito ao lado de cada uma.

**As duas últimas são da Fase 83** (S-539/S-541): a extração de táticas de um livro inteiro, que se
registra porque leva minutos e grava um arquivo, e a medição do custo do lance no treino, que não
se registra porque é uma pergunta de dois segundos cuja resposta a próxima tentativa refaz.

**A vigésima é da Fase 84** (S-544): a gravação do lote de diagramas, que se registra porque um
livro varrido dá centenas de arquivos e a rodada leva dezenas de segundos. Ela é cancelável e
`loses_work=False` -- cada arquivo pronto já está no disco, então fechar custa o que falta, não o
que já saiu. **O PDF do estudo (S-545) não abre thread nenhuma**, e é a decisão do par: um estudo
de 300 lances vira PDF em menos de um segundo, e o `QPrintPreviewDialog` desenha na linha de
eventos por construção -- pôr uma thread ali seria travessia sem trabalho para atravessar.

**As duas da S-535 são um par, e o contraste entre elas é o item.** A consulta à árvore de
aberturas não se registra -- é uma sonda de chave primária, nada é gravado, e a pergunta se refaz
sozinha na posição seguinte --, e a **passada** que constrói a árvore se registra com
`loses_work=True`: dezenas de minutos, e cancelar descarta tudo. É o oposto do índice por nome
(S-532), que retoma de onde parou, e a diferença está escrita nas duas funções de mesmo nome:
`ui/indice_da_base.perde_trabalho_ao_fechar` responde falso e
`ui/arvore_de_aberturas.perde_trabalho_ao_fechar` responde verdadeiro. Cada linha da árvore é uma
**soma**, e uma passada interrompida não tem como ser retomada sem contar duas vezes o que já
entrou.

A contagem é conferida por `tests/test_docs.py` contra `qt/*.py` (S-410/S-506). **Ela conta duas
formas**: `threading.Thread(`, que veio do Tk, e `Tarefa(`, o `QThread` de `qt/trabalho.py`.
Contar só a primeira deixaria de fora a leitura da página, que é o laço interno do programa.

| operação | onde | cancelável | perde trabalho ao fechar | empresta o modelo do serviço |
|---|---|---|---|---|
| marcar e reconhecer a página | `qt/janela.py::_rodar` | sim, entre diagramas (OCR_UI C2); o lido fica | não, o lido fica na lista | sim (S-31) |
| marcar a página que acabou de aparecer (S-68) | `qt/trabalho.py::DeteccaoDeFundo`, sem trancar nada; só o último pedido espera | não (é rápido) | — declarada | não (o detector não usa o modelo) |
| exportação de um livro | `qt/exportador.py` | sim, entre páginas (S-24) | não, tem parcial | sim (S-57) |
| treino | `qt/dialogos.py::ControladorDeTreino` | sim, entre épocas (S-60) | sim, desde a melhor época | escreve o `.pt` |
| varredura do livro — Galeria **e** fila de revisão (S-119) | `qt/painel_da_galeria.py`, com o `SumidouroDeRevisao` de `qt/painel_de_revisao.py` | sim, entre páginas | não, retoma de onde parou (S-120) | sim (S-57) |
| busca por nome na base | `qt/painel_da_galeria.py` | sim, entre partidas | não, é curta | não |
| busca por posição na base | `qt/painel_da_galeria.py` | sim, entre pedaços | **sim**, a passada inteira | não |
| detecção de duplicatas | `qt/painel_do_dataset.py` | não | não, é derivada | não |
| leitura do texto da página | `qt/texto_leitura.py` | sim, entre páginas | não, o `.cvtxt` já está em disco | não (é o classificador de caractere) |
| exportação do texto lido | `qt/texto_leitura.py` | não | **sim**, o destino fica pela metade | não |
| avaliação do motor sobre a posição | `qt/sala_motor.py` | não | — declarada | não (é o Stockfish) |
| índice por nome da base de partidas (S-532) | `qt/indice_da_base.py::IndexadorDaBase` | sim, a cada 16 mil linhas | não: cada arquivo é uma transação, e a rodada seguinte retoma | não |
| busca por jogador, evento, ano, Elo e ECO (S-533) | `qt/busca_de_partidas.py::DialogoDeBusca` | não (dezenas de ms com índice) | — declarada: nada é gravado | não |
| fila de livros (S-546) | `qt/fila_de_livros.py::VarreduraDeLivros`, uma thread para a fila inteira | sim, entre páginas e entre livros | não: cada livro pronto tem o PGN, e o em curso tem o parcial da S-24 | sim (S-57), um livro de cada vez |
| lote de diagramas (S-544) | `qt/lote_de_diagramas.py::ExportacaoDoLote`, uma thread para o lote inteiro | sim, entre arquivos | não: cada diagrama pronto já está no disco | não (desenha da FEN) |
| árvore de aberturas: a consulta (S-535) | `qt/arvore_de_aberturas.py::DialogoDaArvore` | não (é uma sonda de chave primária) | — declarada: nada é gravado | não |
| árvore de aberturas: a passada (S-535) | `qt/arvore_de_aberturas.py::ConstrutorDaArvore`, dez processos sob uma thread | sim, entre pedaços | **sim**, a passada inteira: cada linha é uma soma, e não há parcial a retomar | não |
| abrir o livro e rasterizar a página exibida (passo 15) | `qt/painel_do_pdf.py::_executar`, via o processo de trabalho | não (é rápido) | — declarada | não |
| reduzir a página ao zoom novo (passo 15) | `qt/visor.py::_pedir_reescalonamento` | não (é rápido) | — declarada | não |
| abrir o cache de posições ao abrir o livro (passo 15) | `qt/painel_da_galeria.py::_abrir_cache_de_posicoes` | não (é rápido) | — declarada | não |
| a miniatura de uma página do trilho (passo 17) | `qt/trilho.py::_proxima_miniatura`, via o processo de trabalho | não (é rápido) | — declarada | não |
| importar o livro inteiro pela suíte (passo 17) | `caissa.ui.views.importacao` (thread da suíte), registrada por `qt/importador_de_livro.py` | sim, entre páginas; o parcial fica (R3.5) | não, o que foi lido fica | não |
| aquecer o modelo depois de abrir o livro (OCR_UI C2) | `qt/leitura.py::Aquecimento.iniciar`, 3 s de ócio depois da abertura | não (é a carga, uma vez por processo) | não, é derivada | é a carga do modelo (sob o mesmo lock) |
| segunda opinião sobre o diagrama (OCR_UI C3) | `qt/painel_de_resultado.py::segunda_opiniao` | não (é um diagrama) | — declarada | não (é o leitor tsoj, outra família) |

O modelo é compartilhado entre elas e fica **sob lock durante o uso**, não só durante a
carga: o treino reescreve o mesmo `.pt` que uma leitura concorrente estaria lendo (S-31).

Até a S-57 essa frase valia para **uma** delas. A exportação e a varredura da fila
chamavam `load_model` por conta própria, fora do lock — e são justamente as duas longas, as
que de fato coexistem com um treino. Hoje as duas recebem `model_session` do `OcrService`; o
único `load_model` que sobrou em `pdf_to_pgn.py` está em `_own_model_session`, o caminho dos
CLIs, onde não há serviço nem treino concorrente.

Fechar a janela consulta `ui/busy.py` antes de destruir: `BusyRegistry` sabe o que está
rodando e **o que se perde**, que não é a mesma coisa em todas — a exportação tem checkpoint
parcial e sobrevive, o treino perde o progresso desde a última época melhor (S-60).

A lista de quem se registra é travada por teste, e não por convenção: `test_busy.py` varre
`qt/*.py` por `threading.Thread(` e `Tarefa(` e exige que cada uma ou registre, ou esteja na
lista de exceções **com o motivo escrito**. No corte do Tk (S-506) a varredura quase ficou
apontada para `ui/`, que já não abre thread nenhuma -- uma guarda verde sobre zero threads. Sem isso, a S-60 cobriu duas operações
e as dez seguintes entraram em silêncio — inclusive a mais cara do programa (S-112).

---

## Formatos e persistência

A tabela é conferida por `tests/test_docs.py` **nos dois sentidos** (S-135): artefato em `data/`
sem linha aqui, e linha aqui apontando para um caminho que não existe e não está marcado como
**sob demanda**, fazem a suíte falhar. Ela já esteve com 8 dos 16 artefatos, o `splits.csv`
duplicado e uma linha para um arquivo que este repositório nunca teve.

| arquivo | o que guarda | versionado |
|---|---|---|
| `data/labels.csv` | rótulos: imagem, FEN, lado a jogar, origem, split, e a confirmação de ilegalidade deliberada (`illegal_ok`) | sim |
| `data/splits.csv` | partição treino/validação/teste, estável sob crescimento, atribuída às amostras novas pelo próprio treino (S-56) | sim |
| `data/samples/` | os PNGs 800×800 dos tabuleiros | não (19,7 GB) |
| `data/field_set.jsonl` | as páginas reais anotadas à mão: a régua de campo (S-41, S-77, S-95) | **sim** |
| `data/quarantine.csv` | as linhas que o `cvoff-audit --fix` tirou do `labels.csv`, com o motivo | não — `.gitignore:28` |
| `data/settings.json` | preferências do usuário, incluindo o endpoint remoto | não |
| `data/janela.json` | o que a janela lembra entre execuções: último livro, página, zoom, geometria, divisor, aba, pele, densidade e conjunto de peças (S-25/S-156) | não — **sob demanda**: nasce no primeiro fechamento da janela |
| `data/app_tkinter_state.json` | o mesmo arquivo com o nome de antes do corte (S-506). É **lido uma vez**, quando o `janela.json` ainda não existe, e nunca reescrito: ele guarda o histórico de 50 livros com a página de cada um, e renomear sem lê-lo apagaria meses de "onde eu parei neste livro?" | não |
| `data/review_queue.json` | a fila de revisão | não |
| `data/review_cache/` | os recortes das páginas já varridas, para a fila não reabrir o PDF | não (10,4 GB — o maior artefato do projeto) |
| `data/orphans/` | os PNGs cujo rótulo sumiu do `labels.csv`, guardados em vez de apagados (S-63) | não |
| `data/gallery/<livro>.json` | as anotações de exportação por diagrama: lance, vez, link, headers e a partida escolhida (S-67) | **não** — descreve o conteúdo de um livro protegido, como o `review_cache` |
| `data/gallery/<livro>.index.json` | onde estão os diagramas daquele livro e o recorte de cada um | não — derivado do PDF, refeito varrendo o livro |
| `data/gallery_human.jsonl` | **o extrato do que uma pessoa digitou ou escolheu** na galeria (S-115) | **sim** |
| `data/games_index.sqlite` | o índice por nome e por posição da base de partidas (S-72, S-73) | não (490 MB — reconstruível a partir do `pgn_database/`) |
| `data/games_positions.sqlite` | o cache de posições da varredura, **uma linha por colocação** (S-84, S-113, S-140) | não — **sob demanda**: nasce na primeira vez que alguém abre o cache |
| `data/games_positions__<bases>.sqlite` | o mesmo cache, **de um conjunto de bases que não é a pasta inteira** — `ui/database_choice.store_path_for` nomeia o arquivo pelos `.pgn` escolhidos, para que experimentar uma base não descarte o cache da outra | não — **sob demanda**: um por conjunto que alguém selecionar |
| `data/games_positions.json` | o mesmo cache no formato anterior. Lido **uma vez** e renomeado; depois disso não é lido por nada | não — **sob demanda**: só em quem usou o programa antes da S-140 |
| `data/games_positions.json.migrado` | o anterior, já dentro do SQLite. Renomear em vez de apagar porque apagar o que era do usuário não é da alçada de uma migração | não — **sob demanda**: aparece quando o SQLite é criado |
| `data/games_matches.json` | os casamentos livro↔partida, formato v1 | não |
| `data/games_matches_v2.json` | os mesmos, formato v2 — o artefato dos 104 minutos de 2026-08-13 (S-128) | não |
| `data/provenance_index.jsonl` | dHash de cada diagrama do acervo, para recuperar procedência (S-52) | não — **sob demanda**: só existe depois de `cvoff-provenance`, e são horas |
| `data/texto_conflitos.json` | **o julgamento humano dos 83 grupos em que a mesma imagem está arquivada sob dois caracteres** (S-202): o hash do recorte, os rótulos em disputa, quem venceu e **por quê** — inclusive as 50 fichas em que ninguém consegue decidir, e a razão | **sim** — é trabalho humano, e é o que `cvoff-texto-conflitos --aplicar` obedece |
| `data/estudos/` | **a sala de estudo de cada livro** (S-271): um `.pgn` por PDF, com uma partida por diagrama analisado e `SourcePDF`/`Page`/`Diagram` nos headers. É PGN de verdade -- abre no ChessBase e no Scid como base de partidas | não -- é análise de uma pessoa sobre um livro que nem está no repositório, e a chave do arquivo carrega o caminho dele |
| `data/estilo/` | **o conjunto do estilo da palavra** (S-661): `palavras.npz` com os recortes de palavra das folhas tipográficas do acervo em 32x192, a classe (normal, negrito, itálico, negrito-itálico) que a camada declara e o livro de cada um, e `manifesto.csv` com identidade do livro, arquivo, folha, palavra, rótulo e partição. Feito por `cvoff-texto-estilo-conjunto` e lido por `cvoff-texto-estilo-classificador` | não — **sob demanda**: só existe onde alguém mediu a Fase 96, e se refaz do `PDF/` |
| `data/rascunhos/` | **o rascunho automático da aba de texto** (S-255): um `.cvtxt` por folha de cada livro, gravado alguns segundos depois da última tecla e apagado quando alguém salva ou recupera. É a rede que impede uma tarde de correção de morrer com a janela | não — **sob demanda**: nasce na primeira folha editada. **Sem teto** desde a S-605: com o caderno (S-610) ela só guarda o trabalho de quem não tem caderno — a folha cujo livro sumiu, ou o caderno que outra janela trava |
| `data/cadernos/<livro>_<identidade>/` | **o caderno do livro da aba Texto** (S-610): uma folha lida ou corrigida por `.cvtxt` (`folha-0012.cvtxt`), a versão de quando a pessoa chegou a ela (`.anterior.cvtxt`), o que o motor leu (`.lida.cvtxt`), o `indice.json` com o estado de cada folha, a `lingua.json` com a língua do livro (S-723) e a trava `caderno.lock`. Achado pelo **conteúdo** do PDF (o primeiro MiB), e não pelo caminho: o livro movido e o duplicado abrem o mesmo | não — **sob demanda**: nasce na primeira folha lida com um livro aberto. É trabalho humano e não tem poda, mas descreve um livro protegido, como `data/estudos/` |
| `data/cache_texto/` | **a leitura do Tesseract guardada** (S-725): um `.json` por lote de linhas, com a chave completa, teto de 200 MB e despejo do usado há mais tempo. Só a janela o usa: a régua e os CLIs leem sempre sem ele. É texto de livro comercial | não — **sob demanda**: nasce na primeira folha lida com a fusão na janela; apagar é sempre seguro, e o menu Texto faz isso |
| `data/quarentena_texto/` | os recortes que saíram da base por rótulo contraditório, na pasta da classe de origem, mais o manifesto que `--desfazer` lê de volta | não — **sob demanda**: nasce no primeiro `cvoff-texto-conflitos --aplicar`. São os mesmos PNGs de `training_data/`, e a pasta existe para que a poda seja reversível |
| `data/faixas_para_transcrever/` | os PNGs das 123 faixas de legenda exportados por `cvoff-texto-placar --exportar`, um por linha da referência, mais o `indice.json` que liga número a livro e página — **a imagem que os motores leem**, para a transcrição humana da S-183 | não — **sob demanda**: nasce no `--exportar` e é refeito a partir de `docs/metrics/texto_faixa_referencia.jsonl`. São recortes de PDF protegido, como o `review_cache` |
| `data/djvu_convertidos/` | o PDF de cada livro em DjVu já aberto (`djvu_io`). Descartável: apagado, o livro é convertido de novo na abertura seguinte | não — **sob demanda**: nasce ao abrir o primeiro DjVu |
| `data/importacao/` | o andamento de cada pasta aberta em *Importar imagens*: um `.json` por pasta e origem, com o status e a leitura de cada imagem. O que um lote decidiu vale para os outros, pelo caminho inteiro da imagem | não — **sob demanda**: nasce ao abrir a primeira pasta |
| `data/marcas/anotacoes.json` | **as marcas impressas nos diagramas**, anotadas à mão na conferência da importação e no Resultado: as de casa por nome da casa e os traços em unidades de casa, pelo SHA-256 da imagem (no Resultado, a do PNG da amostra, que só existe depois do Salvar). É o rótulo do dataset de marcas e fica fora do `labels.csv` de propósito: a marca não é peça. Sem entrada quer dizer que ninguém anotou, e não que a imagem não tem marca. Arquivo ilegível desliga a paleta e nunca é sobrescrito | não — **sob demanda**: nasce na primeira anotação |
| `data/posicoes_do_livro.json` | as posições salvas na janela que ainda não chegaram à suíte (`posicoes_do_livro.py`); a exportação do livro as entrega e as tira daqui, e `cvoff-posicoes` põe nele as que já estavam no `labels.csv` | não — **sob demanda**: nasce na primeira posição salva sem a suíte |
| `data/marcas/teste_congelado.json` | **o teste do modelo de marcas**: os diagramas reais anotados, cada um com a amostra, o SHA-256 dela e o gabarito das casas no dia em que entrou (`teste_de_marcas.py`). Só cresce, por `cvoff-marcas congelar`: o caso que já estava não muda quando a imagem é reanotada, e amostra trocada depois do congelamento é acusada na medição. `cvoff-marcas treinar` tira estas amostras do treino, e o modelo treina só com marca sintética | não — **sob demanda**: nasce no primeiro `cvoff-marcas congelar` |
| `models/*.pt` | checkpoints, com semente, split e métrica gravados | não |
| `PGN/<livro>.pgn` | as posições aceitas | não |
| `PGN/<livro>.review.pgn` | as rejeitadas e as de baixa confiança, com o motivo | não |
| `PGN/<livro>.partial.jsonl` | checkpoint da exportação, apagado ao concluir | não |

**A galeria entra pela metade, e a metade é escolhida** (S-115). São 15,3 MB e 15.412 anotações,
das quais o que a base preencheu volta com `cvoff-games --apply` a partir do cache de posições
— o que **não** volta é a vez a jogar que alguém conferiu na legenda impressa e as 23 partidas
escolhidas a mão na lista de candidatas (S-86). O crivo é o `filled_fields`, que já responde a
pergunta campo a campo, e o extrato são ~214 KB:

```bash
cvoff-gallery --census          # quanto há, e quanto disso é irrecuperável
cvoff-gallery --export-human    # data/gallery/ -> data/gallery_human.jsonl
cvoff-gallery --import-human    # o caminho de volta; o que é da pessoa vence o da base
```

Toda escrita de arquivo de trabalho passa por `atomic_io`: grava num temporário e troca. O
`labels.csv` é 23.421 rótulos de trabalho humano acumulado, e a interface o regrava inteiro a
cada correção. Desde a S-57 o `.pt` também passa por ali — era o maior dos arquivos, o mais
demorado de escrever, e o único cuja escrita acontece numa thread de fundo enquanto outra
pode estar lendo o mesmo caminho.

**O `labels.csv` tem uma porta só: `labels.LabelStore` (S-51).** Antes eram cinco módulos com
pandas, cada um conhecendo o esquema por conta própria — e elas não concordavam: três
caminhos do `audit.py`, todos alcançáveis por `cvoff-audit --fix`, gravavam com `to_csv`
direto no destino, sem escrita atômica e sem a normalização de inteiro da S-58. O `splits.csv`
tinha o mesmo defeito de escrita, e ele carrega uma decisão irreversível na prática.

A regra é verificada por teste (`tests/test_labels.py`), e não por disciplina: a suíte varre a
árvore e falha se `read_csv` ou `to_csv` reaparecerem fora do `labels.py`. Foi essa varredura
que encontrou a **sexta** porta, em `review_queue.rare_classes_from_labels`, que nenhum
levantamento tinha listado.

`LabelStore` usa o `csv` da biblioteca padrão e não pandas. A S-58 existe porque o pandas
infere tipo — `source_page` tem 84,1% de células vazias, a coluna virava `float64` e `20`
voltava `20.0`, e como a gravação relê o arquivo inteiro antes de acrescentar uma linha, uma
amostra nova reescrevia todas as antigas nesse formato. Com `csv.DictReader` não há tipo a
inferir: todas as colunas do esquema são texto. O defeito deixou de ser evitado e passou a não
existir.
