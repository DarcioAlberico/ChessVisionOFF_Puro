"""A linha em itálico, e o `l` que sai `/` dentro dela (S-211).

**O diagnóstico é do dono do projeto**, e ele veio junto com a página: *"o caractere `/` aparece
muito no lugar do `l` em textos itálicos"*. Estava certo, e a medição só precisou confirmar o
tamanho.

Na página 311 do `Secrets of Chess Training`, o trecho citado em itálico saía assim:

    impresso   not a bad player. He will possibly play better, but I am sure...
    lido       not a bad p/ayer. He wi// possib/y p/ay better, but / am sure...

**Todo** `l` e todo `I` do trecho vira `/`, e a razão é a forma: em itálico o `l` é um traço
inclinado, que é o desenho do `/`. Medido: a classe certa está em **rank 2 em 16 de 16 casos**.

## Por que a régua é o pendor da linha, e não a palavra

`/` legítimo **existe** neste acervo, e é caro errar: `1/2-1/2` é resultado de partida. Medido em
4 páginas de cada um dos 42 livros, as 25 ocorrências de `/` são todas entre dígitos (`1/2`,
`2/4`, `51/2`) ou em `+/-`. Trocar `/` por `l` sem olhar o contexto apagaria placar de torneio.

O que separa os dois casos é que um mora em **linha itálica** e o outro não. E itálico se mede:
o centroide de tinta da metade de cima do glifo fica à **direita** do da metade de baixo, porque o
traço pende. Medido em 157 linhas da mesma página:

    linhas em itálico    n= 12   p10 +0,110   mediana +0,116   p90 +0,126
    linhas em pé         n=145   p10 -0,018   mediana +0,000   p90 +0,010

Não há sobreposição, e o corte fica em 0,05 -- bem no meio do vão.

## As duas fontes, e qual responde onde (2026-08-25)

O pendor mede a **imagem**, e por isso só responde onde o classificador de glifo roda. Nos livros
lidos pela **camada de texto** não há binária para medir, e o campo saía `None` -- o que fazia a
S-236 desenhar em pé uma citação que o PDF declara itálica.

A segunda fonte é a mesma do negrito: o nome da fonte e o bit de `span["flags"]`. Ela é **metadado
e não palpite**, e a máquina para lê-la já existia -- `spans → cobertura → marcar`, hoje em
`text/camada.py`.

**A precedência é por ausência, e não por preferência.** A régua da imagem responde onde ela roda;
a camada responde onde ela não rodou (`italico is None`). Nenhuma das duas sobrescreve a outra --
sobrescrever exigiria decidir qual erra menos, e isso ninguém mediu.

Medido em 2026-08-25 sobre 4 folhas de cada um dos 42 livros de `PDF/`
(`docs/metrics/texto_italico_camada.json`):

    livros com camada de texto             32
    **declaram itálico**                   **12**
    declaram negrito                       13
    camada sem estilo nenhum               18
    sem camada                             10

**Doze, e não mais que o negrito** -- que é o contrário do que se supunha ao escrever o item. Só
**um** livro declara itálico sem declarar negrito (`Vishy_Anand_Great_Chess_Combinations.pdf`);
nos outros onze a camada já registrava peso, e o pendor vem junto. O ganho, então, não é alcance
novo: é a **outra metade do mesmo livro** -- onde a S-237 já lia negrito e o itálico saía `None`.

E ele é fino: 138 linhas itálicas em 8.379 linhas da amostra (**1,6%**), concentradas em citação e
nome de abertura. O `Kmoch` é o extremo, com 36 de 310 (11,6%).

## O que este módulo não faz

Não conserta `pesition` nem `f6w`: aquilo é confusão de letra por letra, e quem trata disso é o
léxico. Aqui só se decide `/` contra `l`, e só dentro de linha inclinada.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

import numpy as np

from . import camada
from .boxes import Caixa

FONTE_ITALICO = re.compile(r"italic|oblique|-it(?![a-z])|kursiv", re.I)
"""O nome da fonte que denuncia pendor. `Times-Italic`, `Arial-Oblique`, `FreeSerif-It`.

Vale junto com o bit `2**1` de `flags`, pela mesma razão do negrito: há PDF com o nome sem o bit e
vice-versa. `kursiv` está aqui porque o acervo tem livros alemães, e é como as fontes deles se
chamam.

**O `-it` pede a guarda `(?![a-z])`**, e não ``: sem ela, `MS-Item` viraria itálico -- o ``
depois de `-it` casa com a fronteira antes do `e`, que não existe. A negativa de classe é o que
pega o caso: `-It` no fim do nome é abreviação de itálico, `-Item` é outra palavra."""

BIT_DE_ITALICO = 2**1
"""O bit de itálico em `span["flags"]` do `get_text("dict")`. O de negrito é o `2**4`."""


def _span_e_italico(span: dict) -> bool:
    """O nome da fonte **ou** o bit. Ver `FONTE_ITALICO`."""
    return bool(FONTE_ITALICO.search(str(span.get("font", "")))) or bool(
        int(span.get("flags", 0)) & BIT_DE_ITALICO
    )


def marcar_da_camada(
    bboxes: Sequence[camada.Retangulo],
    spans: Sequence[camada.Retangulo],
    *,
    registra: bool,
    minimo: float = camada.COBERTURA_MINIMA,
) -> list[bool | None]:
    """Uma resposta por linha, a partir do que a camada declara. Ver `text/camada.marcar`.

    Existe como nome próprio -- em vez de o leitor chamar `camada.marcar` direto -- porque é aqui
    que mora o **critério** do itálico, e o dia em que a cobertura mínima dele precisar ser
    diferente da do negrito é este o lugar de mudar.
    """
    return camada.marcar(bboxes, spans, registra=registra, minimo=minimo)


def spans_de_italico(page: object) -> list[camada.Retangulo]:
    """Os retângulos em itálico da página, em **pontos do PDF**. Vazio quando não há nenhum."""
    return camada.spans_com(page, _span_e_italico)


def linhas_de_italico(page: object) -> list[camada.LinhaDeCamada]:
    """As linhas da camada com o pendor marcado **caractere a caractere** (S-429).

    O irmão fino de `spans_de_italico`, e o que ele acrescenta é maior aqui que no peso: das 407
    linhas com itálico da amostra do acervo, **279 (68,6%) misturam pendor dentro de si** -- a
    citação que começa no meio da linha, o nome de abertura no meio da frase. Ver "A régua desceu
    ao caractere" em `text/camada.py`."""
    return camada.linhas_com(page, _span_e_italico)


def documento_registra_italico(doc: object, *, amostra: int = camada.PAGINAS_DE_AMOSTRA) -> bool:
    """Este documento registra pendor de fonte em algum lugar? Ver `text/camada.py`.

    **É a pergunta que separa `False` de `None`**: uma página sem itálico num livro que o registra
    é "aqui não tem"; num livro que não o registra é "não se sabe".
    """
    return camada.documento_registra(doc, _span_e_italico, amostra=amostra, marca="italico")

PENDOR_DE_ITALICO = 0.05
"""Deslocamento do centroide de tinta do topo em relação ao da base, em larguras de box.

Acima disto a linha está inclinada. Medido: itálico em 0,116 e texto em pé em 0,000 -- o corte
fica no meio de um vão de mais de duas ordens de grandeza."""

MIN_BOXES_PARA_MEDIR = 8
"""Abaixo de tantos boxes a mediana do pendor é ruído, e a linha não é declarada itálica.

Uma linha de três caracteres -- um número de lance, um rótulo de eixo -- não tem população para
medir inclinação nenhuma, e chutar ali trocaria `/` em notação, que é onde o `/` é legítimo."""

TROCA = {"/": "l"}
"""O que uma linha itálica corrige. **Um par só, e é o único que foi medido.**

`I` maiúsculo também sai `/` no mesmo trecho, e **não** entra: escolher entre `l` e `I` precisa de
caixa, e caixa nesse par não é altura -- os dois são hastes da mesma altura. Isso é do léxico."""


def pendor_do_box(binaria: np.ndarray, caixa: Caixa) -> float | None:
    """Quanto o topo do glifo pende à direita da base, em larguras de box. `None` se não dá medir.

    O sinal é o do itálico: positivo quando o traço se inclina para a direita, que é o sentido de
    toda fonte itálica latina. Box com menos de quatro linhas de pixel não tem duas metades, e
    devolve `None` em vez de um número inventado.
    """
    recorte = binaria[caixa.y1 : caixa.y2, caixa.x1 : caixa.x2]
    if recorte.size == 0 or recorte.shape[0] < 4 or caixa.largura <= 0:
        return None
    meio = recorte.shape[0] // 2

    def centro(bloco: np.ndarray) -> float | None:
        _, xs = np.nonzero(bloco)
        return float(xs.mean()) if xs.size else None

    topo, base = centro(recorte[:meio]), centro(recorte[meio:])
    if topo is None or base is None:
        return None
    return (topo - base) / caixa.largura


def inclinacao_do_box(binaria: np.ndarray, caixa: Caixa) -> float | None:
    """A inclinação do traço em `dx/dy` -- que **não** é o que `pendor_do_box` devolve.

    **As duas funções existem porque são duas grandezas, e confundi-las já custou uma fórmula
    errada num relatório.** `pendor_do_box` devolve o deslocamento dos centroides *em larguras de
    box*: é um traço de forma, e serve para o que ele foi calibrado -- separar linha itálica de
    linha reta, com o corte de `PENDOR_DE_ITALICO` medido nessa escala. Esta devolve `dx/dy`, que
    é o que se multiplica por um Δy para achar quantos **pixels** um ponto se desloca.

    A conversão é `2 · pendor · largura / altura`, e o `2` é a meia altura: os dois centroides que
    `pendor_do_box` compara distam ~`altura/2`.

    **Sem ela o número é quase cego para a inclinação**, porque num bbox apertado a largura cresce
    junto com o pendor e o divisor cancela o sinal. Medido em traços sintéticos de inclinação
    conhecida, em três espessuras cada:

        inclinação real   pendor bruto            convertido
        0,35              0,409 / 0,348 / 0,290   0,348 nas três
        0,20              0,364 / 0,286 / 0,222   0,200 nas três
        0,10              0,286 / 0,200 / 0,143   0,100 nas três

    O bruto de um traço **fino** a 0,10 (0,286) é maior que o de um traço **grosso** a 0,35
    (0,290): ordenar por pendor bruto não ordena por inclinação.
    """
    pendor = pendor_do_box(binaria, caixa)
    if pendor is None or caixa.altura <= 0:
        return None
    return 2.0 * pendor * caixa.largura / caixa.altura


def inclinacao_da_linha(binaria: np.ndarray, caixas: Sequence[Caixa]) -> float | None:
    """A mediana das inclinações dos boxes da linha, em `dx/dy`.

    **A conversão entra antes da mediana, e essa ordem é obrigatória**: a mediana de valores
    normalizados cada um pela *sua* largura não tem largura única que a desfaça depois. Os três
    valores brutos da tabela acima, para a mesma inclinação real, são a prova.
    """
    return _mediana_dos_boxes(inclinacao_do_box, binaria, caixas)


def pendor_da_linha(binaria: np.ndarray, caixas: Sequence[Caixa]) -> float | None:
    """A mediana do pendor dos boxes da linha. `None` quando não há boxes o bastante.

    Mediana e não média pela razão de sempre: um glifo de xadrez ou um respingo no meio da linha
    move a média e não move a mediana.
    """
    return _mediana_dos_boxes(pendor_do_box, binaria, caixas)


def extremos_endireitados(
    binaria: np.ndarray, caixas: Sequence[Caixa], inclinacao: float
) -> list[tuple[float, float]]:
    """`(esquerda, direita)` da tinta de cada caixa com a inclinação da linha desfeita, em pixels.

    Cada ponto de tinta anda `inclinacao · (y - base)` em x, e a base é **uma só para a linha** (a mediana dos
    fundos): com uma base por caixa, a caixa alta e a baixa andariam por réguas diferentes, e o vão entre elas
    mudaria de mentira. A direita é exclusiva, como `Caixa.x2`. Caixa sem tinta anda pelo centro.

    É o que `linhas.texto_da_linha(endireitados=)` usa para achar o espaço que o retângulo reto perde em
    itálico: a cauda do `p` entra debaixo do `n`, e `on page` saía `onpage`. Ver `linhas.VAO_ENDIREITADO`.
    """
    if not caixas:
        return []
    base = float(np.median([c.y2 for c in caixas]))
    extremos: list[tuple[float, float]] = []
    for caixa in caixas:
        ys, xs = np.nonzero(caixa.recortar(binaria))
        if xs.size == 0:
            desvio = inclinacao * ((caixa.y1 + caixa.y2) / 2 - base)
            extremos.append((caixa.x1 + desvio, caixa.x2 + desvio))
            continue
        endireitado = xs + caixa.x1 + inclinacao * (ys + caixa.y1 - base)
        extremos.append((float(endireitado.min()), float(endireitado.max()) + 1.0))
    return extremos


def _mediana_dos_boxes(
    medida: Callable[[np.ndarray, Caixa], float | None], binaria: np.ndarray, caixas: Sequence[Caixa]
) -> float | None:
    """A mediana de `medida` nos boxes que respondem, ou `None` com menos de `MIN_BOXES_PARA_MEDIR` deles.

    É a regra da linha para as duas medidas por box (S-864): o box que não responde não conta, e uma
    linha de três boxes não tem população para dizer nada.
    """
    medidas = [m for m in (medida(binaria, c) for c in caixas) if m is not None]
    if len(medidas) < MIN_BOXES_PARA_MEDIR:
        return None
    return float(np.median(medidas))


def declarar(
    binaria: np.ndarray, caixas: Sequence[Caixa], *, corte: float | None = None
) -> bool | None:
    """A linha está inclinada -- ou **não deu para medir** (S-236).

    Três estados, e o terceiro é o item: `None` é "não se sabe", e não é o mesmo que `False`. Uma
    linha de três boxes não tem população para medir inclinação nenhuma (ver `MIN_BOXES_PARA_MEDIR`),
    e dizer que ela está em pé seria afirmar sobre o que não se olhou. É o mesmo idioma de
    `LinhaLida.negrito`, e pela mesma razão.

    `e_italica` continua existindo e continua achatando `None` em `False`, porque no caminho da
    **correção** é isso que se quer: não se troca `/` por `l` sobre uma dúvida.
    """
    pendor = pendor_da_linha(binaria, caixas)
    if pendor is None:
        return None
    return pendor >= (PENDOR_DE_ITALICO if corte is None else corte)


def e_italica(binaria: np.ndarray, caixas: Sequence[Caixa], *, corte: float | None = None) -> bool:
    """A linha está inclinada? `corte=None` lê `PENDOR_DE_ITALICO` na hora da chamada.

    Não medir é responder `False`: quem chama isto vai **trocar um caractere**, e a dúvida não
    autoriza a troca. Quem quer a diferença entre "está em pé" e "não se mediu" chama `declarar`.
    """
    return declarar(binaria, caixas, corte=corte) is True


def corrigir(
    lidos: Sequence[tuple[str, float]],
    probs: np.ndarray,
    caixas: Sequence[Caixa],
    idx_to_char: dict[int, str],
    binaria: np.ndarray,
    *,
    corte: float | None = None,
    italica: bool | None = None,
) -> list[tuple[str, float]]:
    """Numa linha itálica, `/` vira `l`. Fora dela, a saída é a entrada.

    A troca só acontece se a classe de destino existir no modelo, e a confiança devolvida é a
    **dela** -- a mesma regra dos módulos irmãos, e pelo mesmo motivo.

    `italica` é a resposta de `declarar` quando quem chama **já a mediu**. Serve para o leitor não
    varrer os boxes duas vezes na mesma linha -- uma para gravar o campo da S-236, outra para
    decidir a troca -- e é o que sustenta a frase de que a S-236 custa zero de tempo de leitura.
    """
    if not lidos or not caixas:
        return list(lidos)
    inclinada = e_italica(binaria, caixas, corte=corte) if italica is None else italica
    if not inclinada:
        return list(lidos)

    indices = {c: i for i, c in idx_to_char.items() if c in TROCA.values()}
    saida: list[tuple[str, float]] = []
    for k, (char, confianca) in enumerate(lidos):
        destino = TROCA.get(char)
        if destino is None or destino not in indices or k >= probs.shape[0]:
            saida.append((char, confianca))
            continue
        saida.append((destino, float(probs[k, indices[destino]])))
    return saida


__all__ = [
    "BIT_DE_ITALICO",
    "FONTE_ITALICO",
    "MIN_BOXES_PARA_MEDIR",
    "PENDOR_DE_ITALICO",
    "TROCA",
    "documento_registra_italico",
    "linhas_de_italico",
    "spans_de_italico",
    "corrigir",
    "declarar",
    "e_italica",
    "extremos_endireitados",
    "pendor_da_linha",
    "pendor_do_box",
]
