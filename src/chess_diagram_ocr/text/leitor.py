"""A página inteira lida como texto, e não só a faixa de legenda (S-211).

**Por que este módulo nasceu.** Da S-184 à S-199 o projeto montou tudo que é preciso para ler
texto de página -- binarização, box de caractere, linha, coluna, parágrafo, tabela, tarja -- e o
único cliente disso era `recognizer.GlyphRecognizer`, que lê **um recorte**: a faixa de legenda
que a `ocr_caption` manda. Ler o livro é outro pedido, e ele não estava servido por ninguém.

## O defeito que este módulo existe para não ter: a escala medida antes de excluir o diagrama

`GlyphRecognizer.read` faz, nesta ordem, `escala_de_texto(binaria)` e depois
`excluir_diagramas(...)`. Para uma faixa de legenda a ordem não importa, porque não há diagrama
dentro dela. Para a página inteira ela é o defeito: a escala é uma **mediana ponderada por massa
de tinta**, e as peças de um diagrama impresso têm 86 px de altura contra 23 de uma letra -- e
massa de tinta muito maior. A escala sai medindo o tabuleiro.

Medido em 2026-08-24, página 20 do `Reinfeld 1001` a 220 dpi:

    escala na página inteira            86      <- é a altura de uma peça
    escala com o diagrama mascarado     42
    altura real da letra (mediana)      23

E o efeito na leitura é total, não parcial: com escala 86 a peneira de área
(`MIN_AREA_GLIFO x escala²`) descarta **todas** as letras, e das 441 componentes da página
sobraram 3 caixas. A página lia uma linha.

`escala_fora_dos_diagramas` é a correção, e ela é uma função à parte em vez de uma mudança em
`read`: a assinatura de `read` já aceita `escala=`, exatamente para o caso de quem tem uma régua
melhor que a que ela mediria -- e mexer na ordem interna dela mexeria no caminho da legenda, que
está medido e não é o que este item pediu.

## O padrão é o classificador deste projeto, e a camada de texto é a exceção

**A primeira versão deste módulo tinha isto invertido.** Ela preferia a camada de texto do PDF
onde ela existisse -- 25 dos 42 livros de `PDF/` --, com o argumento de que a camada não é OCR: é
o que o editor escreveu, e vale 1,0 de confiança. O argumento vale para prosa. Para **notação de
xadrez** ele é falso, e o número diz de que tamanho.

### A camada de texto não codifica figurina

Medido em 2026-08-24 sobre 16 páginas de 4 livros que **têm** camada:

    fonte da leitura     figurinas Unicode (♔-♟)     notação ASCII (Nf3, Bxd4)
    camada de texto                            0                          212
    classificador                            360                           52

**Zero.** Não é "pouca precisão": onde o livro imprime `♘`, a camada devolve o codepoint cru da
fonte de xadrez, sem mapeamento nenhum -- no `AAGAARD`, `2.♘xd4 dxc2!` sai da camada como
`2.l0xd4 dxc2!`, e `33.♕a6!` sai como `33.fta6!`. O texto **parece** prosa e passa por qualquer
verificação de "tem texto?", e é justamente por isso que o defeito atravessou a primeira versão.

### E não há convenção comum entre livros

Nos mesmos 4 livros a camada usa três codificações diferentes: o `Dvoretsky` escreve o lance em
ASCII (`1.Kf2`), o `AAGAARD` numa fonte de xadrez sem mapeamento, e o `Kemeri` em ASCII outra vez.
Um consumidor da camada teria de saber de qual livro veio a página para saber o que a string
significa -- que é o oposto do que um formato de texto deveria custar.

Por isso `MOTOR_PADRAO` é `glifo`. `--motor camada` continua existindo para quem quiser a camada
de um livro específico, e `auto` é o glifo com a camada como **reserva**, só para o caso de os
pesos não carregarem -- e nesse caso quem cai avisa, em vez de trocar de motor em silêncio.

**Continua não havendo voto entre os dois**, e por isso a `PaginaLida` registra em cada bloco de
qual deles ele veio: a procedência é o que permite comparar depois sem remedir.

## Quem lê o quê, depois da régua da prosa (S-771)

O padrão continua `glifo`, em `auto` também. `camada_prosa` lê a prosa da camada nos livros digitais admitidos e a notação pelo glifo;
`fusao` lê a prosa pelo Tesseract e a notação pelo glifo, com `text/arbitro.py` julgando o lance e a figurina. Sem Tesseract, `fusao` é
o glifo, com aviso. Quem decide trocar o padrão é o portão G102, e ele **não passou**: no ouro-teste, fusão 2,11% contra a meta de 0,8%,
e Tesseract nas linhas certas 0,15% (`docs/metrics/texto_prosa_portoes_20261106.json`). O que falta é leiaute, não reconhecimento.

## O separador de colado paga na página, e a primeira medição não viu

**Esta seção existia dizendo o contrário, e a correção é o item.** Em 2026-08-24 eu medi o
separador da S-186 na página, achei ruído e o deixei desligado. O dono do projeto trouxe então uma
página de texto **itálico**, e ali a conclusão se inverte -- em itálico as letras encostam, e é
justamente onde o separador serve.

O que a primeira medição não viu, e por quê:

1. **a população.** Foram 12 páginas de prosa **em pé**. Itálico não estava lá, e é o caso;
2. **a régua.** Media CER e recall de número de lance. Nenhuma das duas enxerga `M♔king`, que é um
   par de letras colado lido como um símbolo de xadrez -- o erro custa dois caracteres num texto de
   mil, e apaga um nome próprio;
3. **a ordem.** Ela rodou **antes** das quatro correções de geometria. Com elas dentro, o que
   sobra para o separador é outro conjunto.

Remedido em 21 páginas de 7 livros, com as correções de geometria ligadas:

    referência                         páginas   nunca    auto      melhoram/pioram
    camada editorada (confiável)            11   0,1077   0,1071    3 / 0
    camada de OCR (suspeita)                10   0,2032   0,1953    6 / 3
    só as páginas com itálico                4   0,1227   0,1207    3 / 0

**Na referência confiável, `auto` não piora uma única página.** O ganho de CER é pequeno -- 0,0006
--, e a evidência forte não é ele: é o caso nomeado.

    nunca   Thus we s♔ that   ·   M♔king   ·   Mcoking
    auto    Thus we see that  ·   Mecking  ·   Mecking

O modo `sempre` continua fora, e agora com o motivo à vista: ele parte **figurina correta**
(`♘f4` vira `♘1f4`), e é exatamente isso que o árbitro do `auto` recusa. Custo do `auto`: 1,58 s
para 1,67 s por página.

## O separador na faixa de legenda continua desligado

A S-186 estava medida só em **faixa de legenda** (`docs/metrics/texto_colados.json`), onde perde.
A pergunta reabriu com um caso concreto de página: `40` saiu `co` e `44` saiu `M`. O argumento
para reabrir era estrutural e parecia forte -- o modelo **não tem nenhuma ligadura de dois
dígitos** (não existe `ligature_40`), então um par colado só poderia sair como uma classe de um
caractere ou como uma ligadura de **letras**, e cortar seria a única saída.

Medido em 12 páginas de 4 livros (`docs/metrics/texto_pagina.json`, bloco `colados`):

    modo      CER      vs nunca    número de lance de 2 dígitos
    nunca     0,2696    --         97 de 104   (93,3%)
    auto      0,2688    -0,0009    97 de 104   (93,3%)
    sempre    0,2826    +0,0129    97 de 104   (93,3%)

**Idêntico nos três modos.** E a razão é que a hipótese estava errada: os dígitos **não estão
colados**. Só 2,1% das caixas da p30 do `Kemeri` passam do piso de largura, e os números perdidos
não estão entre elas -- `10.` sai `1o.`, com o zero lido como `o` minúsculo, em **dois boxes bem
segmentados**. Os de dois dígitos que acertam (`12. Ta1`, `16. c4`, `22. Db3`) já vinham separados.
Não há o que cortar.

Fica registrado porque o erro de diagnóstico é o achado: `40`→`co` **parece** um corte perdido e é
duas confusões de um caractere. Quem for atrás dessa família de erro deve ir para o léxico da
S-209 ou para o treino, e não para a geometria.

## O modo bloco da S-188 saiu da página, e o número é o motivo

Remedido só na prosa (S-726, `docs/metrics/texto_prosa_bloco_2026-11-06.json`, 27 folhas de 5 livros digitais): **6,33%** de CER
de prosa, contra 0,95% do glifo sozinho e 0,24% da fusão, e revocação de figurina de 33%. A tabela abaixo é a medição de agosto, que
misturava prosa com notação, e já tinha dito o mesmo.

A S-188 prometia o maior ganho do plano -- 72,8% para 91,2% de acerto de caractere, medido no
projeto de origem sobre faixas de legenda -- e na página ela **não paga**. Medido em 2026-08-24
sobre 10 páginas de 2 livros, com a camada de texto da própria página como referência
(`docs/metrics/texto_pagina.json`):

    livro                       páginas    glifo    + bloco (S-188)    custo
    AAGAARD (camada de OCR)           6   0,1559             0,1468    1,0 s -> 40,7 s
    Dvoretsky (nativo digital)        4   0,1154             0,1414    0,5 s -> 33,6 s
    ---------------------------------------------------------------------------------
    média                            10   0,1397             0,1446      ~50x

No livro nativo digital ele **piora** 22,5%, e mesmo onde ajuda o ganho é de 0,009 de CER por 40
vezes o tempo. O ganho da medição de origem era sobre **faixa de legenda**, que é texto curto e isolado:
`GlyphRecognizer` e `leitura_de_linha.em_bloco` ficam para ela. A página não é aquele caso.

## O que o número de CER inclui, e o que ele não prova

A referência é a camada de texto da mesma página, e ela **não é verdade de referência humana**: no
`AAGAARD` a camada é OCR de terceiro e traz os próprios erros (`6Jm gdd 1 7.gee 1` é literal do
arquivo). Isso põe um piso no CER que não é do glifo. A comparação entre as duas colunas continua
válida -- as duas são medidas contra a mesma referência --, mas **o valor absoluto de 0,14 não é o
erro do modelo**, e transformá-lo em "86% de acerto" seria inventar um número.
"""

from __future__ import annotations

import logging
import math
import re as _re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

import chess
import numpy as np

from ..config import DEFAULT_DPI
from ..fontes_de_xadrez import MIN_ROTULOS_DE_EIXO, ROTULO_DE_EIXO
from . import a_redondo as _a_redondo
from . import acento as _acento
from . import admissao as _admissao
from . import algarismo_descido as _algarismo_descido
from . import arbitro as _arbitro
from . import boxes as _boxes
from . import caixa_alta as _caixa_alta
from . import camada as _camada
from . import camada_prosa as _camada_prosa
from . import casa_baixa as _casa_baixa
from . import colados as _colados
from . import colunas as _colunas
from . import confianca_palavra as _confianca_palavra
from . import dicionario as _dicionario
from . import empilhados as _empilhados
from . import espacado as _espacado
from . import eszett as _eszett
from . import faixas as _faixas_mod
from . import figurina_em_palavra as _figurina
from . import fronteira as _fronteira
from . import fusao as _fusao
from . import gigantes as _gigantes
from . import guarda_de_leitura as _guarda
from . import italico as _italico
from . import leitor_de_linha as _leitor_de_linha
from . import ligadura as _ligadura
from . import linhas as _linhas_mod
from . import marca_fina as _marca_fina
from . import moldura as _moldura
from . import n_largo as _n_largo
from . import negrito as _negrito
from . import notacao as _notacao
from . import numero as _numero
from . import paragrafos as _paragrafos
from . import pedaco_cortado as _pedaco_cortado
from . import poeira as _poeira
from . import quadros as _quadros
from . import regioes as _regioes
from . import s_oito as _s_oito
from . import t_reto as _t_reto
from . import tesseract as _tesseract
from . import traco as _traco
from . import traco_vertical as _traco_vertical
from . import trema as _trema
from . import vizinhas as _vizinhas
from . import z_dois as _z_dois
from .binarizacao import binarize
from .colados import arbitro_de_confianca
from .folha_da_camada import FolhaDaCamada, LivroDaCamada
from .grade import Arranjo
from .leitor_de_linha import LeitorDeLinha
from .pagina import (
    CACHE_NAO_GRAVADO,
    CAMADA_NA_FOLHA,
    CAMADA_RECUSADA,
    FOLHA_NAO_LIDA,
    LEIAUTE_DE_RESERVA,
    LEITOR_INDISPONIVEL,
    LEITURA_COM_RUIDO,
    LEITURA_PARCIAL,
    Aviso,
    BlocoDeDiagrama,
    BlocoDeTexto,
    Coluna,
    Diagrama,
    Elemento,
    LinhaLida,
    PaginaLida,
    Procedencia,
    menos_confiavel,
    remapear_com_valor,
    sequencia_de_leitura,
    trechos_de_confianca,
    trechos_de_procedencia,
)

if TYPE_CHECKING:
    from ..pdf_io import OpenPdf
    from ..pdf_text import TextLine
    from .modelo import ClassificadorDeGlifo

logger = logging.getLogger(__name__)

MotorDeTexto = Literal["auto", "camada", "glifo", "camada_prosa", "fusao"]
MotorResolvido = Literal["camada", "glifo", "camada_prosa", "fusao"]
"""O que `motor_escolhido` devolve: **nunca** `auto`.

Tipo próprio e não `MotorDeTexto` porque a resposta decide de onde sai cada bloco, e "auto" não é
origem de coisa nenhuma -- é uma pergunta. `camada_prosa` e `fusao` também não são procedência: quem
combina dois leitores diz a procedência linha a linha (S-716, S-717)."""
MOTORES: tuple[MotorDeTexto, ...] = ("auto", "camada", "glifo", "camada_prosa", "fusao")

_MOTORES_DO_GLIFO: frozenset[str] = frozenset({"glifo", "camada_prosa", "fusao"})
"""Os que passam pela segmentação do glifo: a notação e o leiaute são dele, nos três (S-716, S-717)."""

COLADOS_NA_PAGINA = _colados.AUTO
"""O separador de glifo colado (S-186) na **página**, que não é o padrão dele na faixa.

`colados.PADRAO` continua `nunca`, e tem de continuar: aquele número foi medido sobre 155 faixas
de legenda, e é o que descreve o que roda lá. Aqui a população é outra, e a medição também.

**Este item já tinha sido medido e recusado, e a recusa estava errada.** Ver "O separador de
colado paga na página, e a primeira medição não viu" no cabeçalho."""

MOTOR_PADRAO: MotorDeTexto = "glifo"
"""Quem lê por omissão: **o classificador treinado neste projeto**, e não a camada do PDF.

O porquê inteiro está em "A camada de texto não codifica figurina", no cabeçalho. Em uma linha:
a camada não erra *um pouco* na notação de xadrez, ela **não a representa** -- e para o que sobra
não há convenção comum entre livros."""

MIN_CARACTERES_DE_CAMADA = 40
"""Abaixo disto a camada de texto não conta como camada, e `auto` vai para o glifo.

**Não é zero, e o motivo está no acervo.** O `Reinfeld 1001` tem mediana de 3 caracteres por
página: cada página traz o número do exercício como texto de verdade e o resto como imagem
escaneada. Aceitar essa camada como "a página tem texto" faria o livro inteiro sair com uma linha
por página. 40 é uma linha curta de prosa -- menos que isso não é o corpo de uma página."""

FOLGA_DA_MASCARA = 8
"""Pixels a mais de cada lado ao mascarar o diagrama antes de medir a escala.

Serve só para a borda do tabuleiro não sobrar na máscara; **não** é a margem que tira o rótulo
das casas do texto -- essa é a `MARGEM_DIAGRAMA` da S-185, medida em alturas de caractere, e ela
não pode ser usada aqui porque é justamente a escala que ainda não se sabe."""


Retangulo = tuple[float, float, float, float]


def _retangulo(valores: Sequence[float]) -> Retangulo:
    """Quatro floats, com a **forma** que o resto do módulo declara.

    Existe porque `tuple(float(v) for v in r)` é `tuple[float, ...]` para o verificador de tipo, e
    um retângulo de três ou de cinco números atravessaria o módulo inteiro sem ninguém reclamar.
    """
    x0, y0, x1, y1 = valores
    return (float(x0), float(y0), float(x1), float(y1))


@dataclass(frozen=True)
class _Cru:
    """Uma linha lida, antes de virar parágrafo. Geometria em **pixels** da página.

    `coluna` vem de quem leu, e não de quem monta. **É a correção do defeito central deste
    módulo**: no caminho do glifo a coluna é achada nas caixas de **caractere**, antes de as linhas
    existirem, porque `quebrar_em_linhas` junta numa linha só as duas colunas que compartilham a
    mesma banda -- e daí em diante não há como desfazer. Ver `segmentar`.
    """

    texto: str
    caixa: _boxes.Caixa
    confianca: float
    procedencia: Procedencia
    coluna: int = 0
    regiao: int = 0
    """Em que faixa horizontal da folha esta linha está (S-507). Mesma história de `coluna`: quem
    leu a acha nas caixas de caractere, e quem monta não tem como redescobri-la nas linhas."""

    negrito: bool | None = None
    """`None` é "não se sabe" -- ver `text/negrito.py`. Quem preenche é `ler_pagina`, que é quem
    tem o documento na mão; `linhas_do_glifo` e `linhas_da_camada` deixam em `None`."""

    italico: bool | None = None
    """`None` é "não se sabe" -- ver `text/italico.py`. Ao contrário do negrito, quem preenche é
    `linhas_do_glifo`, que é quem tem a **binária** na mão: o pendor sai da imagem, e a camada de
    texto não passa por ela. Ver S-236."""

    negrito_em: tuple[tuple[int, int], ...] = ()
    """Onde o peso está dentro de `texto`. Ver `pagina.LinhaLida.negrito_em` (S-429)."""

    italico_em: tuple[tuple[int, int], ...] = ()
    """Onde o pendor está dentro de `texto`. Ver `pagina.LinhaLida.italico_em` (S-429)."""

    confiancas: tuple[float, ...] = ()
    """A confiança de cada caractere que não é espaço, quando o glifo leu. Vazio é "não se sabe" (S-718)."""

    revisar_em: tuple[tuple[int, int], ...] = ()
    """Quais palavras pedem olho. Ver `pagina.LinhaLida.revisar_em` (S-718)."""

    procedencia_em: tuple[tuple[int, int, Procedencia], ...] = ()
    """De quem é cada trecho. Ver `pagina.LinhaLida.procedencia_em` (S-722)."""

    confianca_em: tuple[tuple[int, int, float], ...] = ()
    """Quanto vale cada palavra. Ver `pagina.LinhaLida.confianca_em` (S-722)."""

    letras: tuple[_boxes.Caixa, ...] = ()
    """As caixas de caractere da linha, quando o glifo leu: dizem ao recorte o que é tinta dela (S-773)."""


def _envolver(caixas: Sequence[Retangulo]) -> Retangulo:
    if not caixas:
        return (0.0, 0.0, 0.0, 0.0)
    return (
        min(c[0] for c in caixas),
        min(c[1] for c in caixas),
        max(c[2] for c in caixas),
        max(c[3] for c in caixas),
    )


def escala_fora_dos_diagramas(
    binaria: np.ndarray,
    diagramas: Sequence[Retangulo] = (),
    *,
    folga: int = FOLGA_DA_MASCARA,
) -> int:
    """A altura de caractere da página, medida **sem** o que está dentro de um diagrama.

    Ver "O defeito que este módulo existe para não ter", no cabeçalho. Os retângulos vêm em pixels
    da mesma imagem. Sem diagrama nenhum é `escala_de_texto` e não copia a imagem.
    """
    if binaria.size == 0:
        return 0
    if not diagramas:
        return _boxes.escala_de_texto(binaria)

    altura, largura = binaria.shape[:2]
    mascarada = binaria.copy()
    for x0, y0, x1, y1 in diagramas:
        ex0 = max(0, int(x0) - folga)
        ey0 = max(0, int(y0) - folga)
        ex1 = min(largura, int(x1) + folga)
        ey1 = min(altura, int(y1) + folga)
        if ex1 > ex0 and ey1 > ey0:
            mascarada[ey0:ey1, ex0:ex1] = 0

    escala = _boxes.escala_de_texto(mascarada)
    if escala > 0:
        return escala
    # A página é **só** diagrama: mascarar apagou toda a tinta. Devolver 0 faria a peneira de área
    # aceitar tudo; medir na imagem inteira dá a régua do tabuleiro, que é a única que existe ali.
    return _boxes.escala_de_texto(binaria)


def _caixa_de(retangulo: Sequence[float]) -> _boxes.Caixa:
    x0, y0, x1, y1 = retangulo
    return _boxes.Caixa(int(x0), int(y0), int(x1), int(y1))


def linhas_da_camada(page: object, *, escala_px: float) -> list[_Cru]:
    """As linhas da camada de texto do PDF, em pixels da página renderizada.

    `escala_px` é `dpi / 72`: a camada mora em pontos e a geometria deste módulo é em pixels, e
    converter aqui em vez de mais tarde é o que impede as duas de se misturarem.

    Confiança 1,0 e procedência `camada` para todas, e não é otimismo: a camada de texto **não é
    uma leitura**, é o que o gerador do PDF escreveu. Ver `pdf_text.TextLine.confidence`.
    """
    from ..pdf_text import page_text_lines

    cruas: list[_Cru] = []
    for linha in page_text_lines(page):
        texto = linha.text.strip()
        if not texto:
            continue
        x0, y0, x1, y1 = linha.bbox
        cruas.append(
            _Cru(
                texto=texto,
                caixa=_caixa_de((x0 * escala_px, y0 * escala_px, x1 * escala_px, y1 * escala_px)),
                confianca=float(linha.confidence),
                procedencia="camada",
            )
        )
    return cruas


def _colapsar_espaco(texto: str) -> str:
    """Espaços repetidos viram um. Nasceu com a leitura em blocos, que os produzia aos pares, e fica de guarda.

    `texto_da_linha` põe um espaço onde o vão entre boxes é largo, e a linha que já traz um espaço
    sairia com dois: `e5,  but`. Colapsar
    aqui, e não em `texto_da_linha`: aquela função está medida no caminho da legenda, e um espaço a
    menos ali mudaria um CER publicado.
    """
    return " ".join(texto.split())


def segmentar(
    imagem_rgb: np.ndarray,
    diagramas: Sequence[Retangulo] = (),
    *,
    escala: int | None = None,
    empilhados: bool = True,
    dpi: int | None = None,
) -> tuple[np.ndarray, np.ndarray, int, list[_boxes.Caixa], list[_regioes.Regiao]]:
    """`(cinza, binaria, escala, caixas de caractere, regiões)` -- a página antes da linha.

    **A ordem destas quatro coisas é o item, e ela estava invertida.** A primeira versão deste
    módulo mandava a página inteira para `GlyphRecognizer.read`, que é um leitor de **faixa**: ele
    quebra em linhas sobre a imagem toda, e numa página de duas colunas as duas linhas que
    compartilham a banda viram **uma** linha. Medido em 2026-08-24 na página 58 do `AAGAARD`:

        `This is a big mistake. The rook is needed to after 44...Qxd1 45.c8=Q Kf6! ...`
                    coluna da esquerda            coluna da direita

    Depois disso não há como desfazer -- a linha já está costurada --, e a coluna detectada a
    partir dessas caixas é **uma**. O CER contra a camada de texto foi de 0,7861 com o texto
    intercalado contra 0,0475 na página de coluna única do mesmo livro: o erro era todo de ordem,
    e nenhum dele era de reconhecimento.

    Por isso a coluna é achada aqui, nas caixas de **caractere**, que é a população para que
    `colunas.calha` foi medida -- e por isso ela é chamada sem `calha_minima`: o piso de largura
    mediana de caractere é o certo quando as caixas são caracteres. Ver `calha_de_linhas`, que é o
    remendo do caminho da camada, onde só existem linhas.

    **O que sai é região, e não coluna** (S-507): a folha de prosa em duas colunas quase sempre
    traz um bloco de largura inteira, e a calha dele não atravessa a folha. Ver `text/regioes.py`.

    `dpi` liga a S-599: com ele, as faixas de texto claro sobre fundo preto (o cabeçalho das
    soluções do Yusupov) são viradas em tinta sobre papel **antes** da binária, e as letras delas
    passam a ser caixas de caractere como as outras. Sem ele nada é tocado -- a régua da faixa é
    física, e sem saber o DPI não há como medi-la. Ver `text/faixas.py`.
    """
    import cv2

    cinza = cv2.cvtColor(imagem_rgb, cv2.COLOR_RGB2GRAY) if imagem_rgb.ndim == 3 else imagem_rgb
    cinza = np.ascontiguousarray(cinza)
    if dpi:
        cinza, _faixas = _faixas_mod.desinverter_faixas(cinza, dpi)
    binaria = binarize(cinza)
    # **Antes da escala e das caixas** (S-711): a moldura que envolve a folha é um contorno só, e as caixas
    # são externas, então tudo o que está dentro dela deixava de existir. Ver `text/moldura.py`.
    binaria, _molduras = _moldura.tirar_moldura(binaria)
    if escala is None:
        escala = escala_fora_dos_diagramas(binaria, diagramas)
    if escala <= 0:
        return (cinza, binaria, 0, [], [])

    # **A binária entra para o pingo do itálico** (`i` que sai `l` + `'`): sem ela a régua de
    # sobreposição é horizontal e o itálico é uma inclinação. Ver `boxes.unir_pingos`.
    caixas = _boxes.unir_pingos(
        _poeira.sem_poeira(_boxes.caixas_de_caractere(binaria, escala=escala)), escala=escala, binaria=binaria
    )
    # **E a serifa que o scan soltou do `s`** (`isL`, `wasL`), que está dentro do retângulo dele.
    caixas = _boxes.unir_serifas(caixas, escala=escala, binaria=binaria)
    if empilhados:
        # **`:`, `;` e `=` são dois contornos**, e sem isto o classificador nunca vê nenhum dos
        # três inteiro -- ele responde `.` duas vezes, corretamente. Ver `text/empilhados.py`.
        caixas = _empilhados.unir(
            caixas, escala=escala, extras=_empilhados.barras(binaria, escala=escala)
        )
        caixas = _linhas_mod.ordem_em_faixa(caixas)
    if diagramas:
        caixas = _boxes.excluir_diagramas(
            caixas, [_retangulo(r) for r in diagramas], escala=escala
        )
    if not caixas:
        return (cinza, binaria, escala, caixas, [])
    # **O quadro emoldurado é região de uma coluna** (S-583): a moldura chega aqui como uma caixa
    # larga, alta e oca, e sem isto ela fecha a calha das soluções em cima dela.
    quadros = _quadros.molduras_nas_caixas(caixas, binaria, escala=escala)
    # **Depois de medir o quadro, e antes da região e da linha** (S-712): a faixa lateral chega aqui como uma
    # caixa só, da altura da folha, e abre uma banda que engole a coluna. Ver `text/gigantes.py`.
    caixas = list(_gigantes.sem_gigantes(caixas, binaria, escala=escala))
    if not caixas:
        return (cinza, binaria, escala, caixas, [])
    # **A poeira de scan não cobre x nenhum na calha** (S-584): aqui as caixas são caracteres, e
    # a escala diz o que é letra e o que é risco.
    regioes = _regioes.detectar_regioes(caixas, quadros=quadros, escala=escala)
    return (cinza, binaria, escala, caixas, regioes)


Lidos = list[tuple[str, float]]
"""`(caractere, confiança)` de cada caixa de uma linha, na ordem das caixas."""


@dataclass(frozen=True)
class LinhaDoGlifo:
    """O que um passo de correção do glifo enxerga de uma linha: as probabilidades e a geometria dela."""

    probs: np.ndarray
    grupo: Sequence[_boxes.Caixa]
    idx_to_char: dict[int, str]
    binaria: np.ndarray
    escala: int
    pendor: bool | None


PassoDoGlifo = Callable[[Lidos, LinhaDoGlifo], Lidos]
"""Uma correção do que o classificador leu numa linha (S-860). Não é `Correcao`, que é a correção humana."""


def _passo_traco(lexico: frozenset[str]) -> PassoDoGlifo:
    def passo(lidos: Lidos, linha: LinhaDoGlifo) -> Lidos:
        # O resize apaga a proporção: o ponto em negrito é um quadrado, e o traço esticado para 32x32 também; e o
        # hífen e o travessão são o mesmo retângulo. Antes da `marca_fina`, que julga o ponto.
        lidos = _traco.corrigir(lidos, linha.probs, linha.grupo, linha.idx_to_char, escala=float(linha.escala))
        # O traço vertical esticado é a mesma imagem que o ponto: `will` -> `wi..` (S-730).
        return _traco_vertical.corrigir(lidos, linha.probs, linha.grupo, linha.idx_to_char, lexico, escala=float(linha.escala))

    return passo


def _passo_simples(corrigir: Callable[[Lidos, np.ndarray, Sequence[_boxes.Caixa], dict[int, str]], Lidos]) -> PassoDoGlifo:
    """O passo cuja correção só pede as probabilidades e as caixas: `marca_fina`, `empilhados` e `numeros`."""

    def passo(lidos: Lidos, linha: LinhaDoGlifo) -> Lidos:
        return corrigir(lidos, linha.probs, linha.grupo, linha.idx_to_char)

    return passo


def _passo_italico(lidos: Lidos, linha: LinhaDoGlifo) -> Lidos:
    # Em linha inclinada o `l` é um traço pendido, que é o desenho do `/`. `italica=pendor` passa a medição já
    # feita para declarar o pendor da linha: medir de novo dobraria o custo (S-236).
    return _italico.corrigir(lidos, linha.probs, linha.grupo, linha.idx_to_char, linha.binaria, italica=linha.pendor)


def _passo_do_dicionario(lexico: frozenset[str]) -> PassoDoGlifo:
    def passo(lidos: Lidos, linha: LinhaDoGlifo) -> Lidos:
        return _dicionario.corrigir(lidos, linha.probs, linha.grupo, linha.idx_to_char, lexico)

    return passo


@dataclass(frozen=True)
class OpcoesDoGlifo:
    """As nove chaves de correção e de segmentação do glifo (S-860). O porquê de cada uma está em `linhas_do_glifo`."""

    colados: str = COLADOS_NA_PAGINA
    caixa_alta: bool = True
    traco: bool = True
    marca_fina: bool = True
    empilhados: bool = True
    italico: bool = True
    dicionario: bool = True
    numeros: bool = True
    juntar_lance: bool = True

    def passos(self, lexico: frozenset[str], *, com_dicionario: bool = True) -> tuple[PassoDoGlifo, ...]:
        """As correções de geometria ligadas, **na ordem em que rodam**. O dicionário vai por último, e só com léxico.

        Por último é a ordem certa: as correções de geometria mudam a palavra que o dicionário vai julgar, e
        julgá-la antes delas seria julgar um texto que não é o que sai. `com_dicionario=False` é a leitura da folha:
        lá o dicionário roda na etapa do léxico (`_pelo_lexico`), depois do acento e do corte por léxico.
        """
        ligados: tuple[tuple[bool, PassoDoGlifo], ...] = (
            (self.traco, _passo_traco(lexico)),
            (self.marca_fina, _passo_simples(_marca_fina.corrigir)),
            # O resize apaga a proporção junto com o tamanho: fundido, o `=` sai `:`.
            (self.empilhados, _passo_simples(_empilhados.corrigir)),
            (self.italico, _passo_italico),
            # O oval dentro de um número é zero, e nenhuma palavra é dígito seguido de `o`.
            (self.numeros, _passo_simples(_numero.corrigir)),
        )
        passos = [passo for ligado, passo in ligados if ligado]
        if lexico and com_dicionario:
            passos.append(_passo_do_dicionario(lexico))
        return tuple(passos)


GLIFO_PADRAO = OpcoesDoGlifo()


@dataclass(frozen=True)
class _Classificacao:
    """O que vale para toda linha de uma folha: quem classifica, com que passos, e sobre que imagens."""

    cinza: np.ndarray
    binaria: np.ndarray
    escala: int
    classificador: ClassificadorDeGlifo
    caixa_alta: bool
    marca_fina: bool
    passos: tuple[PassoDoGlifo, ...]
    """As correções de geometria. O dicionário não está aqui: ele roda na etapa do léxico."""
    lexico: frozenset[str]
    sem_nomes: frozenset[str]
    """O léxico sem os nomes próprios, para os cortes curtos (S-731, S-732)."""
    juntar_lance: bool
    espaco_italico: bool = False


def _classificar(
    classificacao: _Classificacao, grupo: Sequence[_boxes.Caixa], recortes: list[np.ndarray], pendor: bool | None
) -> tuple[Sequence[_boxes.Caixa], Lidos]:
    """O que o classificador leu numa linha, com as correções ligadas, e as caixas dela depois delas.

    **Duas correções de geometria, e a mesma razão para as duas**: o recorte que o classificador recebe é o bbox
    apertado, então o que distingue dois glifos pelo *tamanho* (`s`/`S`) ou pela *posição na linha* (`'`/`,`) é
    apagado antes de ele ver a imagem. Sem correção nenhuma ligada, é `classificar` direto. **As caixas podem
    mudar**: a ligadura e as aspas juntam duas em uma (S-733, S-734).
    """
    classificador = classificacao.classificador
    if not (classificacao.caixa_alta or classificacao.passos or classificacao.lexico):
        return (grupo, classificador.classificar(recortes))
    probs = classificador.probabilidades(recortes)
    i2c = classificador.meta.idx_to_char
    lidos = (
        _caixa_alta.decidir(probs, [c.altura for c in grupo], i2c, caixas=grupo, escala=float(classificacao.escala))
        if classificacao.caixa_alta
        else [(i2c[int(probs[k].argmax())], float(probs[k].max())) for k in range(len(grupo))]
    )
    linha = LinhaDoGlifo(probs, grupo, i2c, classificacao.binaria, classificacao.escala, pendor)
    for passo in classificacao.passos:
        lidos = passo(lidos, linha)
    return _pelo_lexico(classificacao, linha, lidos)


def _pelo_lexico(classificacao: _Classificacao, linha: LinhaDoGlifo, lidos: Lidos) -> tuple[Sequence[_boxes.Caixa], Lidos]:
    """A etapa do léxico, depois da geometria: a caixa coerente, o acento, o corte e o dicionário, e então as caixas.

    A altura-de-x é medida uma vez, antes do acento, e serve ao corte por léxico e à fronteira (S-731, S-732).
    """
    probs, grupo, i2c, escala = linha.probs, linha.grupo, linha.idx_to_char, float(linha.escala)
    lexico, sem_nomes = classificacao.lexico, classificacao.sem_nomes
    if classificacao.caixa_alta:
        lidos = _caixa_alta.coerente(lidos, probs, grupo, i2c, sem_nomes)  # `DEFEsA`, versalete (S-731)
    xh = _caixa_alta.x_height_da_linha([c.altura for c in grupo], [c for c, _ in lidos], escala=escala)
    lidos = _traco_vertical.eles_colados(lidos, grupo, classificacao.binaria, xh=xh)  # `wiu`, `foUowing`
    lidos = _pedaco_cortado.corrigir(lidos, grupo, classificacao.binaria, lexico, xh=xh)  # `Sdiwarz`, `dodi`, `SChwan`
    # Antes de quem consulta o dicionário: `schwor2en` só vira `schwarzen` com o `z` no lugar.
    lidos = _z_dois.corrigir(lidos, probs, grupo, i2c, lexico, xh=xh)  # `schwar2e`, `2um`
    lidos = _s_oito.corrigir(lidos, probs, grupo, i2c, lexico, xh=xh)  # `8ich`, `h8t`, `8f3`
    ler_pedacos = _pedacos_de(classificacao.cinza, classificacao.classificador)
    lidos = _colados.par_largo(lidos, grupo, classificacao.binaria, lexico, ler_pedacos, xh=xh)  # `nac6` por `nach`
    lidos = _colados.algarismo_largo(lidos, grupo, classificacao.binaria, lexico, ler_pedacos, xh=xh)  # `Kampf6`, `Schwaf2`
    lidos = _t_reto.corrigir(lidos, grupo, classificacao.cinza, lexico, xh=xh)  # `haf` por `hat`, no `t` em cruz
    lidos = _a_redondo.corrigir(lidos, grupo, classificacao.cinza, lexico, xh=xh)  # `ouf` por `auf`, no `a` de um andar
    lidos = _acento.corrigir(lidos, probs, grupo, i2c, lexico)  # `näo` (S-735)
    # Depois do acento, que pula a palavra com caixa de duas letras: antes dele, `atuação` saía `atuaçäo`.
    lidos = _colados.haste_colada(lidos, grupo, classificacao.binaria, ler_pedacos, xh=xh)  # `Bhck`, `smdy`, `agamst`
    lidos = _colados.m_alto(lidos, grupo, classificacao.binaria, ler_pedacos, xh=xh)  # `me` por `the`, `omer` por `other`
    lidos = _colados.acento_largo(lidos, grupo, classificacao.binaria, lexico, ler_pedacos, xh=xh)  # `niát` por `nicht`
    # Antes da figurina, que pergunta ao dicionário pelo resto da palavra: `S♔waf2`.
    lidos = _casa_baixa.corrigir(lidos, grupo, classificacao.binaria, lexico, ler_pedacos, xh=xh)  # `dif8er`, `Schwaf2`
    lidos = _figurina.corrigir(lidos, grupo, classificacao.binaria, lexico, ler_pedacos, xh=xh)  # `s♔warz`, `♔is`
    # Depois do `ch` e do `th`, que dão ao dicionário o resto da palavra: `Sáwan`, `Schwan`, `Schwarz`.
    lidos = _n_largo.corrigir(lidos, grupo, classificacao.binaria, lexico, ler_pedacos, xh=xh)  # `Schwan`, `un` por `um`
    lidos = _algarismo_descido.corrigir(  # `Krie8e`, `imp9rtant`
        lidos, probs, grupo, i2c, classificacao.binaria, lexico, ler_pedacos, xh=xh
    )
    lidos = _colados.por_lexico(lidos, grupo, classificacao.binaria, lexico, sem_nomes, ler_pedacos, xh=xh)  # `tums` (S-732)
    if lexico:
        # **Por último entre as correções da imagem**: as de geometria mudam a palavra que o dicionário vai julgar.
        lidos = _dicionario.corrigir(lidos, probs, grupo, i2c, lexico)
    # Depois do dicionário, cuja lista em alemão perdeu os tremas: ele troca `über` por `ober`.
    lidos = _trema.corrigir(lidos, probs, grupo, i2c, classificacao.binaria, classificacao.cinza, lexico, xh=xh)  # `Kõnig`, `K6nig`
    lidos = _eszett.corrigir(lidos, grupo, lexico, xh=xh)  # `daB`, `läBt`: depois do trema, que a palavra precisa ter
    # Daqui em diante `probs` não casa mais com as caixas: duas delas podem virar uma.
    caixas, lidos = _ligadura.corrigir(lidos, grupo)  # `fi1rst` (S-733)
    if lexico:
        lidos = _traco_vertical.um_em_palavra(lidos, caixas, lexico, xh=xh)  # `p1ay`, `Mõg1idikeit`
    if classificacao.marca_fina:
        caixas, lidos = _marca_fina.aspas(lidos, caixas)  # `(tail`, `rook''` (S-734)
    lidos = _fronteira.corrigir(lidos, caixas, classificacao.binaria, lexico, sem_nomes, xh=xh)  # `ofthe` (S-732)
    return (caixas, lidos)


def _texto_de(
    classificacao: _Classificacao, grupo: Sequence[_boxes.Caixa], lidos: Lidos, pendor: bool | None = None
) -> str:
    from .linhas import texto_da_linha

    # **Na linha itálica o vão se mede também na tinta endireitada**: a cauda do `p` entra debaixo do `n`, e o
    # retângulo reto perdia o espaço de `on page`. Ver `linhas.VAO_ENDIREITADO`.
    endireitados = None
    if pendor is True and classificacao.espaco_italico:
        inclinacao = _italico.inclinacao_da_linha(classificacao.binaria, grupo)
        if inclinacao is not None:
            endireitados = _italico.extremos_endireitados(classificacao.binaria, grupo, inclinacao)
    texto = _colapsar_espaco(texto_da_linha(grupo, [char for char, _ in lidos], endireitados=endireitados))
    texto = _fronteira.juntar(texto, classificacao.sem_nomes)  # `ga n ha ndo` (S-732)
    # **Só a notação separa `1 5` de `In 1968`**, e a geometria não: os dois vãos têm o mesmo tamanho. Ver
    # `text/notacao.py`, que traz a medição.
    return _notacao.juntar_numero_de_lance(texto) if classificacao.juntar_lance else texto


def _confiancas_por_caractere(lidos: Lidos, texto: str) -> tuple[float, ...]:
    """Um número por caractere que não é espaço: `juntar_lance` só tira espaço, e a classe de ligadura vale pelas
    letras dela. Se a conta não fechar, a marca fica sem este sinal (vazio)."""
    por_caractere = tuple(conf for char, conf in lidos for letra in char if not letra.isspace())
    return por_caractere if len(por_caractere) == len("".join(texto.split())) else ()


def _cru_do_grupo(
    classificacao: _Classificacao, grupo: Sequence[_boxes.Caixa], *, coluna: int, regiao: int
) -> _Cru | None:
    """Uma linha de caixas lida pelo glifo, ou `None` quando não saiu texto dela."""
    recortes = [c.recortar(classificacao.cinza) for c in grupo]
    # **Uma medição por linha, e ela serve aos dois usos** (S-236): declarar o pendor no `_Cru` e decidir a
    # troca de `/` por `l`. Medir nos dois lugares dobraria o custo do que este item promete entregar de graça.
    pendor = _italico.declarar(classificacao.binaria, grupo)
    grupo, lidos = _classificar(classificacao, grupo, recortes, pendor)
    if not lidos:
        return None
    texto = _texto_de(classificacao, grupo, lidos, pendor)
    if not texto:
        return None
    return _Cru(
        texto=texto,
        caixa=_caixa_de(_poeira.caixa_da_linha(grupo)),
        confianca=min(conf for _, conf in lidos),
        procedencia="glifo",
        coluna=coluna,
        regiao=regiao,
        confiancas=_confiancas_por_caractere(lidos, texto),
        # **Independente de `italico`**, que liga a *correção* de `/` para `l`. Declarar o pendor e trocar um
        # caractere por causa dele são duas coisas, e quem mede o ganho da troca com ela desligada não deve perder
        # o campo junto (S-236).
        italico=pendor,
        letras=tuple(grupo),
    )


def _pedacos_de(
    cinza: np.ndarray, classificador: object
) -> Callable[[Sequence[_boxes.Caixa]], list[list[tuple[str, float]]]]:
    """Caixas -> os dois melhores `(caractere, probabilidade)` de cada uma, para quem corta uma caixa (`colados.por_lexico`, `haste_colada`)."""

    def ler(caixas: Sequence[_boxes.Caixa]) -> list[list[tuple[str, float]]]:
        recortes = [c.recortar(cinza) for c in caixas]
        if not all(r.size for r in recortes):
            return []
        probs = classificador.probabilidades(recortes)  # type: ignore[attr-defined]
        i2c = classificador.meta.idx_to_char  # type: ignore[attr-defined]
        return [
            [(i2c[int(j)], float(probs[k, j])) for j in np.argsort(-probs[k])[:2]] for k in range(len(caixas))
        ]

    return ler


def linhas_do_glifo(
    imagem_rgb: np.ndarray,
    diagramas: Sequence[Retangulo] = (),
    *,
    reconhecedor: object,
    escala: int | None = None,
    opcoes: OpcoesDoGlifo = GLIFO_PADRAO,
    dpi: int | None = None,
) -> tuple[list[_Cru], list[_regioes.Regiao]]:
    """As linhas lidas pelo classificador de glifo, **região a região e coluna a coluna**, e as
    regiões achadas.

    `reconhecedor` é obrigatório (S-847): quem o constrói é a fronteira, `ler_pagina`, que lê a
    configuração.

    `escala=None` a mede com `escala_fora_dos_diagramas`.

    `dpi` é o da imagem, e vai para `segmentar` virar as faixas de texto claro sobre preto (S-599).

    `opcoes` são as nove chaves de correção e de segmentação (S-860); as de correção viram a lista de
    passos de `OpcoesDoGlifo.passos`, montada uma vez por folha.

    `colados` liga o separador de glifo colado (S-186). Entra em `auto` na página -- e não em
    `nunca`, que é o padrão dele na faixa de legenda. Ver `COLADOS_NA_PAGINA`.

    `caixa_alta` decide maiúscula/minúscula das oito letras de mesma forma pela **altura** do box:
    CER 0,1434 -> 0,1114 em 11 páginas, 11 melhoram e nenhuma piora. Ver `text/caixa_alta.py`.

    `traco` devolve ao ponto o quadrado, e ao hífen o traço curto, que o modelo leu como outro traço:
    `2...Rd6` saía `2.——Rd6`, e `f4-f8` saía `f4—f8`. O box do ponto é mais alto que largo, e o do
    hífen mede menos de 0,75 escala de largura. Ver `text/traco.py`.

    `marca_fina` promove a apóstrofo a vírgula que está no alto da linha (`Black,s` -> `Black's`).
    Também entra ligada, mas **pelo motivo certo**: o ganho de CER dela é da ordem do ruído, e o
    que ela paga é legibilidade. Ver o cabeçalho de `text/marca_fina.py`, que explica por que o
    teto é baixo -- o modelo não tem as aspas curvas.

    `empilhados` funde o glifo de dois contornos -- `:`, `;` e `=`. Sem ela os três têm recall
    **zero**: nunca chegam inteiros ao classificador, que responde `.` duas vezes, corretamente.
    CER 0,1115 -> 0,1078. Ver `text/empilhados.py`.

    `italico` troca `/` por `l` em linha inclinada: em itálico o `l` é um traço pendido, que é o
    desenho do `/`. Ligada, e o **controle importa mais que o ganho** -- `1/2-1/2` é resultado de
    partida, e o `/` legítimo é preservado porque a linha dele não é itálica. Ver
    `text/italico.py`. A mesma chave liga o espaço medido na tinta endireitada da linha itálica
    (`onpage` -> `on page`, ver `linhas.VAO_ENDIREITADO`): as duas são a correção da linha inclinada.

    `juntar_lance` junta o número de lance que a segmentação partiu (`1 5` -> `15`), e **só
    dentro de fatia de notação** -- `In 1968` fica. Aplica-se apenas ao caminho do **glifo**: a
    camada é a referência das medições deste subpacote, e normalizá-la mexeria na régua.

    `numeros` troca por `0` o oval que está dentro de um número (`2o` -> `20`) e conserta o roque
    (`O.O` -> `0-0`). Ligada: o sintoma cai de 29 para 2 em 22 páginas, e nenhuma piora. Ver
    `text/numero.py`, que também registra o que **não** dá para consertar assim.

    `dicionario` deixa o léxico desempatar entre os candidatos do modelo -- e **nunca** aproxima
    da palavra mais parecida, que é a decisão medida da S-209. Entrou **ligado** quando as listas
    de palavras foram empacotadas: em 40 páginas de 11 livros de camada editorada, 6 correções,
    **as 6 confirmadas pela camada**, nenhuma palavra certa quebrada, 5 páginas melhoram e nenhuma
    piora (CER 0,1183 -> 0,1181). Custo medido: +1,1% de tempo de página e 65 ms de carga do
    léxico, uma vez. Antes das listas ele corrigia zero, e por isso vinha desligado. Ver
    `docs/metrics/texto_dicionario.json` e `text/dicionario.py`.

    O peso da fonte não é daqui: `ler_pagina(marcar_negrito=...)` o anota **da camada de texto e nunca
    da imagem**. Ver `text/negrito.py`, que traz o número da via recusada.

    Devolve as regiões junto porque quem monta não pode redescobri-las: as caixas de caractere já
    foram consumidas aqui, e detectá-las de novo a partir das linhas é o defeito que `segmentar`
    documenta.
    """
    from .duas_linhas import descartar_fragmentos, partir_linhas_altas
    from .linhas import ordem_em_faixa, quebrar_em_linhas

    cinza, binaria, escala, caixas, regioes = segmentar(
        imagem_rgb, diagramas, escala=escala, empilhados=opcoes.empilhados, dpi=dpi
    )
    if not caixas:
        return ([], regioes)

    classificador = reconhecedor.classifier  # type: ignore[attr-defined]
    lexico = _dicionario.carregar() if opcoes.dicionario else frozenset()
    classificacao = _Classificacao(
        cinza=cinza,
        binaria=binaria,
        escala=escala,
        classificador=classificador,
        caixa_alta=opcoes.caixa_alta,
        marca_fina=opcoes.marca_fina,
        passos=opcoes.passos(lexico, com_dicionario=False),
        lexico=lexico,
        sem_nomes=_dicionario.carregar(nomes=False) if opcoes.dicionario else frozenset(),
        juntar_lance=opcoes.juntar_lance,
        espaco_italico=opcoes.italico,
    )

    # **O separador de colado** (S-186) parte um contorno que tem dois glifos, e o arbitro -- o proprio
    # classificador -- confirma o corte comparando a confianca media dos dois pedacos com a do inteiro. Sem
    # arbitro nao corta: custou 2,3 pontos de F1 no projeto de origem, e a regra e a mesma da S-197 e da S-198.
    if opcoes.colados != _colados.NUNCA:
        caixas = _colados.separar(
            binaria,
            caixas,
            escala=escala,
            arbitro=arbitro_de_confianca(cinza, classificador),
            modo=opcoes.colados,
        )
        # **E o `i` colado pela serifa**, que o separador não vê (a caixa não é larga o bastante): o pingo solto
        # dentro dela aponta a haste, e o classificador confirma que o pedaço é `i`. Ver `colados.cortar_pelo_pingo`.
        # O pingo que já veio dentro da caixa (`in` lido `m`, `li` lido `h`) é de `cortar_pingo_engolido`.
        for cortar in (_colados.cortar_pelo_pingo, _colados.cortar_pingo_engolido):
            caixas = cortar(
                binaria,
                caixas,
                escala=escala,
                ler=lambda pedacos: classificador.classificar([c.recortar(cinza) for c in pedacos]),
            )

    cruas: list[_Cru] = []
    for i_regiao, indice, desta in _tiras(caixas, regioes, escala=escala):
        linhas = _poeira.aparar(_vizinhas.sem_letra_de_margem(partir_linhas_altas(quebrar_em_linhas(ordem_em_faixa(desta)))))
        for grupo in descartar_fragmentos(linhas, escala=escala):
            cru = _cru_do_grupo(classificacao, grupo, coluna=indice, regiao=i_regiao)
            if cru is not None:
                cruas.append(cru)
    return (sem_rotulos_de_eixo(cruas, diagramas), regioes)


def _tiras(
    caixas: Sequence[_boxes.Caixa], regioes: Sequence[_regioes.Regiao], *, escala: int = 0
) -> list[tuple[int, int, list[_boxes.Caixa]]]:
    """`(região, coluna, caixas)` na ordem de leitura, cada tira pronta para virar linha (S-507).

    **A tira é a unidade porque `quebrar_em_linhas` costura a banda inteira.** Numa folha de duas
    colunas a banda recolhe a linha da esquerda e a da direita juntas; quebrar sem separar antes é
    o defeito que `segmentar` documenta. E numa folha com bloco de largura inteira o inverso
    também vale: separar por coluna o que é uma linha só a parte em duas metades.

    **A letra grande sai numa tira só dela, com a mesma região e coluna** (S-712). Junto das outras, ela abre uma banda que
    engole a coluna. `escala=0` é quem não sabe a escala, e não separa. A ordem final é de `montar`, pela geometria.
    """
    saida: list[tuple[int, int, list[_boxes.Caixa]]] = []
    for i_regiao, regiao in enumerate(regioes or [_regioes.Regiao(0, 0, ())]):
        da_regiao = (
            [c for c in caixas if _regioes.atribuir_regiao(c, regioes) == i_regiao]
            if len(regioes) > 1
            else list(caixas)
        )
        faixas = regiao.colunas
        for indice, _faixa in enumerate(faixas or ((0, 0),)):
            desta = (
                [c for c in da_regiao if max(0, _colunas.atribuir_coluna(c, faixas)) == indice]
                if len(faixas) > 1
                else list(da_regiao)
            )
            normais, grandes = _gigantes.separar_grandes(desta, escala=escala)
            saida.extend((i_regiao, indice, grupo) for grupo in (normais, grandes) if grupo)
    return saida


def _para_pontos(caixa: _boxes.Caixa, escala_px: float) -> Retangulo:
    """Pixels da página renderizada -> pontos do PDF.

    **A `PaginaLida` sai em pontos, e não em pixels do DPI com que se leu.** É a lição da S-41: a
    anotação precisa sobreviver a uma troca de DPI, e um bbox em pixels de 220 lido como de 300
    aponta para outro lugar da folha sem nada estourar.
    """
    fator = escala_px or 1.0
    return (caixa.x1 / fator, caixa.y1 / fator, caixa.x2 / fator, caixa.y2 / fator)


def e_fila_de_eixo(texto: str) -> bool:
    """A linha é a fila `a b c d e f g h` (ou a coluna de filas) de um tabuleiro?

    **A régua é estrutural, e não o texto literal, e isso foi medido.** A primeira versão casava
    `^a b c d e f g h$` e funcionou -- até o modo bloco da S-188 entrar: o segundo opinante lê a
    fila como `a b d f a C e h`, porque rótulo isolado é o pior caso para um leitor de linha, e a
    régua literal deixou de casar. A borda voltou ao texto da página em todo diagrama.

    O que ela é de fato é o mesmo da `pdf_text.axis_label_strip`: rótulos **de um caractere só**,
    do alfabeto do tabuleiro, e **distintos**. É por serem distintos que a coluna de resultados de
    uma tabela de torneio (`1 1 0 1`) não cai aqui -- ver a docstring de lá, que mediu o caso.
    """
    partes = texto.split()
    if len(partes) < MIN_ROTULOS_DE_EIXO:
        return False
    marcas = [p.lower() for p in partes]
    if any(not ROTULO_DE_EIXO.match(m) for m in marcas):
        return False
    return len(set(marcas)) >= MIN_ROTULOS_DE_EIXO


VAOS_DE_ALTURA_ATE_O_DIAGRAMA = 2.0
"""A que distância de um diagrama uma fila de rótulos ainda é a borda dele (S-355).

Em alturas da própria linha, e não em pontos: o rótulo de eixo de um diagrama grande é maior que
o de um pequeno, e a distância dele à borda cresce junto."""


def _junto_de_diagrama(caixa: _boxes.Caixa, diagramas: Sequence[Retangulo]) -> bool:
    """A caixa está encostada em algum diagrama, acima ou abaixo dele?"""
    folga = VAOS_DE_ALTURA_ATE_O_DIAGRAMA * max(caixa.altura, 1.0)
    centro = (caixa.x1 + caixa.x2) / 2.0
    for x1, y1, x2, y2 in diagramas:
        if not x1 <= centro <= x2:
            continue
        if y1 - folga <= caixa.y2 and caixa.y1 <= y2 + folga:
            return True
    return False


def sem_rotulos_de_eixo(cruas: Sequence[_Cru], diagramas: Sequence[Retangulo] = ()) -> list[_Cru]:
    """Tira as bordas de diagrama que sobraram como texto, pela régua medida na S-217.

    `excluir_diagramas` já tira o que está **dentro** do retângulo do tabuleiro, com margem; os
    rótulos moram fora dele, e alargar a margem até alcançá-los comeria a legenda, que fica à
    mesma distância. Quem os separa de texto de verdade não é a distância: é serem **alinhados** e
    **distintos** -- as oito filas, cada uma uma vez. A coluna de resultados de uma tabela de
    torneio também é alinhada, mas é `1`, `1`, `0`, `1`, e sobrevive à conta. Ver
    `pdf_text.axis_label_strip`, que é a função que decide, reusada aqui em vez de reescrita.

    **E é preciso haver um diagrama por perto (S-355).** A régua estrutural aceita
    `1 2 3 4 5 6 7 8` -- oito rótulos de um caractere, distintos --, e essa é a linha de cabeçalho
    de toda tabela de torneio com oito rodadas: ela era apagada da página **em silêncio**, sem
    nada no texto dizendo que faltava uma linha. Rótulo de eixo é borda de tabuleiro, e borda de
    tabuleiro fica encostada num tabuleiro; a folha sem diagrama nenhum não tem o que apagar.

    `diagramas` vazio é o caminho de quem não os tem -- e aí nada é apagado, que é a resposta
    certa para "não sei onde estão os tabuleiros".
    """
    from ..pdf_text import axis_label_strip

    fora: set[int] = {
        i
        for i, c in enumerate(cruas)
        if e_fila_de_eixo(c.texto) and _junto_de_diagrama(c.caixa, diagramas)
    }
    soltos = [i for i, c in enumerate(cruas) if ROTULO_DE_EIXO.match(c.texto.strip())]
    if len(soltos) >= MIN_ROTULOS_DE_EIXO:
        itens = [
            (cruas[i].texto.strip(), (float(cruas[i].caixa.x1), float(cruas[i].caixa.y1),
                                      float(cruas[i].caixa.x2), float(cruas[i].caixa.y2)))
            for i in soltos
        ]
        fora |= {soltos[k] for k in axis_label_strip(itens)}
    return [c for i, c in enumerate(cruas) if i not in fora]


def calha_de_linhas(caixas: Sequence[_boxes.Caixa]) -> int:
    """O piso de largura de calha para quem projeta **linhas**, e não caracteres.

    **O piso de `colunas.calha` sai da largura mediana de caractere, e alimentá-lo com caixas de
    linha o multiplica por vinte.** Medido em 2026-08-24 na página 60 do `AAGAARD`, duas colunas
    a 220 dpi:

        largura mediana da caixa de linha    552 px  ->  piso 441 px
        calha de verdade                      34 px
        largura mediana de caractere real     ~14 px  ->  piso  ~11 px

    Com o piso em 441 a calha nunca é achada e a página sai com as duas colunas intercaladas linha
    a linha -- que foi exatamente o que a primeira versão deste módulo produziu.

    O termo de caractere **sai da conta** em vez de ser estimado: uma largura de caractere
    adivinhada a partir da altura da linha erra por fonte, e o que sobra (1% da largura do texto,
    e o piso absoluto) já é a régua que a S-190 mediu para o caso do `Nunn`. Quem impede que um vão
    de sumário passe por calha continua sendo `COLUNA_MINIMA`, que funde a faixa estreita demais
    para ser coluna -- e ele não depende deste piso.
    """
    if not caixas:
        return _colunas.CALHA_MINIMA_ABSOLUTA
    largura = max(c.x2 for c in caixas) - min(c.x1 for c in caixas)
    return max(int(largura * _colunas.CALHA_DA_PAGINA), _colunas.CALHA_MINIMA_ABSOLUTA)


def montar(
    cruas: Sequence[_Cru],
    diagramas: Sequence[Retangulo] = (),
    *,
    escala_px: float = 1.0,
    arranjo: Arranjo = "prosa",
    confiancas: Sequence[float] = (),
    placements: Sequence[str] = (),
    faixas: Sequence[tuple[int, int]] | None = None,
    regioes: Sequence[_regioes.Regiao] | None = None,
    lexico: frozenset[str] = frozenset(),
    quadros: Sequence[tuple[int, int]] = (),
) -> tuple[Coluna, ...]:
    """Linhas e diagramas -> tiras de blocos, na ordem em que a página se lê.

    Os retângulos de diagrama vêm em **pixels**, como as linhas: a ordem de leitura e a atribuição
    de coluna são geometria, e geometria com duas unidades na mesma conta é o defeito que
    `_para_pontos` documenta.

    `regioes` é o que o motor de glifo achou nas caixas de caractere (S-507). `faixas` é o atalho
    de quem sabe que a folha é homogênea -- vale como uma região única com essas colunas --, e
    nenhum dos dois é o caminho da camada, que redescobre as regiões nas linhas com o piso de
    `calha_de_linhas` -- e com os `quadros` da camada (`quadros.quadros_da_camada`, em pixels),
    que só esse caminho usa (S-583).
    """
    if not cruas and not diagramas:
        return ()

    por_id = {id(c.caixa): c for c in cruas}
    caixas = [c.caixa for c in cruas]
    objetos = [Diagrama(bbox=_retangulo(r), indice=i) for i, r in enumerate(diagramas)]

    # **Quem leu manda na coluna.** O caminho do glifo já a achou nas caixas de caractere, que é a
    # população certa (ver `segmentar`); redescobri-la aqui, a partir das linhas, é o defeito que
    # produziu texto intercalado. Sem região nem faixa é o caminho da camada, onde só existem
    # linhas -- e aí o piso da calha é o de `calha_de_linhas`.
    if regioes is None and faixas is not None:
        regioes = [_regiao_unica(caixas, diagramas, tuple(faixas))]
    if regioes is None:
        regioes = (
            _regioes.detectar_regioes(caixas, calha_minima=calha_de_linhas(caixas), quadros=quadros)
            if caixas
            else []
        )
        de_tira = {
            id(c.caixa): _tira_da_caixa(c.caixa, regioes) for c in cruas
        }
    else:
        regioes = list(regioes)
        de_tira = {id(c.caixa): (c.regiao, c.coluna) for c in cruas}
    # **A métrica de recuo é por coluna, e a coluna aqui é a da região** (S-507). Medi-la contra a
    # grade de colunas da folha poria a linha de largura inteira ora numa ora noutra -- o centro
    # dela cai perto da calha, e um pixel decide --, e `paragrafos.cortar` abre parágrafo onde a
    # coluna troca: o parágrafo de abertura saía picado em três. Com a coluna da região, ele é
    # todo coluna 0, e divide a margem com a coluna da esquerda, que é a mesma margem.
    de_linha = {chave: coluna for chave, (_, coluna) in de_tira.items()}
    ordem = sequencia_de_leitura(caixas, objetos, regioes=regioes or None, arranjo=arranjo)

    # **A margem é medida na página inteira**, e não dentro da tira. Ver o cabeçalho de
    # `paragrafos`: a mediana de cinco linhas entre dois diagramas não diz onde fica a margem.
    #
    # **O peso vem junto, e por isso `_com_negrito` roda antes de `montar`.** A quarta regra de
    # `paragrafos.cortar` corta onde o negrito muda, e ela só tem o que ler se a linha já chegar
    # aqui com ele. Quem chama `montar` direto -- teste, camada sem peso -- passa `None`, e a
    # regra fica inerte.
    de_paragrafo: dict[int, _paragrafos.Linha] = {}
    todas: list[_paragrafos.Linha] = []
    for c in cruas:
        linha = _paragrafos.Linha(
            topo=c.caixa.y1,
            esquerda=c.caixa.x1,
            altura=c.caixa.altura,
            texto=c.texto,
            coluna=de_linha.get(id(c.caixa), 0),
            negrito=c.negrito,
        )
        de_paragrafo[id(c.caixa)] = linha
        todas.append(linha)
    metricas = _paragrafos.metricas_por_coluna(todas) if todas else {}

    tiras = _em_tiras(ordem, por_id, de_tira, regioes)
    saida: list[Coluna] = []
    for indice, chave in enumerate(sorted(tiras)):
        blocos: list[BlocoDeTexto | BlocoDeDiagrama] = []
        for tira in tiras[chave]:
            if isinstance(tira, Diagrama):
                blocos.append(
                    BlocoDeDiagrama(
                        indice=tira.indice,
                        bbox=_para_pontos(_caixa_de(tira.bbox), escala_px),
                        confianca=float(confiancas[tira.indice]) if tira.indice < len(confiancas) else 1.0,
                        placement=str(placements[tira.indice]) if tira.indice < len(placements) else "",
                    )
                )
                continue
            blocos.extend(_blocos_de_texto(tira, de_paragrafo, metricas, escala_px, lexico))
        if blocos:
            saida.append(
                Coluna(
                    indice=indice,
                    blocos=tuple(blocos),
                    bbox=_envolver([b.bbox for b in blocos]),
                )
            )
    return _atar_legendas(tuple(saida))


def _em_tiras(
    ordem: Sequence[Elemento],
    por_id: Mapping[int, _Cru],
    de_tira: Mapping[int, tuple[int, int]],
    regioes: Sequence[_regioes.Regiao],
) -> dict[tuple[int, int], list[list[_Cru] | Diagrama]]:
    """Uma tira por **(região, coluna)**, preservando a ordem de leitura dentro dela. O diagrama fecha a tira corrente: é o
    que o põe **entre** os parágrafos, e não no fim da coluna (S-193).

    **A tira é (região, coluna) e não coluna** (S-507). Numa folha com bloco de largura inteira em cima, a coluna da
    esquerda e o bloco cairiam na mesma tira, e o parágrafo de abertura sairia colado no primeiro parágrafo da coluna. A
    ordem entre tiras é a ordem da chave, que é a ordem de leitura: região de cima primeiro, e coluna da esquerda dentro
    dela.
    """
    tiras: dict[tuple[int, int], list[list[_Cru] | Diagrama]] = {}
    corrente: dict[tuple[int, int], list[_Cru]] = {}

    def fechar(chave: tuple[int, int]) -> None:
        acumulado = corrente.pop(chave, None)
        if acumulado:
            tiras.setdefault(chave, []).append(acumulado)

    for elemento in ordem:
        if isinstance(elemento, Diagrama):
            chave, atravessa = _tira_do_diagrama(elemento.caixa, regioes)
            for aberta in list(corrente) if atravessa else [chave]:
                fechar(aberta)
            tiras.setdefault(chave, []).append(elemento)
            continue
        cru = por_id.get(id(elemento))
        if cru is not None:
            # A linha traz a própria tira: quem a leu já sabe em que coluna ela está.
            corrente.setdefault(de_tira[id(elemento)], []).append(cru)
    for chave in list(corrente):
        fechar(chave)
    return tiras


def _tira_do_diagrama(caixa: _boxes.Caixa, regioes: Sequence[_regioes.Regiao]) -> tuple[tuple[int, int], bool]:
    """A tira do diagrama, e se ele **atravessa a calha** e por isso quebra as duas colunas (S-354).

    `_tira_da_caixa` decide pelo **centro**, e o centro de um diagrama largo cai dentro da calha: a coluna saía por
    desempate de proximidade -- esquerda ou direita conforme um pixel --, e a tira da outra continuava aberta, juntando num
    parágrafo só o que está acima e o que está abaixo dele. `sequencia_de_leitura` já trata o transversal desde a S-193; o
    que se perdia era aqui, na remontagem por coluna.

    A coluna dele é a **primeira que ele cobre** *dentro da região dele*, que é determinística e é a que a leitura alcança
    antes.
    """
    indice, coluna = _tira_da_caixa(caixa, regioes)
    colunas = regioes[indice].colunas if regioes else ()
    if len(colunas) < 2 or not _colunas.atravessa(caixa, colunas):
        return (indice, coluna), False
    cobertas = (i for i, (x1, x2) in enumerate(colunas) if caixa.x1 <= x2 and caixa.x2 >= x1)
    return (indice, next(cobertas, coluna)), True


def _regiao_unica(
    caixas: Sequence[_boxes.Caixa],
    diagramas: Sequence[Retangulo],
    faixas: tuple[tuple[int, int], ...],
) -> _regioes.Regiao:
    """A folha inteira como uma região só, com as colunas que o chamador afirmou.

    É o que `faixas=` quer dizer: *"já sei que esta folha é homogênea"*. Os cortes em `y` cobrem
    tudo o que há na página, diagrama incluído, para que `atribuir_regiao` nunca deixe nada de
    fora."""
    topos = [c.y1 for c in caixas] + [int(r[1]) for r in diagramas]
    bases = [c.y2 for c in caixas] + [int(r[3]) for r in diagramas]
    return _regioes.Regiao(min(topos, default=0), max(bases, default=0), faixas)


def _tira_da_caixa(
    caixa: _boxes.Caixa, regioes: Sequence[_regioes.Regiao]
) -> tuple[int, int]:
    """`(região, coluna)` de uma caixa, só pela geometria. Ver `montar`."""
    if not regioes:
        return (0, 0)
    indice = _regioes.atribuir_regiao(caixa, regioes)
    faixas = regioes[indice].colunas
    return (indice, max(0, _colunas.atribuir_coluna(caixa, faixas)) if len(faixas) > 1 else 0)


def _atar_legendas(colunas: tuple[Coluna, ...]) -> tuple[Coluna, ...]:
    """Diz qual parágrafo é a **legenda** de qual diagrama, e grava isso na página (S-249).

    **Não decide nada: pergunta a quem já decide.** `pdf_text.assign_lines_to_diagrams` é o dono
    dessa pergunta desde a S-16, com a régua medida -- raio de 60 pt, sobreposição mínima no eixo
    transversal, lado dominante do livro, e a distribuição por **grupo** e não por linha solta (a
    legenda de três linhas do `Schiller` foi o caso que fixou isso). Redecidir aqui, com uma regra
    parecida-mas-diferente, seria a segunda declaração da mesma regra -- e é o que a S-249 registrou
    como o motivo de o item ter ficado parcial.

    O que muda é só o **destino**: até agora o resultado morria dentro do caminho de legenda do PGN,
    e a `PaginaLida` ficava sem saber. Agora ele vira `BlocoDeTexto.legenda_de`, e daí o editor
    pinta o estilo `legenda` (S-249) e a camada da S-253 sabe o que aquele parágrafo é.

    **O grupo é o parágrafo**, que é a unidade que aquela função já espera -- linhas do mesmo bloco
    e da mesma coluna. E o filtro de tamanho é o de lá (`is_caption_like`, 25 palavras): um
    parágrafo de prosa que passa perto de um diagrama é comentário, não legenda.
    """
    from ..pdf_text import TextLine, assign_lines_to_diagrams

    grupos: list[BlocoDeTexto] = []
    onde: list[tuple[int, int]] = []
    diagramas: list[BlocoDeDiagrama] = []
    for i, coluna in enumerate(colunas):
        for j, bloco in enumerate(coluna.blocos):
            if isinstance(bloco, BlocoDeTexto):
                onde.append((i, j))
                grupos.append(bloco)
            elif isinstance(bloco, BlocoDeDiagrama):
                diagramas.append(bloco)
    if not grupos or not diagramas:
        return colunas

    linhas: list[TextLine] = []
    for grupo, bloco in enumerate(grupos):
        palavras = len(bloco.texto.split())
        for linha in bloco.linhas:
            linhas.append(
                TextLine(text=linha.texto, bbox=linha.bbox, block_words=palavras, group_id=grupo)
            )
    baldes = assign_lines_to_diagrams(linhas, [d.bbox for d in diagramas])

    de_grupo: dict[int, int] = {}
    for k, balde in enumerate(baldes):
        primarias = [n for n in balde if n.primary and n.line.is_caption_like]
        if not primarias:
            continue
        # Um grupo serve a um diagrama só -- `assign_lines_to_diagrams` já garante isso do outro
        # lado; o `setdefault` fecha o caso de duas linhas do mesmo grupo virem em baldes
        # diferentes, e faz a primeira valer.
        de_grupo.setdefault(primarias[0].line.group_id, diagramas[k].indice)
    if not de_grupo:
        return colunas

    from dataclasses import replace

    novos: dict[tuple[int, int], BlocoDeTexto] = {
        onde[grupo]: replace(grupos[grupo], legenda_de=indice) for grupo, indice in de_grupo.items()
    }
    saida: list[Coluna] = []
    for i, coluna in enumerate(colunas):
        blocos = [novos.get((i, j), bloco) for j, bloco in enumerate(coluna.blocos)]
        saida.append(replace(coluna, blocos=tuple(blocos)))
    return tuple(saida)


def _blocos_de_texto(
    tira: Sequence[_Cru],
    de_paragrafo: dict[int, _paragrafos.Linha],
    metricas: dict[int, tuple[int, int]],
    escala_px: float,
    lexico: frozenset[str] = frozenset(),
) -> list[BlocoDeTexto]:
    """Uma tira de linhas contíguas -> parágrafos, com a régua de recuo da página."""
    linhas = [de_paragrafo[id(c.caixa)] for c in tira if id(c.caixa) in de_paragrafo]
    if not linhas:
        return []
    volta = {id(de_paragrafo[id(c.caixa)]): c for c in tira if id(c.caixa) in de_paragrafo}

    blocos: list[BlocoDeTexto] = []
    for paragrafo in _paragrafos.cortar(linhas, metricas or None):
        lidas: list[LinhaLida] = []
        for linha in paragrafo.linhas:
            cru = volta.get(id(linha))
            if cru is None:
                continue
            lidas.append(
                LinhaLida(
                    texto=cru.texto,
                    bbox=_para_pontos(cru.caixa, escala_px),
                    confianca=cru.confianca,
                    procedencia=cru.procedencia,
                    negrito=cru.negrito,
                    italico=cru.italico,
                    negrito_em=cru.negrito_em,
                    italico_em=cru.italico_em,
                    revisar_em=cru.revisar_em,
                    procedencia_em=cru.procedencia_em,
                    confianca_em=cru.confianca_em,
                )
            )
        if not lidas:
            continue
        margem = metricas.get(paragrafo.coluna, (0, 1))
        primeira = paragrafo.linhas[0]
        recuado = primeira.esquerda > margem[0] + margem[1] * _paragrafos.RECUO_DE_PARAGRAFO
        blocos.append(BlocoDeTexto.de_linhas(_sem_hifen_de_quebra(lidas, lexico), recuado=recuado))
    return blocos


def _sem_hifen_de_quebra(linhas: list[LinhaLida], lexico: frozenset[str]) -> list[LinhaLida]:
    """As linhas do parágrafo com a palavra que a quebra partiu **juntada** (S-353).

    `lexico.juntar_hifenizadas` existe desde a S-209, com as três condições medidas -- 6 de 6
    junções certas e as 2 que não devem juntar recusadas --, e **ninguém a chamava**: o caminho de
    leitura montava a página sem ela, e o texto saía `em- barrassment` em toda folha em que a
    diagramação partiu uma palavra. A função estava pronta e faltava a pergunta, como o `validar`
    da S-208 e o `recortes=` da S-338.

    **Dentro do parágrafo, e não na folha inteira**: a hifenização é da quebra de linha, e a última
    linha de um parágrafo não continua na primeira do seguinte. Fora dele, `Xue-` no fim de uma
    legenda e `Fierro` no começo do parágrafo de baixo seriam candidatos a uma junção que a
    diagramação nunca fez.

    A bbox de cada linha **não** muda: ela é a geometria do que foi impresso, e a junção é sobre o
    texto. Quem desenha a linha continua desenhando onde ela está.

    **Os intervalos de estilo mudam, e por isso são remapeados** (S-429). Eles apontam para
    posições dentro de `texto`, e esta função é a única que reescreve `texto` depois de eles serem
    achados: sem `camada.remapear`, o negrito do fim de uma linha juntada desenharia no lugar
    errado.
    """
    if not lexico or len(linhas) < 2:
        return linhas
    from . import lexico as _lexico

    novos, juncoes = _lexico.juntar_hifenizadas([linha.texto for linha in linhas], lexico)
    if not juncoes:
        return linhas
    return [
        linha if novo == linha.texto else _com_texto_juntado(linha, novo)
        for linha, novo in zip(linhas, novos, strict=True)
    ]


def _com_texto_juntado(linha: LinhaLida, novo: str) -> LinhaLida:
    def depois(trechos: Sequence[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
        return _camada.remapear(trechos, linha.texto, novo)

    return replace(
        linha,
        texto=novo,
        negrito_em=depois(linha.negrito_em),
        italico_em=depois(linha.italico_em),
        revisar_em=depois(linha.revisar_em),
        procedencia_em=remapear_com_valor(linha.procedencia_em, depois),
        confianca_em=remapear_com_valor(linha.confianca_em, depois),
    )


def motor_escolhido(motor: MotorDeTexto = MOTOR_PADRAO, *, tem_modelo: bool = True) -> MotorResolvido:
    """Qual dos dois vai ler. `auto` é o glifo, com a camada como **reserva**; ver o cabeçalho.

    Devolve `camada` ou `glifo`, nunca `auto` -- quem chama registra a resposta na `PaginaLida`, e
    "auto" não é uma procedência.

    **Não olha mais a página, e a mudança é o item.** Até 2026-08-24 ela media quanto texto a
    camada trazia e a preferia acima de `MIN_CARACTERES_DE_CAMADA`. A pergunta estava errada: o
    que decide não é *quanto* a camada traz, é *o que* ela traz -- e para notação de xadrez ela
    não traz nada de aproveitável. Ver a medição das figurinas no cabeçalho.

    `tem_modelo=False` é o único caso em que `auto` cai para a camada: sem classificador não há
    leitura nenhuma, e uma camada imperfeita é melhor que uma página em branco. É reserva
    declarada, e quem a aciona **avisa** -- ver `ler_pagina`.
    """
    if motor != "auto":
        return motor
    return "glifo" if tem_modelo else "camada"


def _reconhecedor_configurado(motor: MotorDeTexto) -> object | None:
    """O glifo que a configuração aponta (S-847), ou `None` quando `auto` não tem pesos que carreguem.

    **Só `auto` tem reserva**: sem classificador ele cai para a camada, e avisa (ver `ler_pagina`). Pedido
    explícito de um motor do glifo levanta `ModeloInvalido` com o motivo -- e o motivo agora é verdade,
    porque a configuração que ele manda ajustar é a que foi lida aqui.
    """
    from .recognizer import GlyphRecognizer, classificador_configurado

    try:
        classificador = classificador_configurado()
    except Exception as exc:  # noqa: BLE001 - pesos ausentes é caminho normal do `auto`, não erro
        if motor != "auto":
            raise
        logger.debug("Classificador de glifo indisponível: %s", exc)
        return None
    return GlyphRecognizer(classificador)


@dataclass(frozen=True)
class OpcoesDeLeitura:
    """Como ler uma folha, num valor só (S-855, S-860). `ler_pagina` o monta dos parâmetros dela, uma vez.

    O porquê de cada chave está na docstring de `ler_pagina`, e o das nove do glifo em `linhas_do_glifo`.
    Os padrões moram aqui: os da assinatura de `ler_pagina` são lidos de `PADRAO_DE_LEITURA`.
    """

    dpi: int = DEFAULT_DPI
    max_boards: int | None = None
    arranjo: Arranjo = "prosa"
    glifo: OpcoesDoGlifo = GLIFO_PADRAO
    marcar_negrito: bool = True
    marcar_italico: bool = True
    lingua: str = _tesseract.LINGUA_PADRAO
    leitor_de_linha: LeitorDeLinha | None = None
    reserva: bool = False
    marca_por_palavra: bool = True
    posicao_do_diagrama: Callable[[int], chess.Board | None] | None = None
    """A posição do diagrama `n` da folha, para o árbitro da S-729. `None` é quem a ignora."""
    palavras_do_livro: frozenset[str] = frozenset()
    """O léxico do caderno (S-766): o que entra nele passa a existir para os árbitros da fusão."""

    @property
    def escala_px(self) -> float:
        """Pixels da imagem por ponto do PDF."""
        return self.dpi / 72.0

    def leitor(self) -> LeitorDeLinha:
        """O leitor de linha: o que o teste pôs, ou o Tesseract desta máquina."""
        return _leitor_de_linha.leitor_padrao() if self.leitor_de_linha is None else self.leitor_de_linha


PADRAO_DE_LEITURA = OpcoesDeLeitura()


def ler_pagina(
    pdf_source: object,
    indice: int,
    *,
    dpi: int = PADRAO_DE_LEITURA.dpi,
    motor: MotorDeTexto = MOTOR_PADRAO,
    max_boards: int | None = PADRAO_DE_LEITURA.max_boards,
    arranjo: Arranjo = PADRAO_DE_LEITURA.arranjo,
    reconhecedor: object | None = None,
    imagem_rgb: np.ndarray | None = None,
    colados: str = GLIFO_PADRAO.colados,
    caixa_alta: bool = GLIFO_PADRAO.caixa_alta,
    traco: bool = GLIFO_PADRAO.traco,
    marca_fina: bool = GLIFO_PADRAO.marca_fina,
    empilhados: bool = GLIFO_PADRAO.empilhados,
    italico: bool = GLIFO_PADRAO.italico,
    dicionario: bool = GLIFO_PADRAO.dicionario,
    numeros: bool = GLIFO_PADRAO.numeros,
    juntar_lance: bool = GLIFO_PADRAO.juntar_lance,
    marcar_negrito: bool = PADRAO_DE_LEITURA.marcar_negrito,
    marcar_italico: bool = PADRAO_DE_LEITURA.marcar_italico,
    lingua: str = PADRAO_DE_LEITURA.lingua,
    leitor_de_linha: LeitorDeLinha | None = PADRAO_DE_LEITURA.leitor_de_linha,
    reserva: bool = PADRAO_DE_LEITURA.reserva,
    marca_por_palavra: bool = PADRAO_DE_LEITURA.marca_por_palavra,
    posicao_do_diagrama: Callable[[int], chess.Board | None] | None = None,
    palavras_do_livro: Iterable[str] = (),
) -> PaginaLida:
    """Uma página do PDF como `PaginaLida`: colunas de blocos, cabeçalho, rodapé, número impresso.

    `motor="camada_prosa"` lê a prosa da camada nos livros nascidos digitais (S-716); `motor="fusao"`, a
    prosa do leitor de linha na língua `lingua` (S-717). A notação fica com o glifo nos dois. `reserva`
    deixa a folha que a guarda da S-710 acusou ser relida pelo leiaute do leitor de linha (S-715). **Ela
    vem desligada, e só a janela a liga**: ligada por padrão, todo script da régua e todo CLI passariam a
    dar um número que depende de haver Tesseract na máquina, e `cobertura.py` mediria depois do conserto.
    `marca_por_palavra` troca a faixa de confiança do bloco pela marca por palavra nos dois motores que
    combinam leitores (S-718). `leitor_de_linha` existe para o teste: `None` é o Tesseract desta máquina.
    `posicao_do_diagrama` dá ao árbitro da S-729 a posição do diagrama `n` da folha, e `None` quem a ignora. **Ninguém na janela a
    passa ainda:** ler a posição custa o classificador de peças, e o alcance medido não paga (ver a spec).
    `palavras_do_livro` é o léxico do caderno (S-766): o que entra nele passa a existir para os árbitros da fusão, e o Tesseract não muda.

    `reconhecedor=None` é o glifo que a configuração aponta (`ocr.glyph_model`, S-847), lido aqui e só aqui.

    `imagem_rgb` deixa quem já renderizou a página (a interface, sempre) não renderizá-la de novo:
    são ~200 ms por página a 220 dpi, e a aba de texto abriria com um atraso que ela não precisa
    ter. Quando vem, o `dpi` tem de ser o mesmo com que ela foi renderizada -- é o que liga pixels
    a pontos, e não há como conferir aqui.

    As chaves de leitura viram uma `OpcoesDeLeitura` aqui, e é ela que desce (S-855); a assinatura fica
    como está porque os scripts da régua a chamam com `**variante`.
    """
    from ..pdf_io import opened

    opcoes = OpcoesDeLeitura(
        dpi=dpi,
        max_boards=max_boards,
        arranjo=arranjo,
        glifo=OpcoesDoGlifo(
            colados=colados,
            caixa_alta=caixa_alta,
            traco=traco,
            marca_fina=marca_fina,
            empilhados=empilhados,
            italico=italico,
            dicionario=dicionario,
            numeros=numeros,
            juntar_lance=juntar_lance,
        ),
        marcar_negrito=marcar_negrito,
        marcar_italico=marcar_italico,
        lingua=lingua,
        leitor_de_linha=leitor_de_linha,
        reserva=reserva,
        marca_por_palavra=marca_por_palavra,
        posicao_do_diagrama=posicao_do_diagrama,
        palavras_do_livro=frozenset(palavras_do_livro),
    )

    if reconhecedor is None and motor != "camada":
        reconhecedor = _reconhecedor_configurado(motor)
    qual = motor_escolhido(motor, tem_modelo=reconhecedor is not None)
    if motor == "auto" and qual == "camada":
        logger.warning(
            "Sem classificador de glifo: a folha %d vai pela camada de texto do PDF, que não "
            "representa figurina de xadrez. Ver text/leitor.py.",
            indice + 1,
        )

    # **Uma abertura por folha, e não três (S-351).** `render_pdf_page`, a leitura da camada e o
    # detector recebiam o **caminho** e abriam o documento cada um: três aberturas por página numa
    # varredura de 402 folhas. O empréstimo da S-61 existe desde então para isto -- `opened`
    # devolve um `OpenPdf` que os três aceitam, e é reentrante, então quem já chega com um
    # documento aberto não paga nada aqui.
    with opened(pdf_source) as livro:  # type: ignore[arg-type]
        return _ler_pagina_do_livro(livro, indice, opcoes, qual=qual, reconhecedor=reconhecedor, imagem_rgb=imagem_rgb)


def _cruas_da_camada(
    page: object, doc: object, indice: int, margem: Sequence[object], altura: float, escala_px: float
) -> list[_Cru]:
    """As linhas da camada e a margem que é corpo (S-597): o que o motor `camada` lê na folha."""
    from ..pdf_text import page_margin_lines

    def correntes() -> set[str]:
        vizinhas = range(max(0, indice - PAGINAS_VIZINHAS), min(len(doc), indice + PAGINAS_VIZINHAS + 1))  # type: ignore[arg-type]
        return {
            chave_de_corrente(linha.text)
            for outra in vizinhas
            if outra != indice
            for linha in page_margin_lines(doc[outra])  # type: ignore[index]
        }

    return [
        *linhas_da_camada(page, escala_px=escala_px),
        *margem_no_corpo(margem, altura, escala_px=escala_px, correntes=correntes),
    ]


def _confianca_de_token(confiancas: Sequence[float], tokens: Sequence[str]) -> list[float | None]:
    """A confiança de cada token, a mínima dos caracteres dele. Sem `confiancas`, nenhuma se sabe."""
    if not confiancas:
        return [None] * len(tokens)
    saida: list[float | None] = []
    posicao = 0
    for token in tokens:
        fim = posicao + len(token)
        saida.append(min(confiancas[posicao:fim], default=None))
        posicao = fim
    return saida


def _com_prosa_de_outro_leitor(
    cruas: Sequence[_Cru],
    leituras: Sequence[tuple[str, Sequence[float], Sequence[bool]] | None],
    *,
    existe: Callable[[str], bool],
    e_da_camada: bool,
    marca_por_palavra: bool,
    regra: str = _fusao.V5,
    guarda_prosa_sem_par: bool = False,
    relato_do_arbitro: _arbitro.Relato | None = None,
    posicoes: Sequence[tuple[int, chess.Board]] = (),
    lingua: str = _tesseract.LINGUA_PADRAO,
) -> list[_Cru]:
    """Cada linha do glifo fundida com o que o outro leitor leu nela (S-716, S-717).

    **`None` é "não leu", e a linha fica como o glifo a leu**, sem tocar em nada. Uma linha só de prosa da
    camada é registro: procedência `camada`, confiança 1,0. Linha mista leva a menos confiável das que a compõem,
    e os trechos dizem de quem é cada palavra (S-722). **A confiança da palavra de prosa é a calibrada da S-760**, pelo domínio da
    regra, a da linha é a da palavra mais fraca, e a marca é o corte da S-761. Com `confianca_palavra.LIGADO` desligado, a linha volta à do glifo, a
    palavra à de quem a escreveu, e a marca ao ranque da S-718. **Nada disso muda texto.**
    """
    quem_le: Procedencia = "camada" if e_da_camada else LEITOR_DE_LINHA
    fundidas: list[list[_fusao.Token]] = []
    for cru, leitura in zip(cruas, leituras, strict=True):
        tokens_do_glifo = cru.texto.split()
        confianca_do_glifo = _confianca_de_token(cru.confiancas, tokens_do_glifo)
        if leitura is None:
            fundidas.append(
                [_fusao.Token(tok, "glifo", tok, conf) for tok, conf in zip(tokens_do_glifo, confianca_do_glifo, strict=True)]
            )
            continue
        texto, confiancas, bloqueados = leitura
        fundidas.append(
            _fusao.fundir(
                cru.texto,
                texto,
                existe=existe,
                confiancas_do_leitor=confiancas,
                confiancas_do_glifo=confianca_do_glifo,
                bloqueados=bloqueados,
                regra=regra,
                guarda_prosa_sem_par=guarda_prosa_sem_par,
                da_camada=e_da_camada,
            )
        )
    if not e_da_camada:
        # O árbitro olha a folha inteira, porque o número de lance continua de uma linha para a outra (S-729).
        fundidas = _arbitro.arbitrar(fundidas, existe=existe, posicoes=posicoes, lingua=lingua, relato=relato_do_arbitro)
    erros: list[list[float]] | None = None
    if not e_da_camada and _confianca_palavra.LIGADO:
        fundidas, erros = _confianca_palavra.calibrar_folha(fundidas, existe=existe, dominio=_confianca_palavra.dominio_da_regra(regra))
    if not marca_por_palavra:
        marcadas = [frozenset[int]() for _ in fundidas]
    elif erros is not None:
        marcadas = _fusao.marcar_por_erro(erros, _fusao.CORTE_DE_REVISAR[regra])
    else:
        marcadas = _fusao.marcar(fundidas, existe=existe, e_da_camada=e_da_camada)

    def confianca_de(tokens: Sequence[_fusao.Token], cru: _Cru) -> float:
        return _confianca_palavra.confianca_da_linha(tokens, cru.confianca) if erros is not None else cru.confianca

    saida: list[_Cru] = []
    for cru, leitura, tokens, marcados in zip(cruas, leituras, fundidas, marcadas, strict=True):
        if leitura is None:
            saida.append(
                replace(
                    cru,
                    confianca=confianca_de(tokens, cru),
                    revisar_em=_fusao.intervalos_de(tokens, marcados),
                    confianca_em=trechos_de_confianca((t.texto, t.confianca) for t in tokens),
                )
            )
            continue
        if not tokens:
            # O leitor leu vazio e a linha do glifo era só prosa sem par: a regra tirou tudo, e linha sem
            # texto não sai. Quem lê uma folha com caixa e sem texto é a guarda, um nível acima.
            continue
        de_quem: list[tuple[str, Procedencia]] = [
            (token.texto, cru.procedencia if token.origem == "glifo" else quem_le) for token in tokens
        ]
        procedencia = menos_confiavel([quem for _, quem in de_quem])
        saida.append(
            replace(
                cru,
                texto=_fusao.texto_fundido(tokens),
                confianca=1.0 if procedencia == "camada" else confianca_de(tokens, cru),
                procedencia=procedencia,
                confiancas=(),
                revisar_em=_fusao.intervalos_de(tokens, marcados),
                procedencia_em=trechos_de_procedencia(de_quem),
                confianca_em=() if procedencia == "camada" else trechos_de_confianca((t.texto, t.confianca) for t in tokens),
            )
        )
    return saida


def linhas_depois_dos_diagramas(cruas: Sequence[_Cru], retangulos: Sequence[Retangulo]) -> list[int | None]:
    """Em que linha a leitura de cada diagrama começa: a primeira abaixo dele na mesma coluna, senão a primeira da coluna seguinte.

    As cruas já vêm em ordem de leitura. `None` é diagrama sem linha depois dele na folha (S-729).
    """
    saida: list[int | None] = []
    for x0, _y0, x1, y1 in retangulos:
        na_mesma = next(
            (k for k, c in enumerate(cruas) if c.caixa.y1 >= y1 - 2 and min(c.caixa.x2, x1) > max(c.caixa.x1, x0)), None
        )
        if na_mesma is None:
            na_mesma = next((k for k, c in enumerate(cruas) if c.caixa.x1 >= x1), None)
        saida.append(na_mesma)
    return saida


def posicoes_da_folha(
    cruas: Sequence[_Cru],
    retangulos: Sequence[Retangulo],
    posicao_do_diagrama: Callable[[int], chess.Board | None] | None,
) -> list[tuple[int, chess.Board]]:
    """O que o árbitro precisa: `(linha, posição)` de cada diagrama que `posicao_do_diagrama` soube ler."""
    if posicao_do_diagrama is None:
        return []
    saida = []
    for n, linha in enumerate(linhas_depois_dos_diagramas(cruas, retangulos)):
        tabuleiro = posicao_do_diagrama(n)
        if linha is not None and tabuleiro is not None:
            saida.append((linha, tabuleiro))
    return saida


LEITOR_DE_LINHA: Procedencia = "tesseract"
"""De quem é o texto que o leitor de linha escreve, com o nome do motor (S-722). O da Fase 105 terá o dele."""

REGRA_POR_ESTRATO = True
"""O interruptor do estrato da S-721: desligado, `motor="fusao"` é a v5 em toda folha, como a S-717 a entregou."""

GUARDA_PROSA_SEM_PAR = True
"""A regra 5 da S-721 no `motor="fusao"`. A camada é a tinta, e não passa por aqui."""

_CRITERIOS_DE_SCAN = frozenset(
    {_admissao.PRODUTOR, _admissao.FONTE, _admissao.LIVRO_DE_SCAN, _admissao.INVISIVEL, _admissao.COBERTO, _admissao.SEM_TEXTO}
)
"""Por que a camada não é a tinta, quando a resposta quer dizer que a folha é scan ou ClearScan: critério (d) e (a) da S-702, e
folha sem camada visível. Recusa por (b) e (c) é de livro digital com a fonte de diagrama ou a figurina fora do lugar."""


def regra_da_folha(documento: object, indice: int, retangulos: Sequence[Retangulo]) -> str:
    """Qual regra funde esta folha, decidido em tempo de execução pela admissão (S-721). Retângulos em pontos."""
    if not REGRA_POR_ESTRATO:
        return _fusao.V5
    criterio = _camada_prosa.admitir(documento, indice, retangulos).criterio
    return _fusao.V3 if criterio in _CRITERIOS_DE_SCAN else _fusao.V5


DICIONARIO_FORA_NA_NOTACAO = False
"""`load_system_dawg=0` nas linhas de notação, um ajuste que a S-720 adiou (S-721). Medido e deixado desligado: ver a spec."""


def _lido_pelo_outro(
    leitor: LeitorDeLinha, recortes: Sequence[np.ndarray], cruas: Sequence[_Cru], *, lingua: str, dpi: int
) -> _leitor_de_linha.Leitura:
    """As linhas lidas pelo outro leitor; as de notação, sem o dicionário, quando a constante manda."""
    leitura = leitor.ler_linhas(recortes, lingua=lingua, dpi=dpi)
    indices = [k for k, c in enumerate(cruas) if _notacao.e_linha_de_notacao(c.texto)] if DICIONARIO_FORA_NA_NOTACAO else []
    if leitura.falha or not indices:
        return leitura
    outra = leitor.ler_linhas(  # type: ignore[call-arg]
        [recortes[k] for k in indices], lingua=lingua, dpi=dpi, sem_dicionario=True
    )
    if outra.falha:
        return leitura
    linhas = list(leitura.linhas)
    for k, linha in zip(indices, outra.linhas, strict=True):
        linhas[k] = linha
    return _leitor_de_linha.Leitura(tuple(linhas), aviso=leitura.aviso)


def _imagem_do_leitor(imagem: np.ndarray, dpi: int) -> np.ndarray:
    """A folha que o leitor de linha recebe: as faixas pretas viradas em tinta sobre papel, como as vê o glifo (S-599).

    Sem isto o glifo lia o cabeçalho e o Tesseract recebia a faixa com a borda serrilhada e a franja, que saíam
    como `Anderssen|` e `$.Bouaziz)` na fusão. Sem faixa na folha volta a mesma imagem, sem conversão nenhuma.
    """
    cinza, faixas = _faixas_mod.desinverter_faixas(imagem, dpi)
    return cinza if faixas else imagem


def _recorte_de_linha(
    imagem: np.ndarray, caixa: _boxes.Caixa, escala_px: float, letras: Sequence[_boxes.Caixa] = ()
) -> np.ndarray:
    """O recorte que o leitor de linha lê: a caixa do glifo, com 12% da altura de folga, sem a tinta das vizinhas (S-773)."""
    x0, y0, x1, y1 = (v * escala_px for v in _para_pontos(caixa, escala_px))
    folga = max(2, round((y1 - y0) * 0.12))
    altura, largura = imagem.shape[:2]
    topo, esquerda = max(0, int(y0) - folga), max(0, int(x0) - folga)
    recorte = imagem[topo : min(altura, math.ceil(y1) + folga), esquerda : min(largura, math.ceil(x1) + folga)]
    return _vizinhas.limpar(recorte, letras, origem=(esquerda, topo))


_FIO_DE_COLUNA = _re.compile(r"[|¦│┃‖]+")
VAO_DE_COLUNA = 1.5
"""Um vão maior que isto vezes a altura da linha não é espaço entre palavras: é a calha entre colunas."""


def _partida_no_vao(palavras: Sequence[_tesseract.Palavra]) -> list[list[_tesseract.Palavra]]:
    """A linha do Tesseract partida na calha (S-715).

    **Com um fio entre as colunas, o `psm 3` escreve as duas na mesma linha**: no *Kmoch* 106, 369 palavras
    em 40 linhas, onde a folha tem 70. Saía texto intercalado, que é o defeito da S-507. Partida aqui, cada
    pedaço é uma linha de uma coluna, e `montar` acha as colunas nas caixas, como no caminho da camada.
    """
    ordem = sorted(palavras, key=lambda p: p.caixa[0])
    if not ordem:
        return []
    altura = sorted(p.caixa[3] - p.caixa[1] for p in ordem)[len(ordem) // 2]
    pedacos: list[list[_tesseract.Palavra]] = [[]]
    for palavra in ordem:
        if _FIO_DE_COLUNA.fullmatch(palavra.texto):
            # O fio é tinta, e o Tesseract o lê como `|`: visto assim, o vão em volta dele é pequeno.
            pedacos.append([])
            continue
        if pedacos[-1] and palavra.caixa[0] - pedacos[-1][-1].caixa[2] > VAO_DE_COLUNA * altura:
            pedacos.append([])
        pedacos[-1].append(palavra)
    return [pedaco for pedaco in pedacos if pedaco]


def _com_diagramas_em_branco(imagem: np.ndarray, retangulos: Sequence[Retangulo]) -> np.ndarray:
    """A folha em cinza, com os diagramas apagados: o que o leitor de linha recebe na folha inteira."""
    import cv2

    cinza = cv2.cvtColor(imagem, cv2.COLOR_RGB2GRAY) if imagem.ndim == 3 else imagem.copy()
    cinza = np.ascontiguousarray(cinza).copy()
    altura, largura = cinza.shape[:2]
    for x0, y0, x1, y1 in retangulos:
        cinza[
            max(0, int(y0) - FOLGA_DA_MASCARA) : min(altura, int(y1) + FOLGA_DA_MASCARA),
            max(0, int(x0) - FOLGA_DA_MASCARA) : min(largura, int(x1) + FOLGA_DA_MASCARA),
        ] = 255
    return cinza


def _e_ruido_emoldurado(imagem: np.ndarray, cruas: Sequence[_Cru]) -> bool:
    """Saiu sinal solto de uma folha com moldura? A binária só é refeita nas raras folhas que dão esse número."""
    if not _guarda.parece_ruido([t for c in cruas for t in c.texto.split()]):
        return False
    return _moldura.tirar_moldura(binarize(imagem))[1] > 0


def _pede_outra_leitura(palavra: _camada_prosa.PalavraDaCamada) -> bool:
    """A palavra suspeita que o Tesseract pode resolver: a prosa com ligadura, e nunca lance ou sinal de figurina."""
    return palavra.bloqueada and not palavra.de_figurina and not _fusao.e_notacao(palavra.texto)


def _camada_montada(
    cruas: Sequence[_Cru],
    palavras: Sequence[_camada_prosa.PalavraDaCamada],
    leituras: Sequence[_tesseract.Palavra],
    escala_px: float,
) -> list[_Cru]:
    """As linhas da camada com as palavras partidas no vão, e a suspeita trocada ou marcada (S-716).

    A palavra suspeita vira o que o Tesseract leu dentro da caixa dela, quando leu; se não, fica como a camada a
    escreve, e marcada `revisar`. **A linha em que nenhuma palavra caiu fica como veio**: nada sai daqui calado.
    """
    fator = escala_px or 1.0
    por_linha, _fora = _camada_prosa.por_linha([_para_pontos(c.caixa, escala_px) for c in cruas], palavras)
    saida: list[_Cru] = []
    for cru, desta in zip(cruas, por_linha, strict=True):
        # **Só troca o texto da linha se as palavras somarem as mesmas letras.** Palavra que caiu noutra linha, ou
        # linha que a camada escreveu de outro jeito, ficariam a menos: aí a linha fica como veio.
        if "".join(p.texto for p in desta) != _camada_prosa.sem_ligadura("".join(cru.texto.split())):
            saida.append(cru)
            continue
        pedacos: list[str] = []
        marcas: list[tuple[int, int]] = []
        de_quem: list[tuple[str, Procedencia]] = []
        posicao = 0
        for palavra in desta:
            texto = palavra.texto
            quem: Procedencia = cru.procedencia
            # **Lance nunca é trocado, nem marcado.** O da camada vem em fonte de figurina, e por isso chega
            # bloqueado, mas a letra está certa (`Rxd5!`): o Tesseract ali lê `Af6` onde está `Nf6`. A folha já
            # diz, no selo, que os lances estão sem figurina.
            if _pede_outra_leitura(palavra):
                x0, y0, x1, y1 = palavra.bbox
                lidas = [
                    p.texto
                    for p in leituras
                    if x0 <= (p.caixa[0] + p.caixa[2]) / 2 / fator <= x1 and y0 <= (p.caixa[1] + p.caixa[3]) / 2 / fator <= y1
                ]
                if lidas:
                    texto, quem = " ".join(lidas), LEITOR_DE_LINHA
                else:
                    marcas.append((posicao, posicao + len(texto)))
            pedacos.append(texto)
            de_quem.append((texto, quem))
            posicao += len(texto) + 1
        saida.append(
            replace(
                cru,
                texto=" ".join(pedacos),
                revisar_em=tuple(marcas),
                # A linha com uma palavra do Tesseract não é mais registro, e a S-703 precisa ver isso (S-722).
                procedencia=menos_confiavel([q for _, q in de_quem]) if de_quem else cru.procedencia,
                procedencia_em=trechos_de_procedencia(de_quem),
            )
        )
    return saida


LINHA_DE_LIXO = 5
"""Caracteres. A linha da reserva até este tamanho, sem palavra que exista e sem notação, é o resto da faixa
lateral ou do fio lido como letra (`fh) a) pe i) —`): 277 de 673 linhas em 13 folhas do *Chess Evolution 2014*."""

CONFIANCA_DE_LIXO = 0.8


def _e_lixo_da_reserva(tokens: Sequence[_fusao.Token], existe: Callable[[str], bool]) -> bool:
    """Linha curta, sem palavra que exista nem lance, e que o próprio leitor leu sem certeza."""
    if sum(len(t.texto) for t in tokens) > LINHA_DE_LIXO:
        return False
    nus = [t.texto.strip(".,;:)(") for t in tokens]
    if any(existe(nu) or nu.isdigit() for nu in nus) or any(_fusao.e_notacao(t.texto) for t in tokens):
        return False
    return min((t.confianca for t in tokens if t.confianca is not None), default=0.0) < CONFIANCA_DE_LIXO


def _na_mesma_linha(do_glifo: _boxes.Caixa, do_leitor: _boxes.Caixa) -> bool:
    return (
        do_glifo.altura <= 2 * do_leitor.altura
        and min(do_glifo.y2, do_leitor.y2) - max(do_glifo.y1, do_leitor.y1) > 0.5 * do_leitor.altura
        and min(do_glifo.x2, do_leitor.x2) > max(do_glifo.x1, do_leitor.x1)
    )


def _pedacos_da_reserva(palavras: Sequence[_tesseract.Palavra]) -> tuple[list[list[_tesseract.Palavra]], list[_boxes.Caixa]]:
    """As palavras da folha por linha, partidas no vão das colunas, e a caixa de cada pedaço."""
    grupos: dict[tuple[int, int, int], list[_tesseract.Palavra]] = {}
    for palavra in palavras:
        grupos.setdefault((palavra.bloco, palavra.paragrafo, palavra.linha), []).append(palavra)
    pedacos = [pedaco for g in grupos.values() for pedaco in _partida_no_vao(g)]
    caixas = [
        _boxes.Caixa(
            min(p.caixa[0] for p in grupo),
            min(p.caixa[1] for p in grupo),
            max(p.caixa[2] for p in grupo),
            max(p.caixa[3] for p in grupo),
        )
        for grupo in pedacos
    ]
    return (pedacos, caixas)


def _tokens_da_reserva(
    pedacos: Sequence[Sequence[_tesseract.Palavra]],
    caixas: Sequence[_boxes.Caixa],
    cruas_do_glifo: Sequence[_Cru],
    existe: Callable[[str], bool],
) -> list[list[_fusao.Token]]:
    """Cada pedaço fundido com a linha do glifo que é só dele; sem par, os tokens do leitor de linha."""
    pares = [next((i for i, c in enumerate(cruas_do_glifo) if _na_mesma_linha(c.caixa, caixa)), None) for caixa in caixas]
    tokens: list[list[_fusao.Token]] = []
    for grupo, i_par in zip(pedacos, pares, strict=True):
        confiancas = _tesseract.confiancas_por_token(grupo)
        texto = " ".join(p.texto for p in grupo)
        # A linha do glifo que cobre dois pedaços não é par de nenhum: fundida com cada um, ela sairia inteira duas vezes.
        par = cruas_do_glifo[i_par] if i_par is not None and pares.count(i_par) == 1 else None
        if par is not None:
            tokens.append(_fusao.fundir(par.texto, texto, existe=existe, confiancas_do_leitor=confiancas))
        else:
            tokens.append(
                [_fusao.Token(t, "outro", t, c) for t, c in zip(texto.split(), confiancas, strict=True)]
            )
    return tokens


def _crua_da_reserva(caixa: _boxes.Caixa, linha: Sequence[_fusao.Token], marcados: frozenset[int]) -> _Cru:
    return _Cru(
        texto=_fusao.texto_fundido(linha),
        caixa=caixa,
        confianca=min((t.confianca for t in linha if t.confianca is not None), default=0.0),
        procedencia=menos_confiavel(["glifo" if t.origem == "glifo" else LEITOR_DE_LINHA for t in linha]),
        revisar_em=_fusao.intervalos_de(linha, marcados),
        procedencia_em=trechos_de_procedencia((t.texto, "glifo" if t.origem == "glifo" else LEITOR_DE_LINHA) for t in linha),
        confianca_em=trechos_de_confianca((t.texto, t.confianca) for t in linha),
    )


def _linhas_da_reserva(
    imagem: np.ndarray,
    retangulos: Sequence[Retangulo],
    cruas_do_glifo: Sequence[_Cru],
    *,
    leitor: LeitorDeLinha,
    lingua: str,
    dpi: int,
    existe: Callable[[str], bool],
    marca_por_palavra: bool,
) -> tuple[list[_Cru], str]:
    """A folha relida pelo leiaute do leitor de linha, com os diagramas em branco (S-715). E a falha, se houver.

    **A notação continua do glifo onde ele achou caixa de altura de linha**: uma leitura perdida ainda pode
    ter uma ou outra linha boa. A caixa degenerada do tamanho da folha, que é o sintoma, não casa com nada.
    """
    palavras, falha = leitor.ler_folha(_com_diagramas_em_branco(_imagem_do_leitor(imagem, dpi), retangulos), lingua=lingua, dpi=dpi)
    if falha or not palavras:
        return ([], falha)
    pedacos, caixas = _pedacos_da_reserva(palavras)
    tokens = _tokens_da_reserva(pedacos, caixas, cruas_do_glifo, existe)
    marcadas = _fusao.marcar(tokens, existe=existe) if marca_por_palavra else [frozenset[int]() for _ in tokens]
    return (
        [
            _crua_da_reserva(caixa, linha, marcados)
            for caixa, linha, marcados in zip(caixas, tokens, marcadas, strict=True)
            if linha and not _e_lixo_da_reserva(linha, existe)
        ],
        "",
    )


@dataclass(frozen=True)
class _EstiloDaCamada:
    """O negrito e o itálico que a camada declara na folha (S-237, S-429, S-660), lidos uma vez."""

    spans_negrito: list[Retangulo]
    registra_negrito: bool
    linhas_negrito: list[_camada.LinhaDeCamada]
    spans_italico: list[Retangulo]
    registra_italico: bool
    linhas_italico: list[_camada.LinhaDeCamada]
    tipografica: bool
    """A camada é a tipografia do livro, e não o palpite de outro OCR? Só então o itálico dela vale no glifo
    também (S-660): ver o comentário de `anotar_estilo`."""


def _um_estilo(
    page: object,
    doc: object,
    *,
    ligado: bool,
    spans_de: Callable[[object], list[Retangulo]],
    registra_no: Callable[[object], bool],
    linhas_de: Callable[[object], list[_camada.LinhaDeCamada]],
) -> tuple[list[Retangulo], bool, list[_camada.LinhaDeCamada]]:
    """Os spans do estilo na folha, se o livro o registra, e as linhas finas dele.

    Uma folha sem o estilo num livro que o registra é `False`; num livro que não o registra é `None`, e por isso
    a pergunta ao documento. **A leitura fina, do mesmo `get_text("dict")`** (S-429), só é pedida quando há span
    do estilo na folha: sem nenhum, não há intervalo a achar.
    """
    if not ligado:
        return ([], False, [])
    spans = spans_de(page)
    return (spans, bool(spans) or registra_no(doc), linhas_de(page) if spans else [])


def _estilo_da_camada(page: object, doc: object, qual: MotorResolvido, opcoes: OpcoesDeLeitura) -> _EstiloDaCamada:
    spans_negrito, registra_negrito, linhas_negrito = _um_estilo(
        page,
        doc,
        ligado=opcoes.marcar_negrito,
        spans_de=_negrito.spans_de_negrito,
        registra_no=_negrito.documento_registra_negrito,
        linhas_de=_negrito.linhas_de_negrito,
    )
    # **O itálico da camada tem a mesma máquina do peso** (S-237), e a mesma pergunta de documento.
    spans_italico, registra_italico, linhas_italico = _um_estilo(
        page,
        doc,
        ligado=opcoes.marcar_italico,
        spans_de=_italico.spans_de_italico,
        registra_no=_italico.documento_registra_italico,
        linhas_de=_italico.linhas_de_italico,
    )
    return _EstiloDaCamada(
        spans_negrito=spans_negrito,
        registra_negrito=registra_negrito,
        linhas_negrito=linhas_negrito,
        spans_italico=spans_italico,
        registra_italico=registra_italico,
        linhas_italico=linhas_italico,
        tipografica=bool(spans_italico) and qual in _MOTORES_DO_GLIFO and _camada.camada_tipografica(page),
    )


@dataclass(frozen=True)
class _Folha:
    """A folha extraída uma vez por leitura (S-851): a página da camada e o que se lê dela sem o motor."""

    doc: LivroDaCamada
    page: FolhaDaCamada
    indice: int
    largura: float
    altura: float
    margem: list[TextLine]
    numero: int | None
    documento: str
    estilo: _EstiloDaCamada


def _extrair_folha(livro: OpenPdf, indice: int, qual: MotorResolvido, opcoes: OpcoesDeLeitura) -> _Folha:
    """A folha da camada, a margem, o número impresso e o estilo declarado.

    **A folha é extraída uma vez** (S-851): `doc` entrega `FolhaDaCamada`, e todo leitor da camada abaixo -- a
    margem, as linhas, o negrito, o itálico, os quadros, o número impresso e as vizinhas dele -- recebe a mesma
    extração. Ver `text/folha_da_camada.py`.
    """
    from ..pdf_text import page_margin_lines, running_page_number

    doc = LivroDaCamada(livro.doc)
    page = doc[indice]
    return _Folha(
        doc=doc,
        page=page,
        indice=indice,
        largura=float(page.rect.width),
        altura=float(page.rect.height),
        margem=[linha for linha in page_margin_lines(page) if linha.text.strip()],
        numero=running_page_number(doc, indice),
        documento=str(getattr(doc, "name", "") or ""),
        estilo=_estilo_da_camada(page, doc, qual, opcoes),
    )


def _diagramas(
    livro: OpenPdf, indice: int, imagem: np.ndarray, opcoes: OpcoesDeLeitura
) -> tuple[list[Retangulo], list[float]]:
    """Os retângulos dos diagramas da folha, em pixels da imagem, e a confiança do detector em cada um."""
    from ..detection.hybrid import detect_diagrams_in_pdf_page

    if opcoes.max_boards:
        candidatos = detect_diagrams_in_pdf_page(livro, indice, imagem, max_boards=opcoes.max_boards)
    else:
        candidatos = detect_diagrams_in_pdf_page(livro, indice, imagem)
    escala_px = opcoes.escala_px
    retangulos = [
        (
            c.bbox_pdf[0] * escala_px,
            c.bbox_pdf[1] * escala_px,
            c.bbox_pdf[2] * escala_px,
            c.bbox_pdf[3] * escala_px,
        )
        for c in candidatos
    ]
    return (retangulos, [float(c.detector_score) for c in candidatos])


@dataclass(frozen=True)
class LeituraDoCorpo:
    """O corpo da folha como um motor o leu, antes do estilo e da montagem (S-860).

    `procedencia` é o motor que respondeu, e pode não ser o pedido: a folha do glifo que se perdeu sai pela
    camada (S-716), e daí em diante ela é `camada` também para o itálico fino.
    """

    cruas: list[_Cru]
    regioes: list[_regioes.Regiao] | None
    quadros: list[tuple[int, int]]
    procedencia: MotorResolvido
    avisos: tuple[Aviso, ...] = ()
    por_palavra: bool = False


def _quadros_em_px(page: object, escala_px: float) -> list[tuple[int, int]]:
    """Os quadros de largura inteira da camada, para `montar` cortar a folha em volta (S-583)."""
    return [(int(y0 * escala_px), int(y1 * escala_px)) for y0, y1 in _quadros.quadros_da_camada(page)]


def _corpo_camada(folha: _Folha, opcoes: OpcoesDeLeitura) -> LeituraDoCorpo:
    return LeituraDoCorpo(
        cruas=_cruas_da_camada(folha.page, folha.doc, folha.indice, folha.margem, folha.altura, opcoes.escala_px),
        regioes=None,
        quadros=_quadros_em_px(folha.page, opcoes.escala_px),
        procedencia="camada",
    )


@dataclass(frozen=True)
class _LidaPeloGlifo:
    """A folha lida pelo glifo e medida pela guarda: o que os ramos de `_corpo_glifo` decidem."""

    imagem: np.ndarray
    retangulos: list[Retangulo]
    folha: _Folha
    qual: MotorResolvido
    existe: Callable[[str], bool]
    palavras: list[_camada_prosa.PalavraDaCamada]
    admissao: _admissao.Admissao | None
    guarda: _guarda.Medida
    regra: str
    """Qual regra funde a folha no `motor="fusao"` (S-721). Os outros motores não a usam."""
    corpo: LeituraDoCorpo
    """O que sai quando ninguém mexe: as linhas do glifo, as regiões dele e os avisos até aqui."""

    def com_aviso(self, aviso: Aviso) -> LeituraDoCorpo:
        return replace(self.corpo, avisos=(*self.corpo.avisos, aviso))


def _em_pontos(retangulos: Sequence[Retangulo], escala_px: float) -> list[Retangulo]:
    return [(r[0] / escala_px, r[1] / escala_px, r[2] / escala_px, r[3] / escala_px) for r in retangulos]


def _avisos_da_recusa(admissao: _admissao.Admissao | None) -> tuple[Aviso, ...]:
    """O aviso da camada que a admissão recusou (S-716). A folha sem texto não é recusa, e não avisa."""
    if admissao is None or admissao.admitida or admissao.criterio == _admissao.SEM_TEXTO:
        return ()
    motivo = _camada_prosa.MOTIVOS_DA_RECUSA.get(admissao.criterio or "", "a camada não é a tinta")
    return (Aviso(CAMADA_RECUSADA, f"A prosa desta folha veio do glifo: {motivo}."),)


def _corpo_glifo(
    imagem: np.ndarray,
    folha: _Folha,
    livro: OpenPdf,
    retangulos: list[Retangulo],
    qual: MotorResolvido,
    reconhecedor: object | None,
    opcoes: OpcoesDeLeitura,
) -> LeituraDoCorpo:
    """As linhas do glifo, medidas pela guarda da S-710, e a prosa de outro leitor onde o motor a pede."""
    cruas, regioes = linhas_do_glifo(imagem, retangulos, reconhecedor=reconhecedor, opcoes=opcoes.glifo, dpi=opcoes.dpi)
    pontos = _em_pontos(retangulos, opcoes.escala_px)
    existe = _fusao.existe_do_livro(opcoes.lingua, opcoes.palavras_do_livro)
    palavras = _camada_prosa.palavras_da_folha(folha.page) if qual == "camada_prosa" else []
    caracteres_da_camada = _camada_prosa.caracteres_fora(folha.page, pontos)
    # O documento cru, e não o da camada: o perfil do livro é guardado pela identidade dele.
    admissao = _camada_prosa.admitir(livro.doc, folha.indice, pontos) if qual == "camada_prosa" else None
    regra = regra_da_folha(livro.doc, folha.indice, pontos) if qual == "fusao" else _fusao.V5
    guarda = _guarda.medir(
        imagem,
        retangulos,
        lidos=sum(len("".join(c.texto.split())) for c in cruas),
        linhas_lidas=len(cruas),
        dpi=opcoes.dpi,
        caracteres_da_camada=caracteres_da_camada,
        ruido=_e_ruido_emoldurado(imagem, cruas),
    )
    lida = _LidaPeloGlifo(
        imagem=imagem,
        retangulos=retangulos,
        folha=folha,
        qual=qual,
        existe=existe,
        palavras=palavras,
        admissao=admissao,
        guarda=guarda,
        regra=regra,
        corpo=LeituraDoCorpo(cruas=cruas, regioes=regioes, quadros=[], procedencia=qual, avisos=_avisos_da_recusa(admissao)),
    )
    if guarda.nao_lida:
        return _guarda_e_reserva(lida, opcoes)
    return _prosa_de_outro_leitor(lida, opcoes)


def _guarda_e_reserva(lida: _LidaPeloGlifo, opcoes: OpcoesDeLeitura) -> LeituraDoCorpo:
    """A folha que a guarda acusou de não lida: a camada admitida responde por ela, ou a reserva a relê (S-715)."""
    if lida.admissao is not None and lida.admissao.admitida:
        return _camada_na_folha(lida, opcoes)
    guarda = lida.guarda
    corpo = lida.com_aviso(
        Aviso(
            FOLHA_NAO_LIDA,
            f"O que saiu desta folha são {guarda.lidos} sinais soltos ou texto despedaçado: confira se há o que ler nela."
            if guarda.ruido
            else f"Esta folha não foi lida inteira: saíram {guarda.lidos} caractere(s) para ~{guarda.componentes} letras impressas.",
            guarda.densidade,
        )
    )
    if not opcoes.reserva:
        return corpo
    relidas, falha = _linhas_da_reserva(
        lida.imagem, lida.retangulos, corpo.cruas, leitor=opcoes.leitor(), lingua=opcoes.lingua, dpi=opcoes.dpi,
        existe=lida.existe, marca_por_palavra=opcoes.marca_por_palavra,
    )
    if relidas:
        aviso = Aviso(LEIAUTE_DE_RESERVA, "A folha foi relida pelo leiaute do Tesseract: confira a ordem e o texto das linhas.")
        return replace(
            corpo, cruas=relidas, regioes=None, avisos=(*corpo.avisos, aviso), por_palavra=opcoes.marca_por_palavra
        )
    if falha:
        return replace(corpo, avisos=(*corpo.avisos, Aviso(LEITOR_INDISPONIVEL, f"A reserva não leu a folha. {falha}")))
    return corpo


def _camada_na_folha(lida: _LidaPeloGlifo, opcoes: OpcoesDeLeitura) -> LeituraDoCorpo:
    """**A segmentação se perdeu, e não há linha do glifo em que pôr a prosa** (S-716).

    Quem manda é a montagem da camada, com as palavras partidas onde a tinta tem vão: nada se perde, e o lance
    dela fica como ela o escreve. Com a reserva, só a palavra suspeita vem do Tesseract, na mesma caixa, e é o que
    devolve o `after` que a ligadura perdeu. A primeira versão fazia o contrário, com as linhas do Tesseract no
    lugar do glifo, e trocava `10.Qxd2` por `10.8xd2`.
    """
    folha, escala_px = lida.folha, opcoes.escala_px
    da_camada = _cruas_da_camada(folha.page, folha.doc, folha.indice, folha.margem, folha.altura, escala_px)
    quadros = _quadros_em_px(folha.page, escala_px) if da_camada else []
    leituras_da_reserva: list[_tesseract.Palavra] = []
    falha = ""
    if opcoes.reserva and any(_pede_outra_leitura(p) for p in lida.palavras):
        leituras_da_reserva, falha = opcoes.leitor().ler_folha(
            _com_diagramas_em_branco(_imagem_do_leitor(lida.imagem, opcoes.dpi), lida.retangulos),
            lingua=opcoes.lingua,
            dpi=opcoes.dpi,
        )
    avisos = [
        *lida.corpo.avisos,
        Aviso(
            CAMADA_NA_FOLHA,
            "A leitura desta folha se perdeu: o texto veio da camada do PDF, e os lances estão sem figurina.",
            lida.guarda.densidade,
        ),
    ]
    if falha:
        # A falha era jogada fora aqui, e os outros dois ramos a avisam (S-853).
        avisos.append(Aviso(LEITOR_INDISPONIVEL, f"A reserva não leu as palavras suspeitas. {falha}"))
    return LeituraDoCorpo(
        cruas=_camada_montada(da_camada, lida.palavras, leituras_da_reserva, escala_px),
        regioes=None,
        quadros=quadros,
        procedencia="camada",
        avisos=tuple(avisos),
        por_palavra=opcoes.marca_por_palavra,
    )


def _prosa_de_outro_leitor(lida: _LidaPeloGlifo, opcoes: OpcoesDeLeitura) -> LeituraDoCorpo:
    """A folha lida: a prosa vem da camada (`camada_prosa`, S-716) ou do leitor de linha (`fusao`, S-717)."""
    corpo = _com_aviso_da_guarda(lida)
    if lida.qual == "camada_prosa" and lida.admissao is not None and lida.admissao.admitida:
        return replace(corpo, cruas=_prosa_da_camada(lida, opcoes), por_palavra=opcoes.marca_por_palavra)
    if lida.qual == "fusao" and corpo.cruas:
        return _prosa_do_leitor_de_linha(lida, corpo, opcoes)
    return corpo


def _com_aviso_da_guarda(lida: _LidaPeloGlifo) -> LeituraDoCorpo:
    """A folha lida que a guarda achou incompleta, ou afogada em ruído (S-710). Os dois avisos não vêm juntos."""
    guarda = lida.guarda
    if guarda.parcial:
        return lida.com_aviso(
            Aviso(
                LEITURA_PARCIAL,
                f"Esta folha pode estar incompleta: {guarda.linhas_lidas} linhas lidas para ~{guarda.linhas_estimadas}.",
                guarda.densidade,
            )
        )
    if guarda.afogada:
        return lida.com_aviso(
            Aviso(
                LEITURA_COM_RUIDO,
                f"Esta folha saiu com ruído: {guarda.lidos} sinais para ~{guarda.componentes} letras impressas. "
                "Se há texto certo, ele está misturado a eles: confira contra a folha.",
                guarda.densidade,
            )
        )
    return lida.corpo


def _prosa_da_camada(lida: _LidaPeloGlifo, opcoes: OpcoesDeLeitura) -> list[_Cru]:
    cruas = lida.corpo.cruas
    por_linha, _fora = _camada_prosa.por_linha([_para_pontos(c.caixa, opcoes.escala_px) for c in cruas], lida.palavras)
    return _com_prosa_de_outro_leitor(
        cruas,
        [(" ".join(p.texto for p in desta), (), [p.bloqueada for p in desta]) if desta else None for desta in por_linha],
        existe=_fusao.existe_na_camada(lida.existe),
        e_da_camada=True,
        marca_por_palavra=opcoes.marca_por_palavra,
    )


def _prosa_do_leitor_de_linha(lida: _LidaPeloGlifo, corpo: LeituraDoCorpo, opcoes: OpcoesDeLeitura) -> LeituraDoCorpo:
    do_leitor = _imagem_do_leitor(lida.imagem, opcoes.dpi)
    leitura = _lido_pelo_outro(
        opcoes.leitor(),
        [_recorte_de_linha(do_leitor, c.caixa, opcoes.escala_px, c.letras) for c in corpo.cruas],
        corpo.cruas,
        lingua=opcoes.lingua,
        dpi=opcoes.dpi,
    )
    if leitura.aviso:
        corpo = replace(corpo, avisos=(*corpo.avisos, Aviso(CACHE_NAO_GRAVADO, leitura.aviso)))
    # `None` em todas as linhas é o leitor dizendo que não leu nenhuma, com ou sem frase: a folha é a do glifo, e avisa.
    if leitura.falha or all(li is None for li in leitura.linhas):
        aviso = Aviso(LEITOR_INDISPONIVEL, f"A prosa ficou com o glifo. {leitura.falha}".strip())
        return replace(corpo, avisos=(*corpo.avisos, aviso))
    cruas = _com_prosa_de_outro_leitor(
        corpo.cruas,
        [None if li is None else (li.texto, li.confiancas, ()) for li in leitura.linhas],
        existe=lida.existe,
        e_da_camada=False,
        marca_por_palavra=opcoes.marca_por_palavra,
        regra=lida.regra,
        guarda_prosa_sem_par=GUARDA_PROSA_SEM_PAR,
        posicoes=posicoes_da_folha(corpo.cruas, lida.retangulos, opcoes.posicao_do_diagrama),
        lingua=opcoes.lingua,
    )
    return replace(corpo, cruas=cruas, por_palavra=opcoes.marca_por_palavra)


def anotar_estilo(
    cruas: Sequence[_Cru], estilo: _EstiloDaCamada, procedencia: MotorResolvido, opcoes: OpcoesDeLeitura
) -> list[_Cru]:
    """As linhas com o negrito e o itálico que a camada declara, linha a linha e por trecho (S-237, S-429, S-660).

    Pura: tudo o que ela pergunta à camada já veio em `estilo`.
    """
    escala_px = opcoes.escala_px
    saida = list(cruas)
    if opcoes.marcar_negrito and saida:
        saida = _com_negrito(saida, estilo.spans_negrito, estilo.registra_negrito, escala_px)
        # **O peso não tem segunda fonte**, então o detalhe vale nos dois motores: a camada é a
        # única coisa que sabe dizer negrito, e já é ela quem responde o campo de linha logo acima.
        saida = _com_trechos(saida, estilo.linhas_negrito, escala_px, campo="negrito_em")
    if opcoes.marcar_italico and saida:
        if estilo.tipografica:
            saida = _com_italico_da_camada(saida, estilo.spans_italico, estilo.registra_italico, escala_px, por_cima=True)
        saida = _com_italico_da_camada(saida, estilo.spans_italico, estilo.registra_italico, escala_px)
        # **O pendor tem duas fontes, e o detalhe só entra onde a camada é a autoridade** (S-429).
        # No motor de camada ela é a tipografia que o editor do livro escreveu, e não erra. No de
        # glifo a página é scan, e a camada dali é o palpite de *outro* OCR sobre a mesma imagem --
        # o `_OCR_Aprimorar_Aprimorar` do acervo é exatamente isso. Ali quem responde é o pendor
        # medido na binária, que a S-236 separou com +0,116 contra +0,000 e sem sobreposição, e
        # deixá-lo ser sobrescrito por um palpite seria trocar o medido pelo não medido.
        #
        # É a mesma precedência de `_com_italico_da_camada`, um degrau abaixo: lá a camada só
        # preenche o que a imagem não respondeu; aqui ela só detalha o que ela mesma respondeu.
        #
        # **Medido em 2026-10-24 (S-660), a premissa tinha um buraco**: ela vale para a camada de
        # OCR, e não para a tipografia de um livro nascido digital lido pelo glifo -- ali a régua de
        # linha do pendor perdia 34% do itálico declarado e marcava 2,3 vezes mais do que havia.
        # Na folha tipográfica (`camada.camada_tipografica`) a camada responde nos dois motores.
        if procedencia == "camada" or estilo.tipografica:
            saida = _com_trechos(saida, estilo.linhas_italico, escala_px, campo="italico_em")
    return saida


def _montar_pagina(
    folha: _Folha,
    corpo: LeituraDoCorpo,
    cruas: Sequence[_Cru],
    retangulos: list[Retangulo],
    confiancas: list[float],
    opcoes: OpcoesDeLeitura,
    *,
    modelo: str = "",
) -> PaginaLida:
    """A `PaginaLida`: o corpo montado em colunas, e o cabeçalho e o rodapé da margem."""
    cabecalho, rodape = _margens(folha.margem, folha.altura)
    return PaginaLida(
        documento=folha.documento,
        pagina=folha.indice,
        largura=folha.largura,
        altura=folha.altura,
        unidade="pt",
        colunas=montar(
            cruas,
            retangulos,
            escala_px=opcoes.escala_px,
            arranjo=opcoes.arranjo,
            confiancas=confiancas,
            regioes=corpo.regioes,
            quadros=corpo.quadros,
            # O léxico junta a hifenizada da quebra de linha (S-353). Vazio quando `dicionario`
            # está desligado, e aí `montar` não junta nada -- que é o comportamento de antes.
            lexico=_dicionario.carregar() if opcoes.glifo.dicionario else frozenset(),
        ),
        cabecalho=cabecalho,
        rodape=rodape,
        numero_impresso=folha.numero,
        avisos=corpo.avisos,
        modelo=modelo,
        marca_por_palavra=corpo.por_palavra,
    )


def _ler_pagina_do_livro(
    livro: OpenPdf,
    indice: int,
    opcoes: OpcoesDeLeitura,
    *,
    qual: MotorResolvido,
    reconhecedor: object | None,
    imagem_rgb: np.ndarray | None,
) -> PaginaLida:
    """O corpo de `ler_pagina`, com o documento **já aberto**. Ver a nota da S-351.

    Cinco passos (S-860): a folha extraída uma vez (S-851), os diagramas, o corpo pelo motor, o estilo que a
    camada declara e a montagem com as margens.
    """
    from ..pdf_io import render_pdf_page

    imagem = render_pdf_page(livro, indice, dpi=opcoes.dpi) if imagem_rgb is None else imagem_rgb
    folha = _extrair_folha(livro, indice, qual, opcoes)
    retangulos, confiancas = _diagramas(livro, indice, imagem, opcoes)
    corpo = (
        _corpo_glifo(imagem, folha, livro, retangulos, qual, reconhecedor, opcoes)
        if qual in _MOTORES_DO_GLIFO
        else _corpo_camada(folha, opcoes)
    )
    cruas = corpo.cruas
    if opcoes.glifo.dicionario and qual in ("glifo", "fusao"):
        # Depois dos dois motores, e antes dos trechos de estilo, que são medidos no texto final (S-744).
        cruas = _sem_espacado(cruas, opcoes.lingua)
    cruas = anotar_estilo(cruas, folha.estilo, corpo.procedencia, opcoes)
    modelo = _sha_do_modelo(reconhecedor) if qual in _MOTORES_DO_GLIFO else ""
    return _montar_pagina(folha, corpo, cruas, retangulos, confiancas, opcoes, modelo=modelo)


def _sha_do_modelo(reconhecedor: object | None) -> str:
    """O sha do classificador que leu (S-762), ou vazio: quem responde é o metadado que `carregar_classificador` já conferiu."""
    meta = getattr(getattr(reconhecedor, "classifier", None), "meta", None)
    if meta is None and reconhecedor is None:
        from .modelo import CAMINHO_PADRAO_META, ler_metadado

        try:
            meta = ler_metadado(CAMINHO_PADRAO_META)
        except (OSError, ValueError):
            return ""
    return str(getattr(meta, "modelo_sha256", "") or "")


def _sem_espacado(cruas: Sequence[_Cru], lingua: str) -> list[_Cru]:
    """As linhas com o *gesperrt* refeito (S-744). A camada não passa aqui: ela é a referência."""
    saida: list[_Cru] = []
    for cru in cruas:
        texto = _espacado.juntar_na_lingua(cru.texto, lingua)
        if texto == cru.texto:
            saida.append(cru)
            continue

        def depois(par: Sequence[tuple[int, int]], antes: str = cru.texto, junto: str = texto) -> tuple[tuple[int, int], ...]:
            return _espacado.intervalos_depois(antes, junto, par)

        saida.append(
            replace(
                cru,
                texto=texto,
                revisar_em=depois(cru.revisar_em),
                procedencia_em=_vizinhos_unidos(remapear_com_valor(cru.procedencia_em, depois)),
                confianca_em=remapear_com_valor(cru.confianca_em, depois),
            )
        )
    return saida


def _vizinhos_unidos(trechos: Sequence[tuple[int, int, Procedencia]]) -> tuple[tuple[int, int, Procedencia], ...]:
    """O que só o espaço separava e o espaçado juntou volta a ser um trecho, se a origem é a mesma."""
    saida: list[tuple[int, int, Procedencia]] = []
    for inicio, fim, quem in trechos:
        if saida and saida[-1][2] == quem and saida[-1][1] >= inicio - 1:
            saida[-1] = (saida[-1][0], fim, quem)
        else:
            saida.append((inicio, fim, quem))
    return tuple(saida) if len(saida) > 1 else ()


def _com_negrito(
    cruas: Sequence[_Cru],
    spans: Sequence[Retangulo],
    registra: bool,
    escala_px: float,
) -> list[_Cru]:
    """As mesmas linhas, com o peso da fonte anotado. Ver `text/negrito.py`.

    Os spans vêm em **pontos** e as caixas em **pixels**; a conversão acontece aqui, no único
    lugar em que as duas se encontram.
    """
    from dataclasses import replace

    bboxes = [_para_pontos(c.caixa, escala_px) for c in cruas]
    pesos = _negrito.marcar(bboxes, spans, registra=registra)
    return [replace(c, negrito=p) for c, p in zip(cruas, pesos, strict=True)]


def _com_trechos(
    cruas: Sequence[_Cru],
    linhas: Sequence[_camada.LinhaDeCamada],
    escala_px: float,
    *,
    campo: Literal["negrito_em", "italico_em"],
) -> list[_Cru]:
    """As mesmas linhas, com os intervalos de estilo anotados. Ver `text/camada.trechos` (S-429).

    **Vale para os dois motores, e por caminhos diferentes.** No de camada os dois textos são o
    mesmo e os intervalos saem exatos; no de glifo o texto é o que o classificador leu, e o
    casamento por `difflib` alcança o que coincide -- que é a maior parte, e o resto sai de fora
    em vez de sair errado.

    **Não sobrescreve o campo de linha, e é o ponto do desenho.** `negrito`/`italico` continuam
    vindo de `_com_negrito` e `_com_italico_da_camada`, com a régua de maioria que foi medida;
    isto acrescenta o detalhe ao lado. Quando a camada não tem o que dizer, o campo fica vazio e
    quem desenha volta à linha inteira.
    """
    from dataclasses import replace

    if not linhas:
        return list(cruas)
    saida: list[_Cru] = []
    for c in cruas:
        achados = _camada.trechos(_para_pontos(c.caixa, escala_px), c.texto, linhas)
        if not achados:
            saida.append(c)
        # Os dois ramos escritos, e não `replace(c, **{campo: achados})`: o nome de campo dinâmico
        # apaga o tipo do valor para o verificador, e este projeto não gasta um `# type: ignore`
        # onde duas linhas resolvem.
        elif campo == "negrito_em":
            saida.append(replace(c, negrito_em=achados))
        else:
            saida.append(replace(c, italico_em=achados))
    return saida


def _com_italico_da_camada(
    cruas: Sequence[_Cru],
    spans: Sequence[Retangulo],
    registra: bool,
    escala_px: float,
    *,
    por_cima: bool = False,
) -> list[_Cru]:
    """As mesmas linhas, com o pendor que a **camada** declara -- e só onde ele falta (S-237).

    `por_cima=True` é a folha tipográfica (S-660): a camada é a autoridade e responde **toda** linha
    que ela sabe responder, por cima do pendor medido; a linha que ela não sabe (`None`) fica com o
    que a imagem disse.

    **A precedência é por ausência, e não por preferência.** A régua geométrica da S-211 mede a
    binária e responde onde o classificador de glifo rodou; a camada responde onde ela não rodou,
    isto é, onde `italico` ainda é `None`. Nenhuma das duas sobrescreve a outra: sobrescrever
    exigiria decidir qual erra menos, e isso ninguém mediu.

    Na prática são caminhos disjuntos -- `motor="glifo"` preenche todas as linhas, `motor="camada"`
    não preenche nenhuma --, e a regra escrita assim continua valendo no dia em que deixarem de
    ser.
    """
    from dataclasses import replace

    faltando = list(range(len(cruas))) if por_cima else [i for i, c in enumerate(cruas) if c.italico is None]
    if not faltando:
        return list(cruas)
    bboxes = [_para_pontos(cruas[i].caixa, escala_px) for i in faltando]
    pendores = _italico.marcar_da_camada(bboxes, spans, registra=registra)
    saida = list(cruas)
    for indice, pendor in zip(faltando, pendores, strict=True):
        if por_cima and pendor is None:
            continue
        saida[indice] = replace(saida[indice], italico=pendor)
    return saida


def _margens(linhas: Sequence[object], altura: float) -> tuple[LinhaLida | None, LinhaLida | None]:
    """A linha de cabeçalho e a de rodapé, das que moram na faixa de margem.

    A faixa vale para os dois lados, então quem separa é o `y`: acima da metade é cabeçalho. Só
    **uma** de cada, e a mais externa -- uma faixa de margem com três linhas tem um cabeçalho e
    duas linhas de texto que a régua da S-43 pegou por estarem perto da borda.

    **A procedência é `camada`, sempre, e não a do motor da página (S-356).** Estas linhas saem de
    `pdf_text.page_margin_lines`, que lê a camada de texto do PDF -- inclusive numa folha lida
    pelo glifo, onde o resto do texto veio da imagem. Carimbá-las com o motor da página dizia que
    o cabeçalho foi reconhecido quando ele foi **lido**, e a interface pinta as duas coisas
    diferente de propósito: procedência é a resposta a "de onde veio este texto?".
    """
    def como_lida(linha: object) -> LinhaLida:
        return LinhaLida(
            texto=str(linha.text).strip(),  # type: ignore[attr-defined]
            bbox=_retangulo(linha.bbox),  # type: ignore[attr-defined]
            confianca=float(getattr(linha, "confidence", 1.0)),
            procedencia="camada",
        )

    cabecalho, rodape = _externas(linhas, altura)
    return (
        como_lida(cabecalho) if cabecalho is not None else None,
        como_lida(rodape) if rodape is not None else None,
    )


def _externas(linhas: Sequence[object], altura: float) -> tuple[object | None, object | None]:
    """A linha mais alta da metade de cima e a mais baixa da de baixo. Ver `_margens`."""
    meio = altura / 2.0
    acima = [x for x in linhas if float(x.bbox[1]) < meio]  # type: ignore[attr-defined]
    abaixo = [x for x in linhas if float(x.bbox[1]) >= meio]  # type: ignore[attr-defined]
    return (
        min(acima, key=lambda x: float(x.bbox[1])) if acima else None,  # type: ignore[attr-defined]
        max(abaixo, key=lambda x: float(x.bbox[3])) if abaixo else None,  # type: ignore[attr-defined]
    )


PAGINAS_VIZINHAS = 2
"""Quantas folhas de cada lado `margem_no_corpo` consulta para achar o que é corrente (S-596)."""


def chave_de_corrente(texto: str) -> str:
    """O texto de uma linha de margem sem os números: «Chapter 1» na 14 e na 15 é a mesma linha."""
    return _re.sub(r"\d+", "#", " ".join(texto.split())).casefold()


def margem_no_corpo(
    linhas: Sequence[object],
    altura: float,
    *,
    escala_px: float,
    correntes: Callable[[], Iterable[str]] = tuple,
) -> list[_Cru]:
    """As linhas do pé da página que não são o rodapé nem corrente, de volta ao corpo (S-596).

    `_margens` fica com **uma** linha de cada lado, e a docstring dela já dizia o que são as
    outras: texto que a régua da S-43 pegou por estar perto da borda. Até aqui elas sumiam da
    folha. Medido no Harikrishna (2026-10-29): a página 21 termina com o diagrama e a legenda
    «Position after: 20...Qxd5» a 40 pt do pé, dentro dos 7% da faixa, e a folha saía sem a
    legenda -- e a S-595 não tinha onde pôr o diagrama que falta.

    **O que repete nas vizinhas fica fora.** Muito do que mora na faixa é cabeçalho corrente de
    duas linhas -- o título do livro e «Chapter 1» --, e devolvê-lo ao corpo sujaria a folha em 388
    de 400 páginas do Aagaard. `correntes()` devolve as `chave_de_corrente` das linhas de margem
    das folhas vizinhas, e a linha que está entre elas é corrente. É função, e não conjunto,
    porque ler as vizinhas custa e a página comum não tem linha a mais na faixa.

    **Só o pé, e não o topo.** Medido em 11 livros: o que sobra embaixo depois das correntes é
    texto (as 52 linhas do Harikrishna, prosa no Aagaard e no Polgar); o que sobra em cima é o
    cabeçalho da abertura de capítulo, que não repete nas vizinhas, e o lixo da camada de OCR do
    Karpov -- nenhum livro tinha corpo na faixa de cima.

    **Só no motor de camada.** O de glifo lê a imagem inteira, e a faixa já vem nas linhas dele.
    """
    _cabecalho, rodape = _externas(linhas, altura)
    meio = altura / 2.0
    sobram = [linha for linha in linhas if linha is not rodape and float(linha.bbox[1]) >= meio]  # type: ignore[attr-defined]
    repetem = set(correntes()) if sobram else set()
    cruas: list[_Cru] = []
    for linha in sobram:
        if chave_de_corrente(str(linha.text)) in repetem:  # type: ignore[attr-defined]
            continue
        x0, y0, x1, y1 = (float(v) for v in linha.bbox)  # type: ignore[attr-defined]
        cruas.append(
            _Cru(
                texto=str(linha.text).strip(),  # type: ignore[attr-defined]
                caixa=_caixa_de((x0 * escala_px, y0 * escala_px, x1 * escala_px, y1 * escala_px)),
                confianca=float(getattr(linha, "confidence", 1.0)),
                procedencia="camada",
            )
        )
    return cruas


__all__ = [
    "FOLGA_DA_MASCARA",
    "MIN_CARACTERES_DE_CAMADA",
    "COLADOS_NA_PAGINA",
    "MOTORES",
    "MOTOR_PADRAO",
    "MotorResolvido",
    "MotorDeTexto",
    "e_fila_de_eixo",
    "escala_fora_dos_diagramas",
    "ler_pagina",
    "linhas_da_camada",
    "PAGINAS_VIZINHAS",
    "chave_de_corrente",
    "margem_no_corpo",
    "linhas_do_glifo",
    "segmentar",
    "calha_de_linhas",
    "montar",
    "sem_rotulos_de_eixo",
    "motor_escolhido",
    "GLIFO_PADRAO",
    "PADRAO_DE_LEITURA",
    "LeituraDoCorpo",
    "LinhaDoGlifo",
    "OpcoesDeLeitura",
    "OpcoesDoGlifo",
    "PassoDoGlifo",
    "anotar_estilo",
]
