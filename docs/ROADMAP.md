# Roadmap — ChessVisionOFF_Puro

Base: [ANALISE.md](ANALISE.md). Detalhes de implementação: [SPEC.md](SPEC.md). Números medidos: [BASELINE.md](BASELINE.md) e [EXPERIMENTS.md](EXPERIMENTS.md).

> Este documento cobre as **Fases 0 a 6**, todas concluídas. A continuação está em
> [ROADMAP_FASE7.md](ROADMAP_FASE7.md) (Fases 7 a 13) e [SPEC_FASE7.md](SPEC_FASE7.md)
> (S-37 a S-75). Os seis defeitos que a segunda análise abriu — entre eles as 45 amostras que
> não chegavam ao treino porque `ensure_splits` nunca era chamada — estão todos corrigidos.
>
> **As Fases 14 a 19 estão em [ROADMAP_FASE14.md](ROADMAP_FASE14.md)** (avaliação de
> 2026-08-16), especificadas em [SPEC_FASE14.md](SPEC_FASE14.md) (S-95 a S-142). Elas abrem
> com um achado que alcança este documento: **as duas réguas do projeto — o split de teste e o
> conjunto de campo — estão contaminadas pelo que deveriam julgar**, e o 0,9906 que o
> [BASELINE.md](BASELINE.md) publica foi medido sobre um `test` com três diagramas que também
> estão no `train`.

Estimativas em dias de trabalho focado de uma pessoa. As fases são sequenciais por dependência: cada uma depende de algo que a anterior estabelece.

---

## Visão geral

```
Fase 0  Higienização do repositório          1–2 d   ▸ desbloqueia tudo, custo cresce se atrasar
Fase 1  Verdade e medição                    3–5 d   ▸ sem isso "melhorou" é indemonstrável
Fase 2  Precisão do OCR                      5–8 d   ▸ maior ganho de qualidade do projeto
Fase 3  Semântica: lado a jogar e metadados  4–6 d   ▸ concluída — metade dos exercícios saía errada
Fase 4  Produtividade humana                 5–8 d   ▸ concluída — corrigir deixou de ser editar FEN
Fase 5  Modelo e desempenho                  4–6 d   ▸ concluída — 6,11 GiB de RAM viraram 1,27
Fase 6  Consolidação do produto              5–8 d   ▸ unificação, i18n, empacotamento
```

Total: ~27 a 43 dias. As Fases 0 a 2 (9 a 15 dias) entregam a maior parte do valor.

---

## Fase 0 — Higienização do repositório ✅ concluída (2026-07-25)

**Por que primeiro:** é o único item cujo custo aumenta com o tempo. Depois do primeiro commit, 3,3 GB de PNGs e PDFs ficam no histórico do git para sempre.

| # | Entrega | Ref. spec | Status |
|---|---|---|---|
| 0.1 | `.gitignore` cobrindo `data/samples/`, `PDF/`, `PGN/`, `models/*.pt`, `Python-Easy-Chess-GUI-master/`, lixo de raiz | S-01 | ✅ |
| 0.2 | Remover `Python-Easy-Chess-GUI-master/`, `pecg_*` da árvore | S-01 | ✅ removidos do disco |
| 0.3 | Commit inicial com árvore limpa | S-01 | ✅ 41 arquivos, 0,57 MB |
| 0.4 | `pyproject.toml`: `[build-system]`, `[tool.setuptools]` src-layout, `[project.scripts]`, deps de dev, remover markers `<3.9` mortos | S-02 | ✅ |
| 0.5 | Instalação editável funcionando; remover as gambiarras de `sys.path` | S-02 | ✅ 5 removidas |
| 0.6 | `ruff` + `mypy` configurados; CI no GitHub Actions rodando lint + testes | S-03 | ✅ |
| 0.7 | `logging` no lugar de `print`; strings em pt-BR | S-04 | ✅ parcial (ver abaixo) |

**Critério de saída:** atingido. `uv sync --extra dev` → `ruff` limpo, `mypy` limpo em 17 arquivos, `pytest` 8/8, CI verde.

### O que a Fase 0 encontrou de quebrado

Três bugs latentes que as ferramentas expuseram, corrigidos no mesmo commit:

1. **`dataset.py`** — uma célula FEN vazia no `labels.csv` derrubava todo o carregamento com `AttributeError: 'float' object has no attribute 'strip'`. O pandas entrega `NaN` (float) e `is_valid_fen` só capturava `ValueError`. Reproduzido e corrigido.
2. **`pdf_io.render_pdf_page`** — devolvia view somente-leitura sobre o buffer do `Pixmap`; escrita in-place levantava `ValueError`. Agora devolve array próprio e gravável.
3. **`_load_checkpoint`** — duplicado idêntico em `inference.py` e `training.py`; consolidado em `checkpoint.py` com validação de formato.

Efeito colateral útil do gate de plataforma (`sys_platform == 'win32'` em `pythonnet`/`pywebview`): o `uv.lock` perdeu 6 pacotes `pyobjc-*` de macOS **sem alterar nenhuma versão já resolvida**.

### Pendências conhecidas da Fase 0

- **0.7 (acentuação)** — o `logging` está feito e os `except Exception: pass` silenciosos foram eliminados, mas as strings de UI seguem sem acento ("posicao", "Configuracao"). A centralização em `ui/strings.py` depende da decomposição do Tkinter (S-31, Fase 6); acentuar antes disso criaria conflito com aquela refatoração.
- **`requires-python`** — mantido em `==3.10.*`. Relaxar para `>=3.10,<3.14` permitiria matriz de CI, mas exigiria re-resolver o lock; deixado para quando houver motivo.
  ✅ *Resolvida: hoje é `>=3.13,<3.14` no `pyproject.toml`, pela S-830 e a D5 da solidez
  (`ROADMAP_SOLIDEZ.md`).*

---

## Fase 1 — Verdade e medição ✅ concluída (2026-07-25)

**Por que agora:** hoje não existe conjunto de teste. Qualquer mudança da Fase 2 em diante seria adivinhação.

| # | Entrega | Ref. spec | Status |
|---|---|---|---|
| 1.1 | `fen_utils.is_legal_position()` usando `Board.status()`; `is_valid_fen` passa a ser explicitamente sintática | S-05 | ✅ `check_position` devolve os problemas em texto |
| 1.2 | CLI de auditoria: relatório de rótulos ilegais, duplicatas, imagens órfãs | S-06 | ✅ `cvoff-audit` |
| 1.3 | Sanear os 100 rótulos ilegais (49 corrigir/remover; 51 `OPPOSITE_CHECK` → marcar lado a jogar preto) | S-06 | ✅ 0 ilegais em 3.195 linhas |
| 1.4 | Deduplicação por hash perceptual da imagem | S-06 | ✅ resolvida por agrupamento (ver abaixo) |
| 1.5 | Split treino/validação/teste **persistido em arquivo**, estável sob crescimento do dataset | S-07 | ✅ 2.569 / 306 / 320 |
| 1.6 | Harness de avaliação: acurácia por casa, **exata por tabuleiro**, por classe, matriz de confusão, taxa de posição ilegal | S-08 | ✅ `cvoff-eval` |
| 1.7 | Baseline registrado em `docs/BASELINE.md` (número honesto, em conjunto de teste) | S-08 | ✅ [BASELINE.md](BASELINE.md) |
| 1.8 | Testes de `fen_utils`, `dataset`, `inference`; fixtures versionados; teste de regressão de acurácia | S-09 | ⚠ fixtures ✅ (2026-08-18, 134 KB); regressão de **acurácia** depende de decisão (ver abaixo) |

**Critério de saída:** atingido. `cvoff-eval --split test` imprime acurácia exata por tabuleiro; `cvoff-audit` reporta 0 rótulos ilegais; baseline medido com modelo que nunca viu o conjunto de teste.

### Decisões e desvios da Fase 1

- **1.2 mora no pacote, não em `tools/`.** O plano dizia `tools/audit_dataset.py`. Virou `cvoff-audit` (`cli/audit.py` + `audit.py`) porque a lógica de auditoria é testável e reutilizável — `find_duplicate_groups` é usada pelo `splits.py`. Um script solto em `tools/` não seria importável nem entraria no `mypy`. O mesmo vale para `cvoff-eval` no lugar de `tools/evaluate.py`.
- **1.4 — os redundantes ficaram no dataset, de propósito.** A detecção acha 234 amostras redundantes em 220 grupos (~7%). Elas **não** foram removidas: o problema real não era ocupar espaço, era a mesma posição cair em treino *e* em teste. O `splits.py` resolve isso na raiz atribuindo split por **grupo**, não por arquivo. Verificado: **0 dos 220 grupos** está espalhado entre splits. Remover as cópias jogaria fora variações de recorte que são aumento de dados legítimo. Se um dia atrapalharem, `cvoff-audit --dedupe` aplica a remoção.

### Pendências conhecidas da Fase 1

- **1.8 (fixtures e regressão)** — ⚠ **metade entregue em 2026-08-18.** Os fixtures versionados existem: `tests/fixtures/` tem três páginas sintéticas (134 KB no total, contra o teto de 2 MB da S-09) com o gerador ao lado, e `tests/test_fixtures.py` trava contagem, tamanho do recorte, posição dos quads e ordem de leitura. Com elas, `test_detect_boards_still_finds_real_sample` deixou de ler `data/samples/` e de **pular na CI** — era a única cobertura executável do detector sobre imagem, e lá ela não rodava: uma regressão que fizesse `detect_boards` devolver vazio entrava verde.

  **O teste de regressão de acurácia continua aberto, e agora com o motivo medido.** Ele precisa de dois artefatos que estão fora do git: `data/samples/` (peso e licença) e `models/*.pt` (8,4 MB por checkpoint). Sem os dois ele pularia na CI de qualquer forma — a mesma falsa sensação de cobertura de antes, com mais arquivos. E medi-lo sobre as páginas sintéticas daria um número real sobre um domínio que não é o produto. **É decisão do dono do projeto**: versionar um conjunto pequeno de recortes com licença resolvida mais um checkpoint congelado, ou manter o `docs/BASELINE.md` como trava manual. Enquanto não for tomada, é o BASELINE que cumpre o papel.
- ~~**O checkpoint não guarda com que `val_loss` foi salvo.**~~ **Resolvido na Fase 5 (item 5.3):** o checkpoint grava `best_metric` e `best_epoch`, e a retomada os lê de volta em vez de recomeçar em infinito. A métrica também mudou — é `val_board_exact_acc`, não `val_loss` (item 5.4).

---

## Fase 2 — Precisão do OCR ✅ entregue (2026-07-26); **critério de saída fechado em 2026-08-22**

**Por que é o núcleo:** ganho de precisão sem retreinar o modelo. Todos os itens exploram informação que já existe e está sendo descartada.

| # | Entrega | Ref. spec | Status |
|---|---|---|---|
| 2.1 | `predict_board()` retorna distribuição por casa, não só o argmax | S-10 | ✅ `BoardPrediction.probs` |
| 2.2 | Confiança = mínimo/entropia por casa em vez de média; `min_square_confidence` no `DiagramPosition` | S-10 | ✅ mínimo, entropia e `uncertain_squares` |
| 2.3 | **Decodificação com restrições**: busca sobre as probabilidades por casa sujeita às regras (1 rei de cada cor, ≤8 peões, nada na 1ª/8ª fila, ≤16 peças) | S-11 | ✅ `decode.py` |
| 2.4 | Extração de diagrama por **imagem embutida** do PDF (`page.get_image_info`) com recorte da moldura/legenda | S-12 | ✅ `detection/embedded.py` |
| 2.5 | Detector híbrido: candidatos embutidos + contorno, desempate por legalidade e concordância | S-12 | ✅ `detection/hybrid.py`, com desempate diferente (ver abaixo) |
| 2.6 | Auto-orientação por tentativa (0°/180°) escolhendo a mais plausível; `rotate_180` deixa de ser global | S-13 | ✅ `predict_with_orientation` |
| 2.7 | Unificar `reading_order` entre GUI e export (padrão único, configurável) | S-14 | ✅ `DEFAULT_READING_ORDER` + header `[ReadingOrder]` |
| 2.8 | Gate de exportação: posições ilegais ou de baixa confiança vão para `*.review.pgn` separado | S-15 | ✅ `ExportReport` |

**Critério de saída:** zero posições ilegais no PGN exportado dos 27 PDFs; acurácia exata por tabuleiro no conjunto de teste ≥ baseline + margem medida; erros K↔Q do `1937 Kemeri.pdf` corrigidos.

**Conferido em 2026-08-18: as oito entregas estão feitas, e a terceira parte do critério está
medida — a primeira nunca foi.** Os erros do Kemeri caíram de **16 ilegais para 2** (medido na
própria fase), e a acurácia de teste está no `BASELINE.md`. Já *"zero posições ilegais no PGN
exportado dos 27 PDFs"* exige exportar o acervo inteiro, e o acervo cresceu para 39 livros desde
que a frase foi escrita. Isso é uma execução de `cvoff-batch` de horas sobre os PDFs do dono —
não é código pendente, é uma medição que só faz sentido na máquina que tem os livros.

### A medição do acervo, 2026-08-22: **0 ilegais em 29.322 posições**

`cvoff-batch PDF --output PGN_fase2_20260822`, na máquina que tem os livros. **41 PDFs, 20.089
páginas, 3 h 25 min, nenhum livro falhou.** Relatório em
[batch_fase2_20260822.json](metrics/batch_fase2_20260822.json).

| | |
|---|---|
| aceitos (foram para o PGN) | **29.322** |
| mandados para `*.review.pgn` | 2.660 |
| recusados | 153 |
| **posições ilegais no PGN exportado** | **0** |

Conferido lendo **toda** `[FEN "..."]` dos 41 PGN aceitos e aplicando `fen_utils.check_position`
— não o contador do relatório, que conta aceite e não legalidade. Zero ilegais, zero fatais,
zero que só precisassem trocar o lado a jogar.

**E o contrafactual está no mesmo disco:** os `*.review.pgn` guardam 2.813 posições, das quais
**261 são ilegais** (153 por regra dura). O gate não é decorativo — ele desviou 261 posições
ilegais e deixou passar nenhuma. É a S-15 fazendo exatamente o que foi escrita para fazer.

**A saída ficou em `PGN_fase2_20260822/`, não em `PGN/`**: a medição não é entrega, e
sobrescrever os PGN que já estavam lá custaria o que houvesse de trabalho neles.

#### O que a varredura mostrou de novo

**Cinco livros exportam zero** — `Koblenz`, `Levenfis`, `Melhores Finais de Capablanca`,
`Niemeijer` e `Stefaniu`, 1.077 páginas somadas. Não é o gate sendo severo: a confiança mínima
média deles fica entre **0,034 e 0,246**, contra 0,99 dos que exportam quase tudo. É o achado
da 6.6 confirmado em escala de acervo, e a taxa de aceitação por livro continua sendo o número
que diz onde vale gastar rótulo novo.

**O mesmo livro em duas digitalizações dá dois resultados incompatíveis, e não por leitura:**

| | páginas | detectados | aceitos | conf. mín. média |
|---|---|---|---|---|
| `Melhores Finais de Capablanca ... - Copia.pdf` | 423 | 163 | **0** | 0,171 |
| `Melhores Finais de Capablanca ... - Copia_hq.pdf` | 423 | **4** | 4 | 0,987 |

A versão `hq` não é lida pior — ela quase não é **detectada**: 4 diagramas em 423 páginas,
contra 163 da outra, e a varredura inteira dela levou 40 s contra 184 s. O par `400
Quebra-cabeças`/`_hq` não tem esse problema (1.118 contra 1.112 aceitos), então não é uma regra
sobre "hq". É um caso para a Fase 19, que é onde a detecção ganha instrumento.

**Baseline a bater:** 0,9906 de acurácia exata por tabuleiro no split `test` — ver [BASELINE.md](BASELINE.md). Atenção ao que esse número não é: com 3 erros em 320 tabuleiros, meio ponto de diferença é ruído, e a acurácia num PDF nunca revisado é muito mais baixa (46 dos 47 tabuleiros do Kemeri ficam abaixo do limiar de aceite).

### O que a primeira metade da Fase 2 mediu

Números completos em [BASELINE.md](BASELINE.md). O resumo:

- **A média das confianças era o número errado.** No conjunto de teste ela fica em 0,999 quando o tabuleiro está exato e ~0,75 nas casas erradas — mas 77% das casas são vazias e triviais, então a média do tabuleiro fica ~0,97 *mesmo com erro*. O mínimo por casa separa muito melhor: AUC 0,919 contra 0,905 da média. É por isso que a barra de status e os headers do PGN passaram a mostrar o mínimo primeiro.
- **A decodificação com restrições não muda nada no conjunto de teste — e muda muito no PDF.** No teste o argmax já produz 0 posições ilegais em 320 tabuleiros, então a busca nunca é acionada: o conjunto de teste é limpo demais para medir a S-11. Em `1937 Kemeri.pdf` (páginas 10–69, 47 tabuleiros), a ilegalidade real cai de **16 para 2**. Em nenhuma medição uma casa que o argmax acertava foi estragada.
- **2.7 era um bug de configuração, não de algoritmo.** `detect_boards` tinha `"row"` por padrão e a exportação passava `"column"`: numa página de duas colunas o `[Diagram "2"]` do PGN apontava para outra posição que a da tela. Os frontends nunca passavam o parâmetro, então herdavam o padrão errado.

### 2.4 e 2.5 — o levantamento mudou o peso do item, e a arbitragem mudou de forma

**Primeiro, quantos livros isso alcança.** A S-12 mede três PDFs e conclui que o diagrama vem
como imagem embutida. Levantados os 27, amostrando 12 páginas do meio de cada:

| o que a página tem | livros | a imagem embutida serve? |
|---|---|---|
| imagem quadrada por diagrama | **10** | sim |
| a página inteira é um scan | **12** | não: uma imagem só, cobrindo tudo |
| diagrama vetorial/fonte | 2 | não: não há imagem |
| misto | 3 | às vezes |

Ou seja, o caminho por contorno **não** é fallback para caso exótico, é a maioria do acervo.
Isso não derruba o item — os 10 incluem justamente os piores para o contorno (`1937 Kemeri`,
`AAGAARD`, `Schiller`, `Karpov`) — mas muda o que precisa ser robusto: o híbrido tem de sair
idêntico ao detector atual nos 14 livros sem imagem embutida, e sai (verificado).

**Segundo, as duas fontes não competem pela mesma coisa.** A S-12 propõe, quando elas
discordam, ler as duas e arbitrar por legalidade. Medido em 10 páginas de cada livro:

| livro | embutida crua | embutida + warp | contorno puro |
|---|---|---|---|
| `1937 Kemeri` | 0,478 / 0 ilegais | **0,538 / 0** | 0,431 / **2 ilegais** |
| `Schiller` | 0,137 / 0 | **0,360 / 0** | 0,257 / 0 |
| `Karpov 1` | 0,906 / 0 | **0,962** / 1 | 0,948 / 0 |
| `Euwe Band 1-2` | 0,010 / 1 | **0,025 / 1** | 0,014 / 2 |

O bbox embutido é melhor em **localizar** (sabe o que é diagrama e o que é figura); o warp por
contorno é melhor em **alinhar** (acha os cantos exatos, e recortar o bbox cru deixa a grade
8×8 fora de registro). Então não há o que arbitrar: a composição certa é **uma por candidato**
— bbox para saber onde olhar, contorno rodado *dentro* dele para alinhar. Sai melhor que as
duas fontes isoladas em 4 dos 5 livros, empata no quinto, e não paga inferência dupla.

**Terceiro, a tensão que não tem solução limpa.** Duas medições se contradizem:

- Unir as fontes cegamente traz de volta o falso positivo que a embutida evitava (Kemeri: a
  figura que rende `8/8/8/8/8/8/8/8` volta pela porta do contorno).
- Mas tratar a lista embutida como completa **perde diagrama de verdade**: no `Schiller` e no
  `Karpov`, 4 por livro que o contorno acha não estão declarados como imagem.

Tentei um prior de tamanho para separar os dois casos; ele recupera o Schiller e o Karpov mas
não pega o falso positivo do Kemeri, que tem tamanho parecido com os diagramas reais. Diante
disso escolhi **recall**: diagrama perdido na detecção desaparece em silêncio e nada
downstream recupera, enquanto leitura ilegal é exatamente o que o gate da S-15 rejeita — e de
fato os 2 do Kemeri aparecem como "2 rejeitados" no export. Precisão é problema do gate,
recall é problema do detector.

Resultado no acervo (9 livros dos três grupos, 10 páginas cada): **281 diagramas detectados
contra 281** do detector atual, mesmo número de leituras-lixo, e confiança mínima média de
0,691 para **0,716**. No produto, o export das páginas 10–69 do Kemeri vai de **1 diagrama
aceito para 5**; o Reinfeld segue em 40 de 40, sem regressão.

**Consequência de projeto:** GUI e exportação passam a usar o mesmo
`detect_diagrams_in_pdf_page`. Deixar a GUI no contorno enquanto o export usa o híbrido
recriaria, no recorte, exatamente o bug que a S-14 corrigiu na numeração.

### 2.6 — o que a medição mudou no plano, e a armadilha que ela quase deixou passar

A S-13 propunha decidir a orientação por legalidade em primeiro lugar, `min_confidence` em
segundo e prior estrutural (peões **e reis**) como desempate leve. Medido nos 320 tabuleiros
do split de teste, cada sinal isolado:

| sinal | aponta certo | aponta errado | empata |
|---|---|---|---|
| legalidade | 52 | 0 | **268** |
| `min_confidence` | **320** | 0 | 0 |
| prior de peões | 264 | 9 | 47 |
| prior de reis | 267 | **37** | 16 |

A legalidade **não** pode ser o critério dominante: girar a posição 180° manda peão branco da
fila `r` para a `9-r`, e 2..7 vira 7..2 — continua legal. Ela cala em 84% dos casos, embora
nunca erre, então ficou como primeiro filtro. O prior de **reis** erra 37 vezes e ficou fora.

**A armadilha.** Com essa medição o critério de aceite passou de primeira: girando o conjunto
de teste inteiro, 0,9906 no original e 0,9906 no girado. Mas rodar num PDF de verdade mostrou
regressão: 8 dos 47 diagramas do Kemeri giraram sem motivo. Duas páginas cuja leitura de pé
era uma posição de meio-jogo claramente correta (`Q3brk1/pp2q1p1/...`, peões +3,5) tinham
margem de confiança de **0,001** e **0,019**.

A razão: no split de teste a orientação certa tem confiança ~1,0 e a girada ~0,07, então a
margem é enorme. Em página difícil as duas caem para ~0,04 e a margem vira ruído. O
`min_confidence` mede a *aparência* das peças e some junto com ela; o prior de peões mede a
*estrutura da posição* e continua informativo exatamente ali (+3,8 contra −4,2 nos mesmos
casos). Daí a regra por regime, em `predict_with_orientation`:

1. Uma orientação ilegal e a outra não → a legal.
2. Margem de confiança ≥ 0,20 → a mais confiante.
3. Senão, peões decidem por ≥ 1 fila → a que eles apontam.
4. Senão → a mais confiante, marcada `ambiguous` e mandada para revisão.

Resultado: as rotações espúrias do Kemeri caem de 8 para 6, e as 6 restantes são leituras
degeneradas (sem peão de alguma cor) das quais 5 saem marcadas para revisão. O critério de
aceite continua atingido.

**A lição de método:** conjunto de teste limpo não prova comportamento em entrada suja. Foi a
segunda vez nesta fase que o número do split de teste disse "não muda nada" ou "está ótimo" e
o PDF real discordou — a primeira foi a S-11.

### Pendência da S-13: diagrama impresso do ponto de vista das pretas

O que 2.6 resolve é **imagem de cabeça para baixo**: aí as peças aparecem invertidas e o
reparo é girar os pixels. Livro que imprime o diagrama do ponto de vista das pretas é outro
problema: as peças estão desenhadas para cima e o que muda é o mapeamento casa→índice. Girar
a imagem estragaria a leitura; o certo é inverter a ordem das 64 casas, o que **não custa
inferência nova**.

E os sinais são outros: como as imagens de casa são idênticas nas duas interpretações, o
`min_confidence` é rigorosamente igual e não diz nada. Só o prior estrutural pode decidir —
que é justamente o sinal mais fraco. Não medi quantos diagramas assim existem nos 27 PDFs;
antes de implementar, vale contar.

✅ *Resolvida em 2026-09-21 (passo C10 do ciclo 2 do OCR_UI, `20774104`), pelo sinal que este texto
não tinha: as coordenadas impressas na borda. Quando a página as traz, `pdf_text.board_coordinates_for`
as lê, e a `CoordinateRule` de `orientation.py` gira o mapeamento sem girar a imagem
(`black_point_of_view`), com teste em `tests/test_orientation.py`. Onde a camada de texto não tem as
coordenadas, nada mudou: o prior estrutural continua sendo o único sinal.*

✅ *E onde a régua é **pixel da imagem**, em 2026-12-07 (`coordenadas_na_imagem.py`). O caso apareceu
medido no Hansen (`PDF Digitais/`): 984 dos 4.793 diagramas dos 13 livros estão do lado das pretas,
com a régua ``1..8``/``H..A`` desenhada na imagem embutida, onde a camada de texto não alcança; no
`Workbook`, os 63 desses que estão no EPUB só batiam com o gabarito com a FEN girada. A régua é lida
pelo classificador de glifos restrito às oito classes de cada eixo, e decide pela verossimilhança
das duas hipóteses inteiras: 1.393 certos, 0 errados e 118 calados contra o EPUB, e nenhum diagrama
dos 38 livros do `PDF/` virado para as pretas. Sem o `char_classifier.pt` instalado a leitura cala.
Onde nem a camada nem a imagem têm régua, o prior estrutural continua sendo o único sinal.
O campo da S-99 pegou o que o Hansen não pegava: a caixa da p. 100 do `Schiller` traz o título
acima do tabuleiro, e um quadrado encostado no topo leu as peças da primeira fila como colunas
``h..a`` -- caixa fora do quadrado sem aperto agora cala (`QUADRATURA_DA_CAIXA`), e o campo voltou
idêntico nos quatro modelos. O custo some no ruído do `cvoff-field`: 67,7 s contra 66,4 s com a
máquina ociosa (lado a lado sob contenção, 175 s contra 156 s do `main`); no censo do acervo, 86 ms
de mediana por caixa. O relatório grava `glyph_model`: sem os pesos a régua cala, e o mesmo código
mede outro número.*

### Decisão pendente: qual modelo o app usa

`DEFAULT_MODEL_PATH` continua apontando para `models/piece_classifier.pt`, o checkpoint
antigo treinado sobre todo o dataset. Ele é **pior** que o baseline no conjunto de teste
(0,9875 contra 0,9906), apesar de tê-lo visto no treino.

Trocar o default não é automático porque nenhuma das duas opções é a certa:

- `piece_classifier_baseline.pt` mede generalização de forma honesta, mas foi treinado com
  2.569 dos 3.195 tabuleiros — desperdiça 20% dos dados de propósito, para manter `test`
  reservado.
- O modelo **de produção** ideal treina em `train` + `val` (2.875 tabuleiros) e mantém só o
  `test` de fora. Esse checkpoint ainda não existe.

Enquanto não existir, o baseline serve para medir e o antigo para usar. Vale produzir o de
produção junto com a S-27, que arruma o treino reprodutível.

### Decisões da Fase 2

- **Posição rejeitada vai para o `.review.pgn`, não para o lixo.** A S-15 diz que a rejeitada "não vai para PGN; entra no relatório". Aqui ela vai para o arquivo de revisão junto com as de baixa confiança, marcada com `[Review "ilegal: ..."]`. O motivo: uma posição ilegal costuma estar a uma casa da correta, e é exatamente o que vale a pena corrigir à mão — descartá-la perderia o diagrama. O que a S-15 exige de fato, o PGN **principal** sem nenhuma posição ilegal, continua garantido.
- **Limiar de aceite em 0,80 é provisório.** Escolhido a partir da distribuição medida (mínimo ≥ 0,90 em quase todo tabuleiro exato). O número derivado da curva de calibração só sai com a S-28.

---

## Fase 3 — Semântica: lado a jogar e metadados ✅ concluída (2026-07-26)

**Por que:** até aqui 100% dos exercícios saíam como "brancas jogam"; em livros de tática ~50% está errado. Era o maior erro semântico do produto.

| # | Entrega | Ref. spec | Status |
|---|---|---|---|
| 3.1 | Extração do texto vizinho ao diagrama + associação por proximidade geométrica | S-16 | ✅ `pdf_text.py`, por linha e por grupo (ver abaixo) |
| 3.2 | Classificador de lado a jogar por padrões multilíngue | S-16 | ✅ pt/en/de/es/fr + símbolos |
| 3.3 | Inferência de lado a jogar por legalidade quando não há texto | S-17 | ✅ `semantics.infer_side_to_move` |
| 3.4 | Inferência de direitos de roque a partir da posição de reis/torres | S-17 | ✅ `infer_castling_rights` + `[CastlingSource]` |
| 3.5 | Metadados no PGN: número do exercício, jogadores, evento, ano | S-18 | ✅ headers novos em `build_pgn_games` |
| 3.6 | Campo `side_to_move` no `labels.csv` e na UI de correção | S-19 | ✅ esquema novo, `cvoff-migrate-labels`, Tkinter e Streamlit |
| 3.7 | Deduplicação de diagramas repetidos entre páginas | S-18 | ✅ `mark_duplicates` + `--dedupe` |

**Critério de saída:** atingido nos livros onde ele é mensurável, e **impossível no livro que o texto do roadmap escolheu** — ver a última seção.

### O levantamento que decidiu o desenho: quantos livros o texto alcança

Os 27 PDFs, 40 páginas amostradas de cada:

| a camada de texto declara o lado a jogar | livros |
|---|---|
| sim, em legenda ao lado de cada diagrama | **3** |
| tem texto, mas sem declarar o lado | 12 |
| não tem camada de texto (scan puro) | 12 |

O texto resolve a minoria — e é por isso que a S-17 não é um complemento da S-16, é metade do
item. Nos 24 livros restantes a única fonte é a própria posição.

Rodar os padrões na página inteira dá a impressão de cobertura muito maior: 8 livros
"parciais". Todos são falso positivo de prosa — `"se as brancas jogarem 32 f2×g2"`,
`"it was possible for White to play 20.Nd3"`, `"White moves first"` numa nota de rodapé. O
que separa declaração de comentário não é o padrão, é onde ele está.

### O que a S-16 supunha e a medição desmentiu

**A legenda fica acima, não abaixo.** A spec manda priorizar o texto abaixo do diagrama. Dos
quatro livros com legenda, três a põem acima (`Schiller`, `AAGAARD`, `Karpov`); só o
`400 Quebra-cabeças` a põe abaixo.

E o lado não é detalhe de apresentação: é o que decide **de quem é cada legenda**. No `Karpov`
o vão acima do diagrama mede 10 pt e o abaixo 7 pt, então por distância pura cada diagrama
rouba a legenda do diagrama seguinte e a página inteira sai deslocada de um exercício — o
`№79` vira `№81`. Mesmo erro no `Schiller`. A correção é decidir o lado **por página** (o lado
que consegue legenda para mais diagramas vence) e só então distribuir.

**A unidade é o grupo, não a linha nem o bloco.** Um bloco do `Karpov` cobre as legendas das
duas colunas (`№79. Steinitz - Bird` em x 82–181 e `№80. Steinitz - Mortimer` em x 278–402):
associado inteiro, cada diagrama herda o adversário do vizinho. Mas distribuir linha a linha
quebra o `Schiller`, onde o `6` da legenda de baixo cai a 15 pt do diagrama de cima e a 31 pt
do seu — o número não anda sozinho, pertence ao mesmo bloco que os jogadores e o evento. A
unidade certa é o bloco quebrado por coluna.

**Prosa não é legenda, mas cortar toda prosa custa recall.** O crivo por formato (bloco curto)
dá precisão, e derrubaria os exercícios do `AAGAARD`, que grudam o enunciado no comentário
(`"Black to play - Mark Dvoretsky invented this variation..."`). O que separa os dois casos é
a posição na linha: os falsos positivos medidos são todos oracionais e ficam no meio da frase;
os verdadeiros em parágrafo **abrem** a linha. Em legenda o padrão vale onde estiver.

**Não existe deslocamento constante entre número impresso e índice da página.** A primeira
versão do filtro de numeração media essa constante amostrando o documento. No `Reinfeld 1001`
ela vai de **-10 na página 46 a -29 na 1012**, porque o scan tem páginas a mais que o livro.
O que um número de página é não é uma função afim do índice: é um contador *localmente*
consecutivo, e é assim que ele é reconhecido agora — a página vizinha traz o sucessor dele na
mesma coluna. Sem esse filtro o `Reinfeld` reporta "exercício 10" para o número da página, que
fica a 16 pt do diagrama e escapa da faixa de margem.

**O português do acervo tem cinco formas, não duas.** Levantadas as legendas dos 400
exercícios do `400 Quebra-cabeças`: `brancas jogam` (117), `jogada das pretas` (52), `jogada
de pretas` (27), `pretas jogam` (13), `jogar de pretas` (12), `jogam as pretas` (1). Cobrir só
as duas formas que a spec lista deixava 39 exercícios sem lado a jogar num livro que declara
todos — foi o que a primeira medição do critério de aceite mostrou (74%).

### Critério de aceite da S-16, medido

Verdade independente do próprio extrator: no `400 Quebra-cabeças` o número esperado vem da
aritmética (1 diagrama por página, `página - 9`) e não do texto; no `AAGAARD` o lado a jogar é
conferido pelo **multiconjunto** de declarações da página inteira, o que testa a associação,
que é o que pode dar errado.

| livro | amostra | lado a jogar | nº do exercício |
|---|---|---|---|
| `400 Quebra-cabeças` | 50 exercícios | **100%** (50/50) | **100%** (50/50) |
| `AAGAARD - Practical Chess Defence` | 89 declarações / 90 números | **98,9%** | **94,4%** |

Alvos da S-16: ≥95% e ≥90%. Atingidos.

### Critério de aceite da S-17, medido no dataset

Aplicada a regra "o lado que não joga não pode estar em xeque" aos 3.195 rótulos do
`labels.csv`:

- os **51** rótulos que a Fase 1 corrigiu à mão como `OPPOSITE_CHECK` são recuperados
  **51/51** pela regra, sem que ninguém lhe dissesse a resposta;
- **0** posições legais são alteradas;
- ao todo 118 rótulos têm a vez imposta pela posição; os outros 3.077 não têm resposta e ficam
  no padrão, declarado como padrão.

### O efeito no produto

Exportação real, mesmo modelo e mesmas páginas:

| livro (páginas) | diagramas | lado do texto | da legalidade | assumido | saem "pretas jogam" |
|---|---|---|---|---|---|
| `400 Quebra-cabeças` (20–69) | 50 | 50 | 0 | 0 | **21** |
| `AAGAARD` (99–129) | 102 | 88 | 4 | 10 | **55** |
| `Schiller` (20–49) | 178 | 0 | 30 | 148 | **25** |
| `1937 Kemeri` (10–69) | 47 | 7 | 4 | 36 | **5** |
| `Reinfeld 1001` (10–69) | 59 | 0 | 0 | 59 | 0 |

As 106 posições que saem como "pretas jogam" saíam todas erradas antes. E o gancho que a
Fase 2 deixou fechou: no `AAGAARD` a fila de revisão cai de **7 para 1**, porque o xeque
invertido que a S-15 mandava conferir agora tem resposta — 4 pela legalidade e 2 pelo texto.

### Decisões da Fase 3

- **A legalidade vence o texto quando eles discordam, e o caso vai para revisão.** Emitir uma
  FEN que se sabe ilegal seria pior de todos os jeitos, e é o que o gate rejeitaria adiante.
  Mas a discordância significa que uma das duas fontes está errada — casa lida errado ou
  legenda associada ao diagrama vizinho —, e as duas causas merecem olho humano.
- **Lado a jogar assumido continua sendo aceito pelo gate.** Ele é a maioria (3.077 dos 3.195
  rótulos, 148 dos 178 diagramas do `Schiller`): mandá-lo para revisão mandaria quase tudo.
  O que muda é o PGN registrar `[SideToMoveSource "default"]`, para que "brancas jogam" possa
  ser conferido em vez de apenas acreditado.
- **A migração do `labels.csv` não preenche `w` no que não tem resposta.** Gravar o padrão
  numa coluna nova repetiria exatamente o erro que a S-19 existe para corrigir, agora com
  aparência de dado conferido. Fica vazia, que é o que ela é.
- **Deduplicação anota por padrão e só remove sob `--dedupe`.** A mesma posição aparecer duas
  vezes é comum e legítimo — enunciado e solução, ou o mesmo final em capítulos diferentes.
  Nas páginas medidas há 1 repetição em 436 diagramas; remover por conta própria custaria mais
  do que resolveria.
- **O roque inferido entra por padrão, marcado como inferido.** A posição não diz se o rei já
  se moveu, só que ele *poderia* não ter se movido. O erro tem lado: num meio-jogo com rei em
  e1 e torres nos cantos, `KQkq` é quase sempre certo; num final onde seria falso, é
  irrelevante. O `-` fixo de antes errava em toda posição de abertura.

### A pendência que a Fase 3 não resolve, e o critério de saída que não dá para atingir

O critério escrito neste roadmap pede ≥95% de acerto de lado a jogar em 50 exercícios do
`1001 Winning Chess Sacrifices`. Medido: esse livro **não tem** o que ler. A camada de texto
tem uma única linha por página — o número impresso — e nenhuma das 59 posições exportadas das
páginas 10–69 tem a vez imposta pela posição. Todas caem no padrão. Não há fonte de informação
no arquivo que responda à pergunta, e nenhuma implementação da S-16 ou da S-17 mudaria isso.

O critério da S-16, que nomeia o `AAGAARD` e o `400 Quebra-cabeças`, é o mensurável, e foi
atingido nos dois. Para os 12 livros sem camada de texto e sem xeque no diagrama, o lado a
jogar continua sendo um palpite — agora um palpite **declarado como tal**. Resolvê-lo de
verdade exige o motor da S-33 (o lado com ameaça imediata costuma ser o que joga) ou OCR sobre
a imagem da página, e nenhum dos dois pertence a esta fase.

---

## Fase 4 — Produtividade humana ✅ concluída (2026-07-26)

**Por que:** com a Fase 2 pronta, o gargalo passa a ser o tempo do usuário corrigindo. Até aqui corrigir significava editar uma string FEN à mão.

| # | Entrega | Ref. spec | Status |
|---|---|---|---|
| 4.1 | **Editor de posição por clique/arraste** na aba de resultado (reaproveitar o código de arraste do tabuleiro de estudo) | S-20 | ✅ `ui/board_widget.py`, usado nos **dois** painéis |
| 4.2 | **Heatmap de incerteza**: casas de baixa confiança destacadas no tabuleiro reconhecido | S-21 | ✅ com tooltip das 3 classes e marca das casas da S-11 |
| 4.3 | Painel de legalidade: mostra o `Board.status()` em linguagem clara ("faltando rei preto") | S-21 | ✅ `ui/legality.py`, com as **casas culpadas** |
| 4.4 | Fila de revisão ordenada por incerteza (aprendizado ativo) atravessando páginas | S-22 | ✅ `review_queue.py` + `cvoff-review` + aba |
| 4.5 | Navegador/editor do dataset: listar, filtrar por status, recorrigir, remover amostras | S-23 | ✅ `dataset_browser.py` + aba "Dataset" |
| 4.6 | Exportação com cancelamento e retomada (checkpoint por página) | S-24 | ✅ `.partial.jsonl`; paralelização não (ver abaixo) |
| 4.7 | Atalhos de teclado para o ciclo corrigir→salvar→próximo | S-20 | ✅ com guarda de foco |
| 4.8 | Escrita atômica do estado da app; parar de silenciar exceções | S-25 | ✅ `atomic_io.py` + `ui/state.py`, e o `labels.csv` junto |

**Critério de saída:** o da S-20 (≤3 ações de mouse por peça) está atingido e é verificável por
construção. O de tempo (≥50% em 20 diagramas) **não foi medido**: exige um humano cronometrado
nas duas versões, e não há registro do "antes". O que dá para afirmar sem cronômetro está na
próxima seção.

### O que mudou no custo de uma correção

Antes: selecionar o `ttk.Entry`, achar o caractere da casa na string FEN — o que exige contar
casas mentalmente, porque `4k3/8/8/8/2B5/...` não diz onde é `c4` —, digitar, `Enter`. Agora:

| gesto | ações de mouse |
|---|---|
| peça na casa errada | 1 (arrastar) |
| peça de classe errada | 2 (clicar na paleta, clicar na casa) |
| peça sobrando | 1 (botão direito) |
| lado a jogar errado | 1 (rádio "Pretas") |

E o ciclo inteiro tem teclado: `←`/`→` navegam diagramas, `Ctrl+S` salva, `Ctrl+Shift+S` salva
todos, `Ctrl+R` refaz o OCR da página, `Del` apaga a peça selecionada, `Ctrl+N` puxa o próximo
item da fila de revisão. Os atalhos ficam desligados quando o foco está num campo de texto —
sem essa guarda, `←` dentro do campo de FEN trocaria de diagrama em vez de mover o cursor.

### O critério da S-22, medido contra verdade real

A comparação que a S-22 pede ("topo da fila x 20 aleatórios") só significa algo se o erro for
medido contra o **rótulo**, e não contra os mesmos sinais que ordenaram a fila. O único lugar
do projeto com verdade é o split de teste. Rodando o `piece_classifier_baseline.pt` nos 320
tabuleiros e ordenando-os como a fila ordenaria:

| | taxa de erro real (tabuleiro exato) |
|---|---|
| **topo da fila** (os 3 que ela seleciona) | **66,7%** (2 de 3) |
| 20 sorteados (média de 1.000 sorteios) | 1,0% |
| conjunto inteiro | 0,94% (3 de 320) |

Enriquecimento de ~71×. Critério atingido — com duas ressalvas que valem mais que o número:

**A fila tem recall de 2/3, e o erro que ela perde é o pior tipo.** A terceira falha lê um
bispo como peão em `c2` **com confiança 0,9997** e entropia média de 0,00004. Nenhum sinal da
S-22 a enxerga, porque não há sinal nenhum: o modelo está errado e seguro. Priorizar por
incerteza acha erro inseguro; erro confiante é problema de calibração (S-28) ou de modelo.

**A seletividade da fila varia com a qualidade do livro, não é uma constante.** Medido em 60
páginas de cada:

| livro | diagramas varridos | entraram na fila |
|---|---|---|
| `1001 Winning Chess Sacrifices` | 59 | **0** |
| split de teste (dataset limpo) | 320 | 3 (0,9%) |
| `1937 Kemeri` | 47 | **30 (64%)** |

O Reinfeld esvazia a fila, e é a resposta certa: são 59 leituras sem nada a dizer sobre elas. O
Kemeri enche, e também é a resposta certa. Mas isso desfaz a promessa aritmética da S-22 ("430
revisões viram 30"): no livro em que a fila mais importaria, ela filtra pouco mais de um terço.
O ganho real dela ali é a **ordem**, não o corte — os dois ilegais aparecem em 1º e 2º, e as
cinco orientações ambíguas logo atrás, antes de qualquer coisa que seja só confiança baixa.

### O critério da S-24, medido no livro de 1.121 páginas

| o que a S-24 exige | medido |
|---|---|
| cancelar responde em < 2 s | **0,112 s** (`1001 Winning Chess Sacrifices`, 1.121 páginas) |
| cancelar preserva o parcial | ✅ 39 páginas gravadas, 21 KB de `.partial.jsonl` |
| retomar produz o mesmo PGN de uma execução sem interrupção | ✅ **byte a byte**, principal e `.review.pgn` (`1937 Kemeri`, páginas 10–70, 13.681 bytes) |

O cancelamento é conferido **entre** páginas, não dentro da inferência: o pior caso é uma
página, e uma página a 220 DPI leva ~0,18 s. Interromper no meio de uma página tornaria o
parcial inconsistente para ganhar 0,1 s.

### Decisões da Fase 4

- **A "discordância entre fontes de detecção" da S-22 não existe mais, e foi substituída.** A
  S-22 lista "fontes de detecção discordantes (S-12)" como segundo critério de prioridade. Ela
  foi escrita quando a S-12 previa ler o diagrama pelas duas fontes e arbitrar. A medição da
  Fase 2 mudou isso: imagem embutida **localiza** e contorno **alinha**, uma leitura por
  candidato — não há duas leituras para discordarem. O que existe e é discordância de fonte de
  verdade é a da Fase 3: texto do PDF contra legalidade da posição (`SideToMove.conflicting`).
  Entrou no lugar, com o mesmo peso relativo.
- **A orientação ambígua entrou como segundo critério, acima de tudo que é confiança.** A S-22
  não a lista porque a S-13 não existia quando ela foi escrita. É o item mais caro da fila: uma
  casa insegura custa uma correção, um diagrama de cabeça para baixo custa o diagrama.
- **A fila guarda as 64 confianças, e não a `BoardPrediction`.** A S-22 põe `prediction:
  BoardPrediction` no `ReviewItem`. A matriz (64, 13) não é serializável em JSON de forma útil e
  custaria ~5,6 MB por livro; as 64 confianças da classe escolhida custam ~1 KB por item e são o
  que o heatmap precisa. O tooltip das 3 classes, que precisa da matriz, reaparece quando o
  usuário roda o OCR de novo na página — que é o gesto de quem quer olhar aquela casa a fundo.
- **Entropia sozinha não põe ninguém na fila.** Ela pontua em todo diagrama e serve para
  desempatar. Se bastasse para entrar, a fila teria os 320 tabuleiros do conjunto de teste.
- **Classe rara é um sinal que nunca dispara neste dataset.** Medido: nenhuma das 12 classes de
  peça fica abaixo de 0,5% das casas rotuladas. O código está lá e é testado, mas hoje ele não
  muda nenhuma ordem — e dizer isso vale mais do que deixar acreditarem que ele contribui.
- **O parcial é JSONL por página, não JSON reescrito.** Acrescentar não reescreve (evita
  O(páginas²) e uma janela de truncamento por página), e linha rasgada por interrupção é
  detectável e descartável — as anteriores continuam válidas. Um JSON único cortado ao meio não
  tem nada aproveitável.
- **Retomar com parâmetros diferentes não é retomar.** Outro DPI, outro modelo, outra ordem de
  leitura: o parcial é descartado com aviso no log, porque juntar metade de uma varredura com
  metade de outra produziria um PGN que não corresponde a execução nenhuma.
- **O tabuleiro de estudo passou a usar o mesmo widget.** A S-20 manda extrair o editor de lá; o
  resultado só vale se a aba de origem passar a consumir o extraído. Havia duas implementações
  de tabuleiro no mesmo arquivo e só uma era interativa.
- **A escrita atômica alcançou o `labels.csv`, não só o estado da app.** A S-25 fala do
  `app_tkinter_state.json`. Mas a S-23 faz a UI **regravar o CSV inteiro a cada correção**, e
  esse arquivo é 3.195 rótulos de trabalho humano acumulado. Era o alvo mais valioso do projeto
  ainda sujeito a `to_csv` direto no destino.
- **A paralelização da S-24 ficou de fora.** A S-24 sugere um `ThreadPoolExecutor` de 2 a 4
  workers para render+detecção, e manda medir antes de assumir ganho. O pipeline roda a ~0,33
  s/página medido agora (1.121 páginas do Reinfeld, 39 páginas em 20 s com o baseline), e o
  ganho seria em wall-clock de uma operação que já é cancelável e retomável — enquanto o custo é
  concorrência num caminho que grava checkpoint. Não é a troca certa nesta fase.

### Onde a Fase 4 mora, e por que não no `app_tkinter.py`

Seis módulos novos e nenhum deles é Tkinter puro por acidente:

```
atomic_io.py           escrita que não deixa arquivo pela metade
export_checkpoint.py   serialização e parcial da exportação (S-24)
review_queue.py        fila, prioridade e persistência (S-22)
dataset_browser.py     leitura, filtro e edição do labels.csv (S-23)
ui/state.py            estado tipado e versionado (S-25)
ui/legality.py         legalidade em pt-BR com as casas culpadas (S-21)
ui/board_edit.py       edição de posição sem regra de lance (S-20)
ui/board_widget.py     o widget interativo (S-20/S-21)
ui/review_panel.py     a aba de revisão
ui/dataset_panel.py    a aba de dataset
```

A regra foi: o que dá para testar não entra no `app_tkinter.py`. O critério de aceite da S-23 é
"corrigir os 100 rótulos ilegais **pela UI**" — se a regra de o que é ilegal morasse no widget,
não haveria como testá-la. São 116 testes novos (332 no total, todos passando).

O `app_tkinter.py` cresceu pouco apesar de ganhar duas abas: 2.321 → 2.388 linhas, porque as
~260 linhas de desenho de tabuleiro saíram junto. A meta de < 600 linhas continua sendo da
Fase 6 (S-31).

### Pendências conhecidas da Fase 4

- **O critério de tempo (≥50%) não foi medido.** Precisa de sessão cronometrada com o usuário
  nas duas versões, e o "antes" já não existe no código. O que está medido é a contagem de
  ações, acima.
- **O critério de aceite da S-23 não é mais reproduzível como escrito.** Ele pede corrigir os
  100 rótulos ilegais pela UI; a Fase 1 já os saneou e hoje o `labels.csv` tem **0** ilegais
  (3.208 amostras). O caminho existe e é testado (`test_update_row_fixes_an_illegal_label`), mas
  a demonstração no dataset real não tem mais o que corrigir.
- **O heatmap se apaga quando o usuário edita a casa.** É deliberado — a confiança era da
  leitura antiga —, mas significa que corrigir uma casa apaga a informação sobre as **outras**.
  Guardar as confianças das casas não tocadas é possível e não foi feito; o gesto de contorno é
  rodar o OCR da página de novo (`Ctrl+R`).
  ✅ *Resolvida em 2026-11-06, e o defeito na janela de hoje era o inverso do escrito aqui.* A
  frase é da janela do Tk. No Qt o tabuleiro não lê `BoardModel.confidences`: a tinta sai de
  `_pintar_diagrama`, que a recalcula da leitura a cada gesto, então nada se apagava e **a casa
  reescrita continuava tingida** (medido: `casas_incertas()` em `(12, 20)` depois de pôr a dama em
  e6, com o teste abaixo vermelho). Agora a casa corrigida sai da tinta, no tabuleiro, no recorte e
  no `Tab` (`recorte_do_diagrama.tinta_do_diagrama(corrigidas=...)`), as outras ficam, e desfazer
  a devolve porque ela é derivada de `differing_squares`. `BoardModel` segue a mesma regra
  (`SEM_CONFIANCA` só nas casas de `dirty`). Testes: `tests/test_qt_painel_de_resultado.py`
  (`test_corrigir_uma_casa_tira_a_tinta_so_dela`, `test_desfazer_a_correcao_devolve_a_tinta`) e
  `tests/test_board_model.py`.
- **A revisão não volta para o PGN.** Corrigir um item da fila salva a amostra no dataset e
  marca o item como revisado, mas não reescreve o `.pgn` já exportado — quem quer o PGN
  corrigido exporta de novo. Reescrever um PGN existente por diagrama é trabalho da S-34/Fase 6.
  ✅ *Resolvida em 2026-11-06*, sem a Fase 6: `Corrigir o PGN…` na aba de Revisão
  (`qt/painel_de_revisao.reescrever_pgn` sobre `pgn_revisado.py`). Leva os itens `done` ao `.pgn` e
  ao par `.review.pgn`, casando `SourcePDF`, `Page` e `Diagram`; pergunta antes, guarda
  `<nome>.bak-<data>` e grava por `atomic_io`. Só mudam os cabeçalhos do jogo corrigido: a FEN, o
  lado quando ele mudou e o `[ReviewedFrom]` novo com a FEN anterior. Conferido numa cópia de
  `PGN/Simple Chess - Stean, M_.pgn`: 1.634 linhas CRLF, diff de 1 linha trocada e 1 acrescentada,
  o lance 16 da FEN preservado. **O que ela não faz:** não promove o jogo do `.review.pgn` para o
  `.pgn` principal, não reavalia os `OCR*` (eles descrevem a leitura, e o `[ReviewedFrom]` diz isso)
  e recusa o jogo de `[ReadingOrder]` diferente do padrão, porque o número do diagrama ali é outro.

---

## Fase 5 — Modelo e desempenho ✅ concluída (2026-07-26)

**Por que só agora:** sem a Fase 1 não há como saber se uma mudança de modelo ajudou. E a análise mostra que o classificador **não é** o gargalo atual — este é o item de menor prioridade relativa.

| # | Entrega | Ref. spec | Status |
|---|---|---|---|
| 5.1 | Cache do dataset limitado (LRU) — resolve os 5,8 GiB de RAM | S-26 | ✅ 6,11 → **1,27 GiB** de pico |
| 5.2 | `num_workers` configurável | S-26 | ✅ entregue; medido, **não compensa** (ver abaixo) |
| 5.3 | Treino reprodutível: `--fresh`, `strict=True`, semente e split registrados no checkpoint | S-27 | ✅ `checkpoint.py` reescrito |
| 5.4 | Métricas de treino corretas: exata por tabuleiro, por classe, pesos de classe para o desbalanceamento | S-27 | ✅ com o padrão de pesos invertido pela medição |
| 5.5 | Calibração de confiança (temperature scaling) no conjunto de validação | S-28 | ✅ `calibration.py` |
| 5.6 | Experimento controlado: entrada em cor vs cinza, 32/48/64 px, backbone alternativo — decidir por medição | S-29 | ✅ `cvoff-experiment`, 7 variantes |
| 5.7 | TTA leve (deslocamentos de ±2 px) com voto | S-29 | ✅ 7 vistas, desligado por padrão |
| 5.8 | Instalar torch com CUDA; exportação ONNX opcional para CPU rápida | S-30 | ✅ dispositivo explícito + `cvoff-export-onnx` |

**Critério de saída:** atingido nos três itens — época completa em **1,27 GiB** (limite: 2 GiB) e duas execuções com a mesma semente produzindo métricas bit a bit idênticas, o que virou teste da suíte. O terceiro ("ganho ou não-ganho de cada experimento registrado") está em [EXPERIMENTS.md](EXPERIMENTS.md).

### A memória: 6,11 GiB medidos, e por que os dois itens da S-26 são um só

O cache era um `dict` sem teto. Como `index_map` percorre as 64 casas de cada tabuleiro,
uma época carregava **todos** — linear, 1,79 MiB por tabuleiro, e crescendo com um dataset
que é feito para crescer. Uma época real, mesma máquina e mesmo split:

| | HEAD (pré-Fase 5) | Fase 5 (defaults) |
|---|---|---|
| **pico de RSS** | **6,112 GiB** | **1,271 GiB** |
| tempo por época | 538,5 s | 533,8 s a 465 s |

O que não é óbvio na spec: **o item 1 (cache limitado) não funciona sem o item 2
(amostrador)**, e é por isso que o cache original não tinha teto. Com `shuffle=True` puro,
as 205.312 casas são sorteadas independentemente e qualquer cache com teto vira quase só
falta — medido, taxa de acerto < 0,50 com cache de 8. Com o amostrador agrupando, > 0,95.

E a leitura literal da S-26 — "as 64 casas do mesmo tabuleiro no mesmo lote" — resolveria a
memória criando outro problema: com `batch_size=128` isso dá lotes de **2 tabuleiros**, e
um lote com a estatística de 2 posições deixa o BatchNorm ruidoso por um motivo que não tem
nada a ver com memória. Daí a janela de 64 tabuleiros: mantém a localidade que o cache
precisa e devolve a mistura ao lote.

O tamanho de cache que a spec sugere (256) também acabou medido como 4× o necessário: o
conjunto de trabalho é a janela, não um número escolhido. Padrão em 128, e o cache da
validação — que é acesso estritamente sequencial — em 4.

### 5.2 — o `num_workers` foi entregue, e a medição diz para deixá-lo desligado

| | tempo por época | pico de RSS (árvore de processos) |
|---|---|---|
| `num_workers=0` | **533,8 s** | **1,271 GiB** |
| `num_workers=4` | 577,4 s | 2,701 GiB |

Oito por cento **mais lento** e quase três vezes a memória. Os caches não explicam isso —
128 tabuleiros divididos por 5 processos são ~46 MiB cada. O que pesa são quatro
interpretadores Python com o torch importado, ~400 MiB cada: no Windows o start method é
`spawn`, e não há *copy-on-write* amortizando como haveria no Linux.

O parâmetro fica, exposto em `cvoff-train --num-workers`, porque numa máquina com `fork` a
conta provavelmente muda. O que não fica é o padrão que a S-26 sugere: `train_model` usa 0.

Há também uma ressalva de **segurança**, não de desempenho: com `spawn`, cada worker
reimporta o módulo `__main__`. `cvoff-train` e o `app_tkinter.py` têm guarda `if __name__
== "__main__"`; o `app_streamlit.py` não tem — não pode ter, é um script de topo executado
pelo Streamlit — e por isso passa `num_workers=0` explicitamente.

### 5.3 — o que o checkpoint não guardava, e o que isso custou de verdade

A Fase 1 registrou a pendência com um `warning`: retomar o treino zerava o controle de
melhor época, e a primeira época da retomada sobrescrevia o arquivo mesmo sendo pior.
Aconteceu ao treinar o próprio baseline. O checkpoint agora grava `arch_version`,
`class_names`, `seed`, `split_hash`, `dataset_size`, `best_metric`, `best_epoch`,
`git_commit` e a temperatura da S-28 — e a retomada lê `best_metric` de volta.

`strict=False` virou `strict=True`. O caso que isso pega não é hipotético: sem ele, uma CNN
de entrada 48×48 aceita os pesos de uma de 64×64 descartando em silêncio as camadas que não
batem, e o treino continua a partir de metade de um modelo aleatório. A validação explícita
vem **antes** do `load_state_dict` de propósito — o torch também recusaria, mas com uma
lista de tensores faltando, e "size mismatch for classifier.1.weight" não diz a ninguém que
o problema foi trocar a resolução.

### A primeira versão da 5.3 estava errada, e foi o uso que mostrou

A implementação inicial **recusava retomar** qualquer checkpoint anterior à Fase 5, com o
argumento de que sem `arch_version` não dá para saber se ele é de outra arquitetura. Ao
clicar em "Treinar modelo" na interface, o resultado foi um erro e nenhum caminho de saída:
o `piece_classifier.pt` de todo mundo é anterior à Fase 5, e a UI não tinha equivalente a
`--fresh`.

O argumento também estava errado no mérito. **Quem garante que os pesos correspondem à
arquitetura é o `strict=True`, não o metadado.** No espaço de `ArchConfig`, cada fator muda
nome ou formato de algum tensor: `channels` muda a primeira convolução, `image_size` muda a
entrada da cabeça linear (2.048 / 4.608 / 8.192), `head` e `backbone` mudam as próprias
chaves. Retomar de metade de um modelo aleatório era o que o `strict=False` permitia; é
exatamente o que o `strict=True` impede. A checagem de metadados continua, mas como
**mensagem melhor** — "este checkpoint é de `cnn-gray-64-linear`, você pediu
`cnn-gray-32-linear`" em vez de uma lista de tensores incompatíveis.

O que de fato não se sabe de um checkpoint antigo é **que métrica ele atingiu**. Aí a
resposta não é supor 0 (a primeira época grava por cima mesmo sendo pior — o problema
original da Fase 1) nem confiar num número que pode ter sido medido em outro split: é
**medir**. Ao retomar sem métrica registrada, ou com `split_hash` diferente do atual, o
treino faz uma passada de validação no modelo recém-carregado e usa o resultado como o
número a superar. Custa ~20 s e fecha a pendência inclusive para os checkpoints legados.

Verificado no `piece_classifier.pt` real: retoma, mede **0,980392** de acurácia exata por
tabuleiro no `val`, anuncia que só uma época melhor que isso grava por cima, e deixa o
arquivo intacto. A interface ganhou junto a caixa **"Treinar do zero"**, que faltava.

**Para inferência, checkpoints antigos sempre carregaram e continuam carregando** —
`piece_classifier_baseline.pt` é a única forma de reproduzir os números do BASELINE.md, e
recusá-lo tornaria o baseline do projeto inverificável.

### 5.4 — a métrica de decisão estava errada, e os pesos de classe pioram

`val_loss` decidia qual época era salva. A métrica que interessa ao produto é
`val_board_exact_acc`: a fração de diagramas que sai sem nenhuma correção manual. Acurácia
por casa é dominada pelos 77% de casas vazias — um modelo que só respondesse "vazio"
marcaria 0,77. Agora o early stopping é em `val_board_exact_acc`, e o histórico traz também
`val_per_class_recall`, onde uma dama que o modelo nunca acerta deixa de sumir dentro de
0,9988.

Sobre os pesos de classe, ver [EXPERIMENTS.md](EXPERIMENTS.md): a S-27 propõe `"balanced"`
por padrão e a medição desaconselha. O peso inverso compra recall das classes raras
vendendo precisão nas vazias, e como um tabuleiro exato exige as 64 casas certas, cada falso
positivo numa casa vazia custa um diagrama inteiro. O padrão ficou em `"none"`.

### 5.8 — o dispositivo era escolhido em silêncio

`load_model` decidia entre CPU e GPU sem dizer nada, então uma máquina com placa mas com o
torch `+cpu` instalado treinava e inferia em CPU de forma invisível — a diferença entre 9
minutos e ~1 minuto por época. Agora o log e a barra de status dizem
`cpu (torch +cpu, sem CUDA compilada)` ou `cuda:0 (nome da placa)`, e o README documenta a
instalação da wheel CUDA.

A exportação ONNX (`cvoff-export-onnx`) é opcional e só dá o arquivo por bom depois de
conferir paridade com o torch: medido sobre o split de teste, diferença máxima de
**1,19e-07** contra a tolerância de 1e-4 da S-30, e **zero** discordâncias de argmax. Essa
segunda checagem importa mais que a primeira — uma divergência minúscula exatamente num
empate troca a classe, e aí a FEN muda.

O ganho de velocidade ficou em **~3×** de forma consistente (3,02× em lote de 1 tabuleiro,
2,90× com TTA, 2,92× em 8 tabuleiros). Importa no modo interativo: reconhecer uma página de 9
diagramas com auto-orientação são 18 inferências, 0,9 s em torch contra 0,3 s em ONNX. Não
muda a exportação de um livro, onde o render da página domina.

### O que o fechamento decidiu, e o que ele deixou decidido pela medição

**Nenhuma arquitetura entra (5.6).** Os três candidatos empatam em 317 de 320 no split de
teste, e o critério da S-29 exige melhora além do ruído — empate não é melhora.
`DEFAULT_ARCH` fica. Detalhe que dá a medida do ruído: a **mesma** arquitetura retreinada
deu 315/320 contra os 317/320 da Fase 1, com mesmos dados, mesmo split e mesma semente.

**O TTA fica desligado (5.7).** 316 tabuleiros exatos contra 315, ou seja um em 320, por 6×
o tempo de inferência. Ele melhora o AUC de detecção de erro (0,9124 → 0,9193), que é o
sinal que a fila de revisão usa, mas não o suficiente para pagar o custo por padrão.

**A calibração é ajustada e gravada, mas não aplicada (5.5).** Medido no mesmo modelo, com
só a temperatura mudando: o ECE piora ~3× e a fila de revisão dobra (6 → 12 rejeitados em
320), sem mudar uma casa. O motivo é estrutural — o modelo acerta 99,98% das casas, então
confiança 0,9998 já é quase perfeitamente calibrada, e achatá-la afasta a confiança da
verdade. A NLL, que é o que o método minimiza, melhora de verdade; o ECE, que é o que o
critério da S-28 nomeia, vai no sentido oposto. Os dois objetivos discordam nesta faixa de
acurácia. Ver [EXPERIMENTS.md](EXPERIMENTS.md).

**O limiar de 0,80 da S-15 deixou de ser provisório.** Não pela curva de calibração, que é
degenerada aqui (o modelo acerta 99,06% dos tabuleiros, então qualquer limiar atinge um alvo
de 99%), mas pela curva de custo: a 0,80 o gate pega 1 de 3 erros com 1 falso alarme; a
0,999 pega 2 de 3 com **36** falsos alarmes. 0,80 é o joelho.

### A decisão pendente da Fase 2 sobre qual modelo o app usa

A Fase 2 deixou aberto: `DEFAULT_MODEL_PATH` aponta para `piece_classifier.pt`, o checkpoint
antigo treinado sobre todo o dataset, que media 0,9875 no teste — pior que o baseline
honesto apesar de tê-lo visto. Faltava um modelo de produção.

Medido agora, o `piece_classifier.pt` vale **0,980392** de acurácia exata por tabuleiro no
`val`, e os candidatos novos de 8 épocas ficam entre 0,9804 e 0,9902 no mesmo split. Ou seja
o checkpoint antigo **não é o problema que se supunha** — ele está na mesma faixa.

A decisão continua com o dono do projeto, e agora com números:

| checkpoint | exata/teste | exata/val | observação |
|---|---|---|---|
| `piece_classifier.pt` (em uso) | 0,9875 | 0,9804 | viu o teste no treino; número não é honesto |
| `piece_classifier_baseline.pt` | 0,9906 | 0,9837 | honesto, mas desperdiça o split `val` |
| `piece_classifier_phase5.pt` | 0,9844 | 0,9804 | mesma arquitetura, treino da Fase 5 |
| `piece_classifier_phase5_res32.pt` | 0,9906 | 0,9837 | **4,6× mais rápido**, 3,5× menos parâmetros |
| `piece_classifier_phase5_mobilenet.pt` | 0,9906 | **0,9902** | melhor no `val`; depende de pesos da ImageNet |

Nenhum foi promovido a padrão nesta fase, de propósito: trocar o `DEFAULT_MODEL_PATH` muda o
que todo usuário roda, e três dos cinco empatam dentro do ruído. O que a Fase 5 entrega é
poder fazer essa escolha com número em vez de intuição — e o `res32`, que dá o mesmo
resultado com um quarto do tempo de inferência, é o candidato mais interessante para a S-36.

---

## Fora de fase — dois defeitos que o uso encontrou durante a Fase 5

Nenhum dos dois é item de spec. Os dois foram relatados por quem estava usando o produto, e
os dois eram invisíveis para a suíte de testes e para as métricas — o que é a observação
mais útil sobre eles.

### O teto de diagramas por página cortava diagrama de verdade, em silêncio

Numa página de grade 3×3 (`A Matter of Endgame Technique`), oito dos nove diagramas eram
reconhecidos, e o que faltava era o do canto superior direito. `detect_boards` seleciona
candidatos em ordem de **score** e parava em `max_boards = 8`; os nove diagramas daquela
página pontuam entre 0,2667 e 0,3054, um bloco praticamente empatado, e o nono por 0,0079
de diferença era justamente aquele. Score não ordena diagrama por posição.

Medido em 6 livros, 15 páginas de cada, teto 8 contra teto 30: **só o Aagaard muda** (55
para 58 diagramas), e nenhum outro livro ganha um único candidato a mais. Subir o teto não
admite lixo — quem filtra é o piso de score, não ele. Números em
[EXPERIMENTS.md](EXPERIMENTS.md).

O `DEFAULT_MAX_BOARDS` passou a 12 em `config.py`, no lugar do literal `8` repetido em
**oito** lugares. Trocar a constante não bastou: `cvoff-export` e `cvoff-review` têm o
próprio `add_argument(default=8)`, e a exportação continuou saindo com 8 diagramas até isso
ser corrigido também — quem apontou o vazamento foi o aviso novo, na primeira execução
depois da correção parcial. Há teste percorrendo as seis rotas do pipeline e os dois
`parse_args` conferindo que o default vem da constante.

**O defeito de fato era o silêncio.** "8 de 9" na tela é indistinguível de "a página tem
8". Agora, quando o teto corta candidato aprovado no filtro de qualidade, sai um `warning`
com quantos foram e com que score.

### Navegar entre páginas perdia o reconhecimento

O estado do OCR na interface era uma lista só. Reconhecer a página 16 e ir para a 17 não
apagava nada: a lista continuava sendo a da 16, e o seletor "Selecionado" seguia apontando
para diagramas que não estavam na tela. Voltar para a 16 também não trazia nada de volta —
era preciso rodar o OCR outra vez, e as correções feitas à mão se perdiam.

`ui/page_results.py` guarda por página os itens, as FENs e os lados a jogar editados e o
diagrama selecionado. As listas vão **por referência**, então correção feita durante a
edição já está guardada — não existe um passo de "salvar" que dê para esquecer.

Três decisões que o desenho obrigou:

- **Cache com teto de 8 páginas** (~130 MiB). Cada item carrega o recorte 800×800×3, 1,83
  MiB; uma página de exercícios custa ~16,5 MiB e um livro tem centenas de páginas. Sem
  teto, navegar reconhecendo tudo custaria gigabytes — o mesmo problema que a S-26 acabou
  de resolver no dataset, pela mesma causa. Ao descartar página com correção humana, sai
  aviso: o cache é conveniência de navegação, não persistência, e prometer o contrário
  seria pior que o teto.
- **Página sem reconhecimento limpa o editor; conteúdo de outra origem, não.** Uma amostra
  do dataset ou um item da fila abertos no editor não têm relação com a página exibida, e
  apagá-los porque "esta página não tem reconhecimento" destruiria trabalho por um motivo
  que não é dele. `decide_page_switch` tem três respostas, não duas.
- **Mudar DPI, modelo, orientação ou máximo de diagramas invalida o guardado**, seguindo a
  decisão da S-24 ("retomar com parâmetros diferentes não é retomar"). Um recorte feito a
  220 DPI não é o recorte a 300 DPI.

Verificado dirigindo a interface de verdade (reconhecer a 16, corrigir o diagrama 3 à mão,
ir para a 17, reconhecer, voltar): os 9 diagramas voltam, a seleção volta em 3 e a correção
está lá. 36 testes no módulo; a orquestração que sobrou no `app_tkinter.py` são chamadas.

---

## Fase 6 — Consolidação do produto — 6.1 a 6.7 concluídas (2026-07-27)

| # | Entrega | Ref. spec | Status |
|---|---|---|---|
| 6.1 | **Camada de serviço** `src/chess_diagram_ocr/service.py` — Tkinter e Streamlit passam a ser só apresentação | S-31 | ✅ |
| 6.2 | Quebrar `app_tkinter.py` em módulos (`ui/pdf_panel.py`, `ui/result_panel.py`, `ui/study_panel.py`, `ui/state.py`) | S-31 | ✅ 2.388 → **651** |
| 6.3 | "Corrigir Net" opt-in, endpoint configurável, documentado, com aviso de envio externo | S-32 | ✅ |
| 6.4 | Centralizar strings; pt-BR acentuado e consistente | S-04 | ✅ fecha a pendência 0.7 |
| 6.5 | Engine (Stockfish) opcional na aba de análise: avaliação e melhor lance | S-33 | ✅ |
| 6.6 | Processamento em lote de vários PDFs com relatório consolidado | S-34 | ✅ `cvoff-batch` |
| 6.7 | README reescrito (fluxos reais, resolução de problemas) + `CONTRIBUTING.md` | S-35 | ✅ + `docs/ARCHITECTURE.md` |
| 6.8 | Empacotamento Windows (PyInstaller) para uso sem Python instalado | S-36 | ✅ na S-55; log em arquivo na S-127, número vivo na S-135 |

**Critério de saída, revisto em 2026-08-18.** O placar abaixo ficou parado em 2026-07-27 e
duas das três linhas envelheceram — uma para melhor e outra para pior. Ele é conferido por
`tests/test_docs.py`, pela mesma razão da S-135: um número publicado que ninguém recalcula
vira afirmação falsa, e este dizia *"não iniciado"* sobre um `.exe` que roda.

| parte | estado em 2026-07-27 | hoje |
|---|---|---|
| Streamlit e Tkinter com paridade | **parcial** — o pipeline é o mesmo; a edição não | **decidido, não parcial**: a S-54 desfez a promessa de paridade e o README a chama de demonstração |
| a janela abaixo de 600 linhas | **651** (477 de código) | **1.864**, e o arquivo dobrou depois da decomposição — ver S-136. O corte do Tk (S-506) trocou o arquivo vigiado: era o `app_tkinter.py` com 2.327 linhas, é `qt/janela.py` — que subiu de 1.227 para 1.776 ao receber de volta o que o corte tinha deixado sem chamador (estado da janela, aparência, densidade, conjunto de peças, árbitro do `Ctrl+Z`, livros recentes) e a 1.810 com o duplo clique que leva o diagrama do visualizador à sala de estudo, cada subida registrada na catraca de `test_packaging` -- e a 1.863 com a linha da F9 que dá nome acessível a toda a janela de uma vez (`acessibilidade.nomear_tudo`), medida de 40 controles anônimos para zero ; 1.905 depois das abas da suíte (Rotulagem, Revisão de texto) e da exportação EPUB/DOCX; 1.944 com o passo 15 da OCR_UI (2026-09-16): a bandeira `rasterizar_ao_fundo` e os fios que a levam aos três painéis e à detecção de fundo, que passou ao processo de trabalho; 1.984 com o trilho de páginas do passo 17 (ramo `passo-17-trilho`): o trilho à esquerda do visor, a ponte da importação e quatro comandos; 1.967 com a tarefa 3 do mesmo passo: as quatro abas do diagrama viraram modos da aba `Livro` (`qt/painel_principal.py`) e a faixa de abas saiu para `qt/areas_de_trabalho.py`; **1.979** com o passo 13 (o estado «corrigido» das caixas da página: carimbo e religamento). No `main`, cuja conta correu em paralelo a esta, o `qt/janela.py` subiu de 1.227 para 1.788 ao receber de volta o que o corte tinha deixado sem chamador, a 1.805 com o motor das preferências (S-523), e a 1.891 com o duplo clique que leva o diagrama do visualizador à sala de estudo e a detecção ao virar a página (S-68). O merge dos dois ramos (2026-10-01) somou as duas contas: **2.226**; **2.311** em 2026-11-09, com a revisão da solidez; e **1.856** na integração de 2026-11-11, depois das três extrações puras da S-31 para `qt/sessao_da_janela.py` e `qt/montagem_da_janela.py`; 1.864 em 2026-12-19, com a pergunta antes de perder uma correção |
| executável rodando em máquina sem Python | **não iniciado** (6.8 / S-36) | **feito** (S-55): `dist/ChessVisionOFF/`, 684 MB, medido em 2026-08-18 e travado por teste |

**A linha que piorou é a do meio, e ela tem dono.** O 651 era honesto quando foi escrito; em 2026-08-18
eram 1.677, e o crescimento está registrado item a item na catraca de
`tests/test_packaging.py::TamanhoDaJanelaTests`. A S-31 continua aberta e o alvo continua 600 —
o que mudou é que agora crescer exige uma decisão escrita, em vez de acontecer.

O que a fase de fato entregou está medido nas seções abaixo. Duas observações que valem
mais que o placar:

- **A paridade que importava foi atingida.** Até a 6.1 as duas telas implementavam o OCR de
  forma independente, e cinco entregas das Fases 2 e 3 nunca chegaram ao Streamlit. Isso
  acabou. O que segue diferente é a *edição* — o tabuleiro por clique, o painel de
  legalidade, a fila e o dataset são widgets de Tk. Portá-los deixou de exigir reescrever o
  OCR junto, que era o custo real.
- **As 51 linhas que faltam para 600 sairiam movendo a aba de configuração**, que é layout
  puro. Seria mexer no número sem mexer no que ele mede.

### O que a Fase 6 acrescentou em teste

| | antes da fase | depois |
|---|---|---|
| testes | 485 | **611** |
| subtestes | 408 | **498** |
| arquivos sob `mypy` | 47 | **61** |
| linhas em `app_tkinter.py` | 2.388 | **651** |

Os 126 testes novos não são cobertura: são decisões que antes só existiam dentro de uma
janela. O cliente HTTP com seus quatro modos de falha, a ordem das métricas de treino, a
normalização da avaliação do motor para as brancas, o isolamento de falha do lote, a
acentuação das strings — nenhum deles era verificável antes da decomposição.

### 6.1 — o que a duplicação tinha custado, medido no que faltava de um lado

A S-31 descreve o problema como manutenção em dobro. Comparados os dois caminhos linha a
linha antes de unificar, o custo já tinha sido pago: o Streamlit não era uma cópia atrasada
do Tkinter, era uma implementação **diferente**, e cinco entregas das Fases 2 e 3 nunca
chegaram nele.

| sinal | Tkinter | Streamlit (antes) |
|---|---|---|
| refino do recorte pelo contorno dentro do quad | sim | **não** |
| matriz (64, 13) por casa (S-10), insumo do heatmap | sim | **descartada** |
| casas inseguras (S-21) na tela | sim | **não** |
| casas corrigidas pela decodificação com restrições (S-11) | sim | **não** |
| fonte de detecção da S-12 gravada na amostra | sim | lia de uma chave que ninguém preenchia |

A última linha é a que mostra o mecanismo: `_sample_metadata` do Streamlit lia
`item.get("detection_source")` de um dicionário que o próprio arquivo montava **sem essa
chave**. Não era um bug que quebrasse nada — gravava `""` e seguia. Nenhum teste podia
pegá-lo, porque o dicionário não tem forma que possa ser violada. Foi o argumento para o
`RecognizedDiagram` ser dataclass e não `dict[str, Any]`: com campo tipado, "esqueci de
preencher" vira `TypeError` na construção, e não silêncio no arquivo de rótulos.

**O `RecognizedDiagram` precisou de três estados de legalidade, não dois.** Nem todo
diagrama no editor veio do OCR: a fila de revisão (S-22) e o navegador do dataset (S-23)
abrem um tabuleiro que já tem rótulo e não tem predição. O código antigo já sabia disso —
punha `is_legal: None` naqueles dicionários — e colapsar `None` em `False` faria a barra de
status gritar "ILEGAL" para toda amostra aberta pelo dataset. Daí `legality` ser opcional e
`is_legal` devolver `bool | None`.

**A `RecognitionOrigin` existe porque a string era montada em três lugares e interpretada
em dois.** `pdf:livro.pdf:page:16` era f-string na GUI, no recorte de área e no Streamlit;
`page_index_from_origin` a interpretava no cache de página e `_sample_metadata` a
interpretava de novo, com outro código, para achar a página da amostra. Os dois
interpretadores discordavam num ponto que importa: o do cache sabia que recorte de área
**não** é resultado de página, o do salvamento não. Agora há um tipo, e a regra
(`is_whole_page`) mora nele.

### As duas correções que a S-31 manda fazer "no caminho"

- **`reload_model()` era chamada da thread de treino e zerava o cache do modelo.** O
  perigo não é o objeto sumir — quem já pegou a referência continua com ela — é que o
  treino acabou de **reescrever o `.pt`** que a próxima carga vai ler, e duas threads
  podiam disparar duas cargas do mesmo arquivo. O `OcrService` segura o modelo sob lock
  durante o **uso**, não só durante a carga: trocar de modelo espera o reconhecimento em
  andamento terminar. Há teste de concorrência para isso — sem o lock, a invalidação
  retornaria de imediato, e é esse tempo que o teste distingue.
- **`_set_status` chamava `root.update_idletasks()` dentro de callback de evento**,
  reentrando no loop do Tk e deixando outro callback rodar no meio deste. Removido; a
  `StringVar` é observada pelo widget e o texto aparece no próximo ciclo ocioso.

### O defeito que apareceu ao dirigir a interface, e que nenhum teste veria

Rodando o OCR de uma página real pelo Streamlit, o log avisava:

```
max_boards=1 cortou 1 candidato(s) ... Se a pagina tem mais diagramas que isso,
aumente 'Max diagramas'.
```

Só que o usuário tinha pedido 12, não 1. O aviso vinha de **dentro**: a S-12 refina cada
candidato chamando `detect_boards(regiao, max_boards=1)`, e ali o teto é o pedido, não um
limite. O conselho — "aumente 'Max diagramas'" — apontava para uma configuração sem efeito
algum sobre aquela chamada.

É o inverso exato do defeito que a Fase 5 corrigiu. Lá o teto cortava diagrama **em
silêncio**; a correção foi avisar. Aqui o aviso passou a disparar onde não havia nada
errado, e alarme falso que aparece em toda página gasta a credibilidade do alarme
verdadeiro. `detect_boards` ganhou `warn_on_cap`, desligado nos três chamadores internos
que pedem um tabuleiro de propósito — com teste que percorre os três módulos e confere que
nenhum ficou de fora, porque silenciar um só deixaria o vazamento pelos outros dois.

### 6.2 — a decomposição, e o critério de saída que ficou 51 linhas acima

`app_tkinter.py` foi de **2.388 para 651 linhas**. O critério da S-31 pede abaixo de 600,
e não está atingido ao pé da letra. Do que sobrou, 477 linhas são código e 174 são
docstrings, comentários e linhas em branco; são 52 métodos, e o maior deles é o
`_build_config_tab`, que é layout puro.

Onde o conteúdo foi parar:

| módulo | linhas | o que leva |
|---|---|---|
| `ui/result_panel.py` | 745 | o editor: tabuleiro, FEN, lado a jogar, legalidade, cache por página, salvar, fila e dataset |
| `ui/pdf_panel.py` | 456 | exibir o PDF, navegar, zoom, seleção de área, modo leitura |
| `ui/study_panel.py` | 381 | tabuleiro de estudo, árvore de variantes, PGN |
| `ui/training_dialog.py` | 225 | o modal de treino e a thread |
| `ui/export_controller.py` | 222 | destino, decisão sobre o parcial e relatório da exportação |
| `net_correction.py` | 113 | o cliente HTTP do "Corrigir Net" |
| `ui/shortcuts.py` | 50 | os atalhos e a guarda de foco |

**Podia estar abaixo de 600 e não vale a pena.** Faltam ~50 linhas, e a maneira óbvia de
tirá-las seria mover a aba de configuração para um `ui/config_panel.py`. Ela é layout puro
— dez `tk.Variable` e os widgets que as editam —, então mudá-la de arquivo não tornaria
nada testável nem desfaria acoplamento nenhum: seria mexer no número sem mexer no que o
número mede.

> ### O placar de 2026-08-17, e por que ele fica registrado em vez de corrigido (S-136)
>
> **Aquele argumento era honesto a 651 linhas e deixou de ser o mesmo argumento.** Hoje o
> arquivo tem **1.440**. A trajetória: 2.388 antes da S-31 → **651** (2026-07-27) → 703 →
> 1.153 (2026-08-12) → 1.302 (2026-08-16) → **1.440** (2026-08-17). Ele **dobrou depois da
> decomposição**, com as Fases 12 a 19, e nenhum documento registrava.
>
> "Faltam ~50 linhas" virou "faltam 840", e ninguém refez a conta porque nada obrigava.
>
> **O que isso já custou tem nome: a S-95.** A decisão de onde vem a verdade de referência do
> conjunto de campo mora nessas linhas, gravou a leitura do próprio modelo por três meses, e
> não tinha teste porque não dava para testar sem janela.
>
> **A escolha entre reabrir a S-31 e registrar o placar foi feita, e é registrar** — por uma
> razão de data e não de princípio: há uma avaliação de interface em curso (o
> `ROADMAP_UI.md`, Fases 20 a 24), e ela vai reorganizar exatamente este arquivo. Extrair para
> `ui/` agora seria decidir a decomposição antes de ler a avaliação que a estuda, e colidir com
> ela. O que **não** pode esperar é o arquivo continuar crescendo em silêncio enquanto isso se
> resolve, e é isso que `tests/test_packaging.py::TamanhoDaJanelaTests` passa a impedir.
>
> O corte está em **1.440**, que é o valor de hoje e não uma meta: ele é uma catraca, não um
> alvo. Baixá-lo é a S-31 reaberta; subi-lo exige editar o teste, que é onde está escrito por
> que 600 foi o número original. O que a S-31 quer de fato — "zero lógica de OCR fora de `src/`" e
"`OcrService` testável sem Tk" — está atingido, e é isso que os 63 testes dos módulos novos
verificam (485 → **543** na suíte inteira).

**A regra de corte foi a da Fase 4, aplicada ao que tinha sobrado: o que dá para testar não
fica no `app_tkinter.py`.** Foi ela que decidiu os casos duvidosos. O cliente HTTP do
"Corrigir Net" saiu porque tem quatro modos de falha — erro de rede, HTTP de erro, corpo
que não é JSON, JSON sem o campo — e nenhum deles tinha teste, porque testá-los exigia
abrir uma janela. A comparação modelo × rótulo da S-23 saiu pelo mesmo motivo e virou
`OcrService.recheck_label`. Já a montagem das abas ficou: não há o que conferir nela além
de "abriu".

### O defeito que a decomposição encontrou, e o que ele diz sobre o método

Ao converter os `dict` em `RecognizedDiagram` (6.1), duas linhas de `_confidence_summary`
escaparam da conversão e continuaram chamando `item.get('min_confidence', 0.0)` num
dataclass, que não tem `.get`. Isso é `AttributeError` na primeira vez que o usuário
aperta `←` para ir ao diagrama seguinte.

Nada pegou: nem o `ruff`, nem o `mypy` — que não cobre `app_tkinter.py`, porque
`files = ["src"]` —, nem os 509 testes, nem os dois roteiros que dirigiram a interface de
verdade reconhecendo páginas do Kemeri e do Reinfeld. Só apareceu quando o roteiro passou
a **navegar entre diagramas** depois do OCR, e não apenas a reconhecer.

As duas linhas hoje moram em `result_panel.confidence_summary`, que é função pura e tem
teste. É o argumento da S-31 na sua forma mais direta: o problema nunca foi o tamanho do
arquivo, foi que nada dentro dele podia ser verificado sem um humano clicando.

### 6.3 — o endpoint padrão era o defeito, não a configuração faltando

A S-32 pede opt-in e endpoint configurável. A parte que muda o comportamento é mais estreita
e mais decisiva: **não existe mais endpoint embutido.** Habilitar exige escrever o endereço,
em `data/settings.json` ou em `CVOFF_REMOTE_FEN_URL`. Um padrão "desligado, mas apontando
para `helpman.komtera.lt`" reintroduziria a dependência invisível assim que alguém ligasse
a chave sem saber para onde ela apontava — o endereço continua no código, mas como
`KNOWN_PUBLIC_ENDPOINT`, documentado para quem já usava e quiser reescrevê-lo.

**Sem configuração há dois níveis de recusa, e não um.** O botão fica desabilitado com
tooltip, e `build_provider` devolve `None` — que é o único caminho para um provedor
existir. Foi assim que o critério "nenhuma requisição parte no uso padrão" virou teste em
vez de promessa: com `urlopen` substituído, a configuração padrão não consegue nem
**construir** o objeto que faria a chamada.

O tooltip distingue dois estados que pedem ações diferentes: "não configurada" (falta o
endereço, e ele diz onde escrevê-lo) e "desligada" (o endereço existe, e ele o mostra). Um
botão cinza sem explicação é pior que um botão ausente — quem o vê não sabe se está
quebrado ou se falta configuração.

**O aviso nomeia o host.** "Um serviço externo" não é informação; `exemplo.invalido` é. E o
"não perguntar novamente" é gravado por endpoint: trocar o endereço volta a perguntar,
porque o consentimento era sobre aquele destino.

`data/settings.json` fica fora do git — versioná-lo devolveria um endereço fixo ao
repositório, que é exatamente o que a S-32 existe para eliminar.

### 6.4 — a pendência 0.7 fecha, e o que ela escondia

A Fase 0 deixou registrado: o `logging` estava feito, mas "as strings de UI seguem sem
acento (`posicao`, `Configuracao`)", e centralizá-las dependia da decomposição do Tkinter.
Feita a 6.2, foram **291 tokens** de string e comentário acentuados em 15 arquivos, por um
transformador que opera sobre `tokenize` e só reescreve `STRING` e `COMMENT` -- nunca
identificadores, e nunca o interior de `{...}` numa f-string, onde `{pagina}` é código e
virar `{página}` quebraria.

**O que não virou constante.** `ui/strings.py` não é um catálogo das ~140 strings da
interface. Um dicionário com duzentas constantes usadas uma vez cada troca um literal
legível por uma indireção e piora o código de layout sem nada em troca. Entrou o que **duas
telas precisam dizer igual**.

**E aí estava o achado.** Os rótulos de procedência do lado a jogar existiam em dois
lugares — `ui/result_panel.py` e `app_streamlit.py` — e já tinham divergido em **quatro dos
cinco**:

| chave | Tkinter dizia | Streamlit dizia |
|---|---|---|
| `text` | "do texto do PDF" | "declarado no texto do PDF" |
| `legality` | "deduzido da posição" | "deduzido da legalidade da posição" |
| `default` | "assumido" | "assumido (o PDF não diz)" |
| `manual` | "definido por você" | (não existia) |

É o mecanismo da S-31 aplicado a texto: duas implementações do mesmo conceito, a segunda
seguindo por conta própria. E o rótulo não é decoração — ele é o que distingue "pretas
jogam" lido de uma legenda de "pretas jogam" assumido pelo padrão, que é a diferença que a
Fase 3 inteira existe para tornar visível.

**O teste é o que impede a volta.** Ele varre os literais de string via AST (não o arquivo
inteiro: docstring e comentário também são pt-BR, mas o que trava é o que o usuário lê) e
recusa qualquer palavra da lista sem acento. Duas armadilhas apareceram ao escrevê-lo, e as
duas viraram regra explícita: `automaticamente` **é** correto sem acento, então o casamento
é `palavra + s?` e não sufixo livre; e `@media` é regra CSS, desambiguada pelo `@` que a
precede.

### 6.5 — opcional de verdade, e o que a máquina sem Stockfish obrigou a fazer

O critério da S-33 tem dois lados. O primeiro — "sem Stockfish instalado, o app funciona
normalmente com o recurso oculto" — é o caso **desta** máquina, e é o que o
`find_engine → None` entrega: a seção do motor não é montada, não há botão cinza nem
mensagem de erro a cada abertura.

O segundo lado — "avaliação em menos de 2 s, sem bloquear a UI" — não podia ser verificado
aqui por falta de binário. A saída foi escrever um **motor UCI mínimo** em 70 linhas
(`tests/fake_uci_engine.py`), que não joga xadrez mas fala o protocolo. Ele existe porque
`SimpleEngine.popen_uci` precisa de um processo de verdade: não há como fingir isso com um
objeto em memória sem reimplementar o transporte. Com ele, o caminho inteiro é exercitado —
processo aberto, conversa UCI, pontuação normalizada, linha em SAN — e a suíte continua
rodando numa máquina sem motor, que é a própria definição de recurso opcional.

Três decisões que a medição ou o protocolo obrigaram:

- **A pontuação é normalizada para as brancas.** O UCI responde relativo a **quem joga**, e
  mostrar isso cru faria a barra de vantagem pular de lado a cada lance sem que a posição
  tivesse mudado de dono. Há teste: o motor falso responde sempre `+35` para quem está no
  lance, e a avaliação sai positiva com brancas e negativa com pretas.
- **A barra é logística, não linear.** `1/(1+10^(-cp/400))` é a curva de expectativa de
  pontuação do Elo. Linear, a diferença entre +8 e +12 — que não muda nada — gastaria tanta
  tela quanto a diferença entre +0,2 e +1,0, que muda a partida.
- **O limite é tempo, não profundidade.** 20 plies num final são instantâneos; num meio-jogo
  travado, não. `movetime` de 800 ms fica bem abaixo dos 2 s com folga para o custo de ida e
  volta com o processo, e o processo fica **aberto** entre análises — reabri-lo custaria
  100–300 ms de inicialização a cada posição.

**O que não foi feito, e por quê.** A S-33 nota que a avaliação do motor serviria como
validador de plausibilidade para o OCR, alimentando a prioridade da fila da S-22. É uma
hipótese razoável e não medida: quantificá-la exige rodar um motor de verdade sobre
diagramas de verdade, e não há Stockfish aqui. Implementá-la sem medir seria repetir o erro
que a Fase 5 documentou nos pesos de classe — a ideia razoável que a medição desaconselhou.

✅ **Medida em 2026-11-06, e não entra** (`docs/metrics/motor_plausibilidade_20261106.json`:
Stockfish a profundidade 16, sobre o `field_set.jsonl`, 101 exportados conferíveis, 4 errados). O
melhor sinal é o menor |avaliação| entre os dois lados, porque o lado assumido sozinho já inventa
avaliação (AUC 0,68 contra 0,81). Ele separa alguma coisa, e não o bastante para valer um aviso:

| limiar | exportados errados acima (de 4) | certos acima (de 97) | precisão |
|---|---|---|---|
| ≥ 500 | 3 | 24 | 11% |
| ≥ 1000 | 2 | 12 | 14% |
| ≥ 1500 | 1 | 12 | 8% |

O exemplo da spec ("+15 sem razão") é o que menos serve: num livro de táticas a posição certa já é
bizarra, e 35 das 114 verdades anotadas passam de 500. O erro provável simulado (a 2ª classe na casa
de menor margem, nos 97 certos) diz o mesmo: 52 ficam ilegais, e isso a legalidade já pega; dos 45
restantes, 14 cruzam o 500 que o original não cruzava (31%), contra 25% de falso alarme. Com n = 4 a
precisão é indicativa, mas o falso alarme não depende desse n. A produção não muda.

### 6.6 — o relatório mostrou algo que o `Andamento.txt` nunca poderia

`cvoff-batch` substitui o acompanhamento manual. O critério de aceite tem três partes, e a
que decide o desenho é a terceira: "sem perder progresso se um livro falhar". Com 27 PDFs e
minutos por livro, uma exceção no décimo que abortasse o processo custaria tudo que veio
antes. Cada livro é isolado, a falha vira uma linha do relatório com o motivo, e a varredura
segue — verificado com um `corrompido.pdf` de propósito no meio da pasta.

O relatório é gravado **a cada livro**, não no fim, pelo mesmo raciocínio: se o processo
morrer por algo que o `try` não pega, o que já foi medido continua no disco. E é literal:
durante a varredura de teste, o relatório do primeiro livro já estava legível enquanto o
segundo ainda rodava.

**`--skip-existing` não inventa estado.** O PGN no disco *é* o registro de que aquele livro
foi feito. Um segundo lugar para essa verdade morar só teria como divergir do primeiro.

**E aí veio o achado.** Rodando três livros de verdade:

| livro | páginas | aceitos | revisão | ilegais | conf mín média | tempo |
|---|---|---|---|---|---|---|
| `1001 Winning Chess Sacrifices` (hq) | 1.120 | **949** | 52 | 1 | 0,952 | 492 s |
| `Euwe/Kramer – Mittelspiel Band 7` | 56 | **0** | 84 | 2 | 0,065 | 79 s |
| `Koblenz – El dominio del arte` | 70 | **0** | 120 | 0 | 0,205 | 33 s |

O primeiro livro sai com **94,7% de aceitação**; os outros dois com **zero**. Não é o gate
sendo severo — é a confiança mínima média em 0,065 e 0,205 contra 0,952. São dois dos 12
livros que a Fase 2 classificou como "a página inteira é um scan", e o modelo simplesmente
não os lê.

Isso já era verdade antes; o que mudou é que agora **aparece**. Um `Andamento.txt` mantido à
mão registra "processado" e nada mais — e "processado" é exatamente o que esses dois livros
foram. A taxa de aceitação por livro é o número que diz onde vale a pena gastar rótulo novo,
e ele não existia.

**Sem `--workers`, e o motivo é medido.** A S-34 sugere 2 a 4 processos. A inferência do
torch já usa as CPUs disponíveis — a varredura do Reinfeld roda a 0,44 s/página com os 12
núcleos ocupados. Dois processos disputariam os mesmos núcleos e ainda carregariam dois
modelos na memória. É a mesma decisão que a S-24 tomou para páginas, pelo mesmo motivo.

### 6.7 — o que faltava não era o README

O diagnóstico da S-35 é de antes da Fase 0: "documenta comandos que não funcionam como
escrito". Isso deixou de valer quando a S-02 arrumou a instalação, e o README foi crescendo
junto com as fases. O que ele **não** tinha era o que a S-35 lista depois: resolução de
problemas, e um lugar onde a arquitetura estivesse desenhada.

- **`docs/ARCHITECTURE.md`** — o caminho de uma página até a FEN, com cada etapa apontando
  para a spec que a decidiu, e a tabela de quem faz o quê. Depois da 6.2 são 20 módulos em
  `src/` e 14 em `ui/`; sem um mapa, a decomposição vira o problema que ela resolveu.
- **`CONTRIBUTING.md`** — as três verificações, e o que este projeto espera de um teste.
  Inclui o roteiro headless que dirige a interface, porque foi ele que pegou o defeito de
  navegação que 509 testes verdes não pegaram — e a armadilha do `mainloop()` contra o laço
  de `update()`, que faz o erro parecer do código quando é do roteiro.
- **Resolução de problemas no README** — 10 sintomas com causa e saída. Os quatro que a
  S-35 nomeia (WebView2 ausente, torch sem CUDA, PDF sem camada de texto, PDF sem imagem
  embutida) mais os que a Fase 6 tornou possíveis de encontrar.
- **Os recursos opcionais documentados como opcionais**, com a frase que a S-32 exige em
  letra: o projeto funciona inteiramente offline, e nada sai da máquina no uso padrão.

### O que 6.1 não entrega da paridade

O critério de saída pede "paridade de funcionalidades", e o que 6.1 iguala é o **pipeline**:
as duas telas fazem a mesma leitura, com os mesmos sinais e a mesma procedência gravada. O
que segue diferente é a **edição**: o Streamlit não tem o editor de posição por clique
(S-20), o painel de legalidade (S-21), a fila de revisão (S-22) nem a aba de dataset
(S-23) — são widgets de Tk. Com o serviço no lugar, portá-los deixou de exigir reescrever
o OCR junto, que era o custo real; mas continua sendo trabalho de UI, e não foi feito aqui.

---

## Sequenciamento sugerido de curto prazo

Se o tempo disponível for uma semana, o corte de maior retorno é:

1. **Dia 1** — Fase 0 completa (0.1 a 0.5). Repositório versionado e instalável.
2. **Dia 2** — S-05 (legalidade real) + S-06 (auditoria e saneamento do dataset).
3. **Dia 3** — S-07 (split persistido) + S-08 (harness de avaliação e baseline honesto).
4. **Dias 4–5** — S-10 (confiança por casa) + S-11 (decodificação com restrições). Aqui vem o salto de qualidade.
5. **Dia 6** — S-15 (gate de exportação) + S-14 (ordenação unificada). Rodar os 27 PDFs e comparar com o baseline.
6. **Dia 7** — S-21 (heatmap + painel de legalidade). O usuário passa a ver onde o modelo está inseguro.

Ao fim da semana o PGN exportado deixa de conter posições ilegais, os erros K↔Q estão corrigidos, existe um número de acurácia confiável, e o repositório tem histórico.

---

## Riscos e decisões que precisam do dono do projeto

| Risco / decisão | Observação |
|---|---|
| **Os PDFs são material protegido** | Nunca versionar `PDF/`. Se o projeto for publicado, os livros não vão com ele. Decisão sobre distribuição é sua. |
| **`data/samples` com 2,7 GB** | **Decidido (2026-07-25): manter em 800×800.** A redução para 512×512 foi descartada para preservar a resolução original caso o modelo passe a usar entrada maior que 64 px por casa (ver S-29). Consequência: as amostras seguem fora do git e precisam de estratégia própria de backup — não há cópia remota hoje. |
| **Migração do `labels.csv`** | Adicionar `side_to_move` (Fase 3.6) muda o esquema. Script de migração com backup, e `dataset.py` aceitando os dois formatos por um período. |
| **`Python-Easy-Chess-GUI-master/`** | Presumo que seja referência de estudo, não dependência — nenhum código do projeto o importa (verificado). Se estiver errado, me avise antes de remover. |
| **Endpoint `helpman.komtera.lt`** | Serviço de terceiro sem contrato. Pode sair do ar. Tratar como opcional, nunca como dependência do fluxo principal. |
| **Sem GPU no ambiente atual** | **Verificado na Fase 5 (2026-07-26): a máquina não tem CUDA disponível** — `torch 2.10.0+cpu`, 12 CPUs, época de treino em ~9 min. Todo número de tempo da Fase 5 é de CPU e não se transfere. Se houver GPU, a wheel CUDA acelera o treino em ~10×; o README documenta a instalação, e desde a S-30 o log diz qual dispositivo está em uso em vez de escolher em silêncio. |
