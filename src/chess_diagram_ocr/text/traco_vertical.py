"""Traço vertical contra ponto, decidido pela **geometria da caixa** (S-730).

Irmão de `caixa_alta`, `marca_fina` e `traco`, e pelo mesmo motivo de fundo: o recorte que o
classificador recebe é o bbox apertado, esticado para 32x32. O `l` de uma fonte sem serifa é um
retângulo cheio, e esticado é a mesma imagem que o ponto: `will` saía `wi..`, e `I` saía `.`.

## Medido antes de escrever a regra

Nas 27 folhas dos 5 livros aprovados do ouro-dev, nenhuma classe certa estava longe, mas ela também
não estava sempre logo atrás do erro:

    ref -> lido   n     rank da classe certa     altura / altura-de-x     largura / altura
    l -> .       149    2: 62   6: 87            1,03 a 1,32              0,12
    I -> .        13    5: 13                    1,03 a 1,32              0,12 a 0,19
    .  certo    1095    --                       0,15 a 0,28              0,80 a 1,25

**O vão é de quase quatro vezes, e o rank não decide.** Onde o `.` não vence, vence o `—`, e o `l`
cai para o sexto lugar, atrás de quatro traços: quem olha só o rank 2 acha 62 dos 149. É decisão de
geometria sobre a caixa, e a ordem entre `l`, `I` e `1` dentro do modelo não diz nada, porque depois
do resize os três são a mesma mancha. Quem os separa é o contexto.

## A regra irmã: a marca baixa lida como traço

Em *Minhas 60* (Calibri), a vírgula é uma barra inclinada, e o modelo responde `/` a 0,999 (a classe
`,` nem aparece entre as oito primeiras): `entanto,` saía `entantol`, porque depois o `italico` troca
o `/` por `l`. Toda a informação está na caixa:

    ref -> lido   n     altura / altura-de-x     descida / altura
    , -> l / /    20    0,48 a 0,53              0,56 a 0,58
    , certo      191    0,35 a 0,56              > 0,20
    / e l certos  --    >= 1,00                  ~0

Esta é a única decisão do subpacote que aceita uma classe que o modelo não pôs no topo, e é pelo que
ela olha: um traço que tem meia altura de letra e desce abaixo da linha de base não é traço nenhum.

## O que este módulo não faz

Em `corrigir`, não decide `l` contra `1` em caixa que o modelo **já leu** como `l` ou `1`: isso é do
dicionário (S-508), e o que ele não alcança é de `um_em_palavra`, que roda depois dele. E não mexe em caixa alta que o modelo leu como `i`, `!`, `:`, `;`, `(` ou `/`: todas têm a
mesma geometria, e nenhuma é erro de marca fina.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

import numpy as np

from . import caixa_alta as _caixa_alta
from .boxes import Caixa
from .lexico import conhecida, da_lingua, de_outra_lingua
from .palavras_curtas import CURTAS, conhecida_ou_curta

LIGADO = True
"""A reversão da S-730. Desligada, o módulo devolve a entrada intacta."""

MARCAS = ".,'`-–—_"
"""As classes que nunca têm caixa alta e estreita: o que o modelo diz quando o traço é esticado."""

TRACOS_DE_VIRGULA = "/l1I|"
"""O que o modelo responde para a vírgula que é uma barra inclinada."""

ALTURA_MINIMA = 0.85
"""Acima de tantas alturas-de-x, a caixa estreita é traço de verdade.

No meio do vão de 0,28 (o ponto mais alto) a 1,03 (o traço mais baixo); nos dois lados o número é
da altura-de-x de `caixa_alta.x_height_da_linha`, e não da mediana da linha."""

PROPORCAO_MAXIMA = 0.35
"""Largura sobre altura. O traço mede 0,12 a 0,19, e o ponto, 0,80 a 1,25."""

VIRGULA_ALTURA_MAXIMA = 0.65
"""Acima disso a barra inclinada é `/` de verdade: a vírgula vai a 0,56, e `/` e `l` começam em 1,0."""

VIRGULA_DESCIDA_MINIMA = 0.35
"""Fração da altura da caixa abaixo da linha de base. A vírgula passa de 0,5 quando é a barra."""

ARQUIVOS = "abcdefgh"

UM_EM_PALAVRA = True
"""A reversão de `um_em_palavra`."""

ELES_COLADOS = True
"""A reversão de `eles_colados`."""

LIDO_POR_ELES = "uUH"
"""O que o modelo responde para o `ll` colado pela serifa do pé."""

ALTURA_DE_ELES = 1.3
"""Em alturas-de-x. O menor `ll` medido tem 1,32; abaixo disto há `u` borrado (`sufficient`, no *Pachman*)."""

PE_DE_ELES = 0.82
"""Fração da largura com tinta no pé da caixa. O `ll` colado tem de 0,84 a 1,00; o `U`, que é curvo, de 0,55 a 0,79."""

FAIXA_DO_PE = 0.12
"""Que fração da altura, contada de baixo, é o pé."""

LARGURA_DE_ELES = 1.3
"""Em alturas-de-x. Os dois `l` medem de 0,86 a 1,24."""

LARGURA_DO_VAO = 0.3
"""Em alturas-de-x: até aqui, a caixa anterior é a letra vizinha, e não o fim da outra palavra."""

METADE_ALTA = 0.9
"""Altura mínima de cada metade, em alturas da caixa: no `th` e no `ti` a metade do `t` não chega lá."""

ALTURA_DO_L = 1.15
"""Em alturas-de-x. O `l` tem a altura da haste; a serifa que o scan soltou do `s` (`parts1`) e a chamada de nota
são baixas, e trocá-las por `l` seria trocar um erro por outro."""

MIN_DEPOIS_DO_UM = 4
"""Letras que o `1` inicial pede depois de si, fora do léxico: `1st`, `1er` e `1ste` são ordinais."""

_CASA = re.compile(r"[A-Z]?[a-h]?[xX]?[a-h]")
"""O que vem antes do `1` num lance: `Rad1`, `Txf1`, `bxa1`."""

_DEPOIS_DA_CASA = re.compile(r"[A-Z]?|ch|sch|dis|mate?|ep")
"""O que pode vir depois da casa sem que ela deixe de ser casa: `Rd1ch`, `bxa1D`."""

_LANCE_COM_PECA = re.compile(r"[KQRBNDTLS][a-h]?[xX]?[a-h]|[a-h][xX][a-h]")
"""O que vem antes do `1` no lance colado à palavra seguinte. A coluna sozinha não conta (`a1so` é
`also`), nem a maiúscula que não é peça (`Ha1tung`, `Feh1em`)."""

_DUAS_CASAS = re.compile(r"[A-Z]?[a-h]1[lIxX1]?[a-h]1[A-Z]?")
"""A notação longa, com o hífen lido como traço: `a1xb1`, e `f1le1` por `f1-e1` (o *Capablanca*)."""


def e_traco_alto(altura: float, largura: float, xh: float) -> bool:
    """Esta caixa é um traço vertical, pela altura e pela proporção? `False` sem altura-de-x."""
    if xh <= 0 or altura <= 0:
        return False
    return altura / xh >= ALTURA_MINIMA and largura / altura <= PROPORCAO_MAXIMA


def e_virgula_de_barra(altura: float, descida: float, xh: float) -> bool:
    """Esta caixa, lida como traço, é a vírgula? Meia altura de letra e abaixo da linha de base."""
    if xh <= 0 or altura <= 0:
        return False
    return altura / xh <= VIRGULA_ALTURA_MAXIMA and descida / altura >= VIRGULA_DESCIDA_MINIMA


def _e_notacao_perto(palavra: Sequence[str], k: int) -> bool:
    """O traço está num número ou num lance? `11.`, `1.`, `Rf1`, `♖f1`: aí ele é `1`.

    Dígito de um dos lados basta. Sem dígito, só o lance que termina na casa da coluna: figurina ou
    letra de peça, depois a coluna, e o traço no fim. `of.` não é lance, e `Rf.` é.
    """
    vizinhos = [palavra[j] for j in (k - 1, k + 1) if 0 <= j < len(palavra)]
    if any(c and c[-1].isdigit() for c in vizinhos):
        return True
    if k != len(palavra) - 1 or k < 2:
        return False
    return palavra[k - 1] in ARQUIVOS and (
        palavra[k - 2] in "♔♕♖♗♘♙♚♛♜♝♞♟KQRBNDTCSLF" or palavra[k - 2] in "xX:"
    )


def escolher_letra(palavra: Sequence[str], k: int, lexico: frozenset[str]) -> str:
    """`l`, `I` ou `1` para o traço na posição `k` da palavra, pelo contexto.

    **O modelo não opina**: depois do resize os três são a mesma mancha. Sozinho na palavra, é o
    pronome `I`; entre maiúsculas, é `I`; no começo da palavra, o léxico separa `look` de `Informant`
    (`In` é curta demais para o léxico, então a regra é só sobre o que ele conhece); no resto, é `l`,
    que é onde um traço cai na prosa.
    """
    if _e_notacao_perto(palavra, k) and not conhecida_ou_curta("".join(palavra), lexico):
        return "1"
    letras = [c for j, c in enumerate(palavra) if j != k and c and c[0].isalpha()]
    if not letras:
        return "I"
    if k + 1 < len(palavra) and palavra[k + 1] and palavra[k + 1][0] in "'’":
        return "I"
    vizinhas = [palavra[j] for j in (k - 1, k + 1) if 0 <= j < len(palavra) and palavra[j] and palavra[j][0].isalpha()]
    if vizinhas and all(c.isupper() for c in vizinhas) and len(letras) >= 2:
        return "I"
    if k == 0 or not (palavra[k - 1] and palavra[k - 1][0].isalpha()):
        resto = "".join(palavra[k + 1 :]).split("-")[0]
        pre = "".join(palavra[:k])
        if not conhecida_ou_curta(f"{pre}l{resto}", lexico) and conhecida_ou_curta(f"{pre}i{resto}", lexico):
            return "I"
    return _l_ou_i(palavra, k, lexico)


def _l_ou_i(palavra: Sequence[str], k: int, lexico: frozenset[str]) -> str:
    """`l`, salvo se só o `i` faz palavra: em scan o pingo se perde, e `fixed` saía `f.xed`."""
    antes, depois = "".join(palavra[:k]), "".join(palavra[k + 1 :])
    if not conhecida_ou_curta(f"{antes}l{depois}", lexico) and conhecida_ou_curta(f"{antes}i{depois}", lexico):
        return "i"
    return "l"


def corrigir(
    lidos: Sequence[tuple[str, float]],
    probs: np.ndarray,
    caixas: Sequence[object],
    idx_to_char: dict[int, str],
    lexico: frozenset[str] = frozenset(),
    *,
    escala: float | None = None,
) -> list[tuple[str, float]]:
    """Devolve à caixa alta e estreita a letra que ela é, e à barra baixa a vírgula que ela é.

    A confiança devolvida é a da classe escolhida: trocar o caractere e manter a do palpite recusado
    diria que o programa tem certeza de algo sobre o que acabou de mudar de ideia.
    """
    saida = list(lidos)
    if not LIGADO or not lidos or len(lidos) != len(caixas):
        return saida

    from .dicionario import palavras

    de_char = {c: i for i, c in idx_to_char.items() if len(c) == 1}
    alturas = [float(c.altura) for c in caixas]  # type: ignore[attr-defined]
    xh = _caixa_alta.x_height_da_linha(alturas, [c for c, _ in lidos], escala=escala)
    base = float(np.median([c.y2 for c in caixas]))  # type: ignore[attr-defined]

    def por(k: int, novo: str) -> None:
        indice = de_char.get(novo)
        saida[k] = (novo, float(probs[k, indice]) if indice is not None and k < probs.shape[0] else 0.0)

    for inicio, fim in palavras(caixas, lidos):  # type: ignore[arg-type]
        palavra = [c for c, _ in saida[inicio:fim]]
        altos: list[int] = []
        for k in range(inicio, fim):
            char = saida[k][0]
            caixa = caixas[k]
            if char in TRACOS_DE_VIRGULA:
                descida = float(caixa.y2) - base  # type: ignore[attr-defined]
                if "," in de_char and e_virgula_de_barra(alturas[k], descida, xh):
                    por(k, ",")
                    palavra[k - inicio] = ","
            elif char in MARCAS and e_traco_alto(alturas[k], float(caixa.largura), xh):  # type: ignore[attr-defined]
                altos.append(k)
        # Primeiro todos viram `l`, para o contexto de cada um ser a palavra e não a mancha ao lado:
        # em `ca.cu.ate` e `wi..`, a vizinha de um traço é outro traço.
        for k in altos:
            palavra[k - inicio] = "l"
        for k in altos:
            novo = escolher_letra(palavra, k - inicio, lexico)
            por(k, novo)
            palavra[k - inicio] = novo
        _pronome_no_comeco(palavra, inicio, por, lexico)
    return saida


def _pronome_no_comeco(palavra: list[str], inicio: int, por: Callable[[int, str], None], lexico: frozenset[str]) -> None:
    """`lf` e `ln` que o modelo leu como `l`, e que só existem com `I` (S-730). `Hertan`: `If`->`lf`.

    Sem mexer na palavra que existe com `l`, e o léxico aqui não vale para a resposta longa: `like` não é
    `Iike`, porque `like` existe; `Iike` não existiria.
    """
    if len(palavra) < 2 or palavra[0] not in ("l", "1") or not all(len(c) == 1 and c.islower() for c in palavra[1:]):
        return
    resto = "".join(palavra[1:])
    if not conhecida_ou_curta(f"l{resto}", lexico) and conhecida_ou_curta(f"i{resto}", lexico):
        por(inicio, "I")


def eles_colados(
    lidos: Sequence[tuple[str, float]], caixas: Sequence[Caixa], binaria: np.ndarray, *, xh: float
) -> list[tuple[str, float]]:
    """`ll` no lugar do `u` que tem a altura da haste: `wiu`, `foUowing`, `stiH` (2026-12-25, *Excelling* e *Pachman*).

    Os dois `l` colados pela serifa do pé, esticados para 32x32, são um `u`. **O tamanho desmente**: o `u` tem a altura de
    x, e este tem a do `l`. O `U` de verdade também é alto, mas o pé dele é curvo e não enche a largura. A metade que
    traz um vão sob o topo é um `i` com o pingo (`il`, `li`). O `H` só conta depois de minúscula: o pé dele também pode
    encher a largura (`He`). O resultado fica numa caixa só, como a ligadura.
    """
    saida = list(lidos)
    if not ELES_COLADOS or xh <= 0 or len(lidos) != len(caixas):
        return saida

    from .colados import vale

    for k, (char, prob) in enumerate(lidos):
        caixa = caixas[k]
        if char not in LIDO_POR_ELES or caixa.altura < ALTURA_DE_ELES * xh or caixa.largura > LARGURA_DE_ELES * xh:
            continue
        if char == "H" and not (k and lidos[k - 1][0].islower() and caixa.x1 - caixas[k - 1].x2 < LARGURA_DO_VAO * xh):
            continue
        tinta = caixa.recortar(binaria) > 0
        pe = max(1, round(FAIXA_DO_PE * tinta.shape[0]))
        if tinta[-pe:].any(axis=0).mean() < PE_DE_ELES:
            continue
        corte = vale(binaria, caixa)
        if corte is None:
            continue
        metades = [np.asarray(lado.any(axis=1)) for lado in np.split(tinta, [corte - caixa.x1], axis=1)]
        if all(_altura_da_tinta(linhas) >= METADE_ALTA * tinta.shape[0] for linhas in metades):
            saida[k] = ("".join("i" if _tem_vao(linhas) else "l" for linhas in metades), prob)
    return saida


def _altura_da_tinta(linhas: np.ndarray) -> int:
    cheias = np.flatnonzero(linhas)
    return int(cheias[-1] - cheias[0] + 1) if cheias.size else 0


def _tem_vao(linhas: np.ndarray) -> bool:
    cheias = np.flatnonzero(linhas)
    return not linhas[cheias[0] : cheias[-1] + 1].all()


def um_em_palavra(
    lidos: Sequence[tuple[str, float]], caixas: Sequence[Caixa], lexico: frozenset[str] = frozenset(), *, xh: float
) -> list[tuple[str, float]]:
    """`l` (ou `i`) no lugar do `1` que está dentro de uma palavra: `p1ay`, `fi1e`, `Mõg1idikeit`.

    O dicionário só troca quando a palavra **inteira** passa a existir, e por isso não alcança a que tem outro erro,
    a que tem ligadura e a que não está no léxico (2026-12-25: 361 palavras em 96 folhas de 14 livros). Aqui a prova é
    outra: palavra de prosa não tem algarismo no meio. Ficam de fora o lance (`Rad1`, `Rd1ch`), o ordinal (`1st`),
    o número colado a uma palavra que já existe (`Diagram1`) e a caixa baixa, que não é haste (`ALTURA_DO_L`).

    Roda depois da ligadura, que conta com o `1` de `fi1rst`. As probabilidades já não casam com as caixas ali, e a
    confiança devolvida é `1 - p(1)`: o máximo que o modelo podia dar à outra leitura.
    """
    saida = list(lidos)
    if not UM_EM_PALAVRA or xh <= 0 or len(lidos) != len(caixas):
        return saida

    from .dicionario import palavras

    for inicio, fim in palavras(caixas, lidos):
        for de, ate in _trechos_de_letra([c for c, _ in lidos[inicio:fim]]):
            trecho = [c for c, _ in lidos[inicio + de : inicio + ate]]
            uns = [k for k, c in enumerate(trecho) if c == "1"]
            if not uns or any(_e_casa(trecho, k) or _casa_e_palavra(trecho, k, lexico) for k in uns) or _DUAS_CASAS.fullmatch("".join(trecho)):
                continue
            if len("".join(trecho).replace("1", "")) < 3 and not conhecida_ou_curta("".join(trecho).replace("1", "l"), lexico):
                continue  # `we11` é `well`; duas letras soltas com um número, não se sabe
            uns = [k for k in uns if float(caixas[inicio + de + k].altura) / xh >= ALTURA_DO_L]
            palavra = ["l" if k in uns else c for k, c in enumerate(trecho)]
            for k in uns:
                if _um_e_letra(trecho, palavra, k, lexico):
                    # Na ponta é `l`: `pul1` saía `puli`, que o léxico também conhece.
                    palavra[k] = _l_ou_i(palavra, k, lexico) if k < len(trecho) - 1 else "l"
                    saida[inicio + de + k] = (palavra[k], 1.0 - lidos[inicio + de + k][1])
    return saida


def _trechos_de_letra(palavra: Sequence[str]) -> list[tuple[int, int]]:
    """Os trechos só de letras e `1`, com duas minúsculas, que não encostam em algarismo nem figurina."""
    trechos: list[tuple[int, int]] = []
    de = 0
    for k in range(len(palavra) + 1):
        if k < len(palavra) and (palavra[k] == "1" or palavra[k].isalpha()):
            continue
        vizinhos = "".join(palavra[j] for j in (de - 1, k) if 0 <= j < len(palavra))
        letras = "".join(palavra[de:k]).replace("1", "")
        if sum(c.islower() for c in letras) >= 2:
            if not any(c.isdigit() or c in "♔♕♖♗♘♙♚♛♜♝♞♟" for c in vizinhos):
                trechos.append((de, k))
        de = k + 1
    return trechos


def _e_casa(trecho: Sequence[str], k: int) -> bool:
    return bool(_CASA.fullmatch("".join(trecho[:k])) and _DEPOIS_DA_CASA.fullmatch("".join(trecho[k + 1 :])))


def _casa_e_palavra(trecho: Sequence[str], k: int, lexico: frozenset[str]) -> bool:
    """`Rd1and`: um lance, o espaço que faltou e uma palavra curta? `Tab1as` não é, porque `Tablas` existe em espanhol.

    Só as curtas de três letras: com o dicionário inteiro depois do `1`, `Belehrung` seria `Be1` e `Ehrung`.
    """
    antes, depois = ("".join(p).replace("1", "l") for p in (trecho[:k], trecho[k + 1 :]))
    if not _LANCE_COM_PECA.fullmatch(antes) or len(depois) < 3 or depois not in CURTAS:
        return False
    inteiras = [f"{antes}{c}{depois}" for c in "li"]
    return not any(conhecida(p, lexico) or conhecida(p, da_lingua("deu")) or de_outra_lingua(p) for p in inteiras)


def _um_e_letra(trecho: Sequence[str], palavra: Sequence[str], k: int, lexico: frozenset[str]) -> bool:
    """O `1` no meio é letra sempre; na ponta, só se o que sobra sem ele não explica o algarismo."""
    if 0 < k < len(trecho) - 1:
        return True
    if any(conhecida_ou_curta("".join([*palavra[:k], c, *palavra[k + 1 :]]), lexico) for c in "li"):
        return True
    if k == 0:
        return len("".join(trecho[1:])) >= MIN_DEPOIS_DO_UM
    return not conhecida_ou_curta("".join(palavra[:k]), lexico)


__all__ = [
    "ALTURA_DE_ELES",
    "ALTURA_DO_L",
    "ALTURA_MINIMA",
    "ELES_COLADOS",
    "FAIXA_DO_PE",
    "LARGURA_DE_ELES",
    "LARGURA_DO_VAO",
    "LIDO_POR_ELES",
    "LIGADO",
    "MARCAS",
    "METADE_ALTA",
    "PE_DE_ELES",
    "PROPORCAO_MAXIMA",
    "TRACOS_DE_VIRGULA",
    "UM_EM_PALAVRA",
    "VIRGULA_ALTURA_MAXIMA",
    "VIRGULA_DESCIDA_MINIMA",
    "corrigir",
    "e_traco_alto",
    "eles_colados",
    "e_virgula_de_barra",
    "escolher_letra",
    "um_em_palavra",
]
