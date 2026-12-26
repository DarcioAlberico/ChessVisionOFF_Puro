"""`cvoff-games` — casa os diagramas do acervo com a base de partidas (S-72/S-73).

    cvoff-games --all                        # relata, sem escrever nada
    cvoff-games --all --apply                # grava lance, vez e headers nas anotações
    cvoff-games --all --census               # o estado do acervo; não abre a base
    cvoff-games --limpar-cache               # apaga do cache o que não responde por estas bases
    cvoff-games --build-index                # o índice por nome; relê só o que mudou (S-532)
    cvoff-games --build-index --podar        # idem, e tira do índice a base que saiu da pasta (S-809)
    cvoff-games --build-tree                 # a árvore de aberturas por posição (S-535)
    cvoff-games --book "Karpov 1" --names    # só o caminho por nome, ~150 s
    cvoff-games --all --database uma.pgn     # uma base só; repetível

**A base é a pasta, não um arquivo (S-93).** Sem `--database`, todos os `.pgn` de
`pgn_database/` entram -- e o custo é proporcional ao que a pasta tem. Acrescentar um arquivo
invalida o índice por nome e o cache de posições, e os dois avisam como refazer: as contagens
de uma base não valem para outra, e é a contagem que autoriza preencher header.

**Relatar é o padrão, gravar é opção.** Isto escreve na anotação de exportação de centenas de
diagramas de uma vez, e a taxa de casamento é justamente o que decide se vale gravar. É a
mesma disciplina do `cvoff-provenance --match`.

**Um livro por vez é o jeito caro.** A varredura por posição custa ~29 min, e esse custo é da
**passada**, não do livro: o conjunto-alvo cabe na memória sejam 1.400 posições ou 40 mil.
Rodar `--book` cinco vezes custa cinco vezes o que `--all` custa uma. O `--book` existe para
medir um livro isolado, não para processar o acervo.

**E, desde a S-84, o que já foi perguntado não é perguntado de novo.** O cache guarda a
resposta por posição -- inclusive "a base não conhece esta" --, então a segunda execução custa
segundos e um livro novo custa só as posições que ele trouxe. A exceção é o programa ter mudado o
jeito de ler as partidas: aí a resposta antiga não vale, e a posição é perguntada mais uma vez.

**A Galeria é dona do arquivo de anotação.** Com o livro aberto naquela aba, ela tem a versão
dela em memória e vai regravá-la ao editar -- então `--apply` num livro aberto perde o que
este comando gravou. Feche a aba, ou reabra o livro depois.
"""

from __future__ import annotations

import argparse
import json
import logging
import multiprocessing as mp
import sqlite3
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from ..arquivo_do_dono import GravacaoRecusada
from ..arvore_de_aberturas import DEFAULT_TREE_PATH, PROFUNDIDADE
from ..arvore_de_aberturas import construir as construir_arvore
from ..atomic_io import atomic_write_text
from ..gallery import (
    DEFAULT_GALLERY_DIR,
    GaleriaDeOutroLivro,
    livro_do_arquivo,
    load_annotations,
    save_annotations,
)
from ..gallery_scan import GalleryIndex, load_index
from ..games_cache import DEFAULT_STORE_PATH, open_store
from ..games_census import BUCKETS, census_book, census_total
from ..games_db import (
    DEFAULT_DATABASE_DIR,
    DiagramMatch,
    PositionHit,
    PositionIndex,
    database_paths,
    existe_base,
    match_entries,
    match_positions,
    nome_da_base,
    pair_from_caption,
    scan_by_players,
    scan_by_positions,
    tamanho_da_base,
    uri_somente_leitura,
)
from ..games_index import DEFAULT_INDEX_PATH, build_index
from ..logging_setup import configure_logging, default_log_file
from ..ui.gallery_model import GalleryModel
from . import (
    EXIT_BAD_INPUT,
    EXIT_FAILURE,
    add_gallery_dir_argument,
    add_pdf_dir_argument,
    add_verbose,
    cli_errors,
    fronteira,
)

logger = logging.getLogger(__name__)

MODE_NAMES = "names"
MODE_POSITIONS = "positions"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Casa os diagramas varridos na Galeria com uma base de partidas em PGN.",
    )
    parser.add_argument("--book", action="append", default=[], help="nome (ou parte) do PDF. Repetível.")
    parser.add_argument("--all", action="store_true", help="todos os livros já varridos na Galeria.")
    parser.add_argument(
        "--positions",
        dest="mode",
        action="store_const",
        const=MODE_POSITIONS,
        default=MODE_POSITIONS,
        help="busca por posição: alcança todo diagrama, custa uma passada com replay (padrão).",
    )
    parser.add_argument(
        "--names",
        dest="mode",
        action="store_const",
        const=MODE_NAMES,
        help="busca por nome: só os diagramas cuja legenda traz os jogadores, ~150 s.",
    )
    parser.add_argument("--apply", "--aplicar", action="store_true", help="grava nas anotações. Sem isto, só relata.")
    parser.add_argument(
        "--database",
        type=Path,
        action="append",
        default=[],
        help=f"um .pgn. Repetível. Padrão: TODOS os .pgn de {DEFAULT_DATABASE_DIR}",
    )
    add_gallery_dir_argument(parser, DEFAULT_GALLERY_DIR)
    add_pdf_dir_argument(parser)
    parser.add_argument("--workers", type=int, default=None, help="processos na busca por posição. 1 = sem paralelismo.")
    parser.add_argument(
        "--max-games",
        type=int,
        default=5,
        help="acima disto a posição não identifica partida, e nada é preenchido (padrão: 5).",
    )
    parser.add_argument(
        "--save-matches",
        type=Path,
        default=None,
        help="grava os casamentos num JSON. 104 min de varredura viram um arquivo reaplicável.",
    )
    parser.add_argument(
        "--from-matches",
        type=Path,
        default=None,
        help="lê casamentos de um JSON em vez de varrer a base. Não abre o .pgn.",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=DEFAULT_STORE_PATH,
        help=f"cache de posições já perguntadas à base (padrão: {DEFAULT_STORE_PATH.name}).",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="ignora o cache e pergunta tudo de novo. Para conferir o próprio cache.",
    )
    parser.add_argument(
        "--limpar-cache",
        action="store_true",
        help=(
            "apaga do cache as posições respondidas por outro conjunto de bases, ou por uma versão "
            "anterior da leitura, e sai (S-806). É o único caminho que apaga: abrir com outra base só "
            "deixa de usá-las."
        ),
    )
    parser.add_argument(
        "--census",
        action="store_true",
        help="conta o que a base identificou e por qual regra. Não abre o .pgn e não grava.",
    )
    parser.add_argument(
        "--build-index",
        action="store_true",
        help=(
            "constrói ou põe em dia o índice por nome e sai: relê só os arquivos que mudaram (S-532). "
            "Do zero, ~9 min por gigabase. Torna a busca por nome interativa."
        ),
    )
    parser.add_argument(
        "--podar",
        action="store_true",
        help=(
            "com --build-index: tira do índice as bases que não existem mais na pasta (S-809). Sem "
            "isto, uma rodada com parte das bases acrescenta e atualiza, e não apaga nada."
        ),
    )
    parser.add_argument(
        "--build-tree",
        action="store_true",
        help=(
            "constrói a árvore de aberturas por posição e sai (S-535): que lances a base joga a "
            "partir de cada posição dos primeiros lances. Refaz do zero -- ver --arvore."
        ),
    )
    parser.add_argument("--arvore", type=Path, default=DEFAULT_TREE_PATH, help="onde fica a árvore de aberturas.")
    parser.add_argument(
        "--plies",
        type=int,
        default=PROFUNDIDADE,
        help=(
            f"até que meio-lance a árvore vai (padrão {PROFUNDIDADE}, dez lances de cada lado). "
            "Mais fundo custa mais disco e mais tempo, e responde o que a busca já responde."
        ),
    )
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX_PATH, help="onde fica o índice por nome.")
    add_verbose(parser)
    return parser.parse_args(argv)


def _matches_to_json(matches_by_book: dict[Path, list[DiagramMatch]]) -> dict[str, Any]:
    """Versão 2: as candidatas viajam junto (S-83).

    A v1 gravava só a partida vencedora, e por isso refazer a escolha custava a varredura
    inteira. Quem lê continua aceitando a v1 -- é o artefato dos 104 minutos de 2026-08-13.
    """
    return {
        "version": 2,
        "books": {
            livro.name: [
                {
                    "page_index": casamento.page_index,
                    "diagram_index": casamento.diagram_index,
                    "move_number": casamento.move_number,
                    "side_to_move": casamento.side_to_move,
                    "headers": casamento.headers,
                    "games_matched": casamento.games_matched,
                    "game_label": casamento.game_label,
                    "caption_confirmed": casamento.caption_confirmed,
                    "candidates": [candidata.to_dict() for candidata in casamento.candidates],
                }
                for casamento in casamentos
            ]
            for livro, casamentos in matches_by_book.items()
        },
    }


def _matches_from_json(path: Path, books: Sequence[Path]) -> dict[Path, list[DiagramMatch]]:
    dados = json.loads(path.read_text(encoding="utf-8"))
    por_nome = dados.get("books") or {}
    saida: dict[Path, list[DiagramMatch]] = {}
    for livro in books:
        saida[livro] = [
            DiagramMatch(
                page_index=int(item["page_index"]),
                diagram_index=int(item["diagram_index"]),
                move_number=int(item["move_number"]),
                side_to_move=str(item["side_to_move"]),
                headers=dict(item.get("headers") or {}),
                games_matched=int(item.get("games_matched", 1)),
                game_label=str(item.get("game_label", "")),
                caption_confirmed=bool(item.get("caption_confirmed", False)),
                # Ausente na v1, e vazio é a resposta honesta: aquele artefato não guardou as
                # candidatas, e inventar uma lista de um elemento diria "só existe esta".
                candidates=tuple(PositionHit.from_dict(c) for c in (item.get("candidates") or [])),
            )
            for item in (por_nome.get(livro.name) or [])
        ]
    return saida


def _books(args: argparse.Namespace) -> list[Path]:
    """Os PDFs pedidos, resolvidos contra os índices que a Galeria já varreu.

    O índice é a pré-condição: sem varrer, não há diagrama para casar -- e mandar varrer aqui
    faria este comando carregar o modelo, o que ele não faz de propósito.
    """
    indices = sorted(args.gallery_dir.glob("*.index.json"))
    nomes = [caminho.name[: -len(".index.json")] for caminho in indices]
    if args.all:
        escolhidos = nomes
    else:
        escolhidos = [nome for nome in nomes if any(pedaco.lower() in nome.lower() for pedaco in args.book)]
        faltando = [pedaco for pedaco in args.book if not any(pedaco.lower() in nome.lower() for nome in nomes)]
        for pedaco in faltando:
            logger.warning("Nenhum livro varrido casa com %r. Varra-o na aba Galeria primeiro.", pedaco)
    # O livro é o que o índice diz que varreu: pelo nome, um DjVu virava um `.pdf` que não existe, e
    # que o próprio índice recusava como sendo de outro livro.
    return [
        livro_do_arquivo(args.gallery_dir / f"{nome}.index.json") or args.pdf_dir / f"{nome}.pdf" for nome in escolhidos
    ]


def _bases(args: argparse.Namespace) -> list[Path]:
    """As bases desta execução: as pedidas com `--database`, ou **todas** as da pasta (S-93).

    Imprime a lista porque o número de partidas consultadas passou a depender de quantos
    arquivos existem na pasta -- e um relatório que diga "581 casamentos" sem dizer sobre
    quantas bases não é reproduzível.
    """
    escolhidas = [caminho for caminho in (args.database or database_paths()) if existe_base(caminho)]
    for caminho in escolhidas:
        print(f"base: {caminho} ({tamanho_da_base(caminho) / 1e9:.1f} GB)")
    return escolhidas


def _load(book: Path, gallery_dir: Path) -> GalleryIndex | None:
    indice = load_index(book, directory=gallery_dir)
    if indice is None or not indice.entries:
        logger.warning("%s: índice vazio ou ausente.", book.name)
        return None
    return indice


def _report(book: Path, entries: int, matches: list[DiagramMatch], max_games: int) -> tuple[int, int]:
    """Imprime o placar do livro e devolve `(casados, identificáveis)`."""
    identificaveis = [casamento for casamento in matches if casamento.games_matched <= max_games]
    print(f"\n{book.name}")
    print(f"  diagramas varridos ......... {entries}")
    print(f"  casaram na base ............ {len(matches)}  ({len(matches) / max(1, entries):.1%})")
    print(f"  identificam a partida ...... {len(identificaveis)}  (até {max_games} partidas)")
    print(f"  com partida única .......... {sum(1 for c in matches if c.games_matched == 1)}")
    return len(matches), len(identificaveis)


def _apply(book: Path, indice: GalleryIndex, matches: list[DiagramMatch], args: argparse.Namespace) -> None:
    """Grava pelo mesmo caminho que a aba usa -- `GalleryModel.apply_matches`.

    Não é reuso por economia de linha: é a única forma de a regra ("preenche só o vazio, e
    posição comum não preenche nada") ser a mesma nos dois lugares. Duas implementações dela
    divergiriam, e foi isso que a 6.4 encontrou nos rótulos de procedência.
    """
    try:
        anotacoes = load_annotations(book, directory=args.gallery_dir)
    except GaleriaDeOutroLivro as recusa:
        logger.error("%s: nada gravado. %s", book.name, recusa)
        return
    modelo = GalleryModel(
        index=indice,
        annotations=anotacoes,
        pdf_path=book,
        gallery_dir=args.gallery_dir,
    )
    relatorio = modelo.apply_matches(matches, max_games=args.max_games)
    try:
        save_annotations(book, modelo.annotations, directory=args.gallery_dir)
    except GravacaoRecusada as recusa:
        # Um livro com o JSON quebrado não pode levar os outros do `--all` junto.
        logger.error("%s: nada gravado. %s", book.name, recusa)
        return
    print(f"  gravados ................... {relatorio.fields} campo(s) em {relatorio.touched} diagrama(s)")
    print(f"  leituras confirmadas ....... {relatorio.confirmed}  ({relatorio.ambiguous} sem identificar a partida)")
    if relatorio.recovered:
        print(f"  procedência recuperada ..... {relatorio.recovered} campo(s) de execuções anteriores")
    if relatorio.respected:
        # O número que a S-110 tornou honesto, e por isso ele passa a aparecer: até aqui,
        # metade dos diagramas com escolha humana -- os que **concordavam** com o desempate --
        # eram regravados como `date` em vez de contados aqui. Um número alto nesta linha diz
        # que a varredura passou por cima de um livro já revisado à mão, e não desfez nada.
        print(f"  escolha humana respeitada .. {relatorio.respected} diagrama(s), procedência intacta")


def _positions_index(bases: list[Path], alvos: set[str], args: argparse.Namespace) -> PositionIndex:
    """As posições respondidas: as do cache mais as que faltavam (S-84).

    **O cache é consultado antes de a base ser aberta**, e é o que faz a segunda execução
    custar segundos. O que vai à varredura é só o que ninguém perguntou ainda -- e "perguntou"
    inclui as posições que a base não conhece, senão elas voltariam ao alvo para sempre.
    """
    if args.no_cache:
        indice = scan_by_positions(bases, alvos, workers=args.workers, progress=_chunk_progress)
        print(f"partidas lidas: {indice.games_read}  (--no-cache: o cache não foi lido nem gravado)")
        return indice

    with open_store(args.cache, database=bases) as cache:
        faltando = cache.missing(alvos)
        print(
            f"cache: {len(cache)} posição(ões) já perguntada(s), "
            f"{cache.answered_of(alvos)} deste acervo com resposta"
        )
        if cache.de_outro_leitor:
            print(
                f"cache: {cache.de_outro_leitor} posição(ões) de uma versão anterior da leitura não valem "
                "mais, e são perguntadas de novo quando fazem falta"
            )

        if faltando:
            print(f"a varrer: {len(faltando)}  (as outras {len(alvos) - len(faltando)} saem do cache)")
            parcial = scan_by_positions(bases, faltando, workers=args.workers, progress=_chunk_progress)
            print(f"partidas lidas: {parcial.games_read}")
            if not parcial.complete:
                # A passada morreu no meio (S-171). O cache recusa a gravacao sozinho; o que
                # nao pode e o comando sair com cara de sucesso e o usuario achar que o acervo
                # foi varrido. Devolve o indice incompleto, e quem chamou vira codigo de saida.
                print(
                    "A varredura NÃO terminou: um processo de leitura da base morreu. Nada foi "
                    f"gravado, e as {len(faltando)} posições continuam por perguntar."
                )
                return parcial
            print(f"cache: {cache.update(parcial, faltando)} posição(ões) gravadas em {args.cache}")
        else:
            print("a varrer: nada -- todas as posições já estavam no cache, e a base não foi aberta.")

        return cache.to_index(alvos)


def _chunk_progress(feitos: int, total: int) -> None:
    print(f"  ... pedaço {feitos} de {total}", flush=True)


def _index_progress(a_cada_s: float = 5.0) -> Callable[[Path, int, int, int], None]:
    """O progresso do índice na tela: uma linha por arquivo terminado, e uma a cada 5 s no meio.

    `build_index` avisa até dez vezes por segundo (S-532), que é o ritmo de uma barra e não o de
    um terminal: numa gigabase seriam seis mil linhas. Aqui fica o suficiente para saber que anda.
    """
    ultimo_aviso = 0.0
    ultimo_arquivo = ""

    def _avisar(base: Path, lidos: int, total: int, partidas: int) -> None:
        nonlocal ultimo_aviso, ultimo_arquivo
        agora = time.monotonic()
        nome = nome_da_base(base)
        terminou = lidos >= total
        if not terminou and agora - ultimo_aviso < a_cada_s and ultimo_arquivo == nome:
            return
        ultimo_aviso, ultimo_arquivo = agora, nome
        pedaco = f"{lidos / 1e6:.0f} de {total / 1e6:.0f} MB" if total else "vazio"
        print(f"  ... {nome}: {pedaco}, {partidas / 1e6:.2f} M partidas lidas nesta rodada", flush=True)

    return _avisar


def _tree_progress(a_cada_s: float = 5.0) -> Callable[[int, int, int], None]:
    """Um aviso a cada cinco segundos, e não os dois por segundo que `construir` emite.

    O terminal não é uma barra: cinquenta linhas por minuto rolam a resposta anterior para fora
    da tela. É a mesma régua de `_index_progress`, e o passo aqui é o pedaço -- ver
    `qt/arvore_de_aberturas.construir_com_dialogo` sobre por que não é o byte.
    """
    ultimo = [0.0]

    def _avisar(prontos: int, total: int, partidas: int) -> None:
        agora = time.monotonic()
        if agora - ultimo[0] < a_cada_s and prontos < total:
            return
        ultimo[0] = agora
        print(f"  árvore: pedaço {prontos}/{total} · {partidas} partidas", flush=True)

    return _avisar


def _census(indices: dict[Path, GalleryIndex], args: argparse.Namespace) -> int:
    """Conta o que a base identificou e por qual regra (S-89). Não abre a base.

    Sai antes de qualquer varredura de propósito: um instrumento que precisasse de 30 minutos
    para dizer o estado do acervo não seria consultado, e o que não se consulta não mede nada.

    **Abre o cache só para ler (S-806)**, e sob as mesmas bases que a varredura usaria
    (`_bases`): era aqui que um `--census --database X` apagava o cache do acervo inteiro.
    """
    with open_store(args.cache, database=_bases(args), somente_leitura=True) as cache:
        perguntadas, com_resposta = len(cache), cache.answered
        if not perguntadas:
            if cache.guardadas:
                print(
                    f"O cache em {args.cache} guarda {cache.guardadas} posição(ões), respondidas por outro "
                    "conjunto de bases ou por uma versão anterior da leitura: nenhuma vale para este. Para "
                    "responder a este:  cvoff-games --all"
                )
            else:
                print(f"Cache vazio em {args.cache}. Para produzi-lo:  cvoff-games --all")
            return EXIT_BAD_INPUT

        placares = []
        for livro, indice in indices.items():
            placares.append(
                census_book(
                    livro.name,
                    indice.entries,
                    cache,
                    load_annotations(livro, directory=args.gallery_dir),
                    max_games=args.max_games,
                )
            )
    total = census_total(placares)

    faixas = [nome for nome, _ in BUCKETS]
    largura = max(len(p.book) for p in placares) if placares else 10
    print(f"\ncache: {perguntadas} posição(ões) perguntada(s), {com_resposta} com resposta\n")
    print(f"{'livro':{largura}}  {'diagr':>6} {'casou':>6}  " + " ".join(f"{f:>7}" for f in faixas))
    for placar in (*placares, total):
        linha = " ".join(f"{placar.buckets.get(f, 0):>7}" for f in faixas)
        print(f"{placar.book:{largura}}  {placar.diagrams:>6} {placar.matched:>6}  {linha}")

    print(f"\nprocedência do que foi preenchido  (de {total.matched} casamento(s))")
    for regra, rotulo in (
        ("unique", "partida única na base"),
        ("caption", "confirmada pela legenda"),
        ("date", "a mais antiga entre várias"),
        ("human", "escolhida por uma pessoa"),
        ("sem marca", "gravada antes da S-91, regra desconhecida"),
    ):
        print(f"  {rotulo:44} {total.by_rule.get(regra, 0):>6}")
    if total.inferred:
        print(
            f"  ({total.inferred} destes sem marca no arquivo: a regra foi **deduzida** do "
            "número de candidatas, ver `inferred_rule`)"
        )

    print(f"\nambíguos (2+ partidas) ..................... {total.ambiguous:>6}")
    print(f"  já escolhidos por uma pessoa ............. {total.chosen:>6}")
    print(f"  A REVISAR: preenchidos por desempate ..... {total.to_review:>6}")
    print(f"  sem resposta: só a lista da Galeria ...... {total.pending:>6}")
    return 0


def _exige_banco(caminho: Path, *, rotulo: str) -> None:
    """Um banco SQLite apontado que existe e não é banco sai 2 antes do trabalho (S-857).

    O que não existe passa: o cache nasce vazio na primeira corrida. Até a S-857 um `--cache`
    corrompido levantava `sqlite3.DatabaseError` no meio do comando, e ele não era `ValueError`
    nem `OSError`: caía na saída 1, "falha inesperada".
    """
    if not Path(caminho).exists():
        return
    with fronteira(f"{rotulo} {caminho}"):
        conexao = sqlite3.connect(uri_somente_leitura(Path(caminho)), uri=True)
        try:
            conexao.execute("PRAGMA schema_version").fetchone()
        finally:
            conexao.close()


def _construir_indice(args: argparse.Namespace) -> int:
    """`--build-index`: descreve a base, e é construído uma vez para o acervo inteiro."""
    bases = _bases(args)
    if not bases:
        logger.error("Base de partidas não encontrada. Ponha um .pgn em %s.", DEFAULT_DATABASE_DIR)
        return EXIT_BAD_INPUT
    indexacao = build_index(bases, args.index, progress=_index_progress(), podar=args.podar)
    print(
        f"índice: {indexacao.partidas} partidas em {args.index} ({args.index.stat().st_size / 1e6:.0f} MB); "
        f"nesta rodada {indexacao.relidas} lidas de {indexacao.arquivos_relidos} arquivo(s), "
        f"{indexacao.arquivos_pulados} arquivo(s) sem mudança, {indexacao.arquivos_removidos} removido(s)"
    )
    return 0


def _limpar_o_cache(args: argparse.Namespace) -> int:
    """`--limpar-cache`. Sem base à vista -- a pasta vazia, o disco fora do ar -- «tudo que não é desta base»
    seria o arquivo inteiro, e o comando recusa em vez de apagar (S-806).
    """
    bases = _bases(args)
    if not bases:
        logger.error("Nenhuma base encontrada: sem saber que bases valem, limpar apagaria o cache inteiro.")
        return EXIT_BAD_INPUT
    with open_store(args.cache, database=bases) as cache:
        removidas = cache.limpar()
        print(f"cache: {removidas} posição(ões) que não respondiam por estas bases apagadas; {len(cache)} ficam")
    return 0


def _montar_a_arvore(args: argparse.Namespace) -> int:
    """`--build-tree`. **Refaz do zero**: cada linha dela é uma soma, e somar de novo o que já entrou
    daria uma contagem plausível e errada (ver `arvore_de_aberturas.construir`).
    """
    bases = _bases(args)
    if not bases:
        logger.error("Base de partidas não encontrada. Ponha um .pgn em %s.", DEFAULT_DATABASE_DIR)
        return EXIT_BAD_INPUT
    # `--workers` e o mesmo botao das duas passadas: quem pede `1` esta depurando, e uma
    # arvore que ignorasse o pedido daria dez processos onde ele pediu um.
    passada = construir_arvore(
        bases, args.arvore, profundidade=args.plies, workers=args.workers, progress=_tree_progress()
    )
    print(
        f"árvore: {passada.ramos} lance(s) de {passada.partidas} partida(s) até o meio-lance "
        f"{passada.profundidade}, em {args.arvore} ({passada.bytes_no_disco / 1e6:.0f} MB, "
        f"{passada.segundos / 60:.1f} min)"
    )
    return 0


def _casar_por_posicao(
    indices: dict[Path, GalleryIndex], bases: list[Path], args: argparse.Namespace
) -> dict[Path, list[DiagramMatch]] | None:
    """Os casamentos por posição, ou `None` se a passada pela base não se completou."""
    # Uma varredura para todos os livros: o custo e da passada, nao do alvo.
    alvos = {entrada.placement for indice in indices.values() for entrada in indice.entries}
    print(f"posições-alvo distintas: {len(alvos)}  (a varredura é uma só para todos os livros)")
    indice_posicoes = _positions_index(bases, alvos, args)
    if not indice_posicoes.complete:
        # Sem passada nao ha o que casar, e casar com meia base seria pior que nao casar:
        # e a contagem que autoriza preencher header (S-74/S-171).
        return None
    return {
        livro: match_positions(indice.entries, indice_posicoes, max_games=args.max_games)
        for livro, indice in indices.items()
    }


def _casar_por_nome(indices: dict[Path, GalleryIndex], bases: list[Path]) -> dict[Path, list[DiagramMatch]] | None:
    """Os casamentos pela legenda, ou `None` se nenhuma traz os dois jogadores."""
    pares = {
        par
        for indice in indices.values()
        for entrada in indice.entries
        if (par := pair_from_caption(entrada.caption)) is not None
    }
    print(f"pares de nomes distintos: {len(pares)}")
    if not pares:
        logger.warning("Nenhuma legenda destes livros traz os dois jogadores.")
        return None
    partidas = scan_by_players(bases, pares)
    print(f"pares com partida na base: {len(partidas)}")
    return {livro: match_entries(indice.entries, partidas) for livro, indice in indices.items()}


@cli_errors
def main(argv: list[str] | None = None) -> int:
    mp.freeze_support()  # o bundle da S-55 congela o processo; sem isto, `spawn` o reexecuta
    args = parse_args(argv)
    configure_logging(verbose=args.verbose, log_file=default_log_file())
    _exige_banco(args.cache, rotulo="--cache")

    # Os três pedidos que descrevem a base, e não um livro: saem antes de resolver quais livros processar.
    for pedido, atender in (
        (args.build_index, _construir_indice),
        (args.limpar_cache, _limpar_o_cache),
        (args.build_tree, _montar_a_arvore),
    ):
        if pedido:
            return atender(args)

    livros = _books(args)
    if not livros:
        logger.error("Nada a fazer: use --all ou --book com um livro já varrido na Galeria.")
        return EXIT_BAD_INPUT

    indices = {livro: indice for livro in livros if (indice := _load(livro, args.gallery_dir)) is not None}
    if not indices:
        return EXIT_BAD_INPUT

    # O censo vem antes da checagem da base: ele conta o que já foi respondido, e exigir o
    # .pgn de 10,3 GB para relatar o estado do acervo seria uma pré-condição inventada.
    if args.census:
        return _census(indices, args)

    bases = _bases(args)
    if not bases:
        logger.error("Base de partidas não encontrada. Ponha um .pgn em %s ou passe --database.", DEFAULT_DATABASE_DIR)
        return EXIT_BAD_INPUT

    if args.from_matches is not None:
        # Reaplicar sem varrer: a varredura por posicao custa ~104 min, e nada nela depende do
        # que se vai fazer com o resultado. Separar as duas coisas e o que permite mudar o
        # `--max-games`, ou corrigir a regra de preenchimento, sem pagar a base de novo.
        print(f"casamentos lidos de {args.from_matches}")
        with fronteira(f"--from-matches {args.from_matches}"):
            casamentos_por_livro = _matches_from_json(args.from_matches, list(indices))
        return _finish(indices, casamentos_por_livro, args)

    print(f"livros: {len(indices)}  |  modo: {args.mode}")
    if args.mode == MODE_POSITIONS:
        por_posicao = _casar_por_posicao(indices, bases, args)
        return EXIT_FAILURE if por_posicao is None else _finish(indices, por_posicao, args)
    por_nome = _casar_por_nome(indices, bases)
    return 0 if por_nome is None else _finish(indices, por_nome, args)


def _finish(
    indices: dict[Path, GalleryIndex],
    matches_by_book: dict[Path, list[DiagramMatch]],
    args: argparse.Namespace,
) -> int:
    """Relata, grava se pedido, e guarda os casamentos se pedido."""
    if args.save_matches is not None:
        atomic_write_text(
            args.save_matches, json.dumps(_matches_to_json(matches_by_book), ensure_ascii=False, indent=1)
        )
        print(f"casamentos gravados em {args.save_matches}")

    total_casados = total_identificaveis = 0
    for livro, indice in indices.items():
        casamentos = matches_by_book.get(livro, [])
        casados, identificaveis = _report(livro, len(indice.entries), casamentos, args.max_games)
        total_casados += casados
        total_identificaveis += identificaveis
        if args.apply:
            _apply(livro, indice, casamentos, args)

    print(f"\ntotal: {total_casados} casado(s), {total_identificaveis} identificável(is)")
    if not args.apply:
        print("Nada foi gravado. Para gravar nas anotações: cvoff-games ... --apply")
    return 0


if __name__ == "__main__":  # pragma: no cover - entrada de linha de comando
    raise SystemExit(main())
