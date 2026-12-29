"""Duas letras coladas que o classificador leu como figurina, dentro de uma palavra: `s♔warz`, `♔is`, `whe♔er`.

O `ch` e o `th` colados têm a largura e a altura de uma figurina, e esticados para 32x32 viram `♔`. O `colados.por_lexico`
não os alcança por dois motivos: a palavra com figurina pesa como notação, e ele a pula; e o corte dele é a coluna de
menos tinta, que no `ch` cai **dentro do `h`** -- os pedaços saem `d` e `i`.

## Medido antes de escrever a regra (2026-12-25, 96 folhas de 14 livros)

A figurina de verdade sai com confiança 1,00, com poucas exceções; a das letras coladas, de 0,05 a 0,90. São 165 palavras
no *Excelling*, 89 no *Euwe/Kramer* e 57 no *Pachman*.

## A regra

Só a caixa lida como figurina com confiança baixa, numa palavra que não é lance. Ela é cortada em cada vale do perfil, e
não só no mais fundo, e cada pedaço é relido. Entre as leituras em que **todo pedaço é letra**, ganha a que forma palavra
do léxico; sem nenhuma, a mais segura, e só se os pedaços forem quase certos e o resto da palavra for prosa.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from itertools import product

import numpy as np

from .boxes import Caixa
from .caixa_alta import AMBIGUAS, caixa_pela_altura
from .notacao import peso_de_notacao
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""A reversão deste módulo."""

FIGURINAS = frozenset("♔♕♖♗♘♙♚♛♜♝♞♟")

CONFIANCA_DA_FIGURINA = 0.95
"""Daqui para cima a figurina é figurina, e não se corta."""

MAX_CORTES = 7
"""Vales examinados por caixa, os de menos tinta. O teto é de custo: `n` vales são até `(n + 1)(n + 2) / 2` pedaços."""

MAX_LETRAS = 3
"""`whi` e `chi` colam em três. Mais do que isso não é letra colada, é linha borrada."""

LARGURA_DO_PEDACO = 0.2
"""Largura mínima de um pedaço, em alturas-de-x: o `i` tem 0,25."""

SEGURA_COM_LEXICO = 0.2
"""Probabilidade mínima do pior pedaço quando a palavra existe no léxico."""

SEGURA_SEM_LEXICO = 0.6
"""E quando ela não existe: aí a leitura dos pedaços é a única prova."""

LARGURA_DA_LETRA = 1.45
"""Largura máxima de um pedaço que é uma letra só, em alturas-de-x: o `h` do *Euwe/Kramer*, borrado, tem 1,38. O `m` e o
`w` têm `LARGURA_DO_M`."""

LARGURA_DO_M = 2.0

PINGO_MAXIMO = 0.6
"""Altura máxima do pingo solto, em alturas-de-x."""

ALTURA_COM_PINGO = 1.2
"""Em alturas-de-x: o pedaço lido `i` que é mais alto do que isto tem de trazer o pingo dentro dele."""

MAX_LEITURAS = 8
"""Leituras guardadas por caixa, da mais segura para a menos."""

LerPedacos = Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]]
Leitura = tuple[float, str]


def corrigir(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    ler_pedacos: LerPedacos,
    *,
    xh: float,
) -> list[tuple[str, float]]:
    """As letras no lugar da figurina que está dentro de uma palavra. O resultado fica numa caixa só, como a ligadura."""
    saida = list(lidos)
    if not LIGADO or not lexico or xh <= 0 or len(lidos) != len(caixas):
        return saida
    if not any(c in FIGURINAS and p < CONFIANCA_DA_FIGURINA for c, p in lidos):
        return saida

    from .dicionario import palavras

    for inicio, fim in palavras(caixas, lidos):
        chars = [c for c, _ in lidos[inicio:fim]]
        falsas = [k for k, c in enumerate(chars) if c in FIGURINAS and lidos[inicio + k][1] < CONFIANCA_DA_FIGURINA]
        if not falsas or peso_de_notacao("".join(chars)) > 0:
            continue
        leituras = [
            leituras_da_caixa(
                caixas[inicio + k],
                binaria,
                ler_pedacos,
                xh=xh,
                abre_a_palavra=not _tem_letra(chars[:k]),
                pingos=[c for c in caixas[inicio:fim] if c.altura <= PINGO_MAXIMO * xh],
            )
            for k in falsas
        ]
        for k, (prob, letras) in _escolher(chars, falsas, leituras, lexico).items():
            saida[inicio + k] = (letras, prob)
    return saida


def _tem_letra(chars: Sequence[str]) -> bool:
    return any(c[0].isalpha() for c in chars if c)


def _escolher(
    chars: Sequence[str], falsas: Sequence[int], leituras: Sequence[list[Leitura]], lexico: frozenset[str]
) -> dict[int, Leitura]:
    """A leitura de cada figurina falsa da palavra: a que o léxico confirma, ou a que é segura sozinha."""
    if len(falsas) <= 2 and all(leituras):
        melhor: tuple[float, tuple[Leitura, ...]] | None = None
        for escolha in product(*leituras):
            nova = list(chars)
            for k, (_, letras) in zip(falsas, escolha, strict=True):
                nova[k] = letras
            pior = min(prob for prob, _ in escolha)
            if (melhor is None or pior > melhor[0]) and conhecida_ou_curta("".join(nova), lexico):
                melhor = (pior, escolha)
        if melhor is not None:
            return dict(zip(falsas, melhor[1], strict=True))
    if not _e_prosa(chars):
        return {}
    return {k: lidas[0] for k, lidas in zip(falsas, leituras, strict=True) if lidas and lidas[0][0] >= SEGURA_SEM_LEXICO}


def _e_prosa(chars: Sequence[str]) -> bool:
    """O resto da palavra tem duas minúsculas, e uma delas não é coluna do tabuleiro nem a captura?"""
    minusculas = [c for c in "".join(chars) if c.islower()]
    return len(minusculas) >= 2 and any(c not in "abcdefghx" for c in minusculas)


def vales(binaria: np.ndarray, caixa: Caixa, *, minimo: float) -> list[int]:
    """As colunas de menos tinta que os dois lados, em coordenadas da página e em ordem. Um vale plano dá o meio dele."""
    perfil = (caixa.recortar(binaria) > 0).sum(axis=0)
    achados: list[tuple[int, int]] = []
    k = 1
    while k < len(perfil) - 1:
        fim = k
        while fim + 1 < len(perfil) and perfil[fim + 1] == perfil[k]:
            fim += 1
        if fim < len(perfil) - 1 and perfil[k - 1] > perfil[k] < perfil[fim + 1]:
            meio = (k + fim) // 2
            if minimo <= meio <= len(perfil) - minimo:
                achados.append((int(perfil[k]), caixa.x1 + meio))
        k = fim + 1
    return sorted(x for _, x in sorted(achados)[:MAX_CORTES])


def leituras_da_caixa(
    caixa: Caixa,
    binaria: np.ndarray,
    ler_pedacos: LerPedacos,
    *,
    xh: float,
    abre_a_palavra: bool,
    pingos: Sequence[Caixa] = (),
) -> list[Leitura]:
    """`(probabilidade do pior pedaço, letras)` das partições da caixa em até três letras, da melhor para a pior. Inteira,
    ela só se relê quando há vazio em volta da tinta.

    `pingos` são as caixas baixas da palavra: o pedaço lido `i` sem pingo nenhum é a perna do `h` (`au♔` -> `audi`).
    """
    minimo = LARGURA_DO_PEDACO * xh
    pontas = [caixa.x1, *vales(binaria, caixa, minimo=minimo), caixa.x2]
    ultimo = len(pontas) - 1
    # O `w` de `wi` partido por `colados.separar` guarda a altura do inteiro, com o vazio onde estava o pingo do `i`.
    tem_vazio = _justa(binaria, caixa).altura < caixa.altura - 1
    trechos = [
        (i, j) for i in range(ultimo) for j in range(i + 1, ultimo + 1)
        if (tem_vazio or (i, j) != (0, ultimo)) and pontas[j] - pontas[i] >= minimo
    ]
    if not trechos:
        return []
    pedacos = [_justa(binaria, Caixa(pontas[i], caixa.y1, pontas[j], caixa.y2)) for i, j in trechos]
    lidas = ler_pedacos(pedacos)
    if len(lidas) != len(trechos):
        return []
    letras = {
        trecho: _letras(lida, pedaco, binaria, xh, abre=abre_a_palavra and trecho[0] == 0, pingos=pingos)
        for trecho, lida, pedaco in zip(trechos, lidas, pedacos, strict=True)
    }

    achadas: dict[str, float] = {}

    def seguir(de: int, prob: float, texto: str, partes: int) -> None:
        if de == ultimo:
            achadas[texto] = max(prob, achadas.get(texto, 0.0))
            return
        if partes == MAX_LETRAS:
            return
        for ate in range(de + 1, ultimo + 1):
            for letra, p in letras.get((de, ate), ()):
                seguir(ate, min(prob, p), texto + letra, partes + 1)

    seguir(0, 1.0, "", 0)
    return sorted(((p, t) for t, p in achadas.items()), key=lambda x: (-x[0], x[1]))[:MAX_LEITURAS]


def _tem_pingo(binaria: np.ndarray, pedaco: Caixa, pingos: Sequence[Caixa], xh: float) -> bool:
    """O `i` tem um ponto em cima: dentro do pedaço, com uma linha vazia sob ele, ou solto na palavra."""
    if pedaco.altura >= ALTURA_COM_PINGO * xh:
        return not (pedaco.recortar(binaria) > 0).any(axis=1).all()
    folga = 0.2 * xh
    return any(
        pedaco.x1 - folga <= (p.x1 + p.x2) / 2 <= pedaco.x2 + folga and p.y2 <= pedaco.y1 + folga for p in pingos
    )


def _letras(
    lida: Sequence[tuple[str, float]], pedaco: Caixa, binaria: np.ndarray, xh: float, *, abre: bool, pingos: Sequence[Caixa]
) -> list[tuple[str, float]]:
    """O que o pedaço pode ser: letra, com a caixa pela altura, e maiúscula só no começo da palavra."""
    alta = caixa_pela_altura(pedaco.altura, xh)
    saida = []
    for char, prob in lida:
        # O `c` que perdeu as pontas no corte sai `(`; o parêntese de verdade tem a altura da haste.
        if char == "(" and not alta:
            char = "c"
        if len(char) == 1 and pedaco.largura > (LARGURA_DO_M if char in "mwMW" else LARGURA_DA_LETRA) * xh:
            continue
        if char in "ij" and not _tem_pingo(binaria, pedaco, pingos, xh):
            continue
        if prob < SEGURA_COM_LEXICO or not char.isalpha():
            continue
        if char.lower() in AMBIGUAS and not alta:
            char = char.lower()
        if abre or char.islower():
            saida.append((char, prob))
    return saida


def _justa(binaria: np.ndarray, caixa: Caixa) -> Caixa:
    """A caixa apertada à tinta: o `c` do `ch` não tem a altura do `h`."""
    ys, xs = np.nonzero(caixa.recortar(binaria))
    if not len(xs):
        return caixa
    return Caixa(caixa.x1 + int(xs.min()), caixa.y1 + int(ys.min()), caixa.x1 + int(xs.max()) + 1, caixa.y1 + int(ys.max()) + 1)


__all__ = [
    "CONFIANCA_DA_FIGURINA",
    "FIGURINAS",
    "LARGURA_DO_PEDACO",
    "LIGADO",
    "MAX_CORTES",
    "MAX_LEITURAS",
    "MAX_LETRAS",
    "SEGURA_COM_LEXICO",
    "SEGURA_SEM_LEXICO",
    "corrigir",
    "leituras_da_caixa",
    "vales",
]
