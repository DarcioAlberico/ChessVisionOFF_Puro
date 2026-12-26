"""Onde está cada caractere, e o que não é caractere (S-185).

Duas decisões carregam este módulo, e as duas foram compradas com medição no projeto de origem.

## 1. A escala do caractere é medida por massa de tinta, não pela mediana das alturas

A mediana simples não serve, e a página do quadro de pontuação do *Chess Evolution 1* mostra por
quê: o painel de meio-tom põe 22 mil pontos de 1-3 px na conta e a mediana desce para **1**. Todo
limiar relativo do pipeline desaba junto -- com mediana 1, a régua de bloco joga fora tudo acima
de 4 px, isto é, o texto.

A mediana **ponderada pela área de tinta** é estável porque o ponto de trama tem ~4 px de tinta e
uma letra tem ~200. Medido em 6 páginas:

    ponderada    31   39   43   37   36   58
    simples       1    1    8    4    7    4

E ela é sobre **componentes conexos**, não sobre contornos externos: naquela população o diagrama
é *um* componente com dezenas de milhares de pixels de tinta, e a ponderação aterrissaria nele.
Daí a exclusão de bloco, que é regra do domínio: **caractere não ocupa 1% de uma página.**

**O limite da régua, medido aqui em 2026-08-22 e não herdado.** A ponderação funciona porque o
texto pesa mais que a trama, e não porque seja imune a ela. Numa página sintética de 300x420 com
6.228 px de tinta de texto e um painel de meio-tom de 120x200:

    passo da trama   componentes   tinta da trama   mediana simples   ponderada
          4              1.516            1.517            1             17
          3              2.666            2.681            1             17
          2              5.877            6.055            1              5   <- paridade

Na paridade a ponderada cai de 17 para 5. Não é defeito a consertar neste módulo: é a fronteira
dele, e quem a atravessa é a S-196, que **apaga** a trama antes de medir em vez de sobreviver a
ela. `tests/test_text_boxes.py` trava as duas pontas -- a que aguenta e a que degrada.

## 2. A peneira do caractere é área, não altura

**Cortar por altura derruba o ponto final.** A primeira versão de lá cortava a 0,30 da escala e o
livro saía sem pontuação nenhuma: `5.♔xf2` virava `5♔d2`, `G.Levenfish` virava `G Levenfish`.
Medido nas páginas 10 e 11 do Yusupov, com a área normalizada pela escala ao quadrado:

    respingo da régua decorativa   0,0021 - 0,0031
    ponto final                    0,0129 - 0,0514
    hífen e travessão              0,0073 - 0,0882
    letra minúscula                0,1570 - 0,3315

O limiar cai no vão entre a primeira faixa e a segunda, com folga dos dois lados: ~1,6x acima do
maior respingo e ~1,5x abaixo do menor traço legítimo.

## O diagrama sai antes, e com margem

Os rótulos das casas (`a`-`h` embaixo, `8`-`1` ao lado) moram **fora** da borda do tabuleiro que
o detector devolve. Sem margem eles entram no texto como linhas de um caractere -- medido lá,
oito linhas contendo só "8", "7", "6"...
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

import cv2
import numpy as np

FRACAO_MAXIMA_DE_CARACTERE = 0.01
"""Fração da página que a caixa de um componente pode ocupar e ele ainda contar como caractere
ao medir a escala. Um `M` a 300 dpi ocupa ~0,05% de uma página A5; um tabuleiro ocupa 6%, e uma
trama soldada numa malha só, 20%."""

MIN_AREA_GLIFO = 0.005
"""Área mínima de um contorno para ele ser caractere, em escalas de caractere ao quadrado.
Ver a tabela no cabeçalho -- **é área, e não altura**."""

PROPORCAO_MAXIMA = 6.0
"""Largura sobre altura. Acima disto é filete, moldura ou sublinhado, não glifo. Não veio de
tabela: é o piso grosseiro que separa traço de linha decorativa, e a S-199 é quem trata moldura
de tabela como tabela em vez de descartá-la."""

MARGEM_DIAGRAMA = 1.4
"""Quanto o retângulo do tabuleiro cresce antes de o que está dentro dele ser excluído, em
alturas de caractere. Ver "O diagrama sai antes" no cabeçalho."""


@dataclass(frozen=True)
class Caixa:
    """Um contorno aceito como caractere, em pixels da imagem que foi passada.

    **Sem ângulo.** A S-197 deixou aqui um `angulo` que ninguém preenchia na página -- era sempre 0
    em produção --, e com ele um ramo girado no corte de linha e no modo bloco. A decisão de ângulo
    foi para o comando que a mede (`cli/texto_vertical`, S-855), que diz em que ângulo lê a caixa
    em vez de guardá-lo nela.
    """

    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def largura(self) -> int:
        return self.x2 - self.x1

    @property
    def altura(self) -> int:
        return self.y2 - self.y1

    @property
    def area_da_caixa(self) -> int:
        return self.largura * self.altura

    def recortar(self, imagem: np.ndarray) -> np.ndarray:
        return imagem[self.y1 : self.y2, self.x1 : self.x2]


def escala_de_texto(img_bin: np.ndarray) -> int:
    """Altura de caractere da página, medida por **massa de tinta**. `0` quando não há tinta.

    Ver a seção 1 do cabeçalho para o porquê de não ser a mediana simples.
    """
    if img_bin.size == 0:
        return 0
    n, _labels, stats, _ = cv2.connectedComponentsWithStats(img_bin, connectivity=8)
    if n <= 1:
        return 0

    caixas = stats[1:, cv2.CC_STAT_WIDTH].astype(np.int64) * stats[1:, cv2.CC_STAT_HEIGHT].astype(np.int64)
    de_texto = caixas <= img_bin.size * FRACAO_MAXIMA_DE_CARACTERE
    if not de_texto.any():
        # Nenhum componente tem tamanho de caractere -- página só de bloco. Medir com todos é
        # pior que não medir: sem isto a função devolveria 0 e todo limiar relativo cairia.
        de_texto = np.ones(len(caixas), bool)

    alturas = stats[1:, cv2.CC_STAT_HEIGHT][de_texto]
    areas = stats[1:, cv2.CC_STAT_AREA].astype(np.int64)[de_texto]
    ordem = np.argsort(alturas)
    acumulado = np.cumsum(areas[ordem])
    if acumulado[-1] <= 0:
        return 0
    return int(alturas[ordem][np.searchsorted(acumulado, acumulado[-1] / 2)])


def caixas_de_caractere(
    img_bin: np.ndarray,
    *,
    escala: int | None = None,
    min_area: float = MIN_AREA_GLIFO,
    proporcao_maxima: float = PROPORCAO_MAXIMA,
) -> list[Caixa]:
    """Os contornos externos que passam pela peneira de área e de proporção.

    `escala=None` mede com `escala_de_texto`. Passá-la explicitamente é o caminho de quem lê uma
    faixa pequena dentro de uma página: **a régua tem de ser a da página**, e não a da faixa --
    uma faixa com três letras não tem população para medir escala nenhuma.
    """
    if img_bin.size == 0:
        return []
    if escala is None:
        escala = escala_de_texto(img_bin)
    if escala <= 0:
        return []

    piso = min_area * escala * escala
    contornos, _ = cv2.findContours(img_bin, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    aceitas: list[Caixa] = []
    for contorno in contornos:
        x, y, largura, altura = cv2.boundingRect(contorno)
        if largura <= 0 or altura <= 0:
            continue
        if largura * altura < piso:
            continue
        if largura / altura > proporcao_maxima:
            continue
        aceitas.append(Caixa(x, y, x + largura, y + altura))
    return aceitas


CAIXA_CURTA = 0.65
"""Abaixo desta fração da escala, a caixa não tem altura de letra: é pingo, acento ou pontuação."""

SOBREPOSICAO_MINIMA = 0.55
"""Quanto da largura da caixa curta precisa estar sobre a base para elas serem o mesmo glifo.

O ponto final vem **ao lado** da letra e não sobre ela, e é isso que o separa do pingo do `i`."""

VAO_MAXIMO_DO_PINGO = 0.40
"""Vão vertical máximo entre o pingo e a base, em escalas de caractere.

**É o guarda contra o merge atravessar a linha de texto**, e ele tem cicatriz no projeto de
origem (F3.11). Entre linhas o vão é de ~1 escala; dentro do glifo é uma fração dela."""

CISCO = 0.25
"""Abaixo de quantas escalas uma caixa fica fora da mediana de altura de `unir_pingos` -- quando ela quebrou."""

MEDIANA_QUEBRADA = 0.4
"""Mediana de altura, em escalas, abaixo da qual ela não é a altura de letra nenhuma e o cisco sai da conta.

Medido (2026-12-13): nas folhas limpas a mediana fica em ~0,74 da escala (Aagaard 20/27, Dvoretsky 22/29); no
`Simple Chess` sujo, em 0,13-0,22 (3/24, 5/23). **Filtrar sempre foi tentado e recusado**: numa folha de notação o
ponto e a vírgula são fatia grande, e sem eles a mediana sobe da altura de x para a de maiúscula -- a minúscula
vira caixa curta e se funde (`♘e4` -> `♘a`, `h6` -> `ha`), e a pontuação some no Kmoch, no Nunn e no Dvoretsky."""

HASTE_ESTREITA = 2.0
"""Quantas vezes mais alta que larga uma base precisa ser para valer a correção de itálico.

**Só um traço carrega pingo.** `i` e `j` são haste (medido: 6 x 17 px numa página a 220 dpi); `a`
e `e` são largos e o que pousa sobre eles é acento, não pingo. Restringir a correção à haste é o
que a mantém longe do resto -- e do ponto final, cuja base costuma ser letra larga.

**A largura que conta é a do traço endireitado** (2026-12-13): o retângulo de uma haste inclinada é
mais largo que o traço por `inclinação x altura`. No *A Matter of Endgame Technique* a haste do `i`
itálico mede 7 x 13 px (1,86 < 2) com inclinação 0,18: o traço tem 4,7 px, e era a própria
inclinação que a reprovava como haste -- `Solution` saía `Solut2'on`. Endireitada, 2,79."""


def _inclinacao_da_haste(binaria: np.ndarray | None, base: Caixa) -> float:
    """A inclinação `dx/dy` da base, ou `0.0` quando não há imagem ou não é haste.

    Zero é "não corrige", e é o caminho normal: sem `binaria` (a maioria dos chamadores) e em
    qualquer base que não seja estreita, o deslocamento some e `unir_pingos` decide como sempre.

    Estreita **depois de endireitada** (ver `HASTE_ESTREITA`), e a inclinação sai limitada a [-1, 1]:
    é o limite que a janela horizontal de `unir_pingos` supõe, e itálico de livro fica em 0,1-0,3.
    """
    if binaria is None or base.altura <= 0:
        return 0.0
    from .italico import inclinacao_do_box

    inclinacao = inclinacao_do_box(binaria, base) or 0.0
    if not _so_endireitada_e_haste(base):
        return max(-1.0, min(1.0, inclinacao))
    # Reprovada pelo retângulo, só a inclinação **do itálico** a aprova: para a direita, e
    # explicando a largura. Inclinação negativa numa letra larga é ruído de forma (medido no Kmoch:
    # -0,26 e -0,30 em letras de 16 x 23), e não traço pendido.
    largura_do_traco = base.largura - inclinacao * base.altura
    if inclinacao <= 0 or base.altura < HASTE_ESTREITA * largura_do_traco:
        return 0.0
    return min(1.0, inclinacao)


def _so_endireitada_e_haste(base: Caixa) -> bool:
    """A base que o retângulo reprova como haste, e que só a largura endireitada pode aprovar."""
    return base.altura < HASTE_ESTREITA * base.largura


PINGO_DA_HASTE_ENDIREITADA = 1 / 3
"""Altura máxima do pingo, em alturas da base, quando a base só é haste depois de endireitada.

O pingo do `i` tem a espessura do traço: no Aagaard, 3 e 4 px sobre hastes de 13 e 14 (0,21-0,29).
O que se oferecia a letras largas no Kmoch tinha 8 e 9 px sobre 23 (0,35-0,39) -- aspa, vírgula do
alto --, e uni-lo apagava pontuação (`maakte,` -> `maakte`)."""


def altura_de_letra(caixas: list[Caixa], *, escala: int) -> int:
    """A mediana de altura das caixas, a régua de `unir_pingos` e de `colados.cortar_pelo_pingo`.

    É a altura de x num texto corrido. Quando ela sai abaixo de `MEDIANA_QUEBRADA` escala, o cisco é maioria e
    a conta é refeita sem ele (ver o comentário em `unir_pingos`). `1` para lista vazia.
    """
    alturas = sorted(c.altura for c in caixas)
    if not alturas:
        return 1
    mediana = alturas[len(alturas) // 2] or 1
    if escala and mediana < MEDIANA_QUEBRADA * escala:
        sem_cisco = [a for a in alturas if a >= CISCO * escala]
        if sem_cisco:
            mediana = sem_cisco[len(sem_cisco) // 2]
    return mediana


def unir_pingos(
    caixas: list[Caixa], *, escala: int, binaria: np.ndarray | None = None
) -> list[Caixa]:
    """Devolve o pingo do `i`, o acento e o ponto do `!` ao glifo a que pertencem.

    **Sem isto a régua de área da S-185 fica pior que a régua de altura que ela substituiu**, e a
    medição de 2026-08-22 mostrou exatamente isso: com o pingo solto, `Defensive` sai
    `Defens1.ve` -- o pingo vira um ponto final, e o CER da faixa subiu de 0,21 para 0,35.

    Não é argumento para voltar à altura: a régua de altura acertava aqui **por descartar o
    pingo**, e o preço dela era descartar junto o ponto final de verdade (`G.Levenfish` virava
    `G Levenfish`). A régua certa é área, e o que faltava era esta função.

    O que **não** é unido, e cada um por um motivo:

    - o ponto final e a vírgula, que vêm **ao lado** e não sobre a letra (`SOBREPOSICAO_MINIMA`);
    - qualquer coisa a mais de `VAO_MAXIMO_DO_PINGO` de distância, que é o guarda contra o merge
      atravessar a linha de texto -- entre linhas o vão é de ~1 escala;
    - dois pontos e ponto e vírgula, que não têm base alta com que se unir.

    ## `binaria` conserta o pingo do itálico, e nada mais

    **A régua de sobreposição é horizontal e o itálico é uma inclinação: falta o eixo.** Em
    itálico o pingo do `i` pousa à *direita* da haste, e a régua que separa ponto final de pingo
    -- "o ponto final vem ao lado e não sobre a letra" -- o classifica como ponto final. Medido:
    `tecnica` sai `tecnl'ca`, `Fischer` sai `Fl'scher`, e o `i` **não** é recuperável depois,
    porque o classificador nunca o vê inteiro (na haste ele responde `/` com 0,915).

    Com `binaria`, o x do pingo é projetado para onde ele estaria se o glifo fosse reto --
    `inclinacao × vão` -- antes de medir a sobreposição. **O deslocamento é proporcional ao vão, e
    é isso que protege a pontuação**: o ponto final está na altura da letra, o vão dele é ~0, e o
    x dele não se move. Medido na página do `Fischer`: pingo em 0,500 de sobreposição contra o
    mínimo de 0,55, deslocamento de 0,6 px, e o par passa a unir.

    Sem `binaria` nada disso acontece, e é o padrão de todos os chamadores que não são a página.
    """
    if not caixas:
        return caixas

    # **A régua é a mediana das caixas presentes, e não a escala da página.** A escala é medida
    # por massa de tinta e cai perto da altura de maiúscula -- 30 px na página do `AAGAARD`. A
    # haste de um `i` minúsculo tem 18. Com `0,65 x 30 = 19,5` a própria haste conta como curta,
    # não sobra base com que unir, e o merge nunca dispara: medido em 2026-08-22, foi exatamente
    # este erro que deixou `Defensive` sair `Defens1.ve` mesmo com a função ligada.
    #
    # **Mas quando o cisco é maioria, ele não vota** (2026-12-13). Num scan sujo a maior parte das caixas é
    # poeira: no `Simple Chess` (folhas 106 e 136) 45-63% delas têm até 4 px, a mediana cai para 3-5 px, e o
    # pingo do `i` (5-7 px) passa a contar como letra -- `simple` saía `s1'mp1e`. Só aí a conta é refeita sem o
    # que mede menos de `CISCO` escala; a escala **filtra** a população, e não substitui a mediana. Ver
    # `MEDIANA_QUEBRADA` para o porquê de não filtrar sempre.
    mediana = altura_de_letra(caixas, escala=escala)
    piso_de_letra = CAIXA_CURTA * mediana
    vao_maximo = VAO_MAXIMO_DO_PINGO * mediana

    bases = [c for c in caixas if c.altura >= piso_de_letra]
    if not bases:
        return list(caixas)

    def sobreposicao(curta: Caixa, base: Caixa, *, deslocamento: float = 0.0) -> float:
        comum = min(curta.x2 + deslocamento, base.x2) - max(curta.x1 + deslocamento, base.x1)
        return comum / curta.largura if curta.largura else 0.0

    # Uma medição por base, e não uma por par: a haste não muda de inclinação entre os pingos que
    # se oferecem a ela, e medi-la no laço de dentro custaria um recorte de imagem por par.
    inclinacoes: dict[int, float] = {}

    # **As bases plausíveis saem de duas janelas, e não da folha inteira (S-350).** O pingo só se
    # une a uma base que esteja a `vao_maximo` dele **na vertical**: ou logo acima (o pingo do `i`,
    # o acento) ou logo abaixo (o ponto do `!`). Duas listas ordenadas e uma busca binária dão
    # exatamente essas, e o laço deixa de percorrer as duas mil caixas da folha por pingo.
    #
    # A ordem de índice é restaurada com `sorted`: em empate de vão, a original ficava com a
    # **última** base examinada, e essa era a de maior índice.
    altos = [i for i, c in enumerate(caixas) if c.altura >= piso_de_letra]
    por_y1 = sorted(altos, key=lambda i: caixas[i].y1)
    inicios = [caixas[i].y1 for i in por_y1]
    por_y2 = sorted(altos, key=lambda i: caixas[i].y2)
    fins = [caixas[i].y2 for i in por_y2]

    absorvido: dict[int, int] = {}
    for indice, caixa in enumerate(caixas):
        if caixa.altura >= piso_de_letra:
            continue
        acima = por_y1[bisect_left(inicios, caixa.y2) : bisect_right(inicios, caixa.y2 + vao_maximo)]
        abaixo = por_y2[bisect_left(fins, caixa.y1 - vao_maximo) : bisect_right(fins, caixa.y1)]
        melhor: int | None = None
        melhor_vao = vao_maximo
        for outro in sorted(set(acima) | set(abaixo)):
            base = caixas[outro]
            # **O vão vem antes da inclinação, e é isso que tira 42% da leitura de glifo (S-350).**
            # `_inclinacao_da_haste` recorta a imagem binária da base para medir o traço, e a
            # memória por base não ajudava: o laço a pedia para **toda** caixa alta da folha --
            # duas mil recortadas por página, quase todas a linhas de distância do pingo. O teste
            # de vão é aritmética pura e derruba as mesmas duas mil antes do recorte.
            #
            # A decisão não muda: quem falha aqui falharia depois, no mesmo `0 <= vao <=
            # melhor_vao` que fechava o laço. Só a ordem das duas guardas trocou.
            vao = base.y1 - caixa.y2 if caixa.y2 <= base.y1 else caixa.y1 - base.y2
            if not 0 <= vao <= melhor_vao:
                continue
            # **E a base tem de estar ao alcance na horizontal.** O deslocamento do itálico é
            # `inclinacao × (vao + meia altura do pingo)`, e `_inclinacao_da_haste` limita a
            # inclinação a [-1, 1]. Com isso o pingo nunca se desloca mais que `vao_maximo` mais a
            # meia altura dele, e uma base além dessa folga não pode sobrepô-lo -- é recusa por
            # aritmética, e não por heurística.
            alcance = vao_maximo + caixa.altura / 2
            if base.x1 > caixa.x2 + alcance or base.x2 < caixa.x1 - alcance:
                continue
            if outro not in inclinacoes:
                inclinacoes[outro] = _inclinacao_da_haste(binaria, base)
            # **Só o pingo acima da haste é projetado**, e o sinal é o do itálico: o topo pende à
            # direita, então o pingo volta para a esquerda pelo tanto que a inclinação o levou.
            # **A altura é a do centro do pingo**, e não a do fundo: é lá que ele está. Com o fundo,
            # o pingo de 3 px do Aagaard andava ~0,6 px e parava em 0,51-0,53 contra os 0,55.
            deslocamento = (
                -inclinacoes[outro] * (base.y1 - (caixa.y1 + caixa.y2) / 2) if caixa.y2 <= base.y1 else 0.0
            )
            if _so_endireitada_e_haste(base) and caixa.altura > PINGO_DA_HASTE_ENDIREITADA * base.altura:
                deslocamento = 0.0
            if sobreposicao(caixa, base, deslocamento=deslocamento) < SOBREPOSICAO_MINIMA:
                continue
            melhor, melhor_vao = outro, vao
        if melhor is not None:
            absorvido[indice] = melhor

    # **A ordem de entrada é preservada.** Quem ordena é `linhas.ordem_em_faixa`, e devolver uma
    # ordem diferente aqui esconderia um defeito dele atrás de um daqui.
    #
    # O índice da base é guardado no laço acima, e não procurado com `caixas.index(base)`: aquela
    # busca era linear na folha inteira e, com caixas iguais, achava a **primeira** de valor igual
    # em vez daquela que o pingo escolheu.
    uniao: dict[int, Caixa] = {}
    for indice, chave in absorvido.items():
        base = caixas[chave]
        atual = uniao.get(chave, base)
        pingo = caixas[indice]
        uniao[chave] = Caixa(
            min(atual.x1, pingo.x1),
            min(atual.y1, pingo.y1),
            max(atual.x2, pingo.x2),
            max(atual.y2, pingo.y2),
        )

    return [uniao.get(i, caixa) for i, caixa in enumerate(caixas) if i not in absorvido]


SERIFA_SOLTA = True
"""A reversão de `unir_serifas`."""

BASE_BAIXA = 1.2
"""Altura máxima da letra que `unir_serifas` completa, em alturas de letra. Na letra alta, o que está dentro do
retângulo pode ser o pingo do `i` vizinho, e esse é de `colados.cortar_pelo_pingo`."""

FRAGMENTO_MAXIMO = 0.6
"""Lado máximo do pedaço, em alturas de letra. O maior visto tem 0,52: o bojo do `a` no Kmoch."""

PE_DA_LETRA = 0.1
"""A que distância do pé (ou do topo) da letra o pedaço termina, em alturas de letra."""

SERIFA_DE_CIMA = True
"""A reversão da metade de cima de `unir_serifas`, e da folga na borda do retângulo."""

LARGURA_DA_SERIFA_DE_CIMA = 0.9
"""Largura máxima da letra que recebe o pedaço do topo, em alturas de letra. O `s`, o `c` e o `e` vão a 0,86 (um `e`
do Kmoch a 0,93); de 0,94 a 3,7 a caixa é mais de uma letra colada, e o pedaço é o pingo do `i` (`Partie`, `White`).
Sobram os pares colados estreitos, `li`, `ti` e `fi` (5 em 126 folhas): a altura não os separa das letras certas do Kmoch
e do *Kemeri*, que vão a 1,08."""


PINGO_DO_PAR_COLADO = True
"""A reversão de `_e_pingo_de_par_colado`."""

INICIO_DO_PINGO = 0.6
"""Onde o pingo do par colado começa, em larguras da caixa: 0,62 a 0,75 nele; a serifa do `s` de haste longa, até 0,54."""

HASTE_SOB_O_PINGO = 0.68
"""Tinta seguida numa coluna sob o pedaço, em alturas da caixa: 0,71 a 0,81 no par colado; no `s`, até 0,67."""


def unir_serifas(caixas: list[Caixa], *, escala: int, binaria: np.ndarray | None = None) -> list[Caixa]:
    """Devolve à letra baixa o pedaço do pé esquerdo, ou do topo direito, que o scan soltou dela.

    **O pedaço está dentro do retângulo da própria letra** (2026-12-19). No `Excelling at Chess Calculation` a
    serifa de baixo do `s` é um contorno à parte, e saía como letra: `isL`, `wasL`, `firsLt`, `posLition`. Em 132
    folhas de 12 livros, 234 caixas curtas moravam dentro de uma letra baixa, e no pé.

    **O lado decide, e não a distância.** Os 218 da metade esquerda são serifa do `s` e bojo do `a`; entre os da
    direita há ponto final de verdade, que o braço do `r` e do `w` cobre (`orr.`, `draw.`), e a distância à tinta
    não os separa dos outros. Pontuação vem depois da letra, e por isso a da esquerda não pode ser.

    **No topo o lado é o direito** (2026-12-25): a serifa de cima do `s` e a bola do `c` saíam como `1` (`s1hould`,
    `pos1ition`, `onc1e`). O pedaço começa na altura do topo da letra baixa, a -0,05 a 0,00 dela em *Excelling* e
    *Silman*, e ali não há pontuação que o retângulo cubra: o ponto fica no pé, e o pingo e o apóstrofo, acima.

    **Menos o pingo do par colado e estreito** (`ti`, `li`), que cai no mesmo lugar: a `binaria` mostra a haste do `i`
    debaixo dele. Sem ela a união segue só pela geometria.

    A borda tem a folga de `PE_DA_LETRA`: a bola do `c` passa 1 px à direita dele, e o pé do `s`, 1 a 2 px à esquerda.
    """
    if not SERIFA_SOLTA or not caixas or escala <= 0:
        return caixas
    altura = altura_de_letra(caixas, escala=escala)
    curta = FRAGMENTO_MAXIMO * altura
    folga = PE_DA_LETRA * altura
    letras = sorted(
        (i for i, c in enumerate(caixas) if curta < c.altura <= BASE_BAIXA * altura), key=lambda i: caixas[i].y2
    )
    fins = [caixas[i].y2 for i in letras]
    maior = BASE_BAIXA * altura
    uniao: dict[int, Caixa] = {}
    absorvidas: set[int] = set()
    for indice, pedaco in enumerate(caixas):
        if pedaco.altura > curta or pedaco.largura > curta:
            continue
        # O pé fica a uma folga do pé da letra; o topo, a até uma letra dele.
        for dona in letras[bisect_left(fins, pedaco.y2 - max(1.0, folga)) : bisect_right(fins, pedaco.y2 + maior)]:
            letra = caixas[dona]
            if _e_pe_esquerdo(letra, pedaco, folga) or (
                SERIFA_DE_CIMA
                and _e_topo_direito(letra, pedaco, altura)
                and not _e_pingo_de_par_colado(letra, pedaco, binaria)
            ):
                atual = uniao.get(dona, letra)
                uniao[dona] = Caixa(
                    min(atual.x1, pedaco.x1),
                    min(atual.y1, pedaco.y1),
                    max(atual.x2, pedaco.x2),
                    max(atual.y2, pedaco.y2),
                )
                absorvidas.add(indice)
                break
    return [uniao.get(i, c) for i, c in enumerate(caixas) if i not in absorvidas]


def _e_pe_esquerdo(letra: Caixa, pedaco: Caixa, folga: float) -> bool:
    # 1 px de folga embaixo, no mínimo: a serifa solta desce um pixel abaixo do resto da letra.
    borda, baixo = (folga, max(1.0, folga)) if SERIFA_DE_CIMA else (0.0, 1.0)
    return (
        letra.x1 - borda <= pedaco.x1
        and pedaco.x2 <= letra.x2
        and letra.y1 <= pedaco.y1
        and -baixo <= letra.y2 - pedaco.y2 <= folga
        and pedaco.x1 + pedaco.x2 < letra.x1 + letra.x2
    )


def _e_topo_direito(letra: Caixa, pedaco: Caixa, altura: float) -> bool:
    folga = PE_DA_LETRA * altura
    return (
        letra.largura <= LARGURA_DA_SERIFA_DE_CIMA * altura
        and abs(pedaco.y1 - letra.y1) <= max(1.0, folga)
        and pedaco.x2 <= letra.x2 + folga
        and pedaco.x1 + pedaco.x2 > letra.x1 + letra.x2
    )


def _e_pingo_de_par_colado(letra: Caixa, pedaco: Caixa, binaria: np.ndarray | None) -> bool:
    """`ti` e `li` colados: o pedaço está no fim da caixa, e sob ele desce a haste do `i` (2026-12-25)."""
    if not PINGO_DO_PAR_COLADO or binaria is None or pedaco.x1 - letra.x1 < INICIO_DO_PINGO * letra.largura:
        return False
    sob = binaria[pedaco.y2 : letra.y2, pedaco.x1 : min(pedaco.x2, letra.x2)] > 0
    seguida = maior = np.zeros(sob.shape[1], dtype=int)
    for linha in sob:
        seguida = (seguida + 1) * linha
        maior = np.maximum(maior, seguida)
    return bool(maior.max(initial=0) >= HASTE_SOB_O_PINGO * letra.altura)


def excluir_diagramas(
    caixas: list[Caixa],
    diagramas: list[tuple[float, float, float, float]],
    *,
    escala: int,
    margem: float = MARGEM_DIAGRAMA,
) -> list[Caixa]:
    """Tira do texto o que está dentro de um diagrama, **com margem**.

    A margem é o item: sem ela os rótulos das casas viram linhas de um caractere. Ver o
    cabeçalho. Os retângulos vêm em pixels da mesma imagem das caixas.
    """
    if not diagramas:
        return caixas

    folga = escala * margem
    inflados = [(x0 - folga, y0 - folga, x1 + folga, y1 + folga) for x0, y0, x1, y1 in diagramas]

    def dentro(caixa: Caixa) -> bool:
        centro_x = (caixa.x1 + caixa.x2) / 2.0
        centro_y = (caixa.y1 + caixa.y2) / 2.0
        return any(x0 <= centro_x <= x1 and y0 <= centro_y <= y1 for x0, y0, x1, y1 in inflados)

    return [caixa for caixa in caixas if not dentro(caixa)]


__all__ = [
    "altura_de_letra",
    "BASE_BAIXA",
    "CAIXA_CURTA",
    "FRACAO_MAXIMA_DE_CARACTERE",
    "FRAGMENTO_MAXIMO",
    "HASTE_SOB_O_PINGO",
    "INICIO_DO_PINGO",
    "LARGURA_DA_SERIFA_DE_CIMA",
    "MARGEM_DIAGRAMA",
    "MIN_AREA_GLIFO",
    "PE_DA_LETRA",
    "PINGO_DO_PAR_COLADO",
    "PROPORCAO_MAXIMA",
    "SERIFA_DE_CIMA",
    "SERIFA_SOLTA",
    "SOBREPOSICAO_MINIMA",
    "VAO_MAXIMO_DO_PINGO",
    "Caixa",
    "caixas_de_caractere",
    "escala_de_texto",
    "excluir_diagramas",
    "unir_pingos",
    "unir_serifas",
]
