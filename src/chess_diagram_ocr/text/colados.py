"""Dois caracteres num contorno só, e o árbitro que confirma o corte (S-186).

**Este item chega com uma suspeita contra si mesmo, e ela é do projeto de origem.** Lá foram
medidos 231 caracteres colados na horizontal em 10 páginas rotuladas — e, depois que as classes
de **ligadura** entraram no modelo, a vantagem do separador caiu de +0,3 para +0,1 de F1, e os
cortes bons de 23 para 13. O modelo tem `ligature_fi`, `ligature_e4`, `ligature_xf6`: pares que
ele lê inteiros, e que o separador não precisa cortar.

Ou seja: **o separador é candidato legítimo a ficar desligado**, e o item existe para medir isso
aqui antes de decidir — não para portar e ligar.

## A regra que sustenta o desenho, e ela é a mais cara do projeto de origem

**Separar glifo colado sem classificador que confirme custou lá 2,3 pontos de F1.** A geometria
propõe o corte; o classificador dispõe, comparando a confiança média dos dois pedaços contra a do
inteiro. É a mesma regra da S-197 (o ângulo) e da S-198 (o box de duas linhas), e é a mesma
frase: **sem árbitro, não mexer.**

## O corte é vertical, e o vale é de coluna

O gêmeo deste módulo, `duas_linhas`, procura o vale no perfil **horizontal** de tinta: duas linhas
de texto empilhadas. Aqui é o perfil **vertical**: dois caracteres lado a lado, e o vale é a
coluna de menos tinta entre eles. As pontas ficam de fora pela mesma razão — o mínimo colado na
borda é o fim do próprio glifo, e cortar ali produz um pedaço vazio.

## Três modos, e o padrão sai da medição

`auto` pergunta ao árbitro, `sempre` corta onde houver vale, `nunca` não toca em nada. O padrão é
`nunca` **até a tabela dizer o contrário** — que é o oposto de herdar o padrão de lá.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable, Iterator, Sequence
from typing import Literal, Protocol

import cv2
import numpy as np

from .boxes import CAIXA_CURTA, VAO_MAXIMO_DO_PINGO, Caixa, altura_de_letra

logger = logging.getLogger(__name__)

AUTO, SEMPRE, NUNCA = "auto", "sempre", "nunca"
MODOS = (AUTO, SEMPRE, NUNCA)

PADRAO = NUNCA
"""**O padrão sai da medição desta entrega, e não de herança.** Ver a tabela na spec da S-186."""

LARGURA_SUSPEITA = 1.35
"""Acima de quantas escalas de caractere a caixa é candidata a ter dois glifos.

Menos exigente que o `ALTURA_SUSPEITA` de 1,6 da S-198, e por um motivo de forma: caractere é
mais alto que largo, então duas letras lado a lado passam de 1,35 escalas de largura antes de
uma letra sozinha chegar lá. `m` e `w` são a exceção que o árbitro recusa."""

MARGEM_DO_VALE = 0.25
"""Fração de cada ponta que fica fora da busca. O mínimo colado na borda é o fim do glifo."""

GANHO_MINIMO = 0.05
"""Quanto a confiança média dos dois pedaços tem de superar a do inteiro.

**É uma probabilidade, e por isso não atravessa uma calibração** — a mesma regra da S-198. Se a
temperatura do modelo mudar, este limiar precisa ser remedido."""


POR_LEXICO = True
"""A reversão do léxico como árbitro do corte (S-732)."""

LARGURA_DO_SUSPEITO = 0.85
"""Largura da caixa, em alturas-de-x, para ela valer o custo de ser recortada de novo. `tu` colado tem
1,57; `is`, `rr` e `tr` colados passam de 1,0; um `e` ou `a` não chegam a 0,85."""

PROPORCAO_DO_SUSPEITO = 0.6
"""Largura sobre altura. Tira as letras altas e estreitas, que não têm dois glifos."""

MAX_SUSPEITOS = 4
"""Por palavra. O teto é de custo: cada um é uma chamada do classificador."""

MIN_LETRAS_DO_EXAME = 4
"""`bom`, `few` e `far` não estão no léxico por terem 3 letras, e isso não é sinal de erro nenhum."""

NOME_MINIMO_DO_CORTE = 7
"""Abaixo disto, a resposta tem de existir no léxico **sem nomes**: `bem` e `Pap` viravam `belt`, `Beni` e `eap`."""


Eixo = Literal["x", "y"]
"""`x` procura a coluna de menos tinta (dois caracteres lado a lado, este módulo); `y`, a linha (duas linhas
empilhadas, `duas_linhas`)."""


def vale_no_eixo(binaria: np.ndarray, caixa: Caixa, eixo: Eixo, *, margem_do_vale: float = MARGEM_DO_VALE) -> int | None:
    """O corte com menos tinta ao longo de `eixo`, em coordenadas da página. `None` quando não há vale.

    **Uma conta para os dois gêmeos** (S-852): este módulo e `duas_linhas` tinham o perfil e o vale copiados,
    um por coluna e o outro por linha. Ignora as pontas (`margem_do_vale`) -- o mínimo colado na borda é o fim
    do próprio glifo, e cortar ali produz um pedaço vazio -- e exige que o mínimo esteja **abaixo da média**
    do perfil: sem isso, uma letra sozinha de traço uniforme produziria um "vale" em qualquer lugar.
    """
    recorte = caixa.recortar(binaria)
    if recorte.size == 0:
        return None
    perfil = (recorte > 0).mean(axis=0 if eixo == "x" else 1)
    if perfil.size < 3:
        return None

    margem = max(1, int(len(perfil) * margem_do_vale))
    miolo = perfil[margem : len(perfil) - margem]
    if miolo.size == 0:
        return None
    if float(miolo.min()) >= float(perfil.mean()):
        return None
    return (caixa.x1 if eixo == "x" else caixa.y1) + margem + int(miolo.argmin())


def vale(binaria: np.ndarray, caixa: Caixa) -> int | None:
    """A coluna com menos tinta, em coordenadas da página. `None` quando não há vale. Ver `vale_no_eixo`."""
    return vale_no_eixo(binaria, caixa, "x")


class Classificador(Protocol):
    """O que o árbitro pede do classificador: um `(caractere, confiança)` por recorte."""

    def classificar(self, recortes: list[np.ndarray]) -> list[tuple[str, float]]: ...


Arbitro = Callable[[Sequence[Caixa]], float]


def arbitro_de_confianca(cinza: np.ndarray, classificador: Classificador) -> Arbitro:
    """Caixas -> confiança média delas: o árbitro do separador de colado e do corte de linha (S-186, S-198).

    **Um só, e é o que roda** (S-852). Estava em três cópias -- `text/leitor.py` e os dois CLIs que mediram os
    dois cortes --, com um comentário que justificava a cópia: se o separador for medido com um árbitro e rodar
    com outro, a tabela que decidiu ligá-lo deixa de descrever o que está ligado. Recorte vazio não vota.
    """

    def julgar(caixas: Sequence[Caixa]) -> float:
        recortes = [c.recortar(cinza) for c in caixas]
        recortes = [r for r in recortes if r.size]
        if not recortes:
            return 0.0
        lidos = classificador.classificar(recortes)
        return float(sum(c for _, c in lidos) / len(lidos)) if lidos else 0.0

    return julgar


def partir(
    caixa: Caixa,
    corte: int,
    *,
    arbitro: Arbitro | None = None,
    modo: str = AUTO,
) -> list[Caixa]:
    """A caixa partida em duas no `corte`, ou intacta quando o árbitro não confirma.

    **Sem árbitro não corta**, e no modo `auto` isso não é cautela: separar sem confirmação custou
    2,3 pontos de F1 no projeto de origem. O modo `sempre` existe para a tabela ter a linha que
    mostra o preço de ignorar o árbitro — não para ser usado.
    """
    if modo == NUNCA:
        return [caixa]
    if corte <= caixa.x1 or corte >= caixa.x2:
        return [caixa]

    esquerda = Caixa(caixa.x1, caixa.y1, corte, caixa.y2)
    direita = Caixa(corte, caixa.y1, caixa.x2, caixa.y2)
    if modo == SEMPRE:
        return [esquerda, direita]
    if arbitro is None:
        return [caixa]

    inteiro = arbitro([caixa])
    partido = arbitro([esquerda, direita])
    return [esquerda, direita] if partido > inteiro + GANHO_MINIMO else [caixa]


def separar(
    binaria: np.ndarray,
    caixas: Sequence[Caixa],
    *,
    escala: int,
    arbitro: Arbitro | None = None,
    modo: str = PADRAO,
) -> list[Caixa]:
    """As caixas com as coladas partidas, na ordem de leitura da esquerda para a direita.

    **A ligadura conhecida sobrevive por si**, e é o mecanismo que torna este item pequeno: se o
    modelo lê `fi` inteiro com confiança alta, os dois pedaços não superam o inteiro por
    `GANHO_MINIMO`, e o árbitro recusa o corte sem que ninguém precise listar ligaduras.
    """
    if modo not in MODOS:
        raise ValueError(f"modo desconhecido: {modo!r}. Use {', '.join(MODOS)}.")
    if modo == NUNCA or escala <= 0:
        return list(caixas)

    piso = LARGURA_SUSPEITA * escala
    saida: list[Caixa] = []
    for caixa in caixas:
        if caixa.largura < piso:
            saida.append(caixa)
            continue
        corte = vale(binaria, caixa)
        if corte is None:
            saida.append(caixa)
            continue
        saida.extend(partir(caixa, corte, arbitro=arbitro, modo=modo))
    return saida


LETRAS_DE_PINGO = frozenset("ijíìîïĳ")
"""O que o classificador tem de ler no pedaço da haste, com o pingo, para o corte de `cortar_pelo_pingo` valer."""

FAIXA_DA_HASTE = (0.15, 0.85)
"""Que fatia da altura de x, contada da linha de base, mede a haste em `cortar_pelo_pingo`.

**O pé fica de fora porque é ele que cola**: no `Excelling` a serifa do `h` encosta na do `i` na linha de base, e
acima dela a coluna entre os dois está vazia. O topo fica de fora pelo mesmo motivo do outro lado (o braço do `h`)."""

HASTE_CHEIA = 0.8
"""Que fração da faixa uma coluna tem de ter de tinta para ser haste."""

PINGO_ENGOLIDO = True
"""Se `cortar_pingo_engolido` corta. `False` volta à leitura de antes de 2026-12-26."""

CONFIANCA_DO_I = 0.75
"""O que o classificador tem de dar ao pedaço com o pingo. O `ó` de `após` cortado ao meio dá 0,44, e o `ij` holandês 0,46."""

CONFIANCA_DO_LADO = 0.35
"""O mínimo para a letra ao lado. O `N` de `NP)` com um cisco em cima, cortado ao meio, dá `a` com 0,28."""

CERTEZA_DO_SINAL = 0.9
"""Daqui para cima, a caixa lida inteira como letra de acento ou de pingo é essa letra, e o sinal é dela: o `á` dá 0,99, o
`j`, 0,99, e o `wi` lido `é`, 0,5. O `u` acentuado não tem piso: a haste dele, com o acento, passa por `i` (`Moscú`)."""

ALTURA_DO_I = 1.4
"""A altura do `i` com o pingo, em alturas de x (1,36 a 1,55 no `Excelling`).

**Serve à folha em que a mediana não é a altura de x.** Na 164 do `Excelling`, cheia de lance, ela é a da maiúscula (29 px
contra 22), e o `li` de `life`, de 30 px, parecia letra comum."""

LADO_DE_LETRA = 0.25
"""A largura mínima da letra ao lado, em alturas de x. Menos que isso é a serifa do próprio `i` (0,05 a 0,19)."""


HASTE_COLADA = True
"""A reversão de `haste_colada`."""

PARES_DE_HASTE = {
    **{(haste, "a"): "la" for haste in "l1I]|."},
    **{(haste, "n"): "in" for haste in "ij"},
    **{("t", letra): f"t{letra}" for letra in "aeu"},
}
"""`(haste, letra baixa)` -> o par. **A haste sem serifa em cima não tem classe certa**: esticada, é `]`, `1` ou `.`."""

LADO_DO_PAR = 1.2
"""Largura e altura mínimas da caixa, em alturas de x. O `h` de verdade mede de 0,8 a 1,2 de largura, e o `la`, de 1,26 a 1,67."""

LARGURA_DO_PAR = 2.2
"""O teto: daí para cima são três letras (`kne`, `thr`)."""

FAIXA_DO_VAO = (0.2, 0.75)
"""Onde fica o vão depois da haste, em alturas de x a partir da esquerda. A barriga do `a`, onde `vale` cortava, vem depois."""

TINTA_DO_VAO = 0.12
"""Fração da altura com tinta na coluna do vão: a serifa que cola tem de 0,03 a 0,10."""

CERTEZA_DA_LETRA = 0.95
"""O que o classificador tem de dar à letra baixa. Nos 46 pares de 96 folhas ele dá de 0,96 a 1,00."""

M_ALTO = True
"""A reversão de `m_alto`: `me` por `the`, `omer` por `other`."""

PARES_DO_M_ALTO = {"th": "th", "fh": "th", "rp": "rp", "tu": "tu", "ta": "ta"}
"""O que os pedaços têm de dizer. O `t` borrado sai `f`, e `fh` não é par de letras de palavra nenhuma daqui."""

ALTURA_DO_M_ALTO = 1.15
"""Em alturas-de-x. O `m` inteiro tem 1,0; o `th` colado, de 1,4 a 1,7."""

CERTEZA_DO_M_ALTO = 0.6
"""Probabilidade mínima do pior pedaço. Baixa porque a altura já nega o `m`: o de verdade que é alto, por trazer o pingo do
`i` vizinho, sai `m` ou `tn` dos pedaços, e nunca um destes pares (2026-12-26, 202 caixas em 96 folhas)."""

ACENTO_LARGO = True
"""A reversão de `acento_largo`: `niát` por `nicht`, `noó` por `noch`."""

LARGURA_DO_ACENTO_LARGO = (1.5, 2.4)
"""Em alturas-de-x. Em 98 folhas de 13 livros a letra acentuada de verdade vai até 1,27, e o `ch` colado, de 1,53 a 2,15.
Entre os dois só há o `Iá''ufer` (`Läufer`), que não é par nenhum daqui. Acima de 2,4 é resto de diagrama."""

ALTURA_DO_ACENTO_LARGO = (1.2, 1.75)
"""Em alturas-de-x: a haste do `h`."""

PARES_DO_ACENTO = {"ch": "ch", "eh": "eh", "éh": "eh"}

CERTEZA_DO_H = 0.2
"""Para `ch` e `eh`. Baixa porque a largura já nega a letra acentuada: em 98 folhas foram 191 trocas, nenhuma em palavra que
estivesse certa."""

PAR_LARGO = True
"""A reversão de `par_largo`: `nac6` por `nach`, `shodd` por `should`."""

LARGURA_DO_PAR_LARGO = (1.4, 2.4)
"""Em alturas-de-x. O `d` tem até 1,1, e o `+`, até 1,5."""

CERTEZA_DO_CH = 0.7
"""Do pior pedaço. Em 170 folhas de 19 livros o `ch` impresso dá de 0,75 a 0,99, e lance nenhum dá `ch` (2026-12-26)."""

CABEM_TRES = (1.8, 0.6)
"""Acima desta largura cabem três letras (`fatal`, que saía `faul`), e o par do dicionário precisa desta certeza."""


ALGARISMO_LARGO = True
"""A reversão de `algarismo_largo`: `Kampf6` por `Kampfes`, `Schwaf2` por `Schwarz`, `g6Verteidigung` por `g6-Verteidigung`."""

ALTURA_DE_ALGARISMO = 1.2
"""Em alturas-de-x. O algarismo começa em 1,24; o par lido `6` ou `f3` tem de 1,0 a 1,14."""

LARGURA_DO_PAR_BAIXO = (1.15, 2.4)
"""Em alturas-de-x. O algarismo baixo, de estilo antigo, vai até 1,0."""

CERTEZA_DO_PAR_BAIXO = 0.7
"""Do pior pedaço, para o par que não forma palavra conhecida."""

PARES_ALTOS = {"fz": "tz", "tz": "tz", "bs": "bs"}
"""O par alto que cai numa casa, `f2` ou `b6`, e o que se escreve: na letra sem serifa o `t` sai `f` (`Fortsetzung`)."""

CERTEZA_DO_PAR_ALTO = 0.8
"""Do `bs` que não forma palavra conhecida. O `tz` não tem: nenhuma casa se parte em `f` e `z`."""

ALTURA_DOS_OUTROS = 0.9
"""Fração da altura mediana dos algarismos da linha a partir da qual a caixa tem a altura deles, e não é baixa."""

PALAVRA_LONGA = 5
"""Letras da palavra conhecida que basta por si, quando os outros algarismos da linha desmentem a altura."""

_LANCE = re.compile(r"[A-Za-z]?[a-h]?x?[a-h][1-8]")

HIFEN = (1.3, 1.65)
"""Largura, em alturas-de-x, do algarismo com o hífen encostado: ele só tem de 0,85 a 1,0."""


def _apertar(binaria: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> Caixa | None:
    """A caixa justa à tinta dentro do retângulo, ou `None` se não houver tinta."""
    recorte = binaria[y1:y2, x1:x2]
    ys, xs = np.nonzero(recorte)
    if not len(xs):
        return None
    return Caixa(x1 + int(xs.min()), y1 + int(ys.min()), x1 + int(xs.max()) + 1, y1 + int(ys.max()) + 1)


def cortar_pelo_pingo(
    binaria: np.ndarray,
    caixas: Sequence[Caixa],
    *,
    escala: int,
    ler: Callable[[Sequence[Caixa]], list[tuple[str, float]]],
) -> list[Caixa]:
    """O `i` colado à letra vizinha pela serifa, separado no ponto que o pingo dele aponta.

    **O pingo é a prova de que há um `i` ali, e diz onde** (2026-12-13). No `Excelling at Chess Calculation` a
    serifa cola o `i` ao vizinho -- `hi`, `di`, `il` saem num contorno só, 30-34 px de largura contra 20 de altura
    de x. O pingo cai **dentro** da caixa colada (o `h` tem haste alta), `unir_pingos` não o vê como pingo de
    ninguém, o classificador lê o par como `h`, e o pingo sai apóstrofo: `this` vira `th's`, `White` `Wh'te`,
    `did` `d'd` -- 140 palavras em 13 folhas medidas. `separar` não ajuda: a caixa não passa de
    `LARGURA_SUSPEITA`, e o vale dele é de uma coluna só.

    Para cada pingo solto sobre uma caixa mais larga que uma haste: acha a haste sob o pingo na faixa do meio da
    altura de x (`FAIXA_DA_HASTE`, sem o pé que cola), corta no vale de cada lado em que sobra letra, e junta o
    pingo ao pedaço do meio. **O árbitro é o próprio classificador, e a pergunta é estreita**: o pedaço com o
    pingo tem de ser lido como `i` ou `j` (`LETRAS_DE_PINGO`). Sem isso nada muda.
    """
    if not caixas or escala <= 0:
        return list(caixas)
    lista = list(caixas)
    mediana = altura_de_letra(lista, escala=escala)
    piso_de_letra = CAIXA_CURTA * mediana
    vao_maximo = VAO_MAXIMO_DO_PINGO * mediana
    pingos = [
        i for i, c in enumerate(lista) if c.altura < piso_de_letra and c.altura <= 0.5 * mediana and c.largura <= 0.5 * mediana
    ]
    trocas: dict[int, list[Caixa]] = {}
    usados: set[int] = set()
    letras = [i for i, c in enumerate(lista) if c.altura >= piso_de_letra]
    x1, x2, y2 = np.array([(lista[i].x1, lista[i].x2, lista[i].y2) for i in letras], dtype=float).reshape(-1, 3).T
    larga = x2 - x1 >= 0.7 * mediana
    for i_pingo in pingos:
        pingo = lista[i_pingo]
        centro = (pingo.x1 + pingo.x2) // 2
        # O pingo fica logo acima da altura de x da base -- e não na linha de base de outra linha, que é
        # onde a vírgula e o ponto final da linha de cima caem. Em vetor, e não num laço: num scan sujo são milhares
        # de ciscos contra milhares de letras.
        sob = (x1 <= centro) & (centro < x2) & (y2 - mediana - vao_maximo <= pingo.y2) & (pingo.y2 <= y2 - 0.5 * mediana)
        for i_base in (letras[k] for k in np.flatnonzero(sob & larga)):
            if i_base in trocas:
                continue
            if _apoiado_numa_linha(pingo, x1, x2, y2, mediana):
                break
            base = lista[i_base]
            pedacos = _pedacos_pelo_pingo(binaria, base, pingo, mediana)
            if pedacos is None:
                continue
            meio = pedacos[1]
            lido = ler([meio])
            if not lido or lido[0][0] not in LETRAS_DE_PINGO:
                continue
            trocas[i_base] = [p for p in pedacos if p is not None]
            usados.add(i_pingo)
            break
    if not trocas:
        return lista
    saida: list[Caixa] = []
    for i, caixa in enumerate(lista):
        if i in usados:
            continue
        saida.extend(trocas.get(i, [caixa]))
    return saida


def cortar_pingo_engolido(
    binaria: np.ndarray,
    caixas: Sequence[Caixa],
    *,
    escala: int,
    ler: Callable[[Sequence[Caixa]], list[tuple[str, float]]],
) -> list[Caixa]:
    """O mesmo corte de `cortar_pelo_pingo`, para o pingo que já veio **dentro** da caixa colada (2026-12-26).

    `unir_pingos` dá o pingo à caixa debaixo dele, e quando essa caixa é um par (`in`, `ti`, `li`) o pingo deixa de
    estar solto. O par chega inteiro ao classificador, que lê `m`, `fi`, `h`: `life` vira `hfe`, `possibilities`
    `possibihfies`. São umas 440 caixas em 96 folhas de 14 livros, quase todas do `Excelling at Chess Calculation`.

    O pingo aqui é um componente solto da tinta da caixa, pequeno e acima da altura de x. **Um só**: dois são o trema.
    O corte vale quando o pedaço do pingo é lido `i` ou `j` com `CONFIANCA_DO_I`, e o que sobra dos lados, letra. O `i`
    do lado, que não tem pingo, só conta com a mesma confiança, e se o classificador estiver mais certo dele do que da caixa inteira.
    """
    if not PINGO_ENGOLIDO or not caixas or escala <= 0:
        return list(caixas)
    da_folha = altura_de_letra(list(caixas), escala=escala)
    saida: list[Caixa] = []
    for caixa in caixas:
        mediana = da_folha if caixa.altura >= 1.1 * da_folha else int(round(caixa.altura / ALTURA_DO_I))
        pingo = _pingo_de_dentro(binaria, caixa, mediana)
        cortada = _pedacos_pelo_pingo(binaria, caixa, pingo, mediana) if pingo is not None else None
        if cortada is None:
            saida.append(caixa)
            continue
        esquerda, meio, direita = cortada
        lados = [lado for lado in (esquerda, direita) if lado is not None]
        if any(lado.largura < LADO_DE_LETRA * mediana for lado in lados):
            saida.append(caixa)
            continue
        inteira, *partes = ler([caixa, *(pedaco for pedaco in cortada if pedaco is not None)])
        if _vale_o_corte(inteira, partes, i_meio=int(esquerda is not None)):
            saida.extend(pedaco for pedaco in cortada if pedaco is not None)
        else:
            saida.append(caixa)
    return saida


def _vale_o_corte(inteira: tuple[str, float], partes: Sequence[tuple[str, float]], *, i_meio: int) -> bool:
    """A leitura das partes desmente a da caixa inteira? `i_meio` é a parte do pingo. Ver `cortar_pingo_engolido`.

    **Se as duas dizem o mesmo, fica a caixa**: a classe `ri` do modelo já lê o par, e cortar só mudaria as medidas da
    linha -- no Karpov, `Smyslov` perdia a maiúscula por causa de um `ri` certo na mesma linha.
    """
    letra, certeza = inteira
    if "".join(lido for lido, _ in partes) == letra:
        return False
    base = unicodedata.normalize("NFD", letra)
    acentuada = base != letra
    if (acentuada and base[0] in "uU") or (certeza >= CERTEZA_DO_SINAL and (acentuada or letra in LETRAS_DE_PINGO)):
        return False
    for i, (lido, conf) in enumerate(partes):
        de_pingo = lido in LETRAS_DE_PINGO
        if i == i_meio:
            aceita = de_pingo and conf >= CONFIANCA_DO_I
        elif de_pingo:
            aceita = conf >= CONFIANCA_DO_I and conf > certeza
        else:
            aceita = lido.isalpha() and conf >= CONFIANCA_DO_LADO
        if not aceita:
            return False
    return True


def _pingo_de_dentro(binaria: np.ndarray, caixa: Caixa, mediana: int) -> Caixa | None:
    """O único componente da caixa com tamanho e altura de pingo, ou `None` se não há nenhum ou há mais de um."""
    if caixa.altura > 2.2 * mediana or mediana < 8 or not 0.55 * mediana <= caixa.largura <= 3 * mediana:
        return None
    tinta = (caixa.recortar(binaria) > 0).astype(np.uint8)
    _n, _rotulos, medidas, _centros = cv2.connectedComponentsWithStats(tinta, connectivity=8)
    teto = caixa.altura - 0.85 * mediana
    pingos = [
        (int(x), int(y), int(largura), int(altura))
        for x, y, largura, altura, area in medidas[1:]
        if max(largura, altura) <= 0.5 * mediana and y + altura <= teto and area >= 4
    ]
    if len(pingos) != 1:
        return None
    x, y, largura, altura = pingos[0]
    return Caixa(caixa.x1 + x, caixa.y1 + y, caixa.x1 + x + largura, caixa.y1 + y + altura)


def _apoiado_numa_linha(pingo: Caixa, x1: np.ndarray, x2: np.ndarray, y2: np.ndarray, mediana: int) -> bool:
    """O ponto tem letra ao lado com o pé na altura dele? Então é pontuação na linha de base, e não pingo.

    O pingo do `i` flutua: a letra mais próxima dele na linha termina meia altura de x abaixo. O ponto final e a
    vírgula pousam onde a letra vizinha pousa. Os vetores são os lados e o pé das letras da folha.
    """
    perto = 0.6 * mediana
    ao_lado = (x1 <= pingo.x2 + perto) & (x2 >= pingo.x1 - perto)
    no_pe = (pingo.y1 - 0.15 * mediana <= y2) & (y2 <= pingo.y2 + 0.3 * mediana)
    return bool((ao_lado & no_pe).any())


def _pedacos_pelo_pingo(
    binaria: np.ndarray, base: Caixa, pingo: Caixa, mediana: int
) -> tuple[Caixa | None, Caixa, Caixa | None] | None:
    """`(esquerda, haste com o pingo, direita)`, ou `None` quando não há haste sob o pingo ou nada a cortar."""
    baixo = base.y2 - int(round(FAIXA_DA_HASTE[0] * mediana))
    alto = base.y2 - int(round(FAIXA_DA_HASTE[1] * mediana))
    if baixo - alto < 3:
        return None
    faixa = binaria[alto:baixo, base.x1 : base.x2] > 0
    coluna = faixa.sum(axis=0)
    cheia = coluna >= HASTE_CHEIA * (baixo - alto)
    centro = (pingo.x1 + pingo.x2) // 2 - base.x1
    alcance = max(2, int(round(0.25 * mediana)))
    perto = [x for x in range(max(0, centro - alcance), min(len(coluna), centro + alcance + 1)) if cheia[x]]
    if not perto:
        return None
    x = min(perto, key=lambda c: abs(c - centro))
    s1 = s2 = x
    while s1 > 0 and cheia[s1 - 1]:
        s1 -= 1
    while s2 < len(coluna) - 1 and cheia[s2 + 1]:
        s2 += 1
    if s2 - s1 + 1 > 0.4 * mediana:
        return None
    sobra = 0.25 * mediana
    vazio = 0.25 * (baixo - alto)

    def vale(de: int, ate: int) -> int | None:
        if ate <= de:
            return None
        trecho = coluna[de:ate]
        minimo = int(trecho.min())
        if minimo > vazio:
            return None
        zeros = [de + k for k, v in enumerate(trecho) if v == minimo]
        return zeros[len(zeros) // 2]

    corte_esq = vale(max(1, s1 - int(0.5 * mediana)), s1) if s1 >= sobra else None
    corte_dir = vale(s2 + 1, min(len(coluna) - 1, s2 + 1 + int(0.5 * mediana))) if len(coluna) - 1 - s2 >= sobra else None
    if corte_esq is None and corte_dir is None:
        return None
    x_esq = base.x1 + (corte_esq if corte_esq is not None else 0)
    x_dir = base.x1 + (corte_dir + 1 if corte_dir is not None else len(coluna))
    esquerda = _apertar(binaria, base.x1, base.y1, x_esq, base.y2) if corte_esq is not None else None
    direita = _apertar(binaria, x_dir, base.y1, base.x2, base.y2) if corte_dir is not None else None
    haste = _apertar(binaria, x_esq, base.y1, x_dir, base.y2)
    if haste is None:
        return None
    meio = Caixa(min(haste.x1, pingo.x1), min(haste.y1, pingo.y1), max(haste.x2, pingo.x2), max(haste.y2, pingo.y2))
    return esquerda, meio, direita


def haste_colada(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float,
) -> list[tuple[str, float]]:
    """`la`, `ta`, `tu` ou `in` no lugar da letra larga que o par colado parecia: `Bhck`, `smdy`, `agamst` (2026-12-26).

    A haste e a letra baixa coladas pela serifa do pé, esticadas para 32x32, são um `h` ou um `m`. `por_lexico` não as
    separa: o corte dele é a coluna de menos tinta do miolo, que é a barriga do `a`. Aqui o corte é o primeiro vão
    **depois da haste**, e a prova é tripla: a caixa é alta e larga demais para uma letra, a esquerda tem a altura da
    haste e a direita a de x, e a direita sozinha é lida com `CERTEZA_DA_LETRA`. O `h` de verdade cortado ali não dá
    `a` nem `n`. O `in` é o do pingo que encostou na haste, que `cortar_pingo_engolido` não vê.

    O resultado fica numa caixa só, como a ligadura.
    """
    saida = list(lidos)
    if not HASTE_COLADA or xh <= 0 or len(lidos) != len(caixas):
        return saida
    achados: list[int] = []
    pedacos: list[Caixa] = []
    for k, caixa in enumerate(caixas):
        par = _haste_e_letra(binaria, caixa, xh)
        if par is not None:
            achados.append(k)
            pedacos.extend(par)
    lidas = ler_pedacos(pedacos) if pedacos else []
    if len(lidas) != len(pedacos):
        return saida
    for k, haste, letra in zip(achados, lidas[::2], lidas[1::2], strict=True):
        par_lido = PARES_DE_HASTE.get((haste[0][0], letra[0][0]))
        if par_lido is not None and letra[0][1] >= CERTEZA_DA_LETRA:
            saida[k] = (par_lido, min(haste[0][1], letra[0][1]))
    return saida


def _haste_e_letra(binaria: np.ndarray, caixa: Caixa, xh: float) -> tuple[Caixa, Caixa] | None:
    """A caixa cortada no primeiro vão depois da haste, ou `None` se os pedaços não têm altura de haste e de letra baixa."""
    if caixa.altura < LADO_DO_PAR * xh or not LADO_DO_PAR * xh <= caixa.largura <= LARGURA_DO_PAR * xh:
        return None
    coluna = (caixa.recortar(binaria) > 0).sum(axis=0)
    de = max(1, int(FAIXA_DO_VAO[0] * xh))
    trecho = coluna[de : int(FAIXA_DO_VAO[1] * xh)]
    if not trecho.size or trecho.min() > TINTA_DO_VAO * caixa.altura:
        return None
    corte = caixa.x1 + de + int(trecho.argmin())
    haste = _apertar(binaria, caixa.x1, caixa.y1, corte, caixa.y2)
    letra = _apertar(binaria, corte, caixa.y1, caixa.x2, caixa.y2)
    if haste is None or letra is None or haste.altura < LADO_DO_PAR * xh or letra.altura >= LADO_DO_PAR * xh:
        return None
    return haste, letra


def m_alto(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float,
) -> list[tuple[str, float]]:
    """`th` no lugar do `m` alto demais: `me` por `the`, `omer` por `other`, `wim` por `with` (2026-12-26).

    O `th` colado, esticado para 32x32, é um `m`, e o dicionário não o acusa: `me`, `mat`, `men` e `mere` existem. Quem
    acusa é a altura, que o `m` não tem. Cortada em cada vale (`figurina_em_palavra.leituras_da_caixa`), a caixa só muda
    quando a melhor leitura dos pedaços é um par de `PARES_DO_M_ALTO`. O `+` colado a uma minúscula é o mesmo `th`
    (`+is`). O resultado fica numa caixa só, como a ligadura.
    """
    saida = list(lidos)
    if not M_ALTO or xh <= 0 or len(lidos) != len(caixas):
        return saida

    from .figurina_em_palavra import leituras_da_caixa

    for k, (char, _) in enumerate(lidos):
        caixa = caixas[k]
        if char not in ("m", "+") or caixa.altura < ALTURA_DO_M_ALTO * xh:
            continue
        if char == "+" and not _abre_minuscula(lidos, caixas, k, xh):
            continue
        leituras = leituras_da_caixa(caixa, binaria, ler_pedacos, xh=xh, abre_a_palavra=False)
        if leituras and leituras[0][0] >= CERTEZA_DO_M_ALTO and leituras[0][1] in PARES_DO_M_ALTO:
            saida[k] = (PARES_DO_M_ALTO[leituras[0][1]], leituras[0][0])
    return saida


def acento_largo(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float,
) -> list[tuple[str, float]]:
    """`ch` no lugar da letra acentuada larga demais: `niát` por `nicht`, `noó` por `noch`, `stáende` por `stehende` (2026-12-26).

    O `ch` colado, esticado para 32x32, é um `á`: a haste do `h` faz o acento. A largura desmente, porque letra acentuada
    nenhuma tem 1,5 altura-de-x. A caixa é cortada em cada vale; valem `ch` e `eh`, ou então duas letras quase certas
    (`Capálanca` -> `Capablanca`). Quando os pedaços não dizem nada, `ch` só entra se a palavra passar a existir.
    O resultado fica numa caixa só, como a ligadura.
    """
    saida = list(lidos)
    if not ACENTO_LARGO or xh <= 0 or len(lidos) != len(caixas):
        return saida
    largos = [k for k, (char, _) in enumerate(lidos) if _acentuada(char) and _larga_demais(caixas[k], xh)]
    if not largos:
        return saida

    from .dicionario import palavras
    from .figurina_em_palavra import leituras_da_caixa
    from .palavras_curtas import conhecida_ou_curta

    for inicio, fim in palavras(caixas, lidos):
        for k in (k for k in largos if inicio <= k < fim):
            leituras = leituras_da_caixa(caixas[k], binaria, ler_pedacos, xh=xh, abre_a_palavra=False)
            prob, par = next(((p, PARES_DO_ACENTO[t]) for p, t in leituras if t in PARES_DO_ACENTO), (0.0, ""))
            if prob >= CERTEZA_DO_H:
                saida[k] = (par, prob)
            elif leituras and leituras[0][0] >= CERTEZA_DA_LETRA and len(leituras[0][1]) <= 2 and leituras[0][1].isascii():
                saida[k] = (leituras[0][1], leituras[0][0])
            elif conhecida_ou_curta("".join("ch" if n == k else saida[n][0] for n in range(inicio, fim)), lexico):
                saida[k] = ("ch", lidos[k][1])
    return saida


def par_largo(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float,
) -> list[tuple[str, float]]:
    """O par colado que sai `d`, `+` ou casa: `nac6`, `nid` por `nicht`, `s+on` por `schon`, `shodd` por `should` (2026-12-26).

    É o irmão de `acento_largo` para as outras classes em que o par cai. A casa (`c6`, `f3`) é uma classe só, e larga de
    verdade: quem a separa do `ch` são os pedaços, que no lance não dizem `ch`. Os outros pares só entram na palavra de
    letras que passa a existir com eles. O resultado fica numa caixa só, como a ligadura.
    """
    saida = list(lidos)
    if not PAR_LARGO or xh <= 0 or len(lidos) != len(caixas):
        return saida
    largos = [k for k, (char, _) in enumerate(lidos) if _par_possivel(char) and _larga_demais(caixas[k], xh, LARGURA_DO_PAR_LARGO)]
    if not largos:
        return saida

    from .dicionario import palavras
    from .figurina_em_palavra import leituras_da_caixa
    from .palavras_curtas import conhecida_ou_curta

    for inicio, fim in palavras(caixas, lidos):
        for k in (k for k in largos if inicio <= k < fim):
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            if not any(c.islower() for c in antes[-1:] + depois[:1]) and not antes[-1:].isupper():
                continue
            leituras = leituras_da_caixa(caixas[k], binaria, ler_pedacos, xh=xh, abre_a_palavra=False)
            prob = max((p for p, t in leituras if t == "ch"), default=0.0)
            if prob >= CERTEZA_DO_CH:
                saida[k] = ("ch", prob)
                continue
            letras = sum(c.isalpha() for c in antes + depois)
            if letras < 2 or any(c.isdigit() for c in antes + depois) or conhecida_ou_curta(f"{antes}{lidos[k][0]}{depois}", lexico):
                continue
            if len(lidos[k][0]) == 2 and len(antes) <= 2 and not depois[:1].isalpha():  # `Tae1`, `Sbd7`
                continue
            minimo = CABEM_TRES[1] if caixas[k].largura > CABEM_TRES[0] * xh else 0.0
            for prob, par in leituras:
                if prob >= minimo and len(par) == 2 and par.isascii() and par.isalpha() and conhecida_ou_curta(f"{antes}{par}{depois}", lexico):
                    saida[k] = (par, prob)
                    break
    return saida


def algarismo_largo(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float,
) -> list[tuple[str, float]]:
    """O algarismo ou a casa que é larga demais, ou baixa demais, para ser isso (2026-12-26, *Gunderam* e *Pachman*).

    **Baixa**: nenhum algarismo tem a altura da minúscula com mais que a largura dela. São duas letras (`Kampf6` por
    `Kampfes`, `Springef3` por `Springers`, `mak6` por `makes`), e os pedaços dizem quais. **Alta**: o `tz` e o `bs`
    numa palavra (`Besif2`, `Ab6piel`), e o algarismo com o hífen encostado (`g6Verteidigung`), que se vê na imagem. O
    resultado fica numa caixa só, como a ligadura.

    A linha só de lances não tem minúscula que dê a altura-de-x certa, e nela `Sc6` parecia baixo: ali os outros
    algarismos dizem a altura. E o que tem forma de lance só troca por palavra conhecida.
    """
    saida = list(lidos)
    if not ALGARISMO_LARGO or xh <= 0 or len(lidos) != len(caixas):
        return saida
    piso, teto = (v * xh for v in LARGURA_DO_PAR_BAIXO)
    largos = [k for k, (char, _) in enumerate(lidos) if _termina_em_algarismo(char) and piso <= caixas[k].largura <= teto]
    if not largos:
        return saida

    from .dicionario import palavras
    from .figurina_em_palavra import leituras_da_caixa
    from .palavras_curtas import conhecida_ou_curta

    algarismos = [c.altura for (char, _), c in zip(lidos, caixas, strict=True) if len(char) == 1 and char.isdigit() and c.largura < piso]
    limite = min(ALTURA_DE_ALGARISMO * xh, ALTURA_DOS_OUTROS * float(np.median(algarismos)) if algarismos else np.inf)
    for inicio, fim in palavras(caixas, lidos):
        for k in (k for k in largos if inicio <= k < fim):
            char = saida[k][0]
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            baixa = caixas[k].altura <= ALTURA_DE_ALGARISMO * xh
            certeza_da_altura = caixas[k].altura <= limite
            lance = _LANCE.fullmatch(antes + char) is not None and not depois[:1].isalpha()
            if not baixa and _hifen_encostado(antes, char, depois, caixas[k], binaria, xh):
                saida[k] = (f"{char}-", saida[k][1])
                continue
            if not baixa and not _dentro_de_palavra(antes, char, depois):
                continue
            for prob, par in leituras_da_caixa(caixas[k], binaria, ler_pedacos, xh=xh, abre_a_palavra=False):
                if len(par) != 2 or not (par.isascii() and par.isalpha() and par.islower()):
                    continue
                novo = par if baixa else PARES_ALTOS.get(par)
                if novo == "tz" and conhecida_ou_curta(f"{antes}fz{depois}", lexico):
                    novo = "fz"  # `aufziehen`
                if novo is None:
                    continue
                if baixa:
                    # O `x` é a captura: `:4f3`, no *Bachmann*, saía `:xcf3`. E lance nenhum se parte em `ch`.
                    por_si = prob >= CERTEZA_DO_PAR_BAIXO and (novo == "ch" or (certeza_da_altura and not lance and "x" not in novo))
                    pode_existir = certeza_da_altura or (not lance and len(antes + novo + depois) >= PALAVRA_LONGA)
                else:
                    por_si, pode_existir = prob >= CERTEZA_DO_PAR_ALTO or novo == "tz", True
                if por_si or (pode_existir and conhecida_ou_curta(f"{antes}{novo}{depois}", lexico)):
                    saida[k] = (novo, prob)
                    break
    return saida


def _termina_em_algarismo(char: str) -> bool:
    return char[-1:].isdigit() and char.isascii()


def _dentro_de_palavra(antes: str, char: str, depois: str) -> bool:
    """É uma casa entre letras de prosa? `Ab6piel` e `Besif2` são; `Lb6` e `Tef2` não."""
    letras = antes + depois
    return len(char) == 2 and letras.isalpha() and len(letras) >= 3 and (len(antes) >= 3 or (antes != "" and depois != ""))


def _hifen_encostado(antes: str, char: str, depois: str, caixa: Caixa, binaria: np.ndarray, xh: float) -> bool:
    """`g6-Verteidigung`: o algarismo depois da coluna e antes da maiúscula, com um traço no terço da direita?"""
    if len(char) != 1 or antes[-1:] not in tuple("abcdefgh") or not depois[:1].isupper():
        return False
    if not HIFEN[0] * xh <= caixa.largura <= HIFEN[1] * xh:
        return False
    ponta = caixa.recortar(binaria)[:, -max(2, round(0.2 * caixa.largura)) :] > 0
    linhas = np.flatnonzero(ponta.any(axis=1))
    if not len(linhas):
        return False
    return bool(linhas[-1] - linhas[0] + 1 <= 0.3 * caixa.altura and 0.35 * caixa.altura <= linhas.mean() <= 0.85 * caixa.altura)


def _par_possivel(char: str) -> bool:
    """`d`, `+`, ou a classe que é uma casa."""
    return char in ("d", "+") or (len(char) == 2 and char[0] in "abcdefgh" and char[1] in "12345678")


def _acentuada(char: str) -> bool:
    return len(char) == 1 and char.islower() and unicodedata.decomposition(char) != ""


def _larga_demais(caixa: Caixa, xh: float, largura: tuple[float, float] = LARGURA_DO_ACENTO_LARGO) -> bool:
    return (
        largura[0] * xh <= caixa.largura <= largura[1] * xh
        and ALTURA_DO_ACENTO_LARGO[0] * xh <= caixa.altura <= ALTURA_DO_ACENTO_LARGO[1] * xh
    )


def _abre_minuscula(lidos: Sequence[tuple[str, float]], caixas: Sequence[Caixa], k: int, xh: float) -> bool:
    """A caixa seguinte é uma minúscula encostada? O `+` do xeque tem espaço ou pontuação depois."""
    if k + 1 >= len(caixas) or not lidos[k + 1][0].islower():
        return False
    return 0 <= caixas[k + 1].x1 - caixas[k].x2 + 0.2 * xh <= 0.5 * xh


def _apertada(binaria: np.ndarray, caixa: Caixa) -> Caixa:
    """A caixa do pedaço, com a altura da tinta dele: o `u` do `tu` não tem a altura do `t`."""
    recorte = caixa.recortar(binaria)
    linhas = np.nonzero((recorte > 0).any(axis=1))[0] if recorte.size else np.zeros(0, dtype=int)
    if linhas.size == 0:
        return caixa
    return Caixa(caixa.x1, caixa.y1 + int(linhas[0]), caixa.x2, caixa.y1 + int(linhas[-1]) + 1)


def por_lexico(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    sem_nomes: frozenset[str],
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float,
) -> list[tuple[str, float]]:
    """O dicionário, e não a confiança, arbitra o corte da palavra que não existe (S-732).

    `GANHO_MINIMO` compara médias de confiança, que saturam perto de 1: `tu` colado é recusado por 0,007.
    Com o léxico no lugar dela, em 13 folhas do Dvoretsky: 7 resgates certos de 8. O oitavo é `]!]ZWang`, e
    é por isso que aqui **os pedaços têm de ser letras**. Medido nas 27 folhas dos 5 livros aprovados, é a
    família que restava na `letra trocada` de *Minhas 60* (Calibri): `rr`->`f7`, `is`->`fx`, `tr`->`P`,
    `us`->`Th`, e `tu`, `ti`, `rn`->`m`.

    Só examina palavra que não existe e não tem peso de notação, então o custo é por palavra errada, e
    `ler_pedacos` lê os dois pedaços de uma caixa de cada vez, devolvendo os dois melhores de cada um. O
    resultado fica numa caixa só, com dois caracteres, como uma ligadura: não muda quantas caixas há.

    **Ambiguidade não corrige**: duas leituras diferentes que existem, e a caixa fica. E o `w` e o `v` não
    entram: a memória do projeto registra `pawns`->`paM(ns`, e `few` e `movem` iam pelo mesmo caminho. A
    maiúscula só vale na primeira posição da palavra: `moNIem` e `feNN` não são palavra de ninguém.
    """
    from .dicionario import palavras
    from .notacao import peso_de_notacao
    from .palavras_curtas import conhecida_ou_curta

    saida = list(lidos)
    if not POR_LEXICO or not lexico or not lidos or xh <= 0 or len(lidos) != len(caixas):
        return saida

    for inicio, fim in palavras(caixas, lidos):
        chars = [c for c, _ in lidos[inicio:fim]]
        palavra = "".join(chars)
        if conhecida_ou_curta(palavra, lexico) or peso_de_notacao(palavra) > 0:
            continue
        suspeitos = _suspeitos(chars, caixas[inicio:fim], xh)
        achadas: dict[str, tuple[int, str]] = {}
        for k in suspeitos:
            for par in _pares_de_letras(caixas[inicio + k], binaria, ler_pedacos, xh=xh, abre_a_palavra=k == 0):
                nova = "".join([*chars[:k], par, *chars[k + 1 :]])
                longa = len(nova.strip(PONTUACAO_DA_PALAVRA)) >= NOME_MINIMO_DO_CORTE
                if (longa and conhecida_ou_curta(nova, lexico)) or conhecida_ou_curta(nova, sem_nomes):
                    achadas.setdefault(nova.casefold(), (inicio + k, par))
        if len(achadas) == 1:
            k, par = next(iter(achadas.values()))
            saida[k] = (par, lidos[k][1])
    return saida


PONTUACAO_DA_PALAVRA = ".,;:!?()[]'\""


def _suspeitos(chars: Sequence[str], caixas: Sequence[Caixa], xh: float) -> list[int]:
    """As posições da palavra em que a caixa é larga demais para uma letra. Vazio quando a palavra não se examina."""
    nucleo = "".join(chars).strip(PONTUACAO_DA_PALAVRA)
    if len(nucleo) < MIN_LETRAS_DO_EXAME or not any(c.isalpha() for c in nucleo):
        return []
    largas = [
        k
        for k, (c, caixa) in enumerate(zip(chars, caixas, strict=True))
        if c not in "wWvV"
        and caixa.largura / xh >= LARGURA_DO_SUSPEITO
        and caixa.largura / max(1, caixa.altura) >= PROPORCAO_DO_SUSPEITO
    ][:MAX_SUSPEITOS]
    # O dígito só é perdoado na caixa que vai ser relida: `cof7ect` tem a classe `f7`, de lance, numa caixa
    # larga que são dois glifos (`rr`). Fora dela, o dígito é tinta do livro, e a palavra não é palavra.
    fora = "".join(c for k, c in enumerate(chars) if k not in largas)
    return [] if any(ch.isdigit() or ord(ch) >= 0x2190 for ch in fora) else largas


def _pares_de_letras(
    caixa: Caixa,
    binaria: np.ndarray,
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float,
    abre_a_palavra: bool,
) -> Iterator[str]:
    """As leituras da caixa partida no vale, em duas letras e na ordem de confiança: `rn`, `tu`. Só a que abre a palavra
    pode ter maiúscula, e só na primeira letra."""
    from .caixa_alta import AMBIGUAS, caixa_pela_altura

    corte = vale(binaria, caixa)
    if corte is None:
        return
    esquerda = _apertada(binaria, Caixa(caixa.x1, caixa.y1, corte, caixa.y2))
    direita = _apertada(binaria, Caixa(corte, caixa.y1, caixa.x2, caixa.y2))
    melhores = ler_pedacos([esquerda, direita])
    if len(melhores) != 2:
        return

    def letras(lidas: Sequence[tuple[str, float]], pedaco: Caixa) -> list[str]:
        alta = caixa_pela_altura(pedaco.altura, xh)
        return [
            c.lower() if c.lower() in AMBIGUAS and not alta else c for c, _ in lidas if len(c) == 1 and c.isalpha()
        ]

    for a in letras(melhores[0], esquerda):
        for b in letras(melhores[1], direita):
            if not b.isupper() and (abre_a_palavra or not a.isupper()):
                yield a + b


__all__ = [
    "AUTO",
    "FAIXA_DA_HASTE",
    "GANHO_MINIMO",
    "HASTE_COLADA",
    "HASTE_CHEIA",
    "LETRAS_DE_PINGO",
    "Arbitro",
    "Classificador",
    "Eixo",
    "LARGURA_SUSPEITA",
    "MODOS",
    "NUNCA",
    "PADRAO",
    "POR_LEXICO",
    "SEMPRE",
    "acento_largo",
    "algarismo_largo",
    "arbitro_de_confianca",
    "cortar_pelo_pingo",
    "cortar_pingo_engolido",
    "haste_colada",
    "m_alto",
    "partir",
    "por_lexico",
    "separar",
    "vale",
    "vale_no_eixo",
]
