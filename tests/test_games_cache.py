"""O cache de posições (S-84): o que ele promete é que a base não seja aberta duas vezes.

Os testes que importam aqui não são os de ida e volta do arquivo -- são os que guardam
decisões: a pergunta sem resposta fica registrada, o fingerprint descarta o cache de outra
base, a contagem sobrevive à truncagem da lista, e — desde a S-140 — **ler sobre um livro não
lê o acervo**.
"""

from __future__ import annotations

import io
import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest import mock

import chess

from chess_diagram_ocr import games_cache
from chess_diagram_ocr.cli.games import _positions_index
from chess_diagram_ocr.games_cache import (
    CachedPosition,
    PositionCache,
    PositionStore,
    database_fingerprint,
    open_store,
    same_database,
)
from chess_diagram_ocr.games_db import PositionHit, PositionIndex, scan_by_positions
from chess_diagram_ocr.games_index import index_fingerprint

UMA = "8/8/8/8/8/8/4K3/4k3"
OUTRA = "8/8/8/8/8/8/3K4/3k4"
AUSENTE = "8/8/8/8/8/8/2K5/2k5"


def indice(**achados: list[PositionHit]) -> PositionIndex:
    resultado = PositionIndex()
    for colocacao, partidas in achados.items():
        resultado.hits[colocacao] = partidas
        resultado.counts[colocacao] = len(partidas)
    return resultado


def partida(nome: str, data: str = "1990.01.01", lance: int = 20) -> PositionHit:
    return PositionHit(move_number=lance, side_to_move="w", headers={"White": nome, "Date": data})


class PerguntaTests(unittest.TestCase):
    """As decisões do módulo, sobre o cache em memória -- montar um SQLite não muda nenhuma."""

    def setUp(self) -> None:
        self.cache = PositionStore.in_memory()
        self.addCleanup(self.cache.close)

    def test_a_posicao_sem_resposta_fica_registrada_como_perguntada(self) -> None:
        """**A decisão central do módulo.** Sem isto, as 1.922 posições do acervo que a base
        não conhece voltariam ao conjunto-alvo de toda varredura futura, para sempre."""
        self.cache.update(indice(**{UMA: [partida("Anderssen")]}), {UMA, AUSENTE})
        self.assertEqual(self.cache.missing({UMA, AUSENTE}), set(), "as duas foram perguntadas")
        self.assertEqual(self.cache.get(AUSENTE).count, 0, "e uma delas não tem resposta")
        self.assertEqual(self.cache.answered_of({UMA, AUSENTE}), 1)

    def test_o_que_falta_e_so_o_que_ninguem_perguntou(self) -> None:
        self.cache.update(indice(**{UMA: [partida("Anderssen")]}), {UMA})
        self.assertEqual(self.cache.missing({UMA, OUTRA}), {OUTRA})

    def test_a_posicao_sem_resposta_nao_vira_casamento(self) -> None:
        self.cache.update(PositionIndex(), {AUSENTE})
        self.assertEqual(self.cache.to_index({AUSENTE}).hits, {})

    def test_o_indice_reconstruido_traz_contagem_e_candidatas(self) -> None:
        self.cache.update(indice(**{UMA: [partida("Anderssen"), partida("Morphy")]}), {UMA})
        refeito = self.cache.to_index({UMA})
        self.assertEqual(refeito.counts[UMA], 2)
        self.assertEqual([p.headers["White"] for p in refeito.hits[UMA]], ["Anderssen", "Morphy"])

    def test_a_contagem_sobrevive_a_lista_truncada(self) -> None:
        """Uma posição em 147 partidas guarda 32 e conta 147 -- e é a contagem que impede a
        lista curta de passar por completa."""
        muitas = PositionIndex()
        muitas.hits[UMA] = [partida(f"J{n}") for n in range(40)]
        muitas.counts[UMA] = 147
        self.cache.update(muitas, {UMA})
        guardada = self.cache.get(UMA)
        self.assertEqual(guardada.count, 147)
        self.assertEqual(len(guardada.games), 32)
        self.assertTrue(guardada.truncated)

    def test_a_candidata_volta_do_disco_inteira(self) -> None:
        """O que a lista da S-86 mostra vem daqui: lance, vez, headers e o selo de conferida."""
        original = PositionHit(
            move_number=24,
            side_to_move="b",
            headers={"White": "Karpov", "Black": "Korchnoi", "Date": "1974.09.12"},
            verified=False,
        )
        self.cache.update(indice(**{UMA: [original]}), {UMA})
        (volta,) = self.cache.get(UMA).games
        self.assertEqual(volta.move_number, 24)
        self.assertEqual(volta.side_to_move, "b")
        self.assertEqual(volta.headers["Black"], "Korchnoi")
        self.assertFalse(volta.verified, "e o selo, que decide o que pode ser preenchido")

    def test_a_colocacao_nunca_perguntada_responde_vazia_e_nao_erro(self) -> None:
        self.assertEqual(self.cache.get(AUSENTE).count, 0)
        self.assertEqual(self.cache.get(AUSENTE).games, ())


class PorLivroTests(unittest.TestCase):
    """**O item da S-140:** responder sobre um livro não pode custar o acervo.

    O instrumento é contar quantas linhas o cache materializa. Antes era o arquivo inteiro em
    todo caminho -- `json.loads` não sabe ler metade de um JSON --, e o custo crescia com o
    acervo enquanto a pergunta não crescia com nada.
    """

    LIVRO = tuple(f"8/8/8/8/8/8/{n}K5/4k3" for n in range(1, 4))

    def setUp(self) -> None:
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.arquivo = Path(self.pasta.name) / "cache.sqlite"
        self.cache = open_store(self.arquivo)
        self.addCleanup(self.cache.close)
        # Um acervo: as tres colocacoes do livro aberto, e 200 de outros livros.
        acervo = {*self.LIVRO, *(f"8/8/8/8/8/{n}p6/8/4k3" for n in range(200))}
        self.cache.update(indice(**{c: [partida("Anderssen")] for c in acervo}), acervo)
        self.assertEqual(len(self.cache), 203, "o acervo inteiro está guardado")

    def _linhas_lidas(self, chamada: object) -> int:
        """Quantas linhas o cache converteu em resposta -- o custo real da pergunta."""
        contador = {"n": 0}
        original = games_cache._da_linha

        def contando(linha: object) -> CachedPosition:
            contador["n"] += 1
            return original(linha)  # type: ignore[arg-type]

        games_cache._da_linha = contando  # type: ignore[assignment]
        try:
            chamada()  # type: ignore[operator]
        finally:
            games_cache._da_linha = original  # type: ignore[assignment]
        return contador["n"]

    def test_o_indice_do_livro_nao_le_as_posicoes_dos_outros(self) -> None:
        lidas = self._linhas_lidas(lambda: self.cache.to_index(set(self.LIVRO)))
        self.assertEqual(lidas, len(self.LIVRO), "três colocações pedidas, três linhas lidas")

    def test_a_candidata_de_um_diagrama_custa_uma_linha(self) -> None:
        """O caminho da tela: abrir a lista de um diagrama não é abrir o acervo."""
        self.assertEqual(self._linhas_lidas(lambda: self.cache.get(self.LIVRO[0])), 1)

    def test_o_que_falta_no_livro_e_respondido_sem_ler_linha_nenhuma(self) -> None:
        """`missing` só precisa das chaves, e é o que a Galeria pergunta antes de varrer."""
        self.assertEqual(self._linhas_lidas(lambda: self.cache.missing(set(self.LIVRO))), 0)

    def test_o_indice_do_livro_traz_o_livro_e_so_ele(self) -> None:
        refeito = self.cache.to_index(set(self.LIVRO))
        self.assertEqual(set(refeito.hits), set(self.LIVRO))

    def test_o_alvo_maior_que_o_lote_de_consulta_nao_derruba(self) -> None:
        """40 mil colocações num `IN (...)` levantariam `too many SQL variables` -- e é o
        conjunto-alvo do `cvoff-games --all`, que é o caso que roda de verdade."""
        alvos = {f"8/8/8/8/8/8/8/{n}k6" for n in range(games_cache._LOTE_CONSULTA * 3)}
        self.assertEqual(self.cache.missing(alvos), alvos)
        self.assertEqual(self.cache.to_index(alvos).hits, {})
        self.assertEqual(self.cache.answered_of(alvos), 0)


class ArquivoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.raiz = Path(self.pasta.name)
        self.base = self.raiz / "base.pgn"
        self.base.write_text('[Event "x"]\n', encoding="utf-8")
        self.arquivo = self.raiz / "cache.sqlite"

    def _grava(self) -> None:
        with open_store(self.arquivo, database=self.base) as cache:
            cache.update(indice(**{UMA: [partida("Anderssen")]}), {UMA})

    def test_o_cache_volta_inteiro_da_mesma_base(self) -> None:
        self._grava()
        with open_store(self.arquivo, database=self.base) as lido:
            self.assertEqual(lido.missing({UMA}), set())
            self.assertEqual(lido.to_index({UMA}).counts[UMA], 1)

    def test_base_trocada_nao_responde_pelo_cache_da_outra(self) -> None:
        """As contagens de uma base não valem para outra, e é a contagem que autoriza
        preencher header (S-74). Meio cache seria procedência inventada -- e, desde a S-806, as
        linhas da outra ficam guardadas, sem responder, em vez de apagadas."""
        self._grava()
        outra = self.raiz / "outra.pgn"
        outra.write_text('[Event "y"]\n' * 50, encoding="utf-8")
        with open_store(self.arquivo, database=outra) as lido:
            self.assertEqual(len(lido), 0)
            self.assertEqual(lido.missing({UMA}), {UMA}, "tudo volta a ser perguntado")
        with open_store(self.arquivo, database=self.base) as de_volta:
            self.assertEqual(de_volta.missing({UMA}), set(), "e a base de antes reencontra o que era dela")

    def test_arquivo_ilegivel_responde_vazio_em_vez_de_derrubar(self) -> None:
        """Falhar para o lado do vazio significa "varra" -- o comportamento anterior ao cache.
        Derrubar o comando trocaria uma varredura por um erro."""
        self.arquivo.write_text("isto não é um banco", encoding="utf-8")
        with self.assertLogs("chess_diagram_ocr.games_cache", level="WARNING"):
            lido = open_store(self.arquivo, database=self.base)
        self.addCleanup(lido.close)
        self.assertEqual(len(lido), 0)
        self.assertTrue(self.arquivo.exists(), "e o arquivo do usuário continua onde estava")

    def test_arquivo_ausente_e_cache_vazio_e_nao_erro(self) -> None:
        with open_store(self.raiz / "nunca_existiu.sqlite", database=self.base) as lido:
            self.assertEqual(len(lido), 0)

    def test_base_inexistente_nao_derruba_o_fingerprint(self) -> None:
        impressao = database_fingerprint(self.raiz / "nao_existe.pgn")
        self.assertIsNone(impressao["files"][0]["size"], "desconhecido, e não zero (S-807)")

    def test_acrescentar_uma_base_deixa_o_cache_sem_responder(self) -> None:
        """**A parte da S-93 que mais importa para a honestidade dos números.** Uma base a mais
        muda a contagem de *todas* as posições já perguntadas: a que estava em uma partida pode
        estar em três. Um cache que sobrevivesse a isso responderia "partida única" sobre uma
        base que tem quatro -- e é a contagem que autoriza preencher header (S-74).
        """
        self._grava()
        outra = self.raiz / "outra.pgn"
        outra.write_text('[Event "y"]\n', encoding="utf-8")
        lido = open_store(self.arquivo, database=[self.base, outra])
        self.addCleanup(lido.close)
        self.assertEqual(len(lido), 0)
        self.assertEqual(lido.missing({UMA}), {UMA}, "tudo volta a ser perguntado")

    def test_a_conexao_aberta_sabe_dizer_se_ainda_vale(self) -> None:
        """O que a Galeria pergunta a cada troca de livro, e é o que substituiu reler tudo."""
        with open_store(self.arquivo, database=self.base) as cache:
            self.assertTrue(cache.matches(self.base))
            outra = self.raiz / "outra.pgn"
            outra.write_text('[Event "y"]\n', encoding="utf-8")
            self.assertFalse(cache.matches([self.base, outra]))

    # ------------------------------------------ duas passadas ao mesmo tempo (S-113)

    def test_gravar_nao_apaga_o_que_outro_processo_gravou_no_meio(self) -> None:
        """**O fluxo que o próprio README sugere perdia uma das duas passadas.**

        Deixar `cvoff-games --all` rodando enquanto se anota um livro na Galeria: com o cache
        em JSON, os dois liam o dicionário inteiro no começo, varriam ~30 min cada e gravavam
        no fim *o objeto lido lá atrás* -- a segunda a terminar sobrescrevia a primeira, sem
        erro e sem log. Com uma linha por colocação não há retrato para substituir.
        """
        nosso = open_store(self.arquivo, database=self.base)
        self.addCleanup(nosso.close)
        outro_processo = open_store(self.arquivo, database=self.base)
        self.addCleanup(outro_processo.close)

        outro_processo.update(indice(**{OUTRA: [partida("Morphy")]}), {OUTRA})
        nosso.update(indice(**{UMA: [partida("Anderssen")]}), {UMA})

        with open_store(self.arquivo, database=self.base) as lido:
            self.assertEqual(lido.missing({UMA, OUTRA}), set(), "as duas passadas sobrevivem")
            self.assertEqual(lido.to_index({OUTRA}).hits[OUTRA][0].headers["White"], "Morphy")

    def test_a_pergunta_sem_resposta_do_outro_processo_tambem_sobrevive(self) -> None:
        """`count == 0` é resposta, não ausência (S-84) -- e a segunda gravação tem de preservá-la.

        Perder um "a base não conhece esta posição" a devolve ao alvo de toda varredura
        futura, que é o custo que o cache existe para não pagar duas vezes.
        """
        with open_store(self.arquivo, database=self.base) as outro_processo:
            outro_processo.update(indice(), {AUSENTE})
        with open_store(self.arquivo, database=self.base) as nosso:
            nosso.update(indice(**{UMA: [partida("Anderssen")]}), {UMA})
        with open_store(self.arquivo, database=self.base) as lido:
            self.assertEqual(lido.missing({AUSENTE}), set())

    # ------------------------------------------------- o fingerprint, uma regra só (S-113)

    def test_tocar_o_mtime_de_uma_base_intacta_nao_invalida_o_cache(self) -> None:
        """**56 minutos de varredura por um carimbo de data.**

        Uma cópia da pasta, um sync de nuvem ou um antivírus mudam o `mtime` sem tocar num
        byte. O `games_index.py` sempre usou só nome e tamanho; aqui havia `int(st_mtime)`
        junto, e eram duas regras para a mesma pergunta -- com a mais estrita jogando fora o
        trabalho.
        """
        self._grava()
        antigo = self.base.stat().st_mtime
        os.utime(self.base, (antigo + 86_400, antigo + 86_400))
        with open_store(self.arquivo, database=self.base) as lido:
            self.assertEqual(lido.missing({UMA}), set(), "o conteúdo não mudou, o cache vale")

    def test_o_tamanho_continua_separando_as_bases(self) -> None:
        """O que saiu foi o `mtime`, e não a guarda: base com outro conteúdo tem outro tamanho."""
        self._grava()
        self.base.write_text('[Event "x"]\n' * 99, encoding="utf-8")
        with open_store(self.arquivo, database=self.base) as lido:
            self.assertEqual(len(lido), 0)

    def test_a_marca_do_cache_e_a_mesma_regra_da_marca_do_indice(self) -> None:
        """Duas perguntas iguais -- "é a mesma base?" -- não podem ter duas respostas."""
        outra = self.raiz / "outra.pgn"
        outra.write_text('[Event "y"]\n', encoding="utf-8")
        bases = [self.base, outra]
        do_cache = [(item["name"], item["size"]) for item in database_fingerprint(bases)["files"]]
        do_indice = [
            (parte.rsplit(":", 1)[0], int(parte.rsplit(":", 1)[1]))
            for parte in index_fingerprint(bases).split("|")
        ]
        self.assertEqual(do_cache, do_indice)

    # ------------------------------------------- a impressão de membro de .zip (S-807)

    def _zip(self, nome: str, conteudo: str, membro: str = "games.pgn") -> Path:
        recipiente = self.raiz / nome
        with zipfile.ZipFile(recipiente, "w", compression=zipfile.ZIP_DEFLATED) as zipado:
            zipado.writestr(membro, conteudo)
        return recipiente / membro

    def test_impressao_de_membro_de_zip_muda_com_o_conteudo(self) -> None:
        """Um membro reescrito com 50 vezes o conteúdo é outra base, e o cache tem de notar.

        A impressão do cache fazia `stat()` no caminho do membro, que não existe no disco: o
        `OSError` virava tamanho 0, e todo membro de `.zip` tinha o mesmo tamanho para sempre.
        """
        membro = self._zip("z.zip", '[Event "x"]\n')
        antes = database_fingerprint(membro)
        self._zip("z.zip", '[Event "x"]\n' * 50)
        depois = database_fingerprint(membro)
        self.assertFalse(same_database(antes, depois), f"{antes} e {depois} descrevem a mesma base")

    def test_dois_zips_com_mesmo_membro_sao_bases_diferentes(self) -> None:
        """`a.zip/games.pgn` e `b.zip/games.pgn` não são a mesma base, mesmo com o mesmo conteúdo."""
        uma = self._zip("a.zip", '[Event "x"]\n')
        outra = self._zip("b.zip", '[Event "x"]\n')
        self.assertFalse(same_database(database_fingerprint(uma), database_fingerprint(outra)))
        self.assertNotEqual(index_fingerprint(uma), index_fingerprint(outra))

    def test_tamanho_que_nao_le_e_desconhecido_e_nao_zero(self) -> None:
        """Uma base fora do ar não tem tamanho 0: ela tem tamanho desconhecido.

        Com o 0, o arquivo que sumiu e o arquivo vazio de mesmo nome eram a mesma base -- no
        cache e no índice, que liam o tamanho por dois caminhos com o mesmo defeito.
        """
        vazia = self.raiz / "vazia.pgn"
        vazia.write_bytes(b"")
        presente_cache, presente_indice = database_fingerprint(vazia), index_fingerprint(vazia)
        vazia.unlink()
        self.assertFalse(same_database(presente_cache, database_fingerprint(vazia)))
        self.assertNotEqual(presente_indice, index_fingerprint(vazia))

    def test_cache_e_indice_dizem_o_mesmo_de_um_membro_de_zip(self) -> None:
        """A mesma pergunta respondida por uma função só: nome qualificado e tamanho do membro."""
        membro = self._zip("z.zip", '[Event "x"]\n' * 7)
        (do_cache,) = database_fingerprint(membro)["files"]
        self.assertEqual(f"{do_cache['name']}:{do_cache['size']}", index_fingerprint(membro))
        self.assertEqual(do_cache["name"], "z.zip/games.pgn")

    # ------------------------------------------------------ o esquema, travado (S-140)

    def test_a_colocacao_e_a_arvore_e_nao_ha_indice_ao_lado(self) -> None:
        """Um `CREATE INDEX placement` desfaria a economia sem quebrar comportamento nenhum --
        é o mesmo guarda que o item 1 pôs no índice por nome."""
        self._grava()
        # `closing` porque o `__exit__` do `sqlite3` **nao** fecha a conexao: ele comita ou
        # desfaz a transacao, e e tudo (S-435). O handle ficava aberto sobre o arquivo, e o
        # `cleanup` do `TemporaryDirectory` deste mesmo teste estourava com `WinError 32`.
        # Hoje passa porque a contagem de referencias do CPython fecha a tempo -- sincronia,
        # nao garantia, e no 3.13 ela deixou de valer.
        with closing(sqlite3.connect(self.arquivo)) as conexao:
            (esquema,) = conexao.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'positions'"
            ).fetchone()
            indices = conexao.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'positions'"
            ).fetchall()
        self.assertIn("WITHOUT ROWID", esquema)
        self.assertIn("PRIMARY KEY", esquema)
        self.assertEqual(indices, [], "a chave primária já é a árvore de busca")


class MigracaoTests(unittest.TestCase):
    """O JSON da S-84 entra uma vez e sai do caminho. Ele não é um formato aceito (S-140)."""

    def setUp(self) -> None:
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.raiz = Path(self.pasta.name)
        self.base = self.raiz / "base.pgn"
        self.base.write_text('[Event "x"]\n', encoding="utf-8")
        self.json = self.raiz / "games_positions.json"
        self.sqlite = self.raiz / "games_positions.sqlite"
        # Os **dois** padrões, e o par importa: a migração só roda quando o artefato aberto é
        # o do acervo. Remendar só um deles faria este teste passar sobre o `data/` de verdade
        # -- e foi assim que ele renomeou o JSON desta máquina na primeira execução.
        for nome, valor in (("DEFAULT_CACHE_PATH", self.json), ("DEFAULT_STORE_PATH", self.sqlite)):
            self.addCleanup(setattr, games_cache, nome, getattr(games_cache, nome))
            setattr(games_cache, nome, valor)

    def _json(self, fingerprint: dict[str, object] | None = None) -> None:
        antigo = PositionCache(
            fingerprint=fingerprint if fingerprint is not None else database_fingerprint(self.base)
        )
        antigo.positions[UMA] = CachedPosition(count=3, games=(partida("Anderssen"),))
        antigo.positions[AUSENTE] = CachedPosition(count=0)
        self.json.write_text(
            json.dumps(
                {
                    "version": 1,
                    "database": antigo.fingerprint,
                    "positions": {c: g.to_dict() for c, g in antigo.positions.items()},
                }
            ),
            encoding="utf-8",
        )

    def test_o_json_entra_guardado_e_nao_responde(self) -> None:
        """O JSON saiu de uso em 2026-08-18, um dia antes de o leitor aprender a ler a partida com
        variantes: todo ele é resposta do leitor velho, e o "a base não conhece" dele não vale."""
        self._json()
        with open_store(self.sqlite, database=self.base) as cache:
            self.assertEqual(cache.guardadas, 2)
            self.assertEqual(cache.missing({UMA, AUSENTE}), {UMA, AUSENTE})

    def test_o_json_migrado_sai_do_caminho(self) -> None:
        """Depois da migração não há dois caminhos de leitura vivos -- e o arquivo continua no
        disco, renomeado, porque apagar o que era do usuário não é da alçada de uma migração."""
        self._json()
        open_store(self.sqlite, database=self.base).close()
        self.assertFalse(self.json.exists())
        self.assertTrue(self.json.with_suffix(".json.migrado").exists())

    def test_a_migracao_nao_roda_duas_vezes(self) -> None:
        """Com o banco em pé, um JSON que reaparecesse seria mais velho que ele."""
        self._json()
        open_store(self.sqlite, database=self.base).close()
        self._json()  # alguem restaurou um backup
        with open_store(self.sqlite, database=self.base) as cache:
            self.assertEqual(cache.guardadas, 2)
        self.assertTrue(self.json.exists(), "e ele fica onde está, sem ser lido")

    def test_o_json_de_outra_base_nao_entra(self) -> None:
        """Contagem de outra base é resposta errada, e guardada é pior que uma varredura a pagar."""
        self._json({"files": [{"name": "outra.pgn", "size": 999_999}]})
        with self.assertLogs("chess_diagram_ocr.games_cache", level="WARNING"):
            cache = open_store(self.sqlite, database=self.base)
        self.addCleanup(cache.close)
        self.assertEqual(len(cache), 0)

    def test_json_ilegivel_nao_impede_o_cache_de_abrir(self) -> None:
        self.json.write_text("{isto não é json", encoding="utf-8")
        with self.assertLogs("chess_diagram_ocr.games_cache", level="WARNING"):
            cache = open_store(self.sqlite, database=self.base)
        self.addCleanup(cache.close)
        self.assertEqual(len(cache), 0)


class SemBaseTests(unittest.TestCase):
    """O `_positions_index` do `cvoff-games`: o que ele lê, e quando ele abre a base."""

    def setUp(self) -> None:
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.raiz = Path(self.pasta.name)
        self.base = self.raiz / "base.pgn"
        self.base.write_text(
            '[Event "x"]\n[White "Anderssen"]\n[Black "Kieseritzky"]\n\n1. e4 e5 2. f4 *\n',
            encoding="utf-8",
        )
        self.arquivo = self.raiz / "cache.sqlite"

    def _alvo(self) -> str:
        tabuleiro = chess.Board()
        for lance in ("e4", "e5", "f4"):
            tabuleiro.push_san(lance)
        return tabuleiro.board_fen()

    def _args(self, **extra: object) -> object:
        import argparse

        return argparse.Namespace(
            cache=self.arquivo, no_cache=False, workers=1, database=[self.base], **extra
        )

    def test_a_segunda_execucao_nao_abre_a_base(self) -> None:
        """É o que o cache existe para comprar: ~30 min por gigabase viram segundos."""
        alvo = self._alvo()
        primeiro = _positions_index([self.base], {alvo}, self._args())
        self.assertEqual(primeiro.counts[alvo], 1)

        lidas: list[object] = []
        original = games_cache.PositionStore.missing

        def espiando(self_: PositionStore, alvos: object) -> set[str]:
            faltando = original(self_, alvos)  # type: ignore[arg-type]
            lidas.append(faltando)
            return faltando

        games_cache.PositionStore.missing = espiando  # type: ignore[assignment]
        try:
            segundo = _positions_index([self.base], {alvo}, self._args())
        finally:
            games_cache.PositionStore.missing = original  # type: ignore[assignment]
        self.assertEqual(lidas, [set()], "nada faltava, então a base não foi aberta")
        self.assertEqual(segundo.counts[alvo], 1)

    def test_a_varredura_de_verdade_grava_o_que_respondeu(self) -> None:
        alvo = self._alvo()
        achado = scan_by_positions([self.base], {alvo})
        self.assertEqual(achado.counts[alvo], 1)
        with open_store(self.arquivo, database=self.base) as cache:
            self.assertEqual(cache.update(achado, {alvo}), 1)
        with open_store(self.arquivo, database=self.base) as lido:
            self.assertEqual(lido.get(alvo).count, 1)


class PassadaDescartadaTests(unittest.TestCase):
    """Uma varredura que não terminou **não** vira "a base não conhece" (S-171).

    **O defeito, e ele é de corrupção silenciosa.** `scan_by_positions` devolvia um
    `PositionIndex()` vazio tanto para "a base respondeu, e não achou nada" quanto para "a
    passada foi descartada". Quem grava registra o conjunto-alvo **inteiro** como perguntado
    (é a decisão da S-84, e ela é certa), então gravar uma passada descartada escreveria
    `count = 0` sobre milhares de colocações que ninguém chegou a procurar -- e, perguntado
    sendo perguntado, elas nunca mais voltariam ao alvo de varredura nenhuma.

    O caminho de cancelamento escapava por sorte: a Galeria conferia `cancel.is_set()` antes
    de gravar e o `cvoff-games` não tem cancelamento. Com a guarda de filho morto a passada
    passou a poder ser descartada **sem ninguém ter cancelado**, e a sorte acabou.
    """

    def setUp(self) -> None:
        self.cache = PositionStore.in_memory()
        self.addCleanup(self.cache.close)

    def test_a_passada_descartada_nao_grava_uma_linha(self) -> None:
        alvos = {UMA, OUTRA, AUSENTE}
        with self.assertLogs("chess_diagram_ocr.games_cache", level="WARNING"):
            gravadas = self.cache.update(PositionIndex(complete=False), alvos)

        self.assertEqual(gravadas, 0)
        self.assertEqual(len(self.cache), 0)

    def test_as_colocacoes_continuam_por_perguntar(self) -> None:
        """**A metade que importa.** Gravar as marcaria como perguntadas, e o cache existe
        justamente para não perguntar duas vezes -- então elas sumiriam para sempre."""
        alvos = {UMA, OUTRA, AUSENTE}
        with self.assertLogs("chess_diagram_ocr.games_cache", level="WARNING"):
            self.cache.update(PositionIndex(complete=False), alvos)

        self.assertEqual(self.cache.missing(alvos), alvos)

    def test_a_passada_inteira_que_nao_achou_nada_continua_gravando(self) -> None:
        """O outro lado, e é o que a guarda não pode quebrar: "a base não conhece estas" é
        resposta, e são a maioria (1.922 de 3.563 no acervo medido)."""
        alvos = {UMA, AUSENTE}
        self.assertEqual(self.cache.update(PositionIndex(), alvos), 2)
        self.assertEqual(self.cache.missing(alvos), set(), "perguntadas, e sem resposta")
        self.assertEqual(self.cache.get(AUSENTE).count, 0)

    def test_o_cache_em_memoria_recusa_igual(self) -> None:
        """A guarda vale nas duas formas: o `PositionCache` é o que a migração usa."""
        cache = PositionCache()
        with self.assertLogs("chess_diagram_ocr.games_cache", level="WARNING"):
            cache.update(PositionIndex(complete=False), {UMA})
        self.assertEqual(cache.positions, {})

    def test_o_indice_completo_e_o_padrao(self) -> None:
        """Quem monta um `PositionIndex` à mão -- o cache ao reconstruir, os testes -- não pode
        precisar lembrar de dizer que ele está completo."""
        self.assertTrue(PositionIndex().complete)
        self.assertTrue(self.cache.to_index(None).complete)


class CacheQueNaoSeApagaTests(unittest.TestCase):
    """Abrir o cache não apaga linha (S-806).

    `open_store` esvaziava a tabela sempre que a lista de bases de agora não batia com a gravada.
    Quem chegava lá sem querer: um `--census --database X`, que diz "não abre a base"; um `--all`
    com um disco fora do ar, porque `_bases()` tira a base que não existe; um `stat` que falha. O
    cache agora guarda cada linha sob a impressão com que foi feita, e só a limpeza explícita apaga.
    """

    LINHAS = 500

    def setUp(self) -> None:
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.raiz = Path(self.pasta.name)
        self.a = self.raiz / "a.pgn"
        self.a.write_text('[Event "a"]\n', encoding="utf-8")
        self.b = self.raiz / "b.pgn"
        self.b.write_text('[Event "b"]\n' * 3, encoding="utf-8")
        self.cache = self.raiz / "cache.sqlite"
        self.colocacoes = [f"8/8/8/8/8/{n}p6/8/4k3" for n in range(self.LINHAS)]
        with open_store(self.cache, database=[self.a, self.b]) as loja:
            achadas = indice(**{c: [partida("Anderssen")] for c in self.colocacoes[:10]})
            self.assertEqual(loja.update(achadas, set(self.colocacoes)), self.LINHAS)

    def _linhas_de_ab(self) -> int:
        with open_store(self.cache, database=[self.a, self.b]) as loja:
            return len(loja)

    def _cli(self, argv: list[str]) -> int:
        from chess_diagram_ocr.cli import games as cli_games

        with mock.patch.object(cli_games, "configure_logging"), redirect_stdout(io.StringIO()) as saida:
            codigo = cli_games.main(argv)
        self.saida = saida.getvalue()
        return codigo

    def _censo(self, *extra: str) -> int:
        galeria = self.raiz / "galeria"
        galeria.mkdir(exist_ok=True)
        entrada = {"page_index": 0, "diagram_index": 0, "placement": self.colocacoes[0]}
        (galeria / "Livro.index.json").write_text(json.dumps({"entries": [entrada]}), encoding="utf-8")
        argv = ["--census", "--all", "--gallery-dir", str(galeria), "--pdf-dir", str(self.raiz)]
        return self._cli([*argv, "--cache", str(self.cache), *extra])

    def test_census_com_subconjunto_nao_apaga_o_cache(self) -> None:
        self._censo("--database", str(self.a))
        self.assertEqual(self._linhas_de_ab(), self.LINHAS)

    def test_census_nao_grava_no_arquivo(self) -> None:
        """O censo é instrumento: abre o cache só para ler, e o arquivo sai como entrou."""
        antes = self.cache.read_bytes()
        self.assertEqual(self._censo("--database", str(self.a), "--database", str(self.b)), 0)
        self.assertIn(f"cache: {self.LINHAS} posição(ões) perguntada(s), 10 com resposta", self.saida)
        self.assertEqual(self.cache.read_bytes(), antes)

    def test_stat_falho_nao_esvazia(self) -> None:
        """A base fora do ar no meio de uma abertura não é "outra base": é base desconhecida."""
        fora = self.raiz / "b.pgn.fora"
        self.b.replace(fora)
        with open_store(self.cache, database=[self.a, self.b]) as loja:
            self.assertEqual(len(loja), 0, "o que não se confere não responde")
        fora.replace(self.b)
        self.assertEqual(self._linhas_de_ab(), self.LINHAS)

    def test_outra_base_nao_responde_e_a_volta_encontra_tudo(self) -> None:
        with open_store(self.cache, database=[self.a]) as so_a:
            self.assertEqual(so_a.missing({self.colocacoes[0]}), {self.colocacoes[0]})
            so_a.update(indice(), {self.colocacoes[1]})
        self.assertEqual(self._linhas_de_ab(), self.LINHAS)
        with open_store(self.cache, database=[self.a]) as so_a:
            self.assertEqual(len(so_a), 1, "e a resposta de [a] ficou ao lado, sob a impressão dela")

    def test_limpar_cache_apaga_so_o_que_e_de_outra_impressao(self) -> None:
        with open_store(self.cache, database=[self.a]) as so_a:
            so_a.update(indice(), {self.colocacoes[1]})
        argv = ["--limpar-cache", "--cache", str(self.cache), "--database", str(self.a), "--database", str(self.b)]
        self.assertEqual(self._cli(argv), 0)
        self.assertEqual(self._linhas_de_ab(), self.LINHAS)
        with open_store(self.cache, database=[self.a]) as so_a:
            self.assertEqual(len(so_a), 0)

    def test_limpar_cache_sem_base_recusa(self) -> None:
        """Sem base nenhuma à vista -- a pasta vazia, o disco fora -- limpar apagaria tudo."""
        from chess_diagram_ocr.cli import EXIT_BAD_INPUT

        argv = ["--limpar-cache", "--cache", str(self.cache), "--database", str(self.raiz / "sumiu.pgn")]
        self.assertEqual(self._cli(argv), EXIT_BAD_INPUT)
        self.assertEqual(self._linhas_de_ab(), self.LINHAS)

    def test_o_aviso_da_janela_nao_promete_descarte(self) -> None:
        """A janela de escolha de bases avisa o que a busca aproveita -- e ninguém mais descarta."""
        from chess_diagram_ocr.ui.escolha_de_bases import cache_note

        antes = self.cache.read_bytes()
        self.assertIn(f"{self.LINHAS} posição(ões) já respondidas continuam valendo", cache_note([self.a, self.b], store_path=self.cache))
        so_a = cache_note([self.a], store_path=self.cache)
        self.assertIn("não valem para este", so_a)
        self.assertIn("continuam guardadas", so_a)
        self.assertEqual(self.cache.read_bytes(), antes)

    def test_so_a_limpeza_explicita_apaga_linha(self) -> None:
        """Guarda por `grep`, com piso de um achado: a própria limpeza."""
        fontes = Path(games_cache.__file__).resolve().parent
        achados = [
            f"{caminho.relative_to(fontes).as_posix()}:{numero}"
            for caminho in sorted(fontes.rglob("*.py"))
            for numero, linha in enumerate(caminho.read_text(encoding="utf-8").splitlines(), 1)
            if "DELETE FROM positions" in linha
        ]
        self.assertEqual(len(achados), 1, achados)
        self.assertTrue(achados[0].startswith("games_cache.py:"), achados)


class CacheVersaoUmTests(unittest.TestCase):
    """O cache gravado antes da S-806: uma linha por colocação e a marca da base em `meta`."""

    def setUp(self) -> None:
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.raiz = Path(self.pasta.name)
        self.base = self.raiz / "base.pgn"
        self.base.write_text('[Event "x"]\n', encoding="utf-8")
        self.cache = self.raiz / "cache.sqlite"
        marca = {"files": [{"name": "base.pgn", "size": self.base.stat().st_size, "mtime": 1}]}
        with closing(sqlite3.connect(self.cache)) as conexao:
            conexao.execute(
                "CREATE TABLE positions (placement TEXT NOT NULL PRIMARY KEY, count INTEGER NOT NULL, "
                "games TEXT NOT NULL) WITHOUT ROWID"
            )
            conexao.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conexao.execute("INSERT INTO meta VALUES ('version', '1'), ('database', ?)", (json.dumps(marca),))
            jogos = json.dumps([partida("Anderssen").to_dict()])
            conexao.executemany("INSERT INTO positions VALUES (?, ?, ?)", [(UMA, 1, jogos), (AUSENTE, 0, "[]")])
            conexao.commit()

    def test_quem_so_le_o_arquivo_antigo_nao_o_grava(self) -> None:
        antes = self.cache.read_bytes()
        with open_store(self.cache, database=self.base, somente_leitura=True) as loja:
            self.assertEqual((loja.guardadas, loja.de_outro_leitor), (2, 2))
            self.assertEqual(loja.missing({UMA, AUSENTE, OUTRA}), {UMA, AUSENTE, OUTRA})
        self.assertEqual(self.cache.read_bytes(), antes)

    def test_a_abertura_para_gravar_migra_sem_perder_linha(self) -> None:
        with open_store(self.cache, database=self.base) as loja:
            self.assertEqual((loja.guardadas, loja.de_outro_leitor), (2, 2))
        outra = self.raiz / "outra.pgn"
        outra.write_text("x", encoding="utf-8")
        with open_store(self.cache, database=outra) as loja:
            self.assertEqual(loja.de_outro_leitor, 0, "as linhas migradas são da outra base")
        with open_store(self.cache, database=self.base) as loja:
            self.assertEqual(loja.de_outro_leitor, 2, "a outra base não apagou as linhas migradas")


class LeitorNoCacheTests(unittest.TestCase):
    """A impressão diz qual base respondeu, e não com que leitor -- e o leitor também muda a resposta.

    **O caso medido (2026-12-24).** Até 2026-08-19 a partida com variantes entre parênteses era lida
    errado e não casava com posição nenhuma. O conserto entrou, e quatro meses depois os caches do
    dono ainda diziam "a base não conhece" sobre 136 posições que ela conhece: pergunta respondida
    não volta ao alvo, e nada no arquivo dizia que quem respondeu foi o leitor velho.
    """

    def setUp(self) -> None:
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.raiz = Path(self.pasta.name)
        self.base = self.raiz / "base.pgn"
        self.base.write_text(
            '[Event "Karlsbad"]\n[White "Alekhine"]\n[Black "Tartakower"]\n\n1. e4 (1. d4 d5 2. c4) 1... e5 2. f4 *\n',
            encoding="utf-8",
        )
        self.cache = self.raiz / "cache.sqlite"
        tabuleiro = chess.Board()
        for lance in ("e4", "e5", "f4"):
            tabuleiro.push_san(lance)
        self.alvo = tabuleiro.board_fen()

    def _cache_da_versao_dois(self) -> None:
        """O arquivo como a S-806 o gravava, com o "a base não conhece" do leitor velho."""
        impressao = f"base.pgn:{self.base.stat().st_size}"
        with closing(sqlite3.connect(self.cache)) as conexao:
            conexao.execute(
                "CREATE TABLE positions (impressao TEXT NOT NULL, placement TEXT NOT NULL, count INTEGER NOT NULL, "
                "games TEXT NOT NULL, PRIMARY KEY (impressao, placement)) WITHOUT ROWID"
            )
            conexao.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conexao.execute("INSERT INTO meta VALUES ('version', '2')")
            conexao.executemany("INSERT INTO positions VALUES (?, ?, 0, '[]')", [(impressao, self.alvo), (impressao, AUSENTE)])
            conexao.commit()

    def _pergunta(self) -> tuple[PositionIndex, str]:
        import argparse

        args = argparse.Namespace(cache=self.cache, no_cache=False, workers=1, database=[self.base])
        with redirect_stdout(io.StringIO()) as saida:
            return _positions_index([self.base], {self.alvo}, args), saida.getvalue()

    def test_a_resposta_do_leitor_velho_e_perguntada_de_novo(self) -> None:
        self._cache_da_versao_dois()
        resposta, saida = self._pergunta()
        self.assertEqual(resposta.counts.get(self.alvo), 1, "a partida está na base, e o leitor de hoje a acha")
        self.assertIn("2 posição(ões) de uma versão anterior da leitura", saida)
        with open_store(self.cache, database=self.base) as loja:
            self.assertEqual((len(loja), loja.guardadas), (1, 2), "a resposta nova entra no lugar da velha")

    def test_mudar_a_versao_do_leitor_devolve_tudo_ao_alvo(self) -> None:
        with open_store(self.cache, database=self.base) as loja:
            loja.update(indice(**{UMA: [partida("Anderssen")]}), {UMA, AUSENTE})
        with mock.patch.object(games_cache, "VERSAO_DO_LEITOR", games_cache.VERSAO_DO_LEITOR + 1):
            with open_store(self.cache, database=self.base) as loja:
                self.assertEqual((len(loja), loja.answered, loja.get(UMA).count), (0, 0, 0))
                self.assertEqual(loja.missing({UMA, AUSENTE}), {UMA, AUSENTE})
                self.assertEqual((loja.answered_of({UMA}), loja.to_index().counts, loja.to_index({UMA}).counts), (0, {}, {}))
                loja.update(indice(), {UMA})
                self.assertEqual((len(loja), loja.guardadas), (1, 2))

    def test_quem_so_le_a_versao_dois_nao_a_grava(self) -> None:
        self._cache_da_versao_dois()
        antes = self.cache.read_bytes()
        with open_store(self.cache, database=self.base, somente_leitura=True) as loja:
            self.assertEqual((len(loja), loja.de_outro_leitor, loja.guardadas), (0, 2, 2))
        self.assertEqual(self.cache.read_bytes(), antes)

    def test_um_programa_anterior_grava_sem_dizer_o_leitor(self) -> None:
        """Um `.exe` ou um ramo da S-806 abre o arquivo novo e grava com as quatro colunas dele: a
        linha entra como leitor desconhecido, e não como resposta do leitor de hoje."""
        with open_store(self.cache, database=self.base) as loja:
            loja.update(indice(), {UMA})
        with closing(sqlite3.connect(self.cache)) as conexao:
            conexao.execute(
                "INSERT OR REPLACE INTO positions (impressao, placement, count, games) VALUES (?, ?, 0, '[]')",
                (f"base.pgn:{self.base.stat().st_size}", UMA),
            )
            conexao.commit()
        with open_store(self.cache, database=self.base) as loja:
            self.assertEqual((loja.missing({UMA}), loja.guardadas), ({UMA}, 1))

    def test_limpar_leva_tambem_a_resposta_do_leitor_velho(self) -> None:
        """A de outra base pode voltar a valer; a do leitor velho, não."""
        self._cache_da_versao_dois()
        with open_store(self.cache, database=self.base) as loja:
            loja.update(indice(), {self.alvo})
            self.assertEqual((loja.limpar(), loja.guardadas), (1, 1))

    def test_o_aviso_da_janela_diz_por_que_a_resposta_nao_vale(self) -> None:
        from chess_diagram_ocr.ui.escolha_de_bases import cache_note

        self._cache_da_versao_dois()
        so_velhas = cache_note([self.base], store_path=self.cache)
        self.assertIn("2 posição(ões) deste conjunto foram respondidas por uma versão anterior da leitura", so_velhas)
        self.assertNotIn("outro conjunto", so_velhas)
        self._pergunta()
        misturadas = cache_note([self.base], store_path=self.cache)
        self.assertIn("1 posição(ões) já respondidas continuam valendo", misturadas)
        self.assertIn("1 posição(ões) deste conjunto foram respondidas por uma versão anterior", misturadas)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
