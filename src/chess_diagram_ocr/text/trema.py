"""O trema do alemão: dois pontos em cima da vogal, contados na imagem.

`Kõnig`, `K6nig`, `Lãufer`, `wahrend`, `iber`: em corpo pequeno os dois pontos têm três pixels cada um, o recorte vai
para 32x32, e o modelo os lê como til, como nada ou como a barriga de um `6`. Ele quase não os viu em treino: `ä` tem
15 amostras contra 3.797 de `ã`.

**O dicionário não decide isto, e atrapalha**: a lista em alemão perdeu os tremas (`wahrend`, `konnen` e `moglich` estão
nela; `während`, `können` e `möglich`, não), e `über` lido certo com 0,99 virava `ober`.

**A imagem decide.** Na amostra de 70 folhas de 11 livros, 396 caixas dos cinco em alemão têm em cima dois pontos
soltos, do mesmo tamanho e na mesma altura; nos seis em português, espanhol e francês foram 2, e o til é uma peça só.
Quando a impressão juntou os pontos numa barra, o meio dela é mais claro que as pontas: até 0,62 na barra do trema, e
de 0,67 para cima no circunflexo e no til (`MEIO_DA_BARRA`).

A imagem diz que há trema; **qual das três vogais** é a que o modelo pôs na frente, somando os acentos dela (`6` e `0`
contam para o `o`). Entre duas vogais possíveis, vale a que forma palavra (`wõhrend` é `während`, não `wöhrend`), e soma
baixa só vale assim.
"""

from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np

from .a_redondo import tem_haste
from .boxes import Caixa
from .lexico import conhecida
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

ALTURA = (1.15, 2.1)
"""A caixa com o trema, em alturas-de-x: 1,3 a 1,45 na minúscula, até 2 na maiúscula."""

LARGURA = (0.7, 1.35)
"""Uma letra só. Abaixo ficam o `i` e o `j`; acima, duas letras coladas."""

MEIO_DA_BARRA = 0.62
"""Tinta do meio da barra sobre a da ponta mais clara, no cinza. Trema junto: 0,19 a 0,62; til e circunflexo: 0,67 a 1."""

SOMA_CERTA = 0.3
"""Soma da vogal que dispensa o dicionário."""

SOMA_MINIMA = 0.04
"""Abaixo disto o modelo não viu a vogal, e nem o dicionário a põe."""

ACENTO_DO_DIGITO_SOLTO = 0.2
"""Soma dos `o` acentuados que faz do `6` sem letra ao lado o `ö` de `K ö n i g` espaçado, e não um número com sujeira."""

VOGAIS = {"ä": "aáàâãäåAÁÃÄÅ", "ö": "oóôõöOÓÕÖ60", "ü": "uúüUÚ"}
"""O que conta para cada uma, entre as classes do modelo."""

_Marca = tuple[int, int, int, int]


def _marcas(tinta: np.ndarray) -> tuple[list[_Marca], int]:
    """`(x, y, largura, altura)` das peças soltas no alto, da esquerda para a direita, e quantas peças tem o corpo."""
    altura, largura = tinta.shape
    _n, _rotulos, dados, _centros = cv2.connectedComponentsWithStats((tinta > 0).astype(np.uint8), connectivity=8)
    altas: list[_Marca] = []
    corpo = 0
    for x, y, w, h, area in dados[1:].tolist():
        if y + h <= 0.42 * altura:
            if area >= 3:
                altas.append((x, y, w, h))
        elif area >= 0.05 * altura * largura:
            corpo += 1
    return (sorted(altas), corpo)


def _dois_pontos(marcas: Sequence[_Marca], altura: int, largura: int) -> bool:
    """São dois, do tamanho de um ponto, na mesma linha e afastados?"""
    if len(marcas) != 2:
        return False
    (x1, y1, w1, h1), (x2, y2, w2, h2) = marcas
    mesma_linha = max(abs(y1 - y2), abs(y1 + h1 - y2 - h2)) <= 0.12 * altura
    de_ponto = max(w1, w2) <= min(0.42 * largura, 2.2 * max(h1, h2)) and 0.08 * altura <= min(h1, h2) and max(h1, h2) <= 0.3 * altura
    afastados = 0.2 * largura <= (x2 + w2 / 2) - (x1 + w1 / 2) <= 0.65 * largura
    return mesma_linha and de_ponto and afastados


def _barra_de_pontos(marcas: Sequence[_Marca], cinza: np.ndarray) -> bool:
    """É uma peça só, larga, com o meio claro? São os dois pontos que a impressão juntou."""
    if len(marcas) != 1 or marcas[0][2] < max(6, 0.5 * cinza.shape[1]):
        return False
    x, y, w, h = marcas[0]
    tinta = (255.0 - cinza[y : y + h, x : x + w].astype(float)).mean(axis=0)
    pontas = min(tinta[: w // 2].max(), tinta[w // 2 :].max())
    return bool(tinta[w // 3 : w - w // 3].min() <= MEIO_DA_BARRA * pontas)


def tem_trema(tinta: np.ndarray, cinza: np.ndarray, *, xh: float) -> bool:
    """O recorte apertado de uma caixa é uma letra com dois pontos em cima? `cinza` é escuro na tinta."""
    altura, largura = tinta.shape
    if not (ALTURA[0] * xh <= altura <= ALTURA[1] * xh and LARGURA[0] * xh <= largura <= LARGURA[1] * xh):
        return False
    marcas, corpo = _marcas(tinta)
    return corpo == 1 and (_dois_pontos(marcas, altura, largura) or _barra_de_pontos(marcas, cinza))


def vogal(palavra: str, k: int, somas: dict[str, float], lexico: frozenset[str]) -> str | None:
    """A vogal com trema na posição `k`, ou `None` se nem o modelo nem o dicionário a dizem."""
    melhor = max(somas, key=lambda v: somas[v])
    existem = [v for v, soma in somas.items() if soma >= SOMA_MINIMA and _existe(palavra[:k] + v + palavra[k + 1 :], lexico)]
    # `ware` já escrito com `a`: `wore` também é palavra, e a vogal que está lá fica se o modelo a dá quase igual.
    lida = next((v for v in existem if palavra[k] in VOGAIS[v] and somas[v] >= 0.5 * somas[melhor]), None)
    if lida is not None:
        return lida
    if melhor not in existem and len(existem) == 1:
        return existem[0]
    return melhor if melhor in existem or somas[melhor] >= SOMA_CERTA else None


def _existe(palavra: str, lexico: frozenset[str]) -> bool:
    return conhecida(palavra, lexico) or conhecida_ou_curta(palavra, lexico)


def corrigir(
    lidos: Sequence[tuple[str, float]],
    probs: np.ndarray,
    caixas: Sequence[Caixa],
    idx_to_char: dict[int, str],
    binaria: np.ndarray,
    cinza: np.ndarray,
    lexico: frozenset[str],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """Põe o trema onde a imagem o tem. Não muda a palavra acentuada que já existe (o til partido de `não`), o `â` nem o lance."""
    saida = list(lidos)
    if not LIGADO or not lidos or not xh or len(lidos) != len(caixas):
        return saida

    from .dicionario import palavras
    from .notacao import peso_de_notacao

    acentuados = [i for i, c in idx_to_char.items() if len(c) == 1 and c in "óôõö"]
    colunas = {v: [i for i, c in idx_to_char.items() if len(c) == 1 and c in VOGAIS[v]] for v in VOGAIS}
    for inicio, fim in palavras(caixas, lidos):
        for k in range(inicio, fim):
            caixa = caixas[k]
            if len(saida[k][0]) != 1 or k >= probs.shape[0] or not tem_trema(caixa.recortar(binaria), caixa.recortar(cinza), xh=xh):
                continue
            palavra = "".join(c for c, _ in saida[inicio:fim])
            posicao = sum(len(c) for c, _ in saida[inicio:k])  # `sch6nen`: o `ch` colado é uma caixa só
            atual = saida[k][0]
            if atual == "â" or (atual in "áàãóôõú" and conhecida_ou_curta(palavra, lexico)):
                continue
            if atual.isdigit():
                letras = sum(c.isalpha() for c in palavra)
                # `Rxh6` tem três letras; `M6g1ichkeit` também parece notação, e tem mais.
                lance = 1 <= letras <= 3 and peso_de_notacao(palavra) > 0
                if lance or (letras == 0 and float(probs[k, acentuados].sum()) < ACENTO_DO_DIGITO_SOLTO):
                    continue
            somas = {v: float(probs[k, c].sum()) for v, c in colunas.items()}
            nova = vogal(palavra, posicao, somas, lexico)
            if nova == "ö" and tem_haste(caixa, cinza, xh=xh):  # o `a` de um andar, que o modelo vê como `o`
                nova = "ä"
            if nova is not None:
                saida[k] = (nova.upper() if atual.isupper() else nova, max(max(somas.values()), saida[k][1]))
    return saida


__all__ = ["LIGADO", "MEIO_DA_BARRA", "SOMA_CERTA", "SOMA_MINIMA", "corrigir", "tem_trema", "vogal"]
