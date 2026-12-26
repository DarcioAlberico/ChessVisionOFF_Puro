"""O `a` de um andar só (`ɑ`), que o modelo lê como `o`, `c` ou `G`.

`ouf`, `Schworz`, `Dcmif`, `hGf`: no Gunderam, em letra sem serifa, o `a` é um `o` com uma haste reta à direita. O
modelo aprendeu o `a` de dois andares, e mais da metade dos `o` que ele escreve nesse livro são `a`.

**A haste escurece os dois cantos da direita**, e os do `o` são claros. No cinza da caixa, com 0 no papel e 1 na tinta
cheia, o canto mais claro dos dois fica até 0,30 no `o` e de 0,38 para cima no `a`, e a direita é mais escura que a
esquerda. O `c` tem as pontas nos mesmos cantos, mas o meio da borda dele é vazio: ali a haste tem de ser contínua.

**A linha diz que `a` o livro usa.** Os `a` que o modelo já leu nela também têm a haste, se são de um andar; se a maior
parte não tem, são de dois, e o `o` de canto escuro é mancha do scan (`pasition`, no Pachman). Um achado sozinho não
desfaz palavra do dicionário, e fora dele a haste tem de ser mais nítida. E a dúvida só se resolve na linha que tem um
`a` destes certo: aí o canto escuro basta, mesmo com a esquerda borrada, e o quase escuro pede o dicionário.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import cv2
import numpy as np

from .boxes import Caixa
from .lexico import conhecida
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

CANTO_CERTO = 0.38
"""Tinta do canto direito mais claro que diz `a` por si."""

CANTO_NA_LINHA = 0.45
"""O mesmo, com a esquerda também escura, na linha que já tem um `a` certo."""

CANTO_POSSIVEL = 0.28
"""Abaixo disto é `o`, e nem o dicionário o muda."""

DIREITA_MAIS_ESCURA = 0.1
"""Quanto o canto mais claro da direita passa do mais escuro da esquerda."""

SOZINHO = 0.18
"""O mesmo, para o único `a` da linha, lido `o`, quando a palavra com ele não está no dicionário."""

BORDA_CONTINUA = 0.5
"""A tinta da borda direita na linha em que ela é mais clara: 0 a 0,4 no `c`, porque ele é aberto ali."""

REDONDAS = "ocG0"
"""O que o modelo escreve no lugar dele."""

LARGURA = (0.7, 1.3)
"""Em alturas-de-x. Fora dela é o `o` colado a outra letra."""

ALTURA_MAXIMA = 1.25
"""Em alturas-de-x: a letra baixa, sem acento."""

_LADO = 20
_CANTO = 4


class _Medida(NamedTuple):
    direita: float
    esquerda: float
    borda: float

    @property
    def certa(self) -> bool:
        return self.direita >= CANTO_CERTO and self.direita - self.esquerda >= DIREITA_MAIS_ESCURA


def _medir(cinza: np.ndarray) -> _Medida:
    """O canto direito mais claro, o esquerdo mais escuro e o ponto mais claro da borda direita. `cinza` é escuro na tinta."""
    if cinza.size == 0:
        return _Medida(0.0, 0.0, 0.0)
    tinta = 255.0 - cinza.astype(np.float32)
    papel, cheia = (float(v) for v in np.percentile(tinta, (5, 95)))  # o papel do scan é cinza
    if cheia - papel < 1.0:
        return _Medida(0.0, 0.0, 0.0)
    modo = cv2.INTER_AREA if cinza.shape[0] > _LADO else cv2.INTER_LINEAR
    folha = cv2.resize(np.clip((tinta - papel) / (cheia - papel), 0.0, 1.0), (_LADO, _LADO), interpolation=modo)
    alto, baixo = folha[:_CANTO], folha[-_CANTO:]
    return _Medida(
        min(float(alto[:, -_CANTO:].mean()), float(baixo[:, -_CANTO:].mean())),
        max(float(alto[:, :_CANTO].mean()), float(baixo[:, :_CANTO].mean())),
        float(folha[2:-2, -6:].max(axis=1).min()),
    )


def tem_haste(caixa: Caixa, cinza: np.ndarray, *, xh: float) -> bool:
    """O corpo da letra, sem o que está em cima da altura-de-x, tem a haste do `a`?"""
    corpo = Caixa(caixa.x1, max(caixa.y1, caixa.y2 - round(xh)), caixa.x2, caixa.y2)
    return LIGADO and _medir(corpo.recortar(cinza)).certa


def corrigir(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    cinza: np.ndarray,
    lexico: frozenset[str],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """Troca por `a` a letra redonda que tem a haste à direita. Recebe uma linha."""
    saida = list(lidos)
    if not LIGADO or not lidos or not xh or len(lidos) != len(caixas):
        return saida

    from .dicionario import palavras

    duvidas: dict[int, _Medida] = {}
    certos: dict[int, _Medida] = {}
    de_um_andar = de_dois = 0
    for k, (char, _confianca) in enumerate(lidos):
        caixa = caixas[k]
        if len(char) != 1 or char not in REDONDAS + "a" or caixa.altura > ALTURA_MAXIMA * xh:
            continue
        if not LARGURA[0] * xh <= caixa.largura <= LARGURA[1] * xh:
            continue
        medida = _medir(caixa.recortar(cinza))
        if char == "a":
            de_um_andar += medida.certa
            de_dois += not medida.certa
        elif medida.certa and (char == "o" or medida.borda >= BORDA_CONTINUA):
            certos[k] = medida
        elif char == "o" and medida.direita >= CANTO_POSSIVEL:
            duvidas[k] = medida
    de_um_andar += len(certos)
    if not certos or de_um_andar <= de_dois:
        return saida
    for k in certos:
        saida[k] = ("a", saida[k][1])
    for inicio, fim in palavras(caixas, lidos):
        for k in (d for d in (*certos, *duvidas) if inicio <= d < fim):
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            com_a, com_o = _existe(f"{antes}a{depois}", lexico), _existe(f"{antes}{lidos[k][0]}{depois}", lexico)
            if k not in duvidas:
                fraca = lidos[k][0] == "o" and certos[k].direita - certos[k].esquerda < SOZINHO
                if de_um_andar == 1 and not com_a and (com_o or fraca):
                    return list(lidos)
                continue
            if duvidas[k].direita >= CANTO_NA_LINHA and (com_a or not com_o) or (com_a and not com_o):
                saida[k] = ("a", saida[k][1])
    return saida


def _existe(palavra: str, lexico: frozenset[str]) -> bool:
    return conhecida(palavra, lexico) or conhecida_ou_curta(palavra, lexico)


__all__ = ["CANTO_CERTO", "CANTO_NA_LINHA", "CANTO_POSSIVEL", "LIGADO", "REDONDAS", "corrigir", "tem_haste"]
