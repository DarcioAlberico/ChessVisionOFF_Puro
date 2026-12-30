# Chess Diagram OCR (OpenCV + PyTorch)

Projeto para extrair diagramas de xadrez em PDF, converter para FEN e melhorar a acuracia com treino incremental.

> **Primeira vez aqui? [QUICKSTART.md](QUICKSTART.md)** -- instalar, abrir e ler uma pagina,
> em cinco minutos. Este README responde *por que* cada decisao, e e por isso que ele e longo.

## Stack

- OpenCV: deteccao de tabuleiro e recorte por perspectiva.
- PyTorch: classificador de pecas por casa (13 classes: vazio + 12 pecas).
- python-chess: validacao e representacao de FEN/board.
- PyQt6: **a** interface do produto (`app_pyqt.py`).
- Streamlit: demonstracao do servico no navegador (`examples/streamlit_demo.py`), nao e
  uma interface alternativa -- veja abaixo.
- PyMuPDF (`fitz`): render de paginas PDF para imagem.

## Setup

O projeto usa [uv](https://docs.astral.sh/uv/) e um lockfile (`uv.lock`), que e a forma
recomendada de reproduzir o ambiente exato:

```bash
uv sync                 # ambiente de uso
uv sync --extra dev     # inclui pytest, ruff e mypy
```

Alternativa com pip, se preferir gerenciar o venv manualmente:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

Em qualquer um dos casos o pacote `chess_diagram_ocr` fica instalado em modo editavel,
e os comandos `cvoff-*` passam a existir no PATH do ambiente.

**Requer Python 3.13 (S-830).** O piso subiu de 3.10 para 3.13 e o `.python-version` do
repositorio diz 3.13, que e o que `uv sync` instala (e baixa, se faltar). O motivo e prazo, nao
gosto: o Python 3.10 saiu de suporte em outubro de 2026, e o bundle do PyInstaller **embarca o
interpretador**, de modo que um `.exe` gerado num 3.10 distribuiria um Python sem correcao de
seguranca para quem baixa o .zip. A CI roda so o 3.13. Um `.venv` criado antes da troca continua
em 3.10: feche o programa e rode `uv sync --extra dev --python 3.13` (com os mesmos extras de
antes), e `tests/test_environment.py` reprova ate isso ser feito.

Os arquivos de dados (`PDF/`, `data/samples/`) e o checkpoint
(`models/piece_classifier.pt`) nao vem no repositorio -- veja
[Dados e artefatos](#dados-e-artefatos).

## Rodar interface desktop (PyQt6)

```bash
uv run python app_pyqt.py
```

Nao ha dependencia de plataforma: a aba "Leitura" (WebView2, so-Windows) saiu na S-69, e com
ela o `pythonnet` e o `pywebview`. Para ler o livro com rolagem continua e busca de texto, o
botao **Abrir no leitor do sistema** entrega o PDF ao leitor padrao da maquina.

**Livros em DjVu** (`.djvu`, `.djv`) abrem como os PDFs, pelo mesmo **Abrir PDF**, e entram nas
varreduras de pasta. Na primeira abertura o livro e convertido para um PDF guardado em
`data/djvu_convertidos/`, o que leva de segundos a alguns minutos; depois e imediato. Essa pasta
pode ser apagada a qualquer hora: o livro e convertido de novo quando for aberto. O PDF pesa bem mais
que o DjVu, em geral dezenas de MB por livro, e passa de 100 MB nos escaneados em tons de cinza.
Nao e preciso instalar o DjVuLibre. A camada de texto do DjVu, quando existe, vai junto, invisivel,
em alfabeto latino ou cirilico. Uma pagina que nao da para ler sai em branco, com um aviso escrito
nela, e o resto do livro abre normalmente.

**A janela tem duas familias de abas** (OCR_UI passo 17, ramo `passo-17-trilho`): a aba **Livro**,
com o trabalho sobre o livro aberto em quatro **modos** -- Resultado, Estudo, Revisao e Texto,
uma barra de botoes exclusivos no topo dela (`qt/painel_principal.py`) --, e as abas do acervo
(Dataset, Galeria e, com a suite ao alcance, Rotulagem e Revisao de texto). Os quatro modos eram
abas ate o passo 17; nenhum painel saiu, quatro mudaram de casa (`ui/abas.py`,
`qt/areas_de_trabalho.py`). O estado da sessao continua guardando o nome do modo (`Resultado`),
e uma sessao anterior ao passo reabre no mesmo lugar.

**No modo Resultado, o recorte do diagrama fica ao lado do tabuleiro** (OCR_UI passo 13): o
diagrama como o classificador o leu, ampliado, num divisor com o tabuleiro editavel. A casa sob o
ponteiro e a selecionada se espelham nos dois, a dica de qualquer casa diz as tres leituras do
modelo e a margem entre a primeira e a segunda, e um clique no recorte e um clique no tabuleiro
(com pincel, pinta; sem, seleciona). A tinta de incerteza passou a ser **por margem** -- a casa em
que o modelo hesitou entre duas pecas --, ligada por padrao; a caixa «Esconder incerteza» a
desliga. Na pagina, as caixas numeradas ganharam dois estados: **duvidoso** (a leitura hesitou
em alguma casa, ambar, `?`) e **corrigido** (correcao feita no editor e ainda nao gravada,
`✎`), alem de lido, pronto e dispensado. Regra em `ui/recorte_do_diagrama.py` e
`ui/page_overlay.py`; pintura em `qt/painel_de_recorte.py` e `qt/visor.py`.

**O Resultado tambem anota as marcas impressas**, com a mesma paleta **Marcas** da conferencia
da importacao, ao lado da paleta de pecas: bolinha, estrela, X, cruz e outra marca vao numa casa
com um clique (no tabuleiro ou no recorte); seta, reta e moldura se desenham arrastando no
tabuleiro. **Marcar esvazia a casa**, e a caixa que desliga isso aparece abaixo do material junto
com a lista das marcas do diagrama. Como a imagem de um diagrama de pagina so existe depois do
**Salvar**, as marcas ficam presas ao diagrama ate la -- trocar de diagrama ou de pagina e voltar
as traz junto -- e vao para `data/marcas/anotacoes.json` com a amostra, pela imagem dela; dali
em diante cada anotacao vai direto para o disco. A amostra aberta pela aba Dataset mostra a
marca anotada antes, inclusive a da conferencia da importacao. O recorte mostra as marcas em
contorno azul. **Ctrl+Z** desfaz a marca como desfaz a peca, e o clique que pos a marca e tirou a
peca volta num passo so; depois do Salvar, desfazer tambem tira a marca do arquivo. Regra em
`ui/marcas_do_editor.py`.

## Como a interface chegou aqui (Tkinter -> PyQt6)

O produto foi em Tkinter + `ttkbootstrap` ate 2026-08-31, num arquivo `app_tkinter.py` de 2.327
linhas. O PyQt6 nasceu como **versao de teste**: uma segunda janela sobre o mesmo `service.py`,
feita para responder com codigo que roda se a fronteira da S-31 aguentava outro frontend. Ela
aguentou, e o dono decidiu a migracao -- paridade painel a painel, testes portados junto, e so
entao o corte. O corte foi feito no mesmo dia em que a paridade fechou.

**O que a resposta mostrou, e o que ela permitiu.** Nenhum modulo que ja existia precisou mudar
para a janela nova nascer: `service.py` (o pipeline), `detection/` (as caixas),
`ui/page_overlay.py` (onde elas estao, o que um clique nelas significa, como cada estado se
desenha sem depender de cor), `ui/viewport.py` (roda, zoom ancorado, "caber na pagina"),
`ui/editor_model.py` (o que "salvar" significa), `ui/board_model.py`, `ui/atalhos.py` e
`ui/comandos.py` sao reusados como estao. O que o Qt escreve do zero e o desenho -- `QPainter`
no lugar de `create_rectangle`.

E o numero que mede: no dia do corte, `app_tkinter.py` tinha 2.327 linhas e `qt/janela.py` 1.193, fazendo
mais. Hoje a janela passa de 1.800, e cada degrau tem o motivo escrito na catraca de
`tests/test_packaging.py` -- ela sobe por decisao, nao por acidente.
A diferenca nao e codigo omitido -- e a camada pura de `ui/` sendo chamada em vez de reescrita.
O que o Tk carregava sozinho virou 13 modulos puros novos, e `ui/` foi de 81 para 53 modulos,
nenhum deles importando toolkit.

**O que sobrou de Tk no repositorio**: `cvoff-texto-transcrever`, a janela que transcreve as 123
faixas de referencia da S-183. E ferramenta de desenvolvimento com entrada propria, nao abre pelo
`.exe`, e nao foi tocada no corte.

`python app_pyqt.py --selftest` monta a janela sem mostrar, com a plataforma `offscreen`, e
percorre o caminho inteiro: carrega o checkpoint, abre um PDF, desenha a pagina, reconhece,
monta o cromo das tres peles e confere que o treino tambem monta. E o que responde, numa
maquina limpa, se o programa funciona ali -- e nao so se ele sobe.

## Gerar o programa para Windows (sem Python)

```bash
uv sync --extra dev --extra packaging
uv run python packaging/build_windows.py
```

Sai em `dist/ChessVisionOFF/`. Zipe a pasta inteira: ela roda numa maquina Windows limpa,
sem Python e sem `uv`.

**Tamanho: o build grava em [docs/metrics/bundle.json](docs/metrics/bundle.json), e o numero
citado aqui e conferido contra esse arquivo por `tests/test_docs.py` (S-135).** A ultima
medida registrada e de **677 MB, 4.264 arquivos**, do build de 2026-11-06 (commit `3f780eb5`).
Ela substitui a de 2026-08-09, que estava obsoleta -- e refaze-la achou uma coisa: o
`streamlit` de fato tinha saido, mas o `pythonnet` e o `clr_loader` **continuavam dentro do
bundle**, muito depois de a S-69 ter removido o codigo que os usava. O PyInstaller coleta o
que esta *instalado*, e nao o que o `pyproject.toml` declara; os dois entraram para os
`excludes` de `packaging/cvoff.spec`. 696 -> 685 (streamlit) -> **684 MB** (os dois).

E o build **completo** -- leitor *e* treinador. O peso vem quase todo do torch, e o torch
esta ali porque o ciclo que da valor ao projeto e *corrigir, salvar, treinar*: um bundle so
de leitura seria ~5x menor e nao teria o botao "Treinar modelo". O caminho para faze-lo esta
descrito em `packaging/cvoff.spec`, e e uma decisao de produto, nao de empacotamento.

O que fica **ao lado** do executavel, e nao dentro dele: `data/`, `models/`, `PDF/` e `PGN/`.
Isso e proposital -- o `labels.csv` e trabalho humano acumulado, e reinstalar nao pode
apaga-lo. Faca backup copiando a pasta.

Conferir uma instalacao nova, sem abrir a janela:

```bash
set CVOFF_LOG_DIR=logs
ChessVisionOFF.exe --selftest --page 80
```

Ele abre o primeiro PDF de `PDF/`, reconhece a pagina, escreve as FENs no log e confere que
o caminho de treino tambem montou. Codigos de saida: `0` ok, `2` sem PDF (ou PDF que nao
abre), `3` sem checkpoint (ou checkpoint que nao carrega), `1` falha ao reconhecer, `4` le
mas nao treina, `5` alguma aparencia nao monta o cromo, `6` sem PyQt6 (ou a janela nao
montou). Pagina sem diagrama nao e falha: ele diz "nenhum diagrama" e sai com `0`, porque o
caminho rodou inteiro. Funciona igual num checkout
(`uv run python app_pyqt.py --selftest`).

Uma ressalva honesta:

- **O executavel nao e assinado.** O SmartScreen vai avisar na primeira execucao. Resolver
  isso exige um certificado de assinatura de codigo.

## Demonstracao no navegador (Streamlit)

```bash
uv sync --extra demo
uv run streamlit run examples/streamlit_demo.py
```

O `streamlit` esta no extra `demo` e **nao** vem no ambiente padrao (S-386): ele arrasta o
`pyarrow`, e nada em `src/` o importa. Sem o `uv sync` acima o comando falha com
`No module named streamlit` num clone novo.

**Isto nao e uma segunda interface, e sim um exemplo.** Ela abre um PDF, reconhece os
diagramas e mostra a FEN e a legalidade -- tudo pelo mesmo `OcrService` que a janela PyQt6 usa,
sem uma linha de reconhecimento propria. Serve para **ver** o resultado e para provar que o
pipeline nao depende de janela.

O que ela nao tem, e nunca teve: editor de posicao por clique, painel de legalidade com as
casas culpadas, fila de revisao e aba de dataset. Os quatro sao widgets da janela PyQt6, e sao onde
mora o fluxo de valor do produto -- *corrigir, salvar, treinar*. Ate a Fase 10 este README
a chamava de "interface web alternativa", o que prometia uma paridade que nao existe; a
S-54 escolheu desfazer a promessa em vez de perseguir ~1 semana de trabalho por um uso
remoto que ninguem pediu ainda.

## Comandos de linha

Depois da instalacao, **50 comandos** ficam disponiveis no ambiente -- a contagem sai de
`[project.scripts]` e e conferida por `tests/test_docs.py` (S-135). Todos aceitam `-v` para
log em nivel DEBUG, e todos falham em pt-BR com codigo de saida por classe (S-126). Os mais
usados estao no bloco abaixo, com exemplos; a lista inteira vem logo depois dele.

```bash
# Treino. Usa data/splits.csv: treina no split 'train', valida em 'val',
# e nunca toca no split 'test'. --fresh treina do zero.
# Amostra salva depois do ultimo treino recebe split aqui, antes de o dataset ser montado --
# sem isso ela ficava invisivel ao treino, em silencio (S-56).
# A epoca salva e a de melhor acuracia exata por tabuleiro, nao a de menor val_loss.
# No fim, calibra a temperatura no split de validacao e a grava no checkpoint.
cvoff-train --epochs 12 --batch-size 128 --lr 0.001
cvoff-train --fresh --seed 42            # reproduzivel: mesma semente, mesmas metricas
cvoff-train --num-workers 4              # medido: nao compensa nesta maquina (EXPERIMENTS.md)
# Aumento dirigido ao acervo (S-40): m=espelhar h=hachura s=granulacao p=papel i=inversao
# e=espessura do traco x=marca de casa (estrela, X, ponto, cruz, bolinha oca, reta, seta
# ou moldura sobre a casa vazia).
# Desligado por padrao e AINDA NAO MEDIDO -- ligar muda o modelo. A comparacao honesta e
# treinar as duas variantes com a mesma semente e medir com `cvoff-field`.
cvoff-train --fresh --epochs 3 --seed 42 --augment mhsp --model models/experiments/s40.pt

# Inferencia em uma pagina
cvoff-infer "PDF\1937 Kemeri.pdf" --page 0

# Varredura completa do PDF para PGN
cvoff-export "PDF\1937 Kemeri.pdf"
cvoff-export "PDF\1937 Kemeri.pdf" --dedupe   # omite posicoes repetidas no mesmo PDF
cvoff-export "PDF\1937 Kemeri.pdf" --no-text  # ignora a legenda do PDF (lado a jogar so por legalidade)

# Auditoria do dataset: posicoes ilegais, duplicatas, orfaos, distribuicao de classes e
# amostras sem split (invisiveis ao treino ate o proximo cvoff-train).
# Sem flags, apenas relata. Toda escrita cria backup do CSV.
cvoff-audit
cvoff-audit --fix-side-to-move --quarantine --dedupe
# Higiene (S-63). Nenhuma das duas apaga nada: a linha cujo PNG sumiu vai para a quarentena
# (a FEN e trabalho humano e a imagem e reextraivel do livro), e o PNG sem linha e aposentado
# em data/orphans/<data>/. Depois delas, data/samples/ e labels.csv tem os mesmos nomes.
cvoff-audit --drop-missing --prune-orphans

# Migracao do labels.csv para o esquema com lado a jogar e origem. Cria backup;
# deduz o lado a jogar so onde a posicao o impoe, e deixa vazio o resto.
cvoff-migrate-labels

# Recuperar a procedencia dos rotulos orfaos (S-52): 98,6% do dataset nao sabe de que livro
# veio, e sem isso o split nao pode ser agrupado por livro. Casa cada PNG contra os diagramas
# dos PDFs por hash perceptual. Tres passos, e o terceiro e o unico que escreve.
cvoff-provenance --build --book "1937 Kemeri.pdf"   # indexa um livro. Caro: horas para o acervo
cvoff-provenance --match                            # relata taxa e histograma, sem gravar nada
cvoff-provenance --match --apply                    # grava a procedencia recuperada (com backup)

# Avaliacao. A metrica primaria e a acuracia exata por tabuleiro:
# a fracao de diagramas que sai sem nenhuma correcao manual.
cvoff-eval --split test
cvoff-eval --split test --json docs/metrics/atual.json
cvoff-eval --split test --tta                      # soma as 7 vistas do TTA (S-29)
cvoff-eval --split test --calibration-target 0.98  # deriva o limiar de aceite da curva

# Avaliacao de campo (S-41): mede sobre paginas reais anotadas a mao, e nao sobre recortes
# ja aprovados. A metrica primaria e a taxa de exportacao -- dos diagramas que a pagina tem,
# quantos saem detectados, legais e acima do gate. Inclui paginas SEM diagrama, que sao as
# unicas que medem falso positivo.
cvoff-field
cvoff-field --json docs/metrics/atual.json
# Anotar uma pagina nova: o rascunho ja traz o que o pipeline leu, e voce corrige.
cvoff-field --no-placement --regime scan-puro --draft "1937 Kemeri.pdf:80,187"

# Casar os diagramas com uma base de partidas em PGN (S-72/S-73). Preenche lance, vez e
# headers -- SO onde estiver vazio, e nunca sobrescreve o que voce digitou. Posicao que casa
# com mais de 5 partidas nao preenche nada: ali ela deixou de identificar qual partida e.
# A base e sua, fica em pgn_database/ e fora do repositorio. Nada sai da maquina.
# Exige o livro ja varrido na aba Galeria -- e dela que saem as posicoes e as legendas.
cvoff-games --all                         # relata, sem gravar nada
cvoff-games --all --apply                 # grava nas anotacoes da Galeria
cvoff-games --book "Karpov" --names       # so o caminho por nome: ~150 s, alcanca 12,6%
# O padrao (--positions) reproduz os lances da base inteira: ~104 min em dez processos, e
# alcanca todo diagrama. O custo e da PASSADA, nao do livro -- por isso `--all` de uma vez,
# e nao um `--book` por livro, que pagaria 32 vezes pela mesma varredura.

# Procedencia do lado a jogar no acervo (criterio de saida da Fase 8): amostra paginas de
# cada PDF e conta de onde veio o [SideToMoveSource] -- texto, OCR, legalidade ou assumido.
# Rodar com e sem --ocr responde em dois numeros o que o motor da S-43 entregou.
cvoff-sides
cvoff-sides --ocr rapidocr --json docs/metrics/sides_com_ocr.json

# Censo de deteccao (S-82): o que o detector ACEITA no acervo, contado por livro. Nao
# carrega modelo e nao pede rotulo humano -- e distribuicao, nao acuracia. Existe porque
# o projeto media leitura e nao media deteccao, e foi assim que o glifo de cavalo do
# cabecalho do "Secrets" entrou como diagrama em 71 paginas sem aparecer em relatorio
# nenhum. Ver docs/ANALISE_DETECCAO.md.
cvoff-census --csv docs/metrics/deteccao_base.csv
cvoff-census --pdf "PDF/1937 Kemeri.pdf" --all-pages
# O comando que decide se uma mudanca em deteccao presta: o que sumiu, e algum dos que
# sumiram era diagrama de verdade? --fail-on-loss transforma isso em portao.
cvoff-census --csv nova.csv --baseline docs/metrics/deteccao_base.csv --fail-on-loss

# Grade de experimentos de arquitetura (S-29): canais, resolucao, cabeca, backbone.
# Cada variante treina do zero com a mesma semente e e comparada no split 'val'
# -- nunca no 'test', que fica para a confirmacao final da vencedora.
cvoff-experiment --epochs 3
cvoff-experiment --only referencia gap --epochs 8

# Exportacao ONNX (S-30): backend alternativo para CPU, e o par que outro programa usa.
# Grava <nome>.onnx + <nome>.json (classes, preparo da casa, ordem de leitura,
# temperatura e SHA-256 do .onnx). Confere paridade numerica com o torch em tolerancia
# de 1e-4 sobre o split de teste, e que o leitor avulso monta a entrada de cada
# tabuleiro byte a byte igual ao programa, antes de dar por bom.
# Requer o extra: uv sync --extra onnx
cvoff-export-onnx --model models/piece_classifier.pt

# Ler tabuleiros ja recortados com o par, sem torch. O arquivo e um so (numpy, opencv e
# onnxruntime) e se copia para outro projeto.
python src/chess_diagram_ocr/leitor_de_diagrama_onnx.py models/piece_classifier.onnx tabuleiro.png

# O mesmo para o classificador de caracteres: grava <nome>.onnx + <nome>.json (mapa de
# classes, temperatura, preparo da entrada e SHA-256 do .onnx) e confere a paridade com
# o torch. --recortes aponta uma pasta de PNGs; sem ela, a conferencia usa recortes
# aleatorios, que provam a conta e nao o acerto. O par roda em outro programa sem torch.
cvoff-texto-export-onnx --saida models/chess-glyphs.onnx

# Biblioteca inteira de uma vez, com relatorio consolidado. Um livro que falha nao
# derruba a varredura: vira uma linha do relatorio e a varredura segue. Livro cujo PGN
# ja existe e pulado, e e isso que torna a varredura retomavel.
cvoff-batch PDF --output PGN --report PGN/batch_report.json
cvoff-batch PDF --no-skip-existing        # reexporta tudo
cvoff-batch PDF --limit 3                 # so os tres primeiros livros

# Fila de revisao: varre o livro e ordena os diagramas por valor de informacao.
# Ilegal > orientacao incerta > fontes discordantes > confianca baixa > entropia.
# Grava em data/review_queue.json, que a aba "Revisao" do app le.
cvoff-review "PDF\1937 Kemeri.pdf" --start-page 10 --end-page 70

# O que do plano de reconhecimento de texto (S-178 a S-217) ja existe no disco.
# Olha o disco -- arquivo no lugar, simbolo definido, extra declarado --, e nao o
# documento; quem compara os dois e tests/test_text_status.py.
cvoff-texto-status                  # tudo, agrupado por fase
cvoff-texto-status --fase 25        # so uma fase
cvoff-texto-status --pendentes      # so o que falta
cvoff-texto-status --sondas         # cada sonda, e o que ela respondeu
cvoff-texto-status --json           # para a CI
cvoff-texto-status --exigir S-181   # portao: codigo 1 se o item nao esta inteiro

# A regua da ordem de leitura (S-194). A referencia e a ordem em que o proprio PDF emite os
# spans, independente da nossa medicao. Pagina cuja camada emite blocos fora da ordem de
# leitura e contada a parte, nao descartada.
cvoff-texto-ordem --por-livro 5
cvoff-texto-ordem --baseline docs/metrics/texto_ordem.json   # regressao de ordem e regressao
cvoff-texto-colunas --baseline docs/metrics/texto_colunas.json   # a estrutura de colunas, pagina a pagina (S-582)

# A direcao em que cada livro numera a grade de exercicios (S-216). A referencia e o numero
# impresso na pagina, e nao a ordem de emissao: nos livros de grade do acervo a camada e do
# Adobe Acrobat Paper Capture, e ela erra a direcao em 1 pagina de grade a cada 7.
# O livro sem numeracao legivel (o Yusupov) e calibrado pela camada mesmo, e sai marcado
# "hipotese": true -- fora do acerto que o --baseline trava, e com o tau em duas colunas.
cvoff-texto-grade --por-livro 40
cvoff-texto-grade --baseline docs/metrics/texto_grade.json   # falha se o acerto cair

# O inventario da base de caractere (S-200/S-201). Nao escreve nada dentro de training_data/,
# le com imdecode e nunca com imread, e nomeia os achados em vez de enfileira-los: classe
# vazia, classe abaixo do minimo e pasta cujo nome nao decodifica.
cvoff-texto-inventario                 # manifesto + relatorio de procedencia em docs/metrics/
cvoff-texto-inventario --minimo 3      # abaixo disto a classe vira achado

# O inventario do EDITOR de texto (S-256), que e outro assunto: nao conta recorte de
# caractere, e sim o que a aba faz -- os comandos do catalogo, os atributos do documento, o
# que cada formato de exportacao suporta e a paleta. Sai com data e commit, e devolve 1
# quando alguma pele esconde comando ou algum atributo nao tem formato que o suporte.
cvoff-editor-inventario                # docs/metrics/editor_inventario_AAAAMMDD.json

# O split, o relatorio de vazamento e a procedencia, sem treinar (S-201/S-203). Um minuto a
# partir do cache; e o arquivo que o `cvoff-audit` le para reprovar rotulo de modelo no teste.
cvoff-texto-train --so-split

# A grade de variantes do treino (S-204): aumento de dados, pesos de classe e forma da rede,
# cada braco com o mesmo orcamento curto e medido **so no val**. O teste e tocado uma vez, pela
# vencedora -- e a vencedora aqui e a que merece a corrida cheia, nao a que deve ser publicada.
cvoff-texto-variantes --epocas 10
cvoff-texto-variantes --bracos controle aumento-leve

# A curva de confiabilidade e o ECE do par ja publicado, sem treinar (S-205). Mede o modelo que
# o programa usa: retreinar para produzir a curva daria a curva de outro modelo com a mesma cara.
cvoff-texto-train --so-calibracao

# A tabela dos quatro angulos (S-197). A linha de pe e girada por transposicao -- a ida e a
# volta fecham byte a byte --, e o relatorio traz duas reguas: o argmax da media, que mede o
# classificador, e a decisao de producao, que so tenta 90 e 270 e exige superar o de pe.
cvoff-texto-vertical --por-livro 3
cvoff-texto-vertical --baseline docs/metrics/texto_vertical.json

# O ganho do corte de linha e do descarte de fragmento (S-198). A faixa de cada linha e
# dilatada em 2 pt, que e onde o defeito aparece e o numero com que a S-185 comparou.
cvoff-texto-duas-linhas --por-livro 3
cvoff-texto-duas-linhas --baseline docs/metrics/texto_duas_linhas.json

# O separador de glifo colado (S-186) nos tres modos -- nunca, auto, sempre. A linha do `sempre`
# e o preco de ignorar o arbitro; a varredura de limiar mostra se a conclusao e do limiar.
cvoff-texto-colados --por-livro 3

# O ganho de ler a linha em vez do caractere (S-188/S-189). O motor de linha e uma decisao do
# dono do projeto: o padrao e o RapidOCR, que ja e extra declarado e nao baixa nada.
cvoff-texto-linha --motor rapidocr

# A pagina inteira lida como texto, e nao so a faixa de legenda (S-211). `--motor auto` prefere
# a camada de texto do PDF e cai para o glifo so quando ela nao existe: dos 42 livros do acervo,
# 25 tem camada, e para eles o glifo seria trocar registro por palpite. `--json` grava a
# `PaginaLida` -- coluna, bloco, linha, bbox, confianca e procedencia -- em vez do texto.
cvoff-texto-pagina "PDF/AAGAARD - Practical Chess Defence.pdf" --paginas 58-62
cvoff-texto-pagina LIVRO.pdf --paginas 40 --motor glifo --json saida.json
# A prosa da camada nos livros digitais (S-716), ou a do Tesseract na lingua dada (S-717). A notacao
# fica com o glifo nos dois, e o padrao nao muda.
cvoff-texto-pagina LIVRO.pdf --paginas 40 --motor camada_prosa
cvoff-texto-pagina LIVRO.pdf --paginas 40 --motor fusao --lingua por

# Empacota uma pasta de listas de palavras em assets/lexico/idioma.txt.gz e nomes.txt.gz -- as
# duas listas que o dicionario le. Reconstruir da byte a byte o mesmo arquivo (o gzip vai com
# mtime=0), entao trocar a lista nao suja a arvore sem ninguem ter mudado uma palavra. O
# dicionario nunca aproxima da palavra mais parecida: ele so desempata entre os candidatos que o
# proprio classificador ja pos no topo. Medido em docs/metrics/texto_dicionario.json.
cvoff-texto-lexico "Lista de Palavras"
cvoff-texto-lexico "Lista de Palavras" --dry-run   # conta e imprime, sem escrever nada
cvoff-texto-lexico --medir --com-glifo             # o alarme falso por perfil, e a juncao (S-209)
cvoff-texto-lexico --linguas-de "C:/Program Files/Tesseract-OCR"   # as listas por lingua, do tessdata (S-728)

# Quanto o texto soma a varredura, etapa a etapa (S-215). As duas pontas da divisao sao medidas
# na mesma corrida -- a varredura de diagramas como ela e hoje, e a leitura de texto --, porque
# dividir por um numero de outro dia mede a maquina e nao o codigo. Medido em 2026-08-26: fator
# 2,21x, e a politica que esse numero escolhe e "texto sob demanda, por pagina".
cvoff-texto-custo --livros 6 --paginas-por-livro 3
cvoff-texto-custo --baseline docs/metrics/texto_custo_20260826.json   # sai 1 se piorou

# A precisao de "aplicar a todos os semelhantes" (S-213). O criterio e a IMAGEM e nao o caractere
# lido: procurar "todos os c" acharia os 300 que sao `e` e junto todos os `c` legitimos. A
# segunda condicao -- a mesma leitura -- vale muito aqui: no limiar de 0,30 ela leva a precisao
# de 82,76% para 99,71% com a mesma cobertura. `--curva` varre a tabela inteira.
cvoff-texto-semelhanca --amostras 3000 --curva

# Quantos diagramas deixam de sair `default` com o classificador de casa lendo a legenda (S-207).
# Mede os dois lados: so a camada de texto, e a camada mais o glifo. Medido em 2026-08-26: 3 de
# 146 diagramas assumidos (2,1%), e o motivo de nao ser mais e que os livros que declaram o lado
# por diagrama ja tem camada de texto, onde o motor nem chega a ser chamado.
cvoff-texto-lado --livros 10 --paginas 8

# Quanto do negrito e do italico que a camada do PDF declara chega ao documento em cada motor
# (S-660). A referencia e o motor `camada`; o `auto` e o `glifo` leem a mesma folha e os textos sao
# casados por `difflib`. Livro sem estilo declarado nas folhas lidas fica fora. Precisa de
# models/char_classifier.pt -- sem ele os dois leriam pela camada e a medida nao diria nada.
cvoff-texto-estilo-motor --folhas 4 --json docs/metrics/texto_estilo_por_motor.json

# O portao do diagrama a esquerda com o texto ao lado (S-624): cada folha e lida, aberta na aba Texto
# com a figura flutuando, e conferida -- a guarda de paridade, o mapa de posicoes, a selecao e a
# letra digitada ao lado da figura. O desenho de hoje e o controle. Folha contada de 1.
cvoff-texto-flutuante --folha "1937 Kemeri.pdf:54" --json docs/metrics/texto_flutuante.json

# O PDF digital com o PGN do livro (S-589): cada diagrama casado com o seu no pela legenda
# («Position after: 5.dxc5») ou pela posicao lida, e conferido pelo modelo. Diz quantos conferem,
# quantos o PGN corrige, quantos discordam e quantos faltam no PDF. --sem-modelo casa so pela legenda.
cvoff-livro-com-pgn --pdf "livro.pdf" --pgn "livro.pgn" --json saida.json

# O estilo da palavra pela imagem (Fase 96). O conjunto: recortes de palavra das folhas tipograficas,
# rotulados pela camada e divididos por livro -- o mesmo livro em dois arquivos e juntado pelo texto.
# O classificador: treina, e julga fora do livro, no render limpo e degradado como scan, contra
# 'chutar normal' e 'chutar pela altura'. Os pesos vao para models/estilo_palavra.pt.
cvoff-texto-estilo-conjunto --folhas 40 --json docs/metrics/texto_estilo_conjunto.json
cvoff-texto-estilo-classificador --json docs/metrics/texto_estilo_classificador.json

# O livro com a camada de texto invisivel do que o motor leu (S-210). A pagina nao muda um pixel
# -- `render_mode=3` --, e a camada e por LINHA para o retangulo da busca cobrir a palavra, e nao
# o paragrafo. Figurina entra como letra do algebrico ingles: a camada e um indice, e nao uma
# renderizacao, e "buscar Nf3 num livro de xadrez" e o problema que o item existe para resolver.
# Linha que o motor leu abaixo do piso NAO entra: a camada e invisivel, e um acerto de busca falso
# nao tem como ser desmentido.
cvoff-texto-pesquisavel "PDF/AAGAARD - Practical Chess Defence.pdf" --paginas 58-62
cvoff-texto-pesquisavel LIVRO.pdf --paginas 1-40 --seco   # diz o que faria, sem gravar

# A referencia de paragrafo e a varredura dos dois cortes (S-257/S-258). O sinal e o fim da linha:
# em texto justificado toda linha alcanca a margem direita, menos a ultima de cada paragrafo -- e
# ele nao olha nem o recuo nem o vao vertical, que sao as reguas sob medicao. `--com-glifo` semeia
# tambem livro SEM camada de texto, que e onde o leitor de verdade roda.
cvoff-texto-paragrafo --semear --com-glifo   # monta a referencia a partir de PDF/
cvoff-texto-paragrafo                        # varre os candidatos sobre a referencia do disco

# O que a mao corrigiu nos .cvtxt do editor de texto, agrupado por troca (S-239). A correcao
# **nao** esta gravada no arquivo: ele guarda os dois lados -- a pagina que o motor leu e o que
# esta na tela --, e a diferenca entre eles e o que este comando deriva. Nao rotula nada: quem
# transforma correcao em rotulo e a fila de revisao de caractere, que tem o criterio.
cvoff-texto-correcoes trabalho/
cvoff-texto-correcoes folha58.cvtxt --todas --json docs/metrics/texto_correcoes.json
cvoff-texto-correcoes trabalho/ --quarentena revisao_ocr/   # S-762: o par que a mao tocou, com a versao do modelo; nunca vai a teste

# As duas reguas lado a lado (S-206). O comando **recusa** publicar so a do recorte: publicar
# "99,1% de acerto" sobre recorte segmentado quando a pagina da outro numero e a forma de
# numero enganoso que este projeto ja cometeu e corrigiu.
cvoff-texto-placar-final --por-livro 2

# Os 123 recortes da referencia da S-183, para transcrever sem abrir o PDF 123 vezes. A
# transcricao e humana por desenho: se ela vier de um motor, a tabela mede o motor contra si.
cvoff-texto-placar --exportar faixas/

# A janela que transcreve essas 123 faixas com o PNG ao lado, marca `conferido` e grava o
# .jsonl na forma que o placar le. Abre na primeira pendente; Ctrl+Enter marca e pula para
# a proxima. Nao tem botao de preencher com OCR, e e por isso que a tabela significa algo.
cvoff-texto-transcrever
cvoff-texto-transcrever --pngs data/faixas_para_transcrever
```

Todos os comandos, na ordem de `[project.scripts]`, com o modulo de cada um. O bloco sai
do `pyproject.toml` e e conferido por `tests/test_docs.py` (S-831): comando novo sem linha
aqui reprova a suite, e a falha imprime o bloco certo.

<!-- comandos: gerado de [project.scripts], conferido por tests/test_docs.py -->
- `cvoff-train` -- `chess_diagram_ocr.cli.train`
- `cvoff-infer` -- `chess_diagram_ocr.cli.infer`
- `cvoff-export` -- `chess_diagram_ocr.cli.export_pgn`
- `cvoff-batch` -- `chess_diagram_ocr.cli.batch`
- `cvoff-audit` -- `chess_diagram_ocr.cli.audit`
- `cvoff-census` -- `chess_diagram_ocr.cli.census`
- `cvoff-eval` -- `chess_diagram_ocr.cli.evaluate`
- `cvoff-field` -- `chess_diagram_ocr.cli.field`
- `cvoff-migrate-labels` -- `chess_diagram_ocr.cli.migrate_labels`
- `cvoff-provenance` -- `chess_diagram_ocr.cli.provenance`
- `cvoff-games` -- `chess_diagram_ocr.cli.games`
- `cvoff-review` -- `chess_diagram_ocr.cli.review`
- `cvoff-sides` -- `chess_diagram_ocr.cli.sides`
- `cvoff-experiment` -- `chess_diagram_ocr.cli.experiment`
- `cvoff-gallery` -- `chess_diagram_ocr.cli.gallery`
- `cvoff-scan` -- `chess_diagram_ocr.cli.scan`
- `cvoff-marcas` -- `chess_diagram_ocr.cli.marcas`
- `cvoff-posicoes` -- `chess_diagram_ocr.cli.posicoes`
- `cvoff-export-onnx` -- `chess_diagram_ocr.cli.export_onnx`
- `cvoff-texto-status` -- `chess_diagram_ocr.cli.text_status`
- `cvoff-texto-placar` -- `chess_diagram_ocr.cli.texto_placar`
- `cvoff-texto-transcrever` -- `chess_diagram_ocr.cli.texto_transcrever`
- `cvoff-texto-ordem` -- `chess_diagram_ocr.cli.texto_ordem`
- `cvoff-texto-colunas` -- `chess_diagram_ocr.cli.texto_colunas`
- `cvoff-texto-inventario` -- `chess_diagram_ocr.cli.texto_inventario`
- `cvoff-editor-inventario` -- `chess_diagram_ocr.cli.editor_inventario`
- `cvoff-texto-train` -- `chess_diagram_ocr.cli.texto_train`
- `cvoff-texto-export-onnx` -- `chess_diagram_ocr.cli.texto_export_onnx`
- `cvoff-texto-conflitos` -- `chess_diagram_ocr.cli.texto_conflitos`
- `cvoff-texto-variantes` -- `chess_diagram_ocr.cli.texto_variantes`
- `cvoff-texto-grade` -- `chess_diagram_ocr.cli.texto_grade`
- `cvoff-texto-vertical` -- `chess_diagram_ocr.cli.texto_vertical`
- `cvoff-texto-duas-linhas` -- `chess_diagram_ocr.cli.texto_duas_linhas`
- `cvoff-texto-colados` -- `chess_diagram_ocr.cli.texto_colados`
- `cvoff-texto-linha` -- `chess_diagram_ocr.cli.texto_linha`
- `cvoff-texto-placar-final` -- `chess_diagram_ocr.cli.texto_placar_final`
- `cvoff-texto-pagina` -- `chess_diagram_ocr.cli.texto_pagina`
- `cvoff-texto-correcoes` -- `chess_diagram_ocr.cli.texto_correcoes`
- `cvoff-texto-lexico` -- `chess_diagram_ocr.cli.texto_lexico`
- `cvoff-texto-custo` -- `chess_diagram_ocr.cli.texto_custo`
- `cvoff-texto-semelhanca` -- `chess_diagram_ocr.cli.texto_semelhanca`
- `cvoff-texto-lado` -- `chess_diagram_ocr.cli.texto_lado`
- `cvoff-texto-estilo-motor` -- `chess_diagram_ocr.cli.texto_estilo_motor`
- `cvoff-texto-flutuante` -- `chess_diagram_ocr.cli.texto_flutuante`
- `cvoff-livro-com-pgn` -- `chess_diagram_ocr.cli.livro_com_pgn`
- `cvoff-texto-estilo-conjunto` -- `chess_diagram_ocr.cli.texto_estilo_conjunto`
- `cvoff-texto-estilo-classificador` -- `chess_diagram_ocr.cli.texto_estilo_classificador`
- `cvoff-texto-pesquisavel` -- `chess_diagram_ocr.cli.texto_pesquisavel`
- `cvoff-texto-paragrafo` -- `chess_diagram_ocr.cli.texto_paragrafo`
- `cvoff-texto-prosa` -- `chess_diagram_ocr.cli.texto_prosa`
<!-- fim dos comandos -->

Os scripts `train_model.py`, `infer_pdf.py` e `export_pdf_pgn.py` na raiz continuam
funcionando como invocadores equivalentes (`uv run python infer_pdf.py ...`).

`cvoff-export` percorre todas as paginas, detecta os diagramas encontrados e salva um
jogo PGN por posicao. Sem `--output`, o arquivo vai para `PGN\<nome-do-pdf>.pgn`.

A exportacao e cancelavel e retomavel: a cada 5 paginas ela grava
`PGN\<nome>.partial.jsonl`, e uma execucao interrompida oferece retomar da pagina seguinte
a ultima concluida -- desde que os parametros sejam os mesmos. Concluir apaga o parcial.

O lado a jogar sai da legenda do PDF quando ela declara, da legalidade da posicao quando
ela impoe (o lado que nao joga nao pode estar em xeque), da partida que a base casou, da
escolha de quem estava com o livro aberto, e do padrao "brancas" quando nenhuma das outras
responde. O header `[SideToMoveSource]` diz **qual das 12** foi, sempre -- a maioria dos livros
do acervo nao declara nada, e um palpite precisa parecer um palpite.

| valor | de onde veio |
|---|---|
| `text` | declarado no texto do PDF |
| `ocr` | lido por OCR da legenda, com motor de terceiros (S-42/S-43) |
| `glifo` | lido na legenda pelo classificador de caractere deste projeto (S-207) |
| `text-page-scope` | declarado no cabecalho da pagina |
| `ocr-page-scope` | lido por OCR do cabecalho da pagina |
| `glifo-page-scope` | lido no cabecalho da pagina pelo classificador deste projeto (S-207) |
| `move-number` | deduzido da numeracao do primeiro lance impresso sob o diagrama (OCR_UI passo 7) |
| `caption-after` | deduzido da legenda «apos N.x» / «after N...x» sob o diagrama (OCR_UI passo 7) |
| `legality` | deduzido da legalidade da posicao |
| `database` | da partida que a base casou (S-72) |
| `manual` | escolhido a mao na Galeria |
| `default` | ninguem respondeu: "brancas", e o header marca o palpite como palpite |

A lista sai de `SideSource`, em `semantics.py`, e `tests/test_docs.py` falha se a tabela e o
`Literal` divergirem (S-135) -- ela ja disse "tres" enquanto o codigo declarava oito.

Para gravar o log em arquivo num checkout, defina `CVOFF_LOG_DIR`:

```bash
set CVOFF_LOG_DIR=logs
```

**No `.exe` isso nao e preciso**: o executavel nao tem console, e por isso grava sozinho em
`logs\chessvisionoff.log`, na pasta ao lado dele -- junto com `data\`, `models\`, `PDF\` e
`PGN\`. E o primeiro lugar a olhar quando a janela nao abre (S-127). A variavel continua
mandando se estiver definida, no `.exe` tambem.

## Recursos opcionais (e o que o projeto faz sem eles)

**O projeto funciona inteiramente offline.** Nada sai da sua maquina no uso padrao. As
integracoes abaixo sao desligadas por padrao e nao afetam o reconhecimento.

### Base de partidas (S-72/S-73)

Um ou mais `.pgn` que voce poe em `pgn_database/` -- soltos, em `.pgn.gz`, `.pgn.bz2` ou dentro
de um `.zip`, lidos em fluxo sem descompactar para o disco (S-531; `.pgn.zst` se o pacote
`zstandard` estiver instalado). Com eles, a Galeria preenche **numero do lance, vez a jogar e
headers** dos diagramas cuja posicao aparece numa partida registrada -- e a vez a jogar deixa de
ser o palpite que a Fase 3 registrou como palpite.

**Todos os arquivos da pasta entram nas buscas (S-93).** Ate aqui era so o maior, e o custo
disso foi medido: numa pasta com duas gigabases, as 10,3 M partidas da segunda nunca eram
consultadas -- e a partida procurada estava la. Acrescentar um `.pgn` invalida o indice por
nome e o cache de posicoes, que avisam como refazer:

```bash
cvoff-games --build-index     # o indice por nome, sobre todas as bases da pasta
```

O indice e **incremental** (S-532): a segunda rodada sobre a mesma pasta rele zero partidas, um
arquivo que saiu da pasta sai do indice, e um `.pgn` que so cresceu e lido a partir do byte em
que a rodada anterior parou. Cancelar no meio guarda os arquivos ja terminados.

E **local**: o arquivo e lido do disco, nada e consultado na rede. Sem ele, os botoes "Buscar
por nome" e "Buscar pela posicao" dizem onde por um e o resto do produto segue igual.

Medido numa base de 10.547.416 partidas, no `Secrets of Chess Training` (1.408 diagramas):
**61 diagramas** pelo caminho por nome (~150 s) e **581** pelo caminho por posicao (~29 min
desde a S-85, eram 104).

Com as duas gigabases da pasta (18,9 GB, 20.902.903 partidas), medido em 2026-08-16 sobre os
mesmos 4 livros: os casamentos por posicao vao de **1.641 para 2.104** em 3.563 diagramas
(46,1% -> 59,1%), e a passada custa **56 min**. O preco esta declarado no plano: 981 diagramas
deixaram de ser "partida unica", e **63,5% disso e a mesma partida repetida nas duas bases**.

Os dois caminhos sao botao da Galeria e comando de linha. O por nome usa o que a legenda
declara; o por posicao (S-92) pergunta pelas **64 casas lidas** e por isso alcanca diagrama
sem nome nenhum impresso -- 53,9% do acervo, onde a legenda nao tinha o que oferecer. Ele
custa uma passada pelo arquivo inteiro, avisa disso antes, mostra em que pedaco esta e da para
cancelar. A resposta fica em `data/games_positions.sqlite`, **uma linha por colocacao**: a
segunda vez custa segundos, um livro novo custa so as posicoes que ele trouxer, e abrir um
livro le as colocacoes daquele livro e nao o acervo (S-140). Cancelar no meio **descarta a passada
inteira** -- meia base lida da contagens que nao valem, e e a contagem que decide se preencher
um header e honesto.

### Correcao remota de FEN ("Corrigir Net")

Envia a **imagem do diagrama** para um servico HTTP de terceiro, que devolve uma FEN. Serve
como segunda opiniao quando o modelo local erra.

Vem **desligado, e sem endereco algum embutido**. Habilitar exige declarar o endpoint:

```jsonc
// data/settings.json
{
  "remote_fen": {
    "enabled": true,
    "endpoint": "https://exemplo.invalido/predict",
    "timeout": 30
  }
}
```

Ou por variavel de ambiente, que vence o arquivo:

```bash
set CVOFF_REMOTE_FEN_URL=https://exemplo.invalido/predict
set CVOFF_REMOTE_FEN_ENABLED=0     # forca desligado, mesmo com o arquivo dizendo o contrario
```

Sem configuracao o botao fica desabilitado, e o tooltip diz por que. Na primeira vez que
voce mandar enviar, um aviso nomeia o host de destino e pede confirmacao; "nao perguntar
novamente" fica gravado **por endereco** -- trocar o endpoint volta a perguntar.

O servico que o projeto usava antes (`https://helpman.komtera.lt/predict`) continua
funcionando se voce o escrever ali. Ele e de terceiro e sem contrato: pode sair do ar.

### Sala de estudo (aba Estudo)

A aba chamava-se **Analise** ate a S-272 e era um tabuleiro: carregava uma posicao de cada vez, e
clicar no diagrama seguinte descartava toda a analise do anterior -- sem pergunta e sem desfazer.
Hoje ela e uma **sala**: um estudo por diagrama do livro, que volta como estava quando se clica
naquele diagrama de novo.

- **o estudo abre com a vez e o roque que o livro diz** (S-269), e no numero de lance que a Galeria
  anotou. Antes ele recebia so o campo de pecas e abria sempre com as brancas a jogar;
- **lista de lances clicavel, com variantes e subvariantes** (S-273/S-274): o lance corrente fica
  marcado e a vista o acompanha, e clicar em qualquer lance -- inclusive na posicao do diagrama --
  vai ate ele;
- **promover, rebaixar e apagar variante** (S-275), com `Ctrl+Z` no lugar em que o foco estiver;
- **anotacao por lance**: comentario, simbolo (`!`, `?!`, `+-`) e setas desenhadas com o botao
  direito -- `Shift` vermelho, `Alt` azul, `Ctrl` amarelo (S-277 a S-279);
- **as setas vao ao livro**: as setas e as casas marcadas do lance saem desenhadas no diagrama do EPUB,
  do DOCX e da folha impressa -- no diagrama inicial e nos pedidos com `[%D]`
- **o estudo do livro fica em `data/estudos/<livro>.pgn`** (S-271), um PGN com uma partida por
  diagrama e com `SourcePDF`, `Page` e `Diagram` nos headers. E PGN de verdade: abre no ChessBase e
  no Scid como base de partidas. A pasta fica fora do git.

E o que as Fases 46 a 48 acrescentaram:

- **os 24 comandos da sala existem para o resto do programa** (S-280): menu **Estudo**, paleta de
  comandos (`Ctrl+Shift+P`) e as tres peles. O catalogo ganhou o setimo grupo, `ESTUDO`;
- **as teclas sairam do canvas** (S-281): `<-`/`->` andam pelos lances e `Home`/`End` vao ao inicio e
  ao fim da linha **enquanto a aba tem o foco** -- e no resto da janela continuam sendo diagrama
  anterior/proximo e primeira/ultima pagina do livro, que e um par que faltava;
- **o recorte do diagrama ao lado do tabuleiro** (S-282), com clique para ampliar: conferir o que o
  modelo leu contra o que esta impresso deixou de exigir troca de aba;
- **a linha impressa no livro vira variante** (S-283). E o que fecha a S-208: `text/notacao.validar`
  joga a notacao da pagina sobre a posicao e **para no primeiro lance que ela nao sustenta**, dizendo
  qual foi. Exige a folha lida na aba Texto;
- **voltar para a pagina do diagrama** (S-284);
- **analise continua com o motor** (S-285), com a avaliacao gravada no lance em `[%eval]` -- que o
  Lichess e o ChessBase leem --, **lances candidatos** em MultiPV e a linha do motor virando variante
  com a procedencia escrita (S-286);
- **que partidas da sua base chegaram a esta posicao** (S-287), lido do cache de `cvoff-games`. A
  resposta tem quatro estados, e "esta posicao nunca foi perguntada a base" e um deles.

E as Fases 49 e 50, que fecham o plano:

- **colar uma FEN ou um PGN** no mesmo campo (S-288). Quem decide qual e o proprio dado: o programa
  pergunta se o `chess` monta um tabuleiro com aquilo, e nao conta barras;
- **abrir um `.pgn`**: o que este programa gravou volta **para a sala** com os estudos nos diagramas
  certos -- e um `.pgn` de fora com muitas partidas abre uma lista para escolher;
- **exportar o estudo** para `.md`, `.html` e `.rtf` (S-289), com o recorte do diagrama gravado ao
  lado do arquivo, alem do PGN que ja existia. E **levar a linha para a aba Texto**, que e o inverso
  exato da S-283;
- **treinar** (S-290): a linha some da lista e o tabuleiro cobra o lance. Acertar avanca; errar
  **nao cria variante** e diz como guardar o lance -- desligando o treino. O placar nao entra no
  arquivo.

O plano completo esta em [docs/ROADMAP_ESTUDO.md](docs/ROADMAP_ESTUDO.md) e
[docs/SPEC_ESTUDO.md](docs/SPEC_ESTUDO.md).

### Motor de analise (Stockfish)

Avalia a posicao na aba **Estudo**: pontuacao, melhor lance, linha principal e barra de
vantagem. Sem binario instalado, a secao simplesmente nao aparece -- nao ha botao cinza nem
mensagem de erro.

O projeto procura o binario nesta ordem: o caminho em `settings.json`, a variavel
`CVOFF_ENGINE_PATH`, o `PATH` do sistema, e por fim `engines/` dentro do projeto. Baixar o
Stockfish para `engines/` e a instalacao mais simples.

```jsonc
// data/settings.json
{
  "engine": {
    "path": "C:/Program Files/Stockfish/stockfish.exe",
    "movetime_ms": 800
  }
}
```

### Segunda opiniao: o botao "2a opiniao" (S-66)

Manda o **mesmo recorte** que esta no editor para um segundo leitor, local, e mostra a FEN
que ele devolve ao lado da sua. Serve para o diagrama em que voce nao tem certeza: duas
leituras independentes concordando valem mais que uma, e discordando dizem exatamente onde
olhar.

**Sao tres coisas separadas, e as tres precisam existir**: o extra, um clone do
[tsoj/Chess_diagram_to_FEN](https://github.com/tsoj/Chess_diagram_to_FEN) fora deste
repositorio (~232,8 MiB, incluindo o modelo), e o caminho dele nas preferencias.

```bash
uv sync --extra second-opinion
```

```jsonc
// data/settings.json
{
  "local_reader": {
    "path": "C:/caminho/para/Chess_diagram_to_FEN"
  }
}
```

**Sem qualquer uma das tres, o botao nao aparece** -- e quando aparece e falha, `tsoj_reader`
diz em pt-BR qual das tres falta. Opcional pelo mesmo motivo do `ocr`: quem ja tem dado do
proprio acervo corrige mais rapido no editor do que pedindo opiniao, e 232,8 MiB de clone e um
preco que so quem quer o recurso deve pagar.

**O que o produto faz sem ele:** tudo, menos este botao. A segunda opiniao nunca grava nada
sozinha -- adotar a leitura dela e um clique seu, e a procedencia registra que veio dali.

### OCR da legenda (S-42/S-43)

Le o texto **em volta do diagrama** nas paginas que nao tem camada de texto. Medido em
2026-08-14, quando o acervo tinha 27 livros: **7 deles sao scan puro** e saem inteiros como
`[SideToMoveSource "default"]`, mesmo quando a pagina tem `LAS BLANCAS JUEGAN PRIMERO`
impresso no topo. (Hoje o acervo tem 58 PDFs; os 31 que entraram depois nao foram
classificados, e por isso o denominador aqui continua 27.) Outros 5 livros tem
camada de texto que falha em parte das paginas.

Vem **desligado**, e para os outros 20 daqueles 27 deve continuar assim: onde a camada de texto
existe, ela responde melhor e de graca.

```bash
uv sync --extra ocr        # ~15 MB de modelos, que vem no wheel
```

```jsonc
// data/settings.json
{
  "ocr": {
    "enabled": true,
    "engine": "rapidocr",              // ou "easyocr", ou "tesseract"
    "languages": ["pt", "en", "es", "de"]
  }
}
```

Ou por linha de comando, que vence o arquivo:

```bash
cvoff-field  --ocr rapidocr            # mede o efeito contra o conjunto de campo
cvoff-export "PDF/livro.pdf" --ocr rapidocr
```

**O RapidOCR e o padrao porque nao baixa nada.** Os modelos vem no wheel, e ele roda no
`onnxruntime` que o extra `onnx` ja traz -- a promessa de "nada sai da sua maquina no uso
padrao" continua valendo com ele ligado. O **EasyOCR baixa ~100 MB de modelo na primeira
execucao**: e uma escolha legitima, le mais idiomas, e por isso mesmo precisa ser sua e nao
do padrao. O Tesseract usa o binario que voce ja tenha instalado.

**O quarto motor e de casa: `glifo` (S-181).** E o classificador de 314 classes portado do
`PyBoxEditor_Tkinter` -- digitos, caixa alta e baixa, acentuacao latina, ligaduras tipograficas
(`fi`, `ffl`), casas de xadrez coladas (`e4`, `xf6`), figurinas (`♔♕♖♗♘♙`) e simbolos de
avaliacao (`±`, `∓`, `⩲`, `∞`). Ele nao baixa nada, e e o unico que aplica o `allowlist` no
**decodificador** em vez de filtrar a saida: pedir `WB` faz o `B` vencer o `8` em vez de apagar
o `8` depois de escolhido.

Os pesos (2,6 MB) **nao vem no repositorio** -- `*.pt` e ignorado. O metadado que descreve as
classes vem (`models/char_meta.json`). Aponte o arquivo assim:

```bash
CVOFF_OCR_GLYPH_MODEL=/caminho/custom_model.pth cvoff-field --ocr glifo
```

ou grave `"glyph_model"` na secao `ocr` do `data/settings.json`. Sem os pesos o motor nao sobe,
o log diz onde apontar, e a varredura segue sem OCR -- o contrato de sempre.

O plano completo do reconhecimento de texto (colunas, tabelas, tarjas, PDF pesquisavel) esta em
[docs/ROADMAP_TEXTO.md](docs/ROADMAP_TEXTO.md), e `cvoff-texto-status` diz o que dele ja existe.

Tres coisas que o recurso **nao** faz, de proposito:

- nao roda na pagina inteira -- so na faixa em volta do diagrama, com o interior do tabuleiro
  apagado antes de o motor ver a imagem. (Quem le a pagina inteira e outro caminho, e ele existe:
  ver **Texto da pagina inteira** logo abaixo.);
- nao roda onde a camada de texto respondeu, diagrama a diagrama;
- nao se disfarca de camada de texto: o PGN sai com `[SideToMoveSource "ocr"]` e, quando o
  motor nao teve certeza, com `[SideToMoveConfidence]` ao lado.

### Texto da pagina inteira, e a aba `Texto` (S-211)

Isto **nao** e o OCR de legenda acima. Aquele le a faixa em volta de um diagrama para descobrir o
lado a jogar; este le a **folha inteira** -- colunas, paragrafos, tabelas, com os diagramas no
lugar em que eles aparecem no texto.

Na janela, o modo **Texto** da aba Livro (era a aba Texto, entre a Revisao e o Dataset, ate o
passo 17 da OCR_UI) abre um editor com o texto da folha e a miniatura de cada diagrama no meio
dele. Sem janela, o mesmo caminho e o `cvoff-texto-pagina`.

**As ferramentas do editor** (Fases 37 e 41): negrito, italico, sublinhado e tachado; cor da letra
e realce; estilo de paragrafo (titulo, prosa, notacao, legenda); **alinhamento** -- esquerda,
centro, direita, justificado --, que vale para o paragrafo inteiro e **leva a figura junto**, e e
assim que se centraliza um diagrama; **corpo** por degraus (`A+` e `A-`, e "voltar ao normal"), que
sobe e desce sobre a fonte do sistema em vez de cravar um tamanho; **caixa** do trecho
(MAIUSCULAS, minusculas, Iniciais Maiusculas), util no nome proprio que o classificador leu em
versalete; achar e substituir; recortar, copiar, colar e selecionar tudo; e a paleta de figurinas
e simbolos.

**O que ajuda a conferir** (Fase 42): **zoom** do texto na tela (`Ctrl++` e `Ctrl+-`), que aumenta
a letra para ler **sem** mudar o documento; **quebrar linha**, que se desliga para ver uma linha de
lances inteira; e **Conferir palavras**, que marca com uma caixa o que o lexico de 363 mil palavras
nao conhece -- e **nao corrige nada**. `study` lido como `smdy` aparece; `Nf3`, `[Diagrama 3]` e
`poSition` nao, porque notacao nao e palavra, a marca do diagrama foi o programa que escreveu, e
quem separa `s` de `S` e a altura do box, com medicao. A regra e a mesma da S-209: **palavra fora do
dicionario e sinalizada, nunca aproximada da mais parecida** -- dos 18 lances tao maltratados que
caem no lexico, nenhum esta no dicionario, e corrigir automaticamente seriam 18 lances reescritos
como palavra. A conferencia **fica ligada**: corrigir uma palavra marcada nao apaga as marcas das
outras, que e o gesto que ela existe para servir.

`Ctrl+F` acha e `Ctrl+H` substitui; `Ctrl+A` seleciona a folha inteira; `Ctrl+B`, `Ctrl+I` e
`Ctrl+U` sao negrito, italico e sublinhado; `Ctrl+L`, `Ctrl+E`, `Ctrl+R` e `Ctrl+J` alinham o
paragrafo; `Ctrl+]` e `Ctrl+[` mudam o corpo; `Ctrl++` e `Ctrl+-` aproximam e afastam a vista. O
zoom e o modo de quebra **sobrevivem ao fechamento da janela**, como os outros dois zooms do
programa. A barra diz o que vale sob o cursor: os quatro interruptores de enfase, o alinhamento
marcado na lista e o degrau de corpo no mostrador entre `A-` e `A+`.

Nada disso vive so na tela: **todo atributo esta no documento**, e por isso ele sobrevive a salvar,
reabrir e exportar. O `.cvtxt` guarda o documento inteiro (formatacao, faixa de confianca, diagramas
e a folha que os originou); `.txt`, `.md`, `.html`, `.rtf` e o PDF pesquisavel saem pelo menu
**Texto**, e cada formato **declara** o que nao sabe expressar em vez de perde-lo em silencio -- o
`.md` nao tem alinhamento nem corpo, e o relatorio da exportacao conta quantos trechos cairam.

**Quem le por padrao e o classificador treinado aqui, e nao a camada de texto do PDF.** A camada
nao erra *um pouco* na notacao de xadrez: ela **nao a representa**. Medido em 2026-08-24 sobre 16
paginas de 4 livros que **tem** camada:

| fonte da leitura | figurinas Unicode (♔-♟) | notacao ASCII (Nf3, Bxd4) |
|---|---:|---:|
| camada de texto do PDF | **0** | 212 |
| nosso classificador | **360** | 52 |

Onde o livro imprime `♘`, a camada devolve o codepoint cru da fonte de xadrez, sem mapeamento: no
AAGAARD, `2.♘xd4 dxc2!` sai da camada como `2.l0xd4 dxc2!`. E nao ha convencao comum -- nos mesmos
4 livros a camada usa tres codificacoes diferentes, entao um consumidor teria de saber de qual
livro veio a pagina para saber o que a string significa.

`--motor camada` continua existindo para quem quiser a camada de um livro especifico, e `auto` e o
glifo com a camada como **reserva**, so para o caso de os pesos nao carregarem -- e ai quem cai
avisa. Cada bloco lido registra de qual dos dois ele veio.

**Oito letras sao decididas pela ALTURA, e nao pela forma.** `c o s u v w x z` tem maiuscula e
minuscula com o mesmo desenho, mudando so o tamanho -- e o classificador recebe todo glifo
redimensionado para 32x32, o que apaga exatamente o que as separa. Sem isso, `position` sai
`poSition` e `However` sai `HoWeVer`. A caixa passa a sair da altura do box relativa a linha:
medido em 11 paginas de 4 livros, CER **0,1434 -> 0,1114** (-22,3%), com 11 melhorando e nenhuma
piorando. Vem ligado; `--sem-caixa-alta` desliga.

**O apostrofo tambem sai da geometria**, e pelo mesmo motivo: `'`, `,` e `.` so diferem por onde
assentam na linha, e o recorte apertado apaga isso. `Black's` saia `Black,s`. Medido nas mesmas
paginas: 10 palavras quebradas por virgula ou ponto no meio viram 2. **O CER nao se move** -- o
ganho e de legibilidade, e o modelo nao tem as aspas curvas (`’ ‘ “ ”` nao sao classes), entao ele
escreve o apostrofo reto. `--sem-marca-fina` desliga.

**`:`, `;` e `=` sao dois contornos**, e chegavam partidos ao classificador -- recall **zero** nos
tres, e nao por falta de classe (o modelo sabe os tres). `defense: he` saia `defense.. he` e
`g1=Q` saia `g1 Q`. Fundidos, voltam: **9/9, 4/4 e 14/14**, com CER 0,1115 -> 0,1078.
`--sem-empilhados` desliga.

**O zero de um numero sai como letra**: `20` vira `2o` e `15 0-0` vira `1 5 O.O`. `0`, `o` e `O`
sao o mesmo oval, e o que os separa e o tamanho -- que o redimensionamento apaga. Quem decide e a
companhia: nenhuma palavra e digito seguido de `o`. O sintoma cai de 29 para 2 em 22 paginas.
`--sem-numeros` desliga.

**O que continua errado, e foi medido para saber**: o numero de lance partido em dois (`15`
saindo `1 5`), 41 casos. O vao entre dois digitos e o vao entre duas palavras tem o **mesmo**
tamanho, entao geometria nao separa -- um corte que juntasse 12 dos 44 digitos destruiria 49
espacos de verdade. Isso e de quem sabe que ali se espera um numero de lance (S-208).

**Par de letras colado vira simbolo de xadrez** em italico, onde as letras encostam: `Mecking`
saia `M♔king` e `we see` saia `we s♔`. O separador da S-186 conserta, com um arbitro confirmando
cada corte -- e na referencia confiavel ele **nao piora uma unica pagina**. `--colados nunca`
desliga; `sempre` existe so para a tabela, porque ele parte figurina correta.

**Em texto italico o `l` vira `/`** -- `player` saia `p/ayer` --, porque em italico o `l` e um
traco inclinado, que e o desenho do `/`. Quem decide e o **pendor da linha**, e nao a palavra:
`1/2-1/2` e resultado de partida, e a barra legitima e preservada porque a linha dela nao e
italica. `--sem-italico` desliga.

Ha tambem um **dicionario**, e desde a S-209 ele sao **tres listas** em `assets/lexico/`, com
367.163 entradas no total: `acervo.txt.gz` (7.588 palavras tiradas da camada editorada do proprio
acervo), `idioma.txt.gz` (10.010 do portugues e do ingles) e `nomes.txt.gz` (349.565 nomes de
jogador, vindos da base de partidas -- so os que aparecem em maiuscula, porque os minusculos sao
apelidos de servidor). Tudo offline. Ele **nao** aproxima da palavra mais parecida -- so pergunta
se alguma combinacao das letras que o classificador ja pos no topo forma palavra conhecida.
Vem **ligado** desde que as tres listas foram empacotadas: em 40 paginas de 11 livros, 6 correcoes,
as 6 confirmadas pela camada de texto, nenhuma palavra certa quebrada, e +1,1% de tempo por pagina.
Antes das listas ele corrigia zero, e por isso vinha desligado. `--sem-dicionario` desliga, e a
procedencia de cada lista esta em `assets/lexico/PROCEDENCIA.md`.

Ao lado delas ha **listas por lingua** em `assets/lexico/linguas/` (S-728), tiradas do `tessdata` do proprio Tesseract, com
licenca Apache-2.0: `eng.txt.gz` (87.680 entradas), `por.txt.gz` (52.199 entradas), `spa.txt.gz` (67.361 entradas),
`deu.txt.gz` (52.854 entradas), `nld.txt.gz` (172.929 entradas), `fra.txt.gz` (31.986 entradas),
`ron.txt.gz` (74.038 entradas) e `rus.txt.gz` (139.107 entradas). O sha de cada uma esta em `linguas/manifesto.json`, e o dicionario do glifo
**nao** as le: o texto dele nao muda.

**O negrito e mostrado na aba**, e vem da **camada de texto** -- nome da fonte e bit de peso,
que sao metadado e nao erram. No Dvoretsky ele marca exatamente os lances da variante principal.
A cobertura e irregular: **13 dos 41 livros** registram peso, 16 tem camada sem peso e 12 nao tem
camada. Nos outros 28 o campo fica em "nao se sabe" (`None`), que **nao** e a mesma coisa que
"nada aqui e negrito".

A via da imagem foi **medida e recusada**: espessura de traco nao passa do acaso (82,2% contra
82,7% de chutar "normal" sempre), e densidade de tinta chega a F1 0,60 -- precisao **48,7%**, ou
seja, metade das marcacoes erradas. Subir de 220 para 400 dpi nao muda. Ver
`docs/metrics/texto_negrito.json`.

O que **pede olho** aparece colorido no editor, em tres faixas: abaixo de `MIN_CONFIDENCE` o
motor estava adivinhando, no meio a leitura e boa mas nao e registro, e o resto sai na cor normal.
A camada de texto e a correcao humana nunca pedem revisao.

**O numero, e o que ele nao prova.** Medido em 10 paginas de 2 livros, com a camada de texto da
propria pagina como referencia (`docs/metrics/texto_pagina.json`): CER **0,0961**. Esse valor tem
um piso que nao e do modelo -- num dos dois livros a propria camada e OCR de terceiro e traz os
proprios erros --, entao ele **nao** vira "90% de acerto". E ele mede **prosa**: pela tabela acima,
na notacao a camada nao e referencia de coisa nenhuma, e ali o glifo e penalizado justamente onde
acerta a figurina. A mesma medicao ja dizia que o modo bloco da S-188 nao pagava na pagina: ~50x o
tempo e 41% pior, 0,0961 contra 0,1354 nas mesmas 10 paginas. Ele saiu na S-726, depois de remedido
so na prosa: 6,33% contra 0,95% do glifo (`docs/metrics/texto_prosa_bloco_2026-11-06.json`).

## Resolucao de problemas

| sintoma | causa provavel | o que fazer |
|---|---|---|
| **Num clone novo:** a janela diz que "o classificador de pecas nao esta em models/piece_classifier.pt" | os `.pt` nao vem no repositorio -- sao binarios treinados, e o `.gitignore` manda `*.pt` para fora | apontar um `.pt` no campo **Modelo (.pt)** da aba Configuracao, ou treinar um com `cvoff-train` depois de corrigir alguns diagramas e salva-los com `Ctrl+S`. **A recusa e o recurso** (S-320): sem ele uma rede nao treinada devolveria uma FEN inventada com ar de certa |
| **Num clone novo:** a aba Texto le a pagina pela camada do PDF e avisa no log | o motor `auto` caiu na reserva porque falta `models/char_classifier.pt` | e o esperado, e a leitura continua: `auto` e o glifo com a camada como reserva. Para o glifo de verdade, ver a linha do `--ocr glifo` abaixo |
| Sumiu a aba **Leitura** do visualizador | saiu na S-69, junto com o WebView2 | o botao **Abrir no leitor do sistema** faz o mesmo, no leitor padrao da maquina. A pagina no app continua sendo a que reconhece, marca e recorta diagramas |
| Treino muito lento (~9 min por epoca) | `torch` `+cpu`, sem CUDA | ver [Desempenho](#desempenho-cpu-gpu-e-onnx). A barra de status diz qual dispositivo esta em uso |
| Todo diagrama sai como "brancas jogam" | o PDF nao tem camada de texto que declare o lado | e o esperado em 24 dos 27 livros medidos em 2026-08-14. O header `[SideToMoveSource "default"]` marca o palpite como palpite. Para os 7 livros de scan puro, ver [OCR da legenda](#ocr-da-legenda-s-42s-43) |
| `--ocr rapidocr` avisa que "o OCR pedido nao esta disponivel" | o extra nao esta instalado | `uv sync --extra ocr`. O comando segue sem OCR em vez de falhar, mas a saida nao tem legenda lida |
| `--ocr glifo` diz que os pesos "nao estao em models/char_classifier.pt" | os 2,6 MB do classificador de caracteres nao vem no repositorio | apontar o arquivo em `CVOFF_OCR_GLYPH_MODEL` ou em `ocr.glyph_model` no `data/settings.json`. O metadado das 314 classes ja esta em `models/char_meta.json` |
| `--ocr glifo` diz que o `.pt` "nao e o modelo descrito por char_meta.json" | os pesos e o metadado sao de rodadas de treino diferentes | e o esperado, e a recusa e o recurso: indices de outro treino apontam para as letras erradas **sem erro nenhum**. Repor o par completo |
| Poucos diagramas detectados numa pagina cheia | o teto "Max diagramas" cortou | o padrao e 12; o log avisa com os scores quando o teto corta candidato aprovado |
| Diagramas de cabeca para baixo | orientacao fixa em 0 ou 180 | usar **Automatica** (padrao). Casos ambiguos entram na fila de revisao marcados |
| "Nenhum tabuleiro foi detectado" numa pagina que tem um | scan de baixo contraste, ou o diagrama nao e imagem embutida | usar **Selecionar area (OCR)** e arrastar em volta do diagrama: ali o recorte e o seu, e o detector nao precisa acertar |
| A exportacao parou no meio | cancelada ou interrompida | exportar de novo para o mesmo arquivo: ele oferece retomar da pagina seguinte a ultima concluida |
| A exportacao recusa retomar e diz que "o arquivo do modelo mudou" | houve treino entre a interrupcao e a retomada | e o esperado: retomar juntaria metade de um PGN lido por um modelo com metade lida por outro. Exportar do zero |
| `cvoff-*` nao existe | ambiente nao instalado em modo editavel | `uv sync --extra dev`, e usar `uv run cvoff-...` |
| `pytest` falha em 33 arquivos com `No module named 'chess_diagram_ocr'` | o projeto foi movido depois de instalado, e o `.pth` do `.venv` aponta para o caminho antigo | `uv sync --extra dev`. A suite em si roda sem instalacao (`pythonpath` no `pyproject.toml`); quem depende dela sao os `cvoff-*` e o `app_pyqt.py` |
| O treino nao aparece no dataset o que voce acabou de salvar | a amostra nao tinha split registrado | resolvido desde a S-56: o proprio `cvoff-train` atribui. `cvoff-audit` mostra quantas estao nesse estado |
| Testes de ONNX pulados | o extra nao esta instalado | `uv sync --extra onnx`, se voce precisa deles |
| Correcoes somem ao navegar entre paginas | o cache guarda 8 paginas | salvar a amostra (`Ctrl+S`) e o que persiste; o cache e conveniencia de navegacao. O log avisa quando descarta pagina com correcao sua |

## Testes e verificacoes

```bash
uv run pytest          # testes
uv run ruff check .    # lint
uv run mypy            # tipos
```

Os testes que dependem de `data/samples/` sao pulados automaticamente quando a pasta
esta vazia, entao a suite roda em um clone limpo. Os testes de ONNX sao pulados quando o
extra `onnx` nao esta instalado.

A suite nao mexe nos dados de quem a roda. O `tests/conftest.py` aponta `CVOFF_DATA_DIR` e
`CVOFF_PGN_DATABASE_DIR` para uma pasta temporaria antes de importar o pacote: o programa,
rodado pelos testes, nao le nem grava o seu `data/` (rotulos, estado da janela, rascunhos, os
caches) e nao enxerga as suas bases em `pgn_database/`. Um teste que crie ou grave um
`data/games_positions*.sqlite` de verdade reprova com o caminho na mensagem -- o cache de
posicoes do acervo custa ~56 min de varredura para refazer. Os testes de numeros vivos continuam
lendo, so para leitura, os arquivos versionados de `data/`. As duas variaveis valem tambem para o
programa, para quem quiser os dados em outro lugar.

## Desempenho: CPU, GPU e ONNX

O `torch` das dependencias e `+cpu`. Na inicializacao o log e a barra de status dizem
qual dispositivo esta em uso -- antes essa escolha era feita em silencio, e uma maquina
com placa de video rodava em CPU sem que nada indicasse isso.

**Com GPU NVIDIA**, instalar a wheel CUDA correspondente acelera o treino em cerca de 10x:

```bash
uv pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
uv run python -c "import torch; print(torch.cuda.is_available())"   # tem de imprimir True
```

Nada mais precisa mudar: o codigo ja escolhe `cuda` quando ela existe, e passa a dize-lo.

**Sem GPU**, o ONNX Runtime e uma alternativa para inferencia (nao para treino):

```bash
uv sync --extra onnx
cvoff-export-onnx --model models/piece_classifier.pt
```

O comando so da o `.onnx` por bom depois de conferir que ele produz as mesmas
probabilidades que o torch em tolerancia de 1e-4 sobre todo o split de teste, e que nao ha
nenhuma discordancia de argmax -- um backend mais rapido que divergisse na terceira casa
produziria outras FENs.

**Para usar o modelo em outro editor**, o mesmo comando grava `models/piece_classifier.json`
ao lado do `.onnx`: o contrato que diz o que o `.onnx` sozinho nao diz -- os nomes das 13
classes, o preparo da casa, a ordem de leitura e a temperatura --, preso ao `.onnx` pelo
SHA-256. O leitor de referencia e `src/chess_diagram_ocr/leitor_de_diagrama_onnx.py`, um
arquivo so que usa numpy, opencv e onnxruntime e nao importa nada deste pacote: copie-o junto
com o par. Para outra linguagem, a lista `preparo.passos` do `.json` descreve o preparo passo a
passo. Ficam de fora a deteccao do tabuleiro na pagina e o reparo por regras
(`decode_constrained`): o leitor recebe o tabuleiro ja recortado e entrega a classe mais
provavel de cada casa.

Numeros medidos de memoria e tempo estao em [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md).

## Fluxo recomendado

1. Abrir PDF.
2. Navegar para a pagina desejada.
3. Rodar OCR (melhor diagrama ou todos), **ou clicar direto no diagrama** que interessa: o
   visualizador marca com um retangulo numerado cada diagrama que o detector achou na pagina.
4. Corrigir a posicao no proprio tabuleiro: arrastar move a peca, botao direito apaga,
   a paleta insere. As casas em que o modelo esta inseguro aparecem tingidas de amarelo a
   vermelho, e o painel abaixo diz o que esta ilegal e em que casas. Ao lado do **Lado a
   jogar** ha o campo **Lance**, para o numero do lance impresso na legenda: ele grava na
   mesma anotacao que a aba **Galeria** edita e que a exportacao le, entao os dois lugares
   mostram sempre o mesmo numero. Em branco **apaga** a declaracao, em vez de gravar zero.
5. Salvar exemplos corrigidos.
6. Treinar modelo.
7. Repetir ciclo para reduzir correcoes manuais.

**Rolagem e zoom no visualizador.** A roda do mouse rola a pagina que estiver **sob o
ponteiro** -- nao importa onde esteja o foco do teclado. Chegando ao fim da pagina, insistir
na roda vai para a seguinte, que entra pelo topo (e para tras, pelo rodape); a caixa **Roda
vira a pagina** desliga isso para quem prefere que a roda so role. `Shift+roda` rola na
horizontal, `Ctrl+roda` amplia **ancorado no ponteiro** -- o ponto sob o cursor fica parado,
que e o que evita cacar de volta, na barra de rolagem, o diagrama que voce estava tentando
ver de perto. Arrastar com o botao esquerdo desloca a pagina (a mao do leitor); com o botao
do meio, funciona ate durante a selecao de area. **Ajustar a largura** (ou `Ctrl+0`) faz a
pagina caber na janela.

**Os diagramas marcados na pagina.** Ao trocar de pagina, o detector roda em segundo plano e
desenha um retangulo numerado sobre cada diagrama; o numero e o mesmo do seletor
"Selecionado" da aba **Resultado**. Clicar num retangulo abre aquele diagrama no editor --
lendo a pagina primeiro, se ela ainda nao tiver sido lida. **Duplo clique** leva o mesmo
diagrama para a aba **Estudo**, que abre a sala dele (e le a pagina antes, se preciso). O
retangulo do diagrama que esta aberto fica destacado, e ele acompanha as setas `←`/`→`: e ele que responde "qual desses eu
estou vendo?". A caixa **Marcar diagramas** desliga tudo isso para quem esta lendo o texto do
livro, e a escolha sobrevive ao fechamento da janela.

A **cor diz em que ponto do trabalho** aquele diagrama esta: azul e localizado pelo detector,
ambar e lido pelo OCR e ainda nao salvo, **violeta e a base de partidas reconheceu a posicao**
(S-75) e **verde e ja tem amostra no `labels.csv`**. O verde vem da procedencia gravada no CSV
e o violeta das anotacoes da galeria -- nenhum dos dois vem da memoria, entao os dois aparecem
assim que voce abre um livro que ja trabalhou antes, e respondem "onde eu parei?" sem custar
uma leitura. O violeta diz uma coisa que nenhuma outra marca da tela sabe dizer: **aquele
diagrama nao precisa de olho humano**, porque as 64 casas dele bateram com um lance de uma
partida registrada. O diagrama
aberto no editor e marcado por **borda dupla e mais grossa**, e nao por cor, justamente para
nao esconder o estado dele -- e nada e pintado por cima do tabuleiro, que e o que se esta
tentando conferir.

O reconhecimento fica guardado por pagina: voltar para uma pagina ja reconhecida traz de
volta os diagramas, o diagrama que estava selecionado e as correcoes feitas a mao, sem
rodar o OCR de novo. Sao as 8 paginas mais recentes; alem disso as mais antigas saem para
nao acumular memoria, e o log avisa quando a que saiu tinha correcao sua. Mudar DPI,
modelo, orientacao ou o maximo de diagramas invalida o que estava guardado, porque o
recorte passa a ser outro.

Para livro inteiro, o caminho mais curto e a aba **Revisao**: ela varre o PDF, ordena os
diagramas por valor de informacao e abre cada um no editor ja na casa suspeita. A aba
**Dataset** lista o `labels.csv` com filtros (legalidade, split, livro, duplicatas) e
permite recorrigir, mandar para quarentena ou remover uma amostra sem tocar no CSV.

Atalhos do ciclo de correcao (desligados quando o foco esta num campo de texto):

| tecla | acao |
|---|---|
| `←` / `→` | diagrama anterior / proximo |
| `PageUp` / `PageDown` | pagina anterior / proxima do PDF |
| `Ctrl+0` | ajustar o zoom a largura da pagina |
| `Ctrl+S` | salvar a amostra atual |
| `Ctrl+Shift+S` | salvar todas |
| `Ctrl+R` | rodar o OCR na pagina de novo |
| `Del` | apagar a peca da casa selecionada |
| `Ctrl+N` | abrir o proximo item da fila de revisao |

## Estrutura

```text
src/chess_diagram_ocr/
  service.py            camada de servico: o pipeline de OCR, sem dependencia de UI
  settings.py           preferencias do usuario (endpoint remoto, motor de analise)
  alinhamento.py       regua de alinhamento do recorte: onde o damero ideal encaixa, em pixel (S-526)
  arquivo_do_dono.py    leitura travada: arquivo do dono que nao le nao e gravado por cima (S-812)
  atomic_io.py          escrita de arquivo que nao deixa arquivo pela metade
  audit.py              auditoria do dataset: legalidade, duplicatas, orfaos
  augment.py            aumento de dados do treino: jitter, afim e ruido, com probabilidade
  arvore_de_aberturas.py  a arvore de aberturas por posicao: que lances a base joga daqui (S-535)
  batch.py              varredura da biblioteca inteira, com relatorio consolidado e o de qualidade por livro (S-548)
  board_detection.py    deteccao do tabuleiro na pagina (OpenCV)
  calibration.py        temperature scaling e curva de confiabilidade
  checkpoint.py         leitura e escrita de checkpoints, com metadados de treino
  config.py             classes de pecas, tamanhos, limiares e caminhos padrao
  coordenadas_na_imagem.py  a regua 1-8/a-h desenhada na imagem do diagrama, lida pelo classificador de glifos: o lado das pretas onde a camada de texto nao alcanca (S-13)
  cor_por_livro.py      calibrador de cor por livro: a tinta do centro da casa contra as pecas corrigidas do mesmo livro (C5)
  dataset.py            dataset de treino, cache limitado e amostrador por tabuleiro
  dataset_browser.py    listar, filtrar, recorrigir e remover amostras
  decode.py             decodificacao sujeita as regras do xadrez
  desenho_de_diagrama.py  o diagrama desenhado de novo (fonte Merida ou PNGs das pecas), em PNG
  detection_census.py   censo da deteccao: quantos diagramas cada regra achou, por livro
  diagrama_png.py       o diagrama em PNG a partir da FEN, com as pecas de assets/ (S-543)
  diagrama_svg.py       o diagrama vetorial a partir da FEN, com as pecas do python-chess (S-542)
  diagramas_em_lote.py  os diagramas de uma origem gravados soltos, um arquivo por posicao (S-544)
  docx_saida.py         o estudo e o texto em DOCX, OOXML minimo com zipfile (S-543)
  eco.py                a tabela ECO embutida: classifica a abertura por posicao ou por lance (S-534)
  engine.py             motor UCI opcional (Stockfish)
  epub.py               o estudo e o texto em EPUB 3, um SVG por diagrama (S-542)
  estipulacao.py        a exigencia do problema («mate em N») jogada sobre a leitura: busca exaustiva, motor UCI, e a troca unica que a faz fechar (C12)
  estudo.py             a arvore de variantes da sala de estudo, e as regras de lance
  estudo_arquivo.py     leitura e escrita dos estudos em disco, um arquivo por posicao
  estudo_paragrafos.py  o estudo em paragrafos de livro: lance, variante recuada, comentario, [%D]
  estudo_partidas.py    a partida da base carregada como linha principal do estudo
  estudo_saida.py       o estudo exportado: PGN com variantes, comentarios e simbolos
  evaluation.py         metricas de qualidade do reconhecimento (sobre recortes rotulados)
  experiments.py        grade de experimentos de arquitetura
  export_checkpoint.py  parcial da exportacao, para cancelar e retomar
  fen_utils.py          conversao de FEN e checagem de legalidade
  field_eval.py         metricas sobre paginas reais anotadas: recall, precisao, exportacao
  fontes_de_xadrez.py   que fonte desenha tabuleiro, que fonte desenha figurina, e o rotulo de eixo: a regra unica da legenda e da admissao (S-836)
  gallery.py            as anotacoes de exportacao de cada diagrama do livro
  gallery_scan.py       o indice da galeria: varre o livro e guarda o que achou
  games_cache.py        cache das posicoes da base, para a busca por posicao nao reler tudo
  games_census.py       censo da base de partidas: quanto ha, e quanto disso e alcancavel
  games_db.py           leitura dos .pgn e a busca por nome e por posicao
  games_index.py        o indice sqlite da base, por nome e por posicao
  detector_de_marcas.py  acha as marcas de casa pela forma, sem modelo; sugere, e a pessoa confirma
  detector_de_tracos.py  acha as setas, retas e molduras impressas pela geometria; sugere, e a pessoa confirma
  djvu_bzz.py           o decodificador BZZ, so para ler os nomes dentro do DIRM de um DjVu
  djvu_io.py            converte o livro em DjVu para um PDF guardado, e o resto do programa nem fica sabendo
  importacao_de_imagens.py  imagens de fora (relatorio do ChessMeridaOCR, pastas soltas) para o dataset, com conferencia
  inference.py          carga do modelo, predicao de FEN e TTA
  labels.py             a porta unica do labels.csv: LabelStore (S-51)
  lance_seguinte.py     o primeiro lance impresso sob o diagrama jogado sobre a leitura, e a troca unica que o faz fechar (C11)
  leitor_de_diagrama_onnx.py  o .onnx de pecas lido sem torch e sem este pacote, pelo contrato .json; o arquivo que outro editor copia (S-30)
  livro_com_pgn.py      cada diagrama do PDF digital casado com o no do PGN do livro, e o estado dele (S-587)
  logging_setup.py      configuracao de logging
  marcas_de_casa.py     as marcas impressas no diagrama (bolinha, estrela, seta...) e o arquivo delas, fora da FEN
  medicao_de_marcas.py  o teste congelado e os alarmes de cada leitor de marca, na mesma regua para o comando e a janela
  model.py              arquitetura do classificador, configuravel por ArchConfig
  mesmo_lugar.py        quando duas caixas da pagina sao o mesmo diagrama; o mesmo corte da suite
  modelo_de_marcas.py   o modelo que diz qual marca a casa vazia tem, treinado so com marca sintetica
  net_correction.py     cliente da correcao remota de FEN (opcional, opt-in)
  ocr.py                os motores de OCR de faixa, atras de uma interface so
  ocr_caption.py        a legenda impressa lida da faixa abaixo do diagrama
  onnx_export.py        exportacao ONNX e conferencia de paridade com o torch
  opiniao_das_marcas.py  a sugestao de marcas da conferencia quando detector e modelo olham o mesmo recorte
  orientation.py        a cascata de regras que decide a orientacao do diagrama
  origem_do_texto.py    de onde veio um texto lido (camada, OCR de terceiros, glifo) e o escopo de pagina do lado a jogar
  pdf_io.py             render de paginas de PDF (PyMuPDF)
  pdf_text.py           legenda e metadados da camada de texto do PDF
  pdf_to_pgn.py         varredura de PDF e exportacao PGN
  pgn_do_livro.py       o PGN que vem com o livro: leitura tolerante e o indice da arvore por lance e por posicao (S-585)
  placar.py             o placar do treino: por livro e por sessao, em tres baldes (S-541)
  posicoes_do_livro.py  as posicoes salvas sem a suite ao alcance, guardadas ate a exportacao do livro
  processo_de_trabalho.py  o filho que rasteriza, le o CSV e detecta, porque o PyMuPDF e o Python seguram o GIL
  provenance.py         o registro de procedencia gravado ao lado de cada rotulo
  proveniencia.py       o sidecar .proveniencia.jsonl ao lado do PGN: retangulo, hash, confiancas, reparos e veredito por diagrama (A11)
  pgn_revisado.py       a decisao da fila de revisao de volta ao .pgn ja exportado, com copia
  relogio.py            a hora gravada com fuso, e a leitura da antiga sem fuso como hora local (S-908)
  review_queue.py       fila de revisao ordenada por valor de informacao
  revisao_arquivo.py    o baralho da repeticao espacada no disco, um para o acervo (S-540)
  revisao_espacada.py   a repeticao espacada dos estudos e das taticas: FSRS e a agenda (S-540)
  second_opinion.py     a segunda leitura local do tabuleiro, para conferir a primeira (S-66)
  semantics.py          lado a jogar e direitos de roque
  side_survey.py        o levantamento do lado a jogar declarado nas legendas do acervo
  splits.py             divisao treino/validacao/teste estavel
  suite_vizinha.py      poe a suite Caissa do checkout ao lado ao alcance da janela
  tablebase.py          tablebases Syzygy opcionais: resultado exato nos finais (S-538)
  taticas.py            o exercicio montado do acervo: FEN lida + solucao impressa (S-539)
  taticas_arquivo.py    os exercicios de tatica no disco, um arquivo por livro (S-539)
  teste_de_marcas.py    o teste congelado das marcas: diagramas reais anotados e a regua que pontua um leitor
  text_status.py        o que do plano de texto ja existe no disco, medido por sonda
  training.py           loop de treino (Trainer, TrainingPlan, BestEpochPolicy)
  tsoj_reader.py        o leitor do formato TSOJ, de onde veio o classificador de caractere
  cli/                  entrypoints cvoff-*
  detection/            detector hibrido: imagem embutida + contorno
  qt/                   a janela, em PyQt6: os sete paineis, os dialogos e a fiacao
  text/                 leitura de texto da pagina: linha, glifo, lexico e camada pesquisavel
  ui/                   a camada pura da interface: decisao, medida e tabela, sem toolkit
app_pyqt.py             interface desktop (--selftest confere uma instalacao sem abrir janela)
examples/               demonstracoes: streamlit_demo.py roda o servico no navegador
packaging/              cvoff.spec e build_windows.py: o .zip para Windows (S-55)
tests/                  suite de testes
docs/                   analise tecnica, roadmap, especificacao, baseline e experimentos
CONTRIBUTING.md         como rodar as verificacoes e o que este projeto espera de um teste
data/labels.csv         rotulos (versionado)
data/splits.csv         particao treino/validacao/teste (versionado)
data/field_set.jsonl    paginas reais anotadas a mao para a avaliacao de campo (versionado)
data/samples/           imagens dos tabuleiros (nao versionado)
models/                 checkpoints (nao versionado)
PDF/                    livros de origem (nao versionado)
PGN/                    saida gerada (nao versionado)
```

## Sobre FEN: sintaxe nao e legalidade

Duas checagens distintas, e confundi-las causava rotulos corrompidos no dataset:

- `is_syntactically_valid_fen(fen)` -- a notacao e interpretavel. Aceita posicoes
  impossiveis, como duas damas brancas sem rei.
- `check_position(fen)` -- aplica as regras do xadrez. Classifica os problemas em:
  - **fatais**, independentes do lado a jogar (rei faltando, pecas demais, peao na
    primeira fila). Quase sempre sao erro real de reconhecimento, e ficam fora do treino.
  - **de turno**, que dependem de quem joga. Num diagrama de livro o lado a jogar nao
    esta na imagem e e preenchido como "brancas"; quando isso torna a posicao ilegal,
    quase sempre significa que era a vez das pretas. As pecas estao certas.

**"Quase sempre", e nao "sempre".** Um livro nao e feito so de posicoes jogaveis: um
capitulo sobre estrutura de peoes desenha o esqueleto sem rei nenhum, um estudo de final
mostra tres pecas, um tabuleiro vazio ilustra as coordenadas. Ler qualquer um desses
**corretamente** produz uma FEN fatalmente ilegal, e ate a fase anterior o programa se
recusava a grava-la -- perdendo justamente o rotulo certo.

Hoje ele pergunta, em vez de recusar. Salvar uma posicao fatalmente ilegal abre uma caixa
que diz o problema e as casas culpadas; **"sim"** grava a linha com a coluna `illegal_ok`
marcada, e **"nao"** cancela sem gravar nada. Quem sabe de qual dos dois casos se trata e
a pessoa que esta com o PDF aberto do lado.

A marca vale para o arquivo inteiro, e nao so para a caixa de dialogo: a amostra marcada
**entra no treino** (o classificador le casa a casa, e as 64 casas de um diagrama de
estrutura estao rotuladas certas), o `cvoff-audit` a lista a parte em vez de chama-la de
problema, e o `cvoff-audit --fix` nao a manda para a quarentena. Sem isso, o "sim" seria
uma pergunta sem consequencia: o comando seguinte tiraria a linha do arquivo. Corrigir o
rotulo depois, ja com os dois reis no lugar, limpa a marca sozinho.

## Importar imagens de outros programas

A aba Dataset tem o botao **Importar imagens...**, que traz diagramas de fora do programa
para o `labels.csv`. Duas fontes:

- **Relatorio do ChessMeridaOCR** (plugin do Sigil): a pasta com um `.html` e a pasta
  `imagens/` por livro, ou a pasta que junta varios livros (o `diagramas.html`, com as imagens
  ao lado dele, e lido do mesmo jeito). A FEN vem do relatorio, mas so
  entra sozinha quando o nosso modelo le a mesma posicao no recorte -- **Importar os que o
  modelo confirma**. O que discorda, o tabuleiro vazio e a imagem com duas FENs diferentes no
  relatorio ficam pendentes, com o aviso, para conferir.
- **Pasta de imagens sem FEN** (o `chessvision-jbc`, por exemplo): nada entra sem conferencia.
  A proposta e a leitura do modelo; corrija no tabuleiro e salve, pule ou descarte. Um
  `index.csv` com as colunas `png` e `to_move` na raiz da pasta da o lado a jogar e a legenda.

O recorte tira coordenadas, numero do diagrama e seta de quem joga: o detector so vale quando
o quadro cobre boa parte da imagem; senao a imagem inteira e o tabuleiro (o caso das imagens
ja recortadas rente as casas), sem a margem de uma cor so em volta, quando ela passa de 2% do
lado. **Usar a imagem inteira** troca um pelo outro na conferencia.

O andamento de cada pasta fica em `data/importacao/`: reabrir a mesma pasta continua de onde
parou, e uma imagem ja gravada nao e gravada de novo. A coluna `source_pdf` da amostra leva a
fonte e o livro (`ChessMeridaOCR: <livro>`), e `corrected_by` diz o caminho:
`importado-com-fen` (relatorio e modelo concordaram, ninguem olhou), `ocr-aceito` ou
`ocr-corrigido` (conferida com a leitura do modelo ao lado).

A conferencia tambem anota as marcas impressas no diagrama, pela paleta **Marcas**: bolinha e
estrela (brancas e pretas), X, cruz e outra marca vao numa casa com um clique; seta, reta e
moldura se desenham arrastando. Com uma marca na mao, o botao direito tira a marca ou o traco e
nunca a peca. **Marcar esvazia a casa** tira a peca junto, porque o modelo costuma ler marca como
peca; desligue quando a marca esta mesmo sobre uma peca. A marca nao entra na FEN nem no
`labels.csv`: fica em `data/marcas/anotacoes.json`, pelo conteudo da imagem, entao vale para a
mesma imagem aberta por outra pasta, e cada anotacao ja vai para o disco, sem precisar salvar.
O recorte mostra as marcas por cima, em contorno azul, para conferir se o lugar bate.

O detector de marcas olha a forma de cada casa e sugere o que viu: bolinha, estrela, X e cruz, em
casa sem peca. A sugestao aparece apagada no tabuleiro e nao vai para lugar nenhum ate voce usar
**Aceitar a sugestao** (Ctrl+M). Seta, reta e moldura ainda sao so a mao.

## Dados e artefatos

O repositorio versiona apenas codigo, documentacao e `data/labels.csv`. Ficam de fora,
por tamanho ou por direito autoral:

| Caminho | Conteudo | Por que fora |
|---|---|---|
| `PDF/` | livros de origem | material protegido por direito autoral |
| `data/samples/` | 23.872 PNGs de tabuleiros, 19,7 GB | tamanho |
| `models/*.pt` | checkpoint treinado, ~8,7 MB | binario que muda a cada treino |
| `PGN/` | saida gerada | reproduzivel a partir dos PDFs |
| `pgn_database/` | sua base de partidas em PGN (as duas gigabases medidas aqui tem 18,9 GB) | material de terceiro, e o GitHub recusa acima de 100 MB |

Em um clone novo e preciso trazer seus proprios PDFs para `PDF/` e treinar o modelo
(`cvoff-train`) ou obter um checkpoint por outro meio.

## Documentacao tecnica

### Onde mora a spec de cada item (S-NN)

A spec deste projeto esta espalhada por cinco arquivos, e essa dispersao ja custou duas
entregas: a S-76 e a S-77 ficaram tres meses em documento nenhum, porque caiam na fenda entre
dois deles. Esta tabela e o indice, e `tests/test_docs.py` a confere contra o disco (S-134) --
tanto o item entregue sem secao quanto a secao no arquivo errado fazem a suite falhar.

| itens | arquivo |
|---|---|
| S-01 a S-36 | [docs/SPEC.md](docs/SPEC.md) |
| S-37 a S-77 | [docs/SPEC_FASE7.md](docs/SPEC_FASE7.md) |
| S-78 a S-82, S-143, S-175, S-176, S-454, S-455 | [docs/ANALISE_DETECCAO.md](docs/ANALISE_DETECCAO.md) |
| S-83 a S-94 | [docs/PLANO_BASE_PARTIDAS.md](docs/PLANO_BASE_PARTIDAS.md) |
| S-95 a S-142, S-171 a S-174, S-218, S-219 | [docs/SPEC_FASE14.md](docs/SPEC_FASE14.md) |
| S-144 a S-170, S-177 | [docs/SPEC_UI.md](docs/SPEC_UI.md) |
| S-178 a S-217 | [docs/SPEC_TEXTO.md](docs/SPEC_TEXTO.md) |
| S-220 a S-234, S-294, S-295, S-324 | [docs/SPEC_APARENCIA.md](docs/SPEC_APARENCIA.md) |
| S-235 a S-267, S-291 a S-293, S-521 | [docs/SPEC_EDITOR.md](docs/SPEC_EDITOR.md) |
| S-268 a S-290 | [docs/SPEC_ESTUDO.md](docs/SPEC_ESTUDO.md) |
| S-296 a S-323, S-325 a S-430, S-451 a S-453 (menos S-324) | [docs/SPEC_REVISAO.md](docs/SPEC_REVISAO.md) |
| S-431 a S-440 | [docs/SPEC_REVISAO_EXTERNA.md](docs/SPEC_REVISAO_EXTERNA.md) |
| S-441 a S-450 | [docs/SPEC_ACABAMENTO.md](docs/SPEC_ACABAMENTO.md) |
| S-507 a S-520 | [docs/SPEC_ESTUDO_QT.md](docs/SPEC_ESTUDO_QT.md) |
| S-522 a S-526 | [docs/SPEC_REVISAO_EXTERNA_2.md](docs/SPEC_REVISAO_EXTERNA_2.md) |
| S-500 a S-506, S-527 a S-580 | [docs/SPEC_SUITE.md](docs/SPEC_SUITE.md) |
| S-581 a S-584 | [docs/PLANO_COLUNAS_SOLUCOES.md](docs/PLANO_COLUNAS_SOLUCOES.md) |
| S-585 a S-598 | [docs/ROADMAP_PDF_COM_PGN.md](docs/ROADMAP_PDF_COM_PGN.md) |
| S-599 | [docs/PLANO_FAIXAS_REVERSAS.md](docs/PLANO_FAIXAS_REVERSAS.md) |
| S-601 a S-668 | [docs/SPEC_MESA_DE_TEXTO.md](docs/SPEC_MESA_DE_TEXTO.md) |
| S-700 a S-773 | [docs/SPEC_TEXTO_PRECISO.md](docs/SPEC_TEXTO_PRECISO.md) |
| S-800 a S-910 | [docs/SPEC_SOLIDEZ.md](docs/SPEC_SOLIDEZ.md) |

A faixa da `ANALISE_DETECCAO` nao e contigua de proposito: **item de deteccao mora com os
outros de deteccao**, e nao com o numero vizinho. Foi assim que a S-143 entrou ali, ao lado da
S-80, que e a medicao que ela corrige.

Os arquivos de medicao -- `EXPERIMENTS.md`, `EXPERIMENTS_FASE7.md`, `BASELINE.md` -- tambem tem
secoes `S-NN`, e elas **nao** substituem a spec: trazem o que foi medido daquele item, nao o
criterio de aceite dele. A tabela acima e sobre a spec.

### Os documentos

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) -- como uma pagina vira uma FEN, e onde
  cada decisao mora
- [CONTRIBUTING.md](CONTRIBUTING.md) -- ambiente, verificacoes, como dirigir a interface
  sem clicar e o que se espera de um teste aqui
- [docs/ANALISE.md](docs/ANALISE.md) -- diagnostico do estado atual, com medicoes
- [docs/ROADMAP.md](docs/ROADMAP.md) -- fases de evolucao planejadas (Fases 0 a 6)
- [docs/SPEC.md](docs/SPEC.md) -- especificacao detalhada das melhorias (S-01 a S-36)
- [docs/ROADMAP_FASE7.md](docs/ROADMAP_FASE7.md) -- Fases 7 a 13, com a medicao de campo que
  as motiva: o gate rejeita 17 de 101 diagramas de pagina real contra 3 de 320 no split de teste
- [docs/SPEC_FASE7.md](docs/SPEC_FASE7.md) -- especificacao das Fases 7 a 13 (S-37 a S-75),
  incluindo os defeitos da Fase 7.0 e a Fase 12, que saiu de uso e nao de varredura
- [docs/ANALISE_DETECCAO.md](docs/ANALISE_DETECCAO.md) -- o glifo do cabecalho reconhecido
  como diagrama, os quatro danos medidos e o censo de candidatos (S-78 a S-82). Guarda tambem
  os itens de recorte que vieram depois: a foto quadrada (S-143), a quina que a rasterizacao
  nao liga (S-175), a faixa que passa por diagrama (S-176) e a legenda que entra no recorte
  (S-454)
- [docs/PLANO_BASE_PARTIDAS.md](docs/PLANO_BASE_PARTIDAS.md) -- a base de partidas como fonte
  de verdade: o indice por nome, a busca por posicao e a escolha que vira procedencia
  (S-83 a S-94)
- [docs/ROADMAP_FASE14.md](docs/ROADMAP_FASE14.md) -- **Fases 14 a 19**, com a avaliacao de
  2026-08-16 que as motiva: as duas reguas do projeto -- o split de teste e o conjunto de
  campo -- estao contaminadas pelo que deveriam julgar, e a metrica primaria mede confianca
  e nao correcao
- [docs/SPEC_FASE14.md](docs/SPEC_FASE14.md) -- especificacao das Fases 14 a 19 (S-95 a
  S-142), com o indice de onde mora cada item da spec
- [docs/ROADMAP_UI.md](docs/ROADMAP_UI.md) -- **Fases 20 a 24**, a avaliacao de interface de
  2026-08-17 em tres passadas: o tema `ttkbootstrap` esta instalado e nenhum widget pede estilo,
  abaixo de ~1500x840 a janela apaga controles (em 1100x760 a fila de salvar fica inalcancavel),
  e azul e violeta significam coisas diferentes na pagina e no tabuleiro
- [docs/SPEC_UI.md](docs/SPEC_UI.md) -- especificacao das Fases 20 a 24 (S-144 a S-170):
  tokens de cor e tipografia, o piso da janela, cor com um significado so, barra de menus e
  rodape de janela, vocabulario e estados vazios
- [docs/ROADMAP_TEXTO.md](docs/ROADMAP_TEXTO.md) -- **Fases 25 a 31**, o plano de reconhecimento
  de texto: o levantamento dos dois projetos, a decisao de portar o classificador de 314 classes
  do PyBoxEditor_Tkinter em vez de depender dele ou reescrever, e os seis riscos que precisam de
  decisao do dono -- entre eles a procedencia das 608.407 imagens de caractere
- [docs/SPEC_TEXTO.md](docs/SPEC_TEXTO.md) -- especificacao das Fases 25 a 31 (S-178 a S-217):
  a fronteira e a prova de vida, segmentacao ate a linha, a coluna achada na imagem, os cinco
  casos que apagam texto (tarja, trama, texto girado, box de duas linhas, tabela), a base de
  608 mil, o que o texto lido serve e o laco que faz a base crescer. Cada item traz uma **sonda**,
  e `cvoff-texto-status` responde quais ja existem no disco
- [docs/PLANO_OCR_TEXTO.md](docs/PLANO_OCR_TEXTO.md) -- o plano de execucao do OCR de texto:
  o que os pesos treinados em `training_data/` destravaram, as dez etapas ate a pagina lida, o
  portao que decide se as tres ultimas acontecem, e as duas dividas que so a origem dos
  recortes pode pagar -- procedencia e livro
- [docs/PLANO_FAIXAS_REVERSAS.md](docs/PLANO_FAIXAS_REVERSAS.md) -- texto claro sobre faixa preta na aba Texto (S-599)
- [docs/PLANO_COLUNAS_SOLUCOES.md](docs/PLANO_COLUNAS_SOLUCOES.md) -- as colunas da pagina de
  solucoes (S-581 a S-584): a medicao em 559 paginas de 12 livros, a causa em duas metades (o
  titulo e o folio na calha; o preenchimento que reprova a coluna de linha curta), as variantes
  medidas e recusadas, e a execucao -- a borda isolada, a regua anotada `cvoff-texto-colunas` e
  o quadro de largura inteira
- [docs/ROADMAP_APARENCIA.md](docs/ROADMAP_APARENCIA.md) -- **Fases 32 a 35**, a leitura das duas
  propostas de interface de `Proposta de interface/` e o plano para adota-las sem aposentar a
  interface de hoje: as duas imagens mostram 4 e 13 comandos onde a janela tem 21 nas barras do
  PDF, 6 na linha de campo, 6 abas e 27 itens de menu -- dai a regra de que pele e apresentacao do
  mesmo conjunto de comandos, nunca um conjunto menor
- [docs/SPEC_APARENCIA.md](docs/SPEC_APARENCIA.md) -- especificacao das Fases 32 a 35 (S-324 a
  S-234): o catalogo de comandos declarado uma vez e desenhado de tres jeitos, o icone que nasce
  do token, a pele "Foco" com cromo escuro e documento claro, a fita de grupos com orcamento de
  altura, o desfazer que a Imagem 2 promete e o programa nao tem, e o inventario que faz nenhuma
  pele esconder um comando
- [docs/ROADMAP_EDITOR.md](docs/ROADMAP_EDITOR.md) -- **Fases 36 a 40**, a analise da aba Texto e o
  plano para transforma-la num editor: a aba tem 6 controles, 3 tags de cor e **1** formato de
  saida, e devolve uma `str` -- dai a regra de que todo atributo (negrito, italico, cor, estilo)
  mora no documento e nao no widget, porque tag do Tk nao sobrevive ao botao Salvar
- [docs/SPEC_EDITOR.md](docs/SPEC_EDITOR.md) -- especificacao das Fases 36 a 42, 51 e 78 (S-235 a S-267, S-291 a S-293, S-521):
  o documento rico como dado, o italico que o leitor ja mede e joga fora, o negrito medido pela
  espessura do traco (a camada declara estilo em 14 dos 41 livros), o arquivo que reabre com
  diagrama e faixa, a paleta gerada das 314 classes do modelo, `Ctrl+S` no editor -- que hoje nao
  faz nada --, e a exportacao para `.md`, `.html`, `.rtf` e PDF pesquisavel. A **Fase 41** e a que
  fecha a barra de ferramentas: alinhamento de paragrafo (que centraliza a figura junto, pela unica
  fronteira que a marca do diagrama abre), corpo por degraus derivados da fonte do sistema, tachado
  e troca de caixa. A **Fase 42** saiu da leitura de dois editores de texto guardados como
  referencia -- area de transferencia, zoom de leitura, modo de quebra de linha --, mais o unico
  item do corretor ortografico deles que cabia aqui: o lexico que **confere e nao troca**
- [docs/ROADMAP_MESA_DE_TEXTO.md](docs/ROADMAP_MESA_DE_TEXTO.md) -- **Fases 90 a 96**, o plano
  da mesa de texto: a folha impressa a esquerda e o editor a
  direita, a fita por abas lida do WordCraft, o caderno do livro que guarda cada folha corrigida
  sem poda, os diagramas centralizados por padrao, o zoom a vista e o negrito da folha sem camada
  com portao de medicao -- e os tres defeitos medidos no widget antes de tudo: o alinhamento e o
  estilo de paragrafo que nao chegam a tela, a miniatura que nao segue a marca, e o rascunho podado
  a oito que apaga a correcao da primeira folha
- [docs/ROADMAP_PDF_COM_PGN.md](docs/ROADMAP_PDF_COM_PGN.md) -- **S-585 a S-598**, plano e
  especificacao do PDF digital com o PGN do livro: o PGN lido inteiro, cada diagrama casado com o
  seu no pela legenda ou pela posicao, a FEN e o lado a jogar do livro no Resultado, o que discorda
  na Revisao, os diagramas que faltam no PDF desenhados do PGN, o Estudo na arvore do autor e o
  livro como lote do dataset -- com as medidas do Harikrishna (951 conferem, 22 corrigidos, 17
  discordam, 188 faltam)
- [docs/SPEC_MESA_DE_TEXTO.md](docs/SPEC_MESA_DE_TEXTO.md) -- especificacao das Fases 90 a 96
  (S-601 a S-668): o desenho que obedece ao documento, o caderno do livro, os diagramas, a letra
  da aba, a mesa, a fita e os paineis, e o portao do negrito e do italico na folha sem camada
- [docs/ROADMAP_ESTUDO.md](docs/ROADMAP_ESTUDO.md) -- **Fases 43 a 50**, o que a aba
  Analise e hoje, por que ela nao e uma sala de estudo e a leitura da pasta de referencia
- [docs/SPEC_ESTUDO.md](docs/SPEC_ESTUDO.md) -- especificacao das Fases 43 a 50 (S-268 a S-290):
  o estudo como dado fora do `tkinter`, um estudo por diagrama, o rascunho e o PGN por livro
- [docs/ROADMAP_REVISAO.md](docs/ROADMAP_REVISAO.md) -- **Fases 52 a 65**, a revisao geral de
  2026-08-27: dezesseis leituras independentes do repositorio inteiro, 181 achados com
  `arquivo:linha`, e a primeira linha do placar, que nao e sobre codigo nenhum -- a CI disparava
  so em `main`, o trabalho acontece em ramo de fase, e onze fases entraram sem que nenhuma das
  tres verificacoes rodasse uma vez
- [docs/SPEC_REVISAO.md](docs/SPEC_REVISAO.md) -- especificacao das Fases 52 a 65 (S-296 em
  diante): o portao que nunca foi aberto, os doze caminhos que apagam trabalho humano sem
  perguntar, os tres botoes "Cancelar" que nao cancelam, e as cinco regras que valem para toda a
  revisao -- entre elas a de que nenhum `# type: ignore` entra sem o motivo escrito
- [docs/ROADMAP_REVISAO_EXTERNA.md](docs/ROADMAP_REVISAO_EXTERNA.md) -- **Fases 66 a 68**, a
  revisao tecnica independente recebida em 2026-08-29: dez achados de fora, cada um conferido
  contra este ramo, e as tres divergencias que so esta bancada podia ver -- entre elas a de
  que a code page desta maquina esconde o defeito principal
- [docs/SPEC_REVISAO_EXTERNA.md](docs/SPEC_REVISAO_EXTERNA.md) -- especificacao das Fases 66
  a 68 (S-431 a S-440): a coleta que gravava zero e relatava cinco, a lei do `imread`/`imwrite`
  virando guarda que pergunta ao git quem e o repositorio, a faixa de Python ate 3.13 antes
  de outubro, e uma recomendacao medida e recusada
- [docs/ROADMAP_ACABAMENTO.md](docs/ROADMAP_ACABAMENTO.md) -- **Fases 69 a 72**, a medicao do
  acabamento da janela feita em 2026-08-29 sobre fotografias das tres peles: o sistema de design
  existe e nao chega aos paineis -- cinco `style.configure` no projeto inteiro, onze widgets sem
  folha de base, e o papel de botao destrutivo pintando cinza no tema claro
- [docs/SPEC_ACABAMENTO.md](docs/SPEC_ACABAMENTO.md) -- especificacao das Fases 69 a 72
  (S-441 a S-450): a folha de base do `ttk`, o indicador que encosta no rotulo, a regra 1 da
  aparencia relida -- a pele classica nao muda de *arranjo*, e acabamento e da janela e nao da
  pele --, os 154 literais de espaco e o tabuleiro que flutua num slab quase-preto
- [docs/ROADMAP_ESTUDO_QT.md](docs/ROADMAP_ESTUDO_QT.md) -- **Fases 73 a 77**, a sala de estudo
  medida no PyQt6 em 2026-09-01: cinco decisoes que existiam e perderam o chamador no porte e no
  corte -- a esteira do tabuleiro que voltou a nao ter fim um dia depois de ter sido consertada, as
  coordenadas, a marca do ultimo lance e a caixa "Seguir OCR selecionado" que nao segue --, mais o
  arranjo das quatro fileiras de botao que o acabamento adiou de proposito
- [docs/SPEC_ESTUDO_QT.md](docs/SPEC_ESTUDO_QT.md) -- especificacao das Fases 73 a 77
  (S-507 a S-520): a esteira do tabuleiro com fim, as coordenadas e a marca do ultimo lance que o
  modelo ja sabia calcular, a caixa "Seguir OCR" religada com guarda de ancora, o recuo de variante
  que o `QTextDocument` descarta em elemento inline, e a conta que pergunta de cada decisao pura
  de `ui/` quem a chama -- 77 nomes exportados que nada toca, medidos em 2026-09-01
- [docs/ROADMAP_REVISAO_EXTERNA_2.md](docs/ROADMAP_REVISAO_EXTERNA_2.md) -- **Fase 79**, a segunda
  revisao externa, recebida em 2026-09-02: seis itens sobre a janela do Qt e um teste no acervo, cada
  um conferido contra este ramo -- tres ja estavam feitos, um venceu, e os dois que valiam foram
  remedidos aqui no estilo `windows11` antes de virar item
- [docs/SPEC_REVISAO_EXTERNA_2.md](docs/SPEC_REVISAO_EXTERNA_2.md) -- especificacao da Fase 79
  (S-522 a S-526): a moldura derivada da superficie (1,04:1 na pele Foco, 3,02:1 depois), o motor e
  o OCR de legenda chegando a janela pelas preferencias, o auto-teste com estado descartavel, a
  ARCHITECTURE descrevendo o Qt, e a regua de alinhamento do recorte no censo
- [docs/ROADMAP_SUITE.md](docs/ROADMAP_SUITE.md) -- **Fases 80 a 86**, a suite de treino: a sala e a
  janela com barra agrupada, a base de partidas de varios gigabytes (indice incremental, busca por
  jogador e ECO, arvore de aberturas), analise de partida, treino de taticas do proprio acervo,
  exportacao EPUB/DOCX para quem edita material, e OCR em lote na janela.
- [docs/SPEC_SUITE.md](docs/SPEC_SUITE.md) -- especificacao das Fases 80 a 86 (S-527 a S-580), item a item.
- [docs/ROADMAP_TEXTO_PRECISO.md](docs/ROADMAP_TEXTO_PRECISO.md) -- **Fases 100 a 107** (S-700 a
  S-772), a prosa lida com precisao de livro: a regua que separa prosa de notacao, medida em
  2026-10-30 (`docs/metrics/texto_prosa_20261030.json`: glifo 3,61% de CER de prosa no ouro digital,
  Tesseract nas mesmas linhas 1,33%, e 0,16% nas linhas certas), as folhas que somem em silencio, a
  prosa da camada nos livros digitais e o leitor de linha ao lado do glifo
- [docs/SPEC_TEXTO_PRECISO.md](docs/SPEC_TEXTO_PRECISO.md) -- especificacao das Fases 100 a 107,
  item a item a medida que sao entregues: a S-702 (a admissao sem motor e o ouro-teste sorteado
  antes de qualquer leitura, em `assets/texto_prosa/ouro.json`) e a primeira entrega: a guarda da
  folha nao lida e o selo (S-710), a moldura que apagava a folha inteira (S-711), a reserva pelo leiaute do Tesseract (S-715), os motores
  "Camada na prosa" (S-716) e "Glifo + Tesseract" (S-717), a marca por palavra (S-718) e o executor
  do Tesseract (S-720), com os numeros em `docs/metrics/texto_prosa_primeira_entrega.json`
  e a caixa que nao e letra, que intercalava a coluna inteira (S-712), em
  `docs/metrics/texto_prosa_s712.json`; e a regua no pacote com `cvoff-texto-prosa` (S-700 a S-707, S-713),
  com a linha de base em `docs/metrics/texto_prosa_20261106.json`: glifo 2,82% no ouro-dev e 6,93% no
  ouro-teste, aberto uma vez, e a suite irma na mesma regua. Os portoes de 2026-11-06, com o codigo
  congelado, estao em `docs/metrics/texto_prosa_portoes_20261106.json`: fusao 2,11% e glifo 4,87% no
  ouro-teste, contra 0,15% do Tesseract nas linhas certas. O G102 nao passou, e o padrao continua o glifo
- [docs/ROADMAP_SOLIDEZ.md](docs/ROADMAP_SOLIDEZ.md) -- **Fases 110 a 121** (S-800 a S-910), a
  revisao do programa inteiro em 2026-11-08: as seis premissas que geravam a maior parte dos 117
  achados (arquivo que nao le tratado como vazio, resultado assincrono marcado so pela pagina, copia
  para manter igual, mensagem usada como dado, relogio que decide, falta de borda de excecao), as
  medicoes de complexidade, duplicacao e cobertura, e a ordem das fases
- [docs/SPEC_SOLIDEZ.md](docs/SPEC_SOLIDEZ.md) -- especificacao das Fases 110 a 121, item a item: o
  problema com a evidencia, a causa, a solucao, o teste que falha primeiro e o criterio de aceite
- [docs/BASELINE.md](docs/BASELINE.md) -- o numero de referencia sobre recortes rotulados
  (0,9906 exata por tabuleiro) e como reproduzi-lo. Para o numero sobre paginas reais, que e
  outro e bem mais baixo, `cvoff-field` e `docs/metrics/field_*.json`
- [docs/EXPERIMENTS_FASE7.md](docs/EXPERIMENTS_FASE7.md) -- o que foi medido na Fase 7:
  o refino do contorno, e a normalizacao de tabuleiro que **nao** entrou (S-38, S-39)
- [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) -- o que foi medido na Fase 5, incluindo o
  que nao ajudou (memoria, workers, pesos de classe, arquitetura, TTA, ONNX)
