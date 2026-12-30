"""O separador de glifo colado, e a regra que ele carrega: **sem árbitro, não mexer** (S-186).

O item chega com uma suspeita contra si mesmo, e ela é do projeto de origem: depois que as
classes de ligadura entraram no modelo, a vantagem do separador caiu de +0,3 para +0,1 de F1. O
modelo lê `fi` inteiro — e o que sobra para o separador é pouco.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from unittest import mock

import numpy as np

from chess_diagram_ocr.text import colados
from chess_diagram_ocr.text.boxes import Caixa
from chess_diagram_ocr.text.colados import (
    AUTO,
    GANHO_MINIMO,
    NUNCA,
    PADRAO,
    SEMPRE,
    cortar_pelo_pingo,
    cortar_pingo_engolido,
    partir,
    separar,
    vale,
)

ESCALA = 20


def _duas_colunas() -> np.ndarray:
    """Duas manchas de tinta com um vale entre elas: o colado horizontal, sintético."""
    binaria = np.zeros((40, 60), np.uint8)
    binaria[10:30, 8:20] = 255
    binaria[10:30, 30:44] = 255
    return binaria


def _arbitro(*, inteiro: float, partido: float):
    def julgar(caixas: Sequence[Caixa]) -> float:
        return partido if len(caixas) == 2 else inteiro

    return julgar


class ValeTests(unittest.TestCase):
    def test_o_vale_sai_entre_as_duas_manchas(self) -> None:
        achado = vale(_duas_colunas(), Caixa(6, 8, 46, 32))
        self.assertIsNotNone(achado)
        self.assertTrue(20 <= int(achado) <= 30, f"o corte saiu em {achado}")

    def test_tinta_uniforme_nao_tem_vale(self) -> None:
        """Sem isto, uma letra de traço uniforme produziria um "vale" em qualquer lugar."""
        cheia = np.full((40, 60), 255, np.uint8)
        self.assertIsNone(vale(cheia, Caixa(6, 8, 46, 32)))

    def test_o_minimo_colado_na_borda_nao_e_vale(self) -> None:
        """Cortar na ponta produz um pedaço vazio, e o pedaço vazio lê como qualquer coisa."""
        binaria = np.zeros((40, 60), np.uint8)
        binaria[10:30, 14:44] = 255  # tinta só à direita: o mínimo está na ponta esquerda
        achado = vale(binaria, Caixa(6, 8, 46, 32))
        if achado is not None:
            self.assertGreater(int(achado), 6 + int(40 * 0.25) - 1)

    def test_recorte_estreito_demais_nao_tem_perfil(self) -> None:
        self.assertIsNone(vale(_duas_colunas(), Caixa(10, 10, 12, 30)))


class ArbitroTests(unittest.TestCase):
    """A regra mais cara do projeto de origem: separar sem confirmar custou 2,3 pontos de F1."""

    CAIXA = Caixa(6, 8, 46, 32)

    def test_sem_arbitro_nenhum_corte_acontece(self) -> None:
        self.assertEqual([self.CAIXA], partir(self.CAIXA, 25, modo=AUTO))

    def test_o_arbitro_que_confirma_corta_em_dois_que_cobrem_o_inteiro(self) -> None:
        pedacos = partir(self.CAIXA, 25, arbitro=_arbitro(inteiro=0.5, partido=0.9))
        self.assertEqual(2, len(pedacos))
        self.assertEqual(self.CAIXA.x1, pedacos[0].x1)
        self.assertEqual(self.CAIXA.x2, pedacos[1].x2)
        self.assertEqual(pedacos[0].x2, pedacos[1].x1)

    def test_a_ligadura_conhecida_nao_e_cortada(self) -> None:
        """**O mecanismo que torna este item pequeno.**

        Se o modelo lê `fi` inteiro com confiança alta, os dois pedaços não superam o inteiro e o
        árbitro recusa — sem que ninguém precise listar ligaduras em lugar nenhum.
        """
        self.assertEqual([self.CAIXA], partir(self.CAIXA, 25, arbitro=_arbitro(inteiro=0.9, partido=0.5)))

    def test_o_ganho_precisa_superar_a_margem(self) -> None:
        raspando = _arbitro(inteiro=0.80, partido=0.80 + GANHO_MINIMO / 2)
        folgado = _arbitro(inteiro=0.80, partido=0.80 + GANHO_MINIMO * 2)
        self.assertEqual(1, len(partir(self.CAIXA, 25, arbitro=raspando)))
        self.assertEqual(2, len(partir(self.CAIXA, 25, arbitro=folgado)))

    def test_corte_fora_da_caixa_e_ignorado(self) -> None:
        for corte in (self.CAIXA.x1, self.CAIXA.x2, 0, 999):
            with self.subTest(corte=corte):
                self.assertEqual(
                    [self.CAIXA], partir(self.CAIXA, corte, arbitro=_arbitro(inteiro=0.1, partido=0.9))
                )


class ModoTests(unittest.TestCase):
    CAIXAS = (Caixa(6, 8, 46, 32),)

    def test_o_padrao_e_nunca_ate_a_tabela_dizer_o_contrario(self) -> None:
        """O oposto de herdar o padrão do projeto de origem, onde o ganho já estava evaporando."""
        self.assertEqual(NUNCA, PADRAO)

    def test_o_modo_nunca_deixa_o_colado_inteiro(self) -> None:
        saida = separar(
            _duas_colunas(),
            self.CAIXAS,
            escala=ESCALA,
            arbitro=_arbitro(inteiro=0.1, partido=0.9),
            modo=NUNCA,
        )
        self.assertEqual(list(self.CAIXAS), saida)

    def test_o_modo_sempre_corta_sem_perguntar(self) -> None:
        """Existe para a tabela ter a linha que mostra o preço de ignorar o árbitro."""
        saida = separar(_duas_colunas(), self.CAIXAS, escala=ESCALA, modo=SEMPRE)
        self.assertEqual(2, len(saida))

    def test_a_caixa_estreita_nao_e_candidata(self) -> None:
        estreita = (Caixa(10, 10, 10 + int(ESCALA), 30),)
        saida = separar(
            _duas_colunas(), estreita, escala=ESCALA, arbitro=_arbitro(inteiro=0.1, partido=0.9), modo=AUTO
        )
        self.assertEqual(list(estreita), saida)

    def test_escala_zero_nao_mexe_em_nada(self) -> None:
        self.assertEqual(
            list(self.CAIXAS), separar(_duas_colunas(), self.CAIXAS, escala=0, modo=SEMPRE)
        )

    def test_modo_desconhecido_levanta(self) -> None:
        with self.assertRaises(ValueError):
            separar(_duas_colunas(), self.CAIXAS, escala=ESCALA, modo="talvez")


class UmArbitroSoTests(unittest.TestCase):
    """O árbitro que se mede é o que roda (S-852).

    Ele estava em três cópias -- o leitor de página e os dois CLIs que mediram o separador e o corte
    de linha --, com um comentário justificando a cópia. Uma edição numa delas separava o que foi
    medido do que está ligado, sem teste nenhum acusar.
    """

    def test_os_tres_chamadores_usam_o_mesmo_arbitro(self) -> None:
        from chess_diagram_ocr.cli import texto_colados, texto_duas_linhas
        from chess_diagram_ocr.text import colados, leitor

        for chamador in (leitor, texto_colados, texto_duas_linhas):
            with self.subTest(chamador=chamador.__name__):
                self.assertIs(colados.arbitro_de_confianca, chamador.arbitro_de_confianca)

    def test_o_arbitro_e_a_confianca_media_dos_recortes_que_tem_tinta(self) -> None:
        from chess_diagram_ocr.text.colados import arbitro_de_confianca

        class Classificador:
            def classificar(self, recortes: Sequence[np.ndarray]) -> list[tuple[str, float]]:
                return [("a", float(r.shape[1]) / 10) for r in recortes]

        julgar = arbitro_de_confianca(np.zeros((40, 60), np.uint8), Classificador())
        self.assertAlmostEqual(0.3, julgar([Caixa(0, 0, 2, 10), Caixa(0, 0, 4, 10), Caixa(5, 5, 5, 5)]))
        self.assertEqual(0.0, julgar([]))


class ValeNosDoisEixosTests(unittest.TestCase):
    """Os gêmeos `colados` e `duas_linhas` acham o vale pela mesma conta, cada um no seu eixo (S-852)."""

    def test_o_vale_de_linha_e_o_vale_de_coluna_da_figura_transposta(self) -> None:
        from chess_diagram_ocr.text import duas_linhas

        binaria = _duas_colunas()
        de_coluna = vale(binaria, Caixa(6, 8, 46, 32))
        de_linha = duas_linhas.vale(np.ascontiguousarray(binaria.T), Caixa(8, 6, 32, 46))
        self.assertIsNotNone(de_coluna)
        self.assertEqual(de_coluna, de_linha)



class CortarPeloPingoTests(unittest.TestCase):
    """O `i` colado pela serifa ao vizinho, separado onde o pingo aponta (2026-12-13).

    Medidas do `Excelling at Chess Calculation`: `hi` num contorno de ~34 x 31, altura de x 20, o pingo 5 x 5
    **dentro** da caixa (o `h` tem haste alta), e os pés do `h` e do `i` encostados na linha de base.
    """

    ALTURA_DE_X = 20

    def _folha(self, *, com_haste: bool = True) -> tuple[np.ndarray, list[Caixa]]:
        img = np.zeros((80, 200), dtype=np.uint8)
        # `h`: haste alta, braço, perna; `i`: haste curta. Os pés colados na linha de base (y 49-50).
        img[20:51, 10:14] = 255
        img[31:35, 14:26] = 255
        img[31:51, 22:26] = 255
        if com_haste:
            img[31:51, 34:38] = 255
        else:  # um anel no lugar da haste: o acento sobre uma letra redonda
            img[31:34, 32:42] = 255
            img[48:51, 32:42] = 255
        img[48:51, 8:40] = 255
        img[22:27, 33:38] = 255  # o pingo
        base = Caixa(8, 20, 42 if not com_haste else 40, 51)
        pingo = Caixa(33, 22, 38, 27)
        letras = [Caixa(60 + 14 * k, 31, 70 + 14 * k, 51) for k in range(8)]
        for c in letras:
            img[c.y1 : c.y2, c.x1 : c.x2] = 255
        return img, [base, pingo, *letras]

    @staticmethod
    def _ler(letra_estreita: str):
        return lambda caixas: [(letra_estreita if c.largura <= 12 else "h", 0.9) for c in caixas]

    def test_o_pingo_dentro_da_caixa_colada_separa_o_i(self) -> None:
        img, caixas = self._folha()
        saida = cortar_pelo_pingo(img, caixas, escala=27, ler=self._ler("i"))
        self.assertEqual(len(caixas), len(saida), "a base vira dois pedaços e o pingo some dentro de um deles")
        self.assertNotIn(caixas[1], saida)
        h, i = saida[0], saida[1]
        self.assertLess(h.x2, i.x1 + 1)
        self.assertEqual(22, i.y1, "o pingo foi junto com a haste")
        self.assertLessEqual(i.largura, 12)

    def test_o_corte_cai_no_meio_do_vao_dos_dois_lados(self) -> None:
        img, caixas = self._folha()
        hi = cortar_pelo_pingo(img, caixas, escala=27, ler=self._ler("i"))[:2]
        self.assertEqual([Caixa(8, 20, 30, 51), Caixa(30, 22, 40, 51)], hi)
        espelho = [Caixa(200 - c.x2, c.y1, 200 - c.x1, c.y2) for c in caixas]  # `ih`: a letra que sobra fica à direita
        ih = cortar_pelo_pingo(img[:, ::-1], espelho, escala=27, ler=self._ler("i"))[:2]
        self.assertEqual([Caixa(160, 22, 171, 51), Caixa(171, 20, 192, 51)], ih)

    def test_cada_pingo_corta_a_sua_caixa(self) -> None:
        img, caixas = self._folha()
        ao_lado = [Caixa(c.x1 + 200, c.y1, c.x2 + 200, c.y2) for c in caixas]
        um = cortar_pelo_pingo(img, caixas, escala=27, ler=self._ler("i"))
        dois = cortar_pelo_pingo(np.hstack([img, img]), [*caixas, *ao_lado], escala=27, ler=self._ler("i"))
        self.assertEqual([*um, *(Caixa(c.x1 + 200, c.y1, c.x2 + 200, c.y2) for c in um)], dois)

    def test_o_ponto_que_nao_flutua_sobre_a_letra_nao_e_pingo(self) -> None:
        """O ponto final da linha de cima, a sujeira alta demais e a mancha ao pé da letra."""
        for nome, y, vizinha in (
            ("ponto da linha de cima", 22, [Caixa(41, 7, 51, 27)]),
            ("alto demais", 12, []),
            ("ao pé", 43, []),
        ):
            with self.subTest(nome):
                img, (base, _pingo, *letras) = self._folha()
                caixas = [base, Caixa(33, y, 38, y + 5), *letras, *vizinha]
                self.assertEqual(caixas, cortar_pelo_pingo(img, caixas, escala=27, ler=self._ler("i")))

    def test_sem_caixa_ou_sem_escala_nada_muda(self) -> None:
        img, caixas = self._folha()
        self.assertEqual([], cortar_pelo_pingo(img, [], escala=27, ler=self._ler("i")))
        self.assertEqual(caixas, cortar_pelo_pingo(img, caixas, escala=0, ler=self._ler("i")))

    def test_sem_o_classificador_ler_i_nada_muda(self) -> None:
        img, caixas = self._folha()
        self.assertEqual(caixas, cortar_pelo_pingo(img, caixas, escala=27, ler=self._ler("l")))

    def test_sem_haste_sob_o_pingo_nada_muda(self) -> None:
        img, caixas = self._folha(com_haste=False)
        self.assertEqual(caixas, cortar_pelo_pingo(img, caixas, escala=27, ler=self._ler("i")))


class CortarPingoEngolidoTests(unittest.TestCase):
    """O par colado que já veio com o pingo dentro da caixa: `in` lido `m`, `li` lido `h` (2026-12-26)."""

    def _folha(self, *, pingos: int = 1) -> tuple[np.ndarray, list[Caixa]]:
        """`in` numa caixa só, 31 x 30, com a altura de x em 20 e os pés colados na linha de base."""
        img = np.zeros((80, 200), dtype=np.uint8)
        img[31:51, 12:16] = 255  # a haste do `i`
        img[31:51, 23:27] = 255  # o `n`
        img[31:35, 23:38] = 255
        img[31:51, 34:38] = 255
        img[48:51, 10:28] = 255  # o pé que cola
        for k in range(pingos):
            img[21:26, 12 + 12 * k : 17 + 12 * k] = 255
        letras = [Caixa(60 + 14 * k, 31, 70 + 14 * k, 51) for k in range(8)]
        for c in letras:
            img[c.y1 : c.y2, c.x1 : c.x2] = 255
        return img, [Caixa(10, 21, 38, 51), *letras]

    @staticmethod
    def _ler(inteira: tuple[str, float], do_i: tuple[str, float] = ("i", 0.99), lado: tuple[str, float] = ("n", 0.98)):
        return lambda caixas: [inteira if c.largura > 20 else do_i if c.y1 < 30 else lado for c in caixas]

    def _cortar(self, img: np.ndarray, caixas: list[Caixa], ler) -> list[Caixa]:
        return cortar_pingo_engolido(img, caixas, escala=27, ler=ler)

    def test_o_in_lido_m_vira_duas_caixas(self) -> None:
        img, caixas = self._folha()
        saida = self._cortar(img, caixas, self._ler(("m", 0.84)))
        self.assertEqual(len(caixas) + 1, len(saida))
        i, n = saida[:2]
        self.assertEqual((21, 31), (i.y1, n.y1), "o pingo fica com o `i`, e o `n` tem a altura dele")
        self.assertLessEqual(i.x2, n.x1)
        self.assertEqual(caixas[1:], saida[2:])

    def test_a_folha_de_maiusculas_nao_esconde_o_par(self) -> None:
        """Com a mediana na altura da maiúscula, 29 px, o par de 30 px não passa por letra comum: o `li` de `life`."""
        img, (par, *_) = self._folha()
        maiusculas = [Caixa(60 + 14 * k, 22, 70 + 14 * k, 51) for k in range(8)]
        self.assertEqual(1 + 1 + 8, len(self._cortar(img, [par, *maiusculas], self._ler(("h", 0.42)))))

    def test_desligado_nada_muda(self) -> None:
        img, caixas = self._folha()
        with mock.patch.object(colados, "PINGO_ENGOLIDO", False):
            self.assertEqual(caixas, self._cortar(img, caixas, self._ler(("m", 0.84))))

    def test_dois_pingos_sao_o_trema(self) -> None:
        img, caixas = self._folha(pingos=2)
        self.assertEqual(caixas, self._cortar(img, caixas, self._ler(("ü", 0.5))))

    def test_a_leitura_que_nao_desmente_a_caixa_nao_corta(self) -> None:
        img, caixas = self._folha()
        for nome, ler in (
            ("a letra acentuada certa", self._ler(("á", 0.99))),
            ("o `u` acentuado, com qualquer certeza", self._ler(("ú", 0.45))),
            ("o `j` que já tem o seu pingo", self._ler(("j", 0.99))),
            ("os pedaços dizem o mesmo", self._ler(("in", 0.6))),
            ("o `i` incerto, do `ó` ao meio", self._ler(("6", 0.75), do_i=("i", 0.44))),
            ("o pedaço que não é `i`", self._ler(("m", 0.84), do_i=("l", 0.99))),
            ("o lado que não é letra", self._ler(("a", 0.5), lado=(":", 0.63))),
            ("o lado incerto", self._ler(("x", 0.11), lado=("a", 0.28))),
            ("o lado lido `i` sem pingo", self._ler(("h", 0.87), lado=("i", 0.76))),
            ("o lado lido `i` sem certeza", self._ler(("i", 0.31), lado=("i", 0.37))),
        ):
            with self.subTest(nome):
                self.assertEqual(caixas, self._cortar(img, caixas, ler))

    def test_a_serifa_do_i_sozinho_nao_e_letra(self) -> None:
        img, (_par, *letras) = self._folha()
        img[21:51, 17:40] = 0
        img[48:51, 7:20] = 255
        caixas = [Caixa(7, 21, 20, 51), *letras]
        self.assertEqual(caixas, self._cortar(img, caixas, self._ler(("i", 0.9))))

    def test_sem_caixa_ou_sem_escala_nada_muda(self) -> None:
        img, caixas = self._folha()
        self.assertEqual([], self._cortar(img, [], self._ler(("m", 0.84))))
        self.assertEqual(caixas, cortar_pingo_engolido(img, caixas, escala=0, ler=self._ler(("m", 0.84))))


class HasteColadaTests(unittest.TestCase):
    """`Bhck` por `Black`: o corte depois da haste, e não na barriga do `a`."""

    XH = 20

    def _par(self, *, largura_do_a: int = 18, colado: int = 1, altura_do_a: int = 20) -> tuple[np.ndarray, Caixa]:
        """Haste de 30 px e uma letra baixa oca ao lado, coladas por `colado` linhas no pé."""
        binaria = np.zeros((60, 80), dtype=np.uint8)
        binaria[10:40, 10:15] = 255
        x = 21
        binaria[40 - altura_do_a : 40, x : x + largura_do_a] = 255
        binaria[40 - altura_do_a + 4 : 36, x + 6 : x + largura_do_a - 4] = 0
        binaria[40 - colado : 40, 15:x] = 255
        return binaria, Caixa(10, 10, x + largura_do_a, 40)

    def _lido(self, binaria: np.ndarray, caixa: Caixa, haste: str, letra: str, p: float = 0.99) -> str:
        self.pedidos: list[Caixa] = []

        def ler(caixas: Sequence[Caixa]) -> list[list[tuple[str, float]]]:
            self.pedidos.extend(caixas)
            return [[(haste, 0.9)], [(letra, p)]]

        return colados.haste_colada([("h", 0.94)], [caixa], binaria, ler, xh=self.XH)[0][0]

    def test_a_haste_e_a_letra_baixa_viram_o_par(self) -> None:
        for haste, letra, par in (("l", "a", "la"), ("]", "a", "la"), ("t", "u", "tu"), ("i", "n", "in")):
            with self.subTest(par=par, haste=haste):
                self.assertEqual(self._lido(*self._par(), haste, letra), par)

    def test_o_corte_e_no_vao_e_nao_na_barriga(self) -> None:
        self._lido(*self._par(), "l", "a")
        haste, letra = self.pedidos
        self.assertLessEqual(haste.x2, 21)
        self.assertEqual((letra.y1, letra.y2), (20, 40))

    def test_fica_a_leitura_quando_o_par_nao_se_prova(self) -> None:
        self.assertEqual(self._lido(*self._par(), "l", "a", 0.8), "h")  # letra incerta
        self.assertEqual(self._lido(*self._par(), "l", "i"), "h")  # o `h` de verdade cortado ao meio
        self.assertEqual(self._lido(*self._par(), "l", "n"), "h")

    def test_nem_pergunta_quando_a_forma_ja_diz_que_nao(self) -> None:
        for nome, medidas in (
            ("estreita, como o `h`", {"largura_do_a": 11}),
            ("sem vao", {"colado": 8}),
            ("direita alta", {"altura_do_a": 28}),
        ):
            with self.subTest(nome):
                self.assertEqual(self._lido(*self._par(**medidas), "l", "a"), "h")
                self.assertEqual(self.pedidos, [])

    def test_a_reversao_desliga(self) -> None:
        with mock.patch.object(colados, "HASTE_COLADA", False):
            self.assertEqual(self._lido(*self._par(), "l", "a"), "h")


class MAltoTests(unittest.TestCase):
    """`me` por `the`: o `m` que tem a altura do `h` não é `m`."""

    XH = 20

    def _lido(self, t: str, h: str, *, altura: int = 30, p: float = 0.99, char: str = "m", depois: str = "e", vao: int = 3) -> str:
        """Dois blocos ligados por um fio no pé, e a letra seguinte a `vao` px."""
        binaria = np.zeros((60, 100), dtype=np.uint8)
        y = 40 - altura
        binaria[y:40, 10:20] = 255
        binaria[y:40, 26:44] = 255
        binaria[39:40, 20:26] = 255
        self.pedidos: list[Caixa] = []

        def ler(caixas: Sequence[Caixa]) -> list[list[tuple[str, float]]]:
            self.pedidos.extend(caixas)
            return [[(t if c.x1 == 10 else h, p)] for c in caixas]

        caixas = [Caixa(10, y, 44, 40), Caixa(44 + vao, 20, 56 + vao, 40)]
        return colados.m_alto([(char, 0.6), (depois, 0.99)], caixas, binaria, ler, xh=self.XH)[0][0]

    def test_o_m_alto_vira_o_par(self) -> None:
        for t, h, par in (("t", "h", "th"), ("f", "h", "th"), ("r", "p", "rp"), ("t", "u", "tu")):
            with self.subTest(par=par, primeiro=t):
                self.assertEqual(self._lido(t, h), par)

    def test_o_m_baixo_nem_se_corta(self) -> None:
        self.assertEqual(self._lido("t", "h", altura=20), "m")
        self.assertEqual(self.pedidos, [])

    def test_fica_o_m_quando_os_pedacos_nao_provam(self) -> None:
        self.assertEqual(self._lido("t", "n"), "m")  # o `m` cortado depois da primeira perna
        self.assertEqual(self._lido("t", "h", p=0.4), "m")

    def test_o_mais_so_quando_abre_uma_palavra(self) -> None:
        self.assertEqual(self._lido("t", "h", char="+", depois="i"), "th")
        self.assertEqual(self._lido("t", "h", char="+", depois="i", vao=15), "+")
        self.assertEqual(self._lido("t", "h", char="+", depois="."), "+")

    def test_outra_letra_alta_nao_se_toca(self) -> None:
        self.assertEqual(self._lido("t", "h", char="M"), "M")
        self.assertEqual(self.pedidos, [])

    def test_a_reversao_desliga(self) -> None:
        with mock.patch.object(colados, "M_ALTO", False):
            self.assertEqual(self._lido("t", "h"), "m")


class AcentoLargoTests(unittest.TestCase):
    """`niát` por `nicht`: letra acentuada nenhuma é tão larga."""

    XH = 20

    def _lido(
        self, c: str, h: str, *, largura: int = 35, p: float = 0.5, char: str = "á", palavra: str = "niát", altura: int = 28
    ) -> str:
        """`ni` + a caixa larga, dois blocos ligados por um fio no pé, + `t`."""
        binaria = np.zeros((60, 120), dtype=np.uint8)
        x, y = 40, 40 - altura
        meio = x + largura // 2
        binaria[20:40, x : meio - 2] = 255
        binaria[y:40, meio + 2 : x + largura] = 255
        binaria[39:40, meio - 2 : meio + 2] = 255
        self.pedidos: list[Caixa] = []

        def ler(caixas: Sequence[Caixa]) -> list[list[tuple[str, float]]]:
            self.pedidos.extend(caixas)
            return [[(c if q.x1 == x else h, p)] for q in caixas]

        fim = x + largura
        caixas = [Caixa(10, 20, 24, 40), Caixa(27, 12, 37, 40), Caixa(x, y, fim, 40), Caixa(fim + 3, 14, fim + 13, 40)]
        lidos = [(palavra[0], 0.99), (palavra[1], 0.99), (char, 0.54), (palavra[3], 0.99)]
        lexico = frozenset({"nicht"})
        return "".join(t for t, _ in colados.acento_largo(lidos, caixas, binaria, lexico, ler, xh=self.XH))

    def test_o_acento_largo_vira_o_par(self) -> None:
        for c, h, lido in (("c", "h", "nicht"), ("e", "h", "nieht"), ("é", "h", "nieht")):
            with self.subTest(primeiro=c):
                self.assertEqual(self._lido(c, h), lido)
        self.assertEqual(self._lido("c", "h", char="ó"), "nicht")

    def test_a_letra_acentuada_de_verdade_nem_se_corta(self) -> None:
        for nome, medidas in (("larga como o `ã`", {"largura": 25}), ("sem haste", {"altura": 22}), ("alta demais", {"altura": 38})):
            with self.subTest(nome):
                self.assertEqual(self._lido("c", "h", **medidas), "niát")
                self.assertEqual(self.pedidos, [])

    def test_a_letra_sem_acento_nao_se_toca(self) -> None:
        self.assertEqual(self._lido("c", "h", char="m"), "nimt")

    def test_outro_par_so_quase_certo(self) -> None:
        self.assertEqual(self._lido("a", "b", p=0.99, palavra="xxáx"), "xxabx")
        self.assertEqual(self._lido("a", "b", p=0.8, palavra="xxáx"), "xxáx")

    def test_sem_leitura_quem_decide_e_o_lexico(self) -> None:
        self.assertEqual(self._lido("c", "h", p=0.1), "nicht")
        self.assertEqual(self._lido("c", "h", p=0.1, palavra="xxáx"), "xxáx")

    def test_a_reversao_desliga(self) -> None:
        with mock.patch.object(colados, "ACENTO_LARGO", False):
            self.assertEqual(self._lido("c", "h"), "niát")


class _ComParDeBlocos:
    """A palavra desenhada com uma caixa larga de dois blocos, lida pela etapa `ETAPA`."""

    XH = 20
    ETAPA = "par_largo"
    LEXICO: frozenset[str] = frozenset()

    def _lido(self, palavra: list[str], k: int, par: str, *, p: float = 0.95, largura: int = 33, altura: int = 30) -> str:
        """A palavra com a caixa `k` larga, dois blocos ligados por um fio no pé, que se partem em `par`."""
        binaria = np.zeros((60, 400), dtype=np.uint8)
        caixas, x = [], 10
        for n in range(len(palavra)):
            larg, alt = (largura, altura) if n == k else (14, 20)
            caixas.append(Caixa(x, 40 - alt, x + larg, 40))
            x += larg + 3
        q = caixas[k]
        meio = q.x1 + largura // 2
        binaria[20:40, q.x1 : meio - 2] = 255
        binaria[q.y1 : 40, meio + 2 : q.x2] = 255
        binaria[39:40, meio - 2 : meio + 2] = 255
        self.pedidos: list[Caixa] = []

        def ler(pedacos: Sequence[Caixa]) -> list[list[tuple[str, float]]]:
            self.pedidos.extend(pedacos)
            return [[(par[0] if c.x1 == q.x1 else par[1], p)] for c in pedacos]

        lidos = [(c, 0.5) for c in palavra]
        etapa = getattr(colados, self.ETAPA)
        return "".join(t for t, _ in etapa(lidos, caixas, binaria, self.LEXICO, ler, xh=self.XH))


class ParLargoTests(_ComParDeBlocos, unittest.TestCase):
    """`nac6` por `nach`, `shodd` por `should`: a caixa é larga demais para uma letra, ou não é uma casa."""

    LEXICO = frozenset({"nicht", "should", "sofa"})

    def test_o_ch_em_cada_classe_em_que_cai(self) -> None:
        for char in ("c6", "d", "+"):
            with self.subTest(char):
                self.assertEqual(self._lido(["n", "i", char, "t"], 2, "ch"), "nicht")
                self.assertEqual(self._lido(["x", "a", char], 2, "ch"), "xach", "fora do dicionário também")
        self.assertEqual(self._lido(["S", "c6", "w", "a"], 1, "ch"), "Schwa")

    def test_o_ch_incerto_nao_entra(self) -> None:
        self.assertEqual(self._lido(["x", "a", "c6"], 2, "ch", p=0.6), "xac6")

    def test_o_lance_fica(self) -> None:
        self.assertEqual(self._lido(["S", "c6"], 1, "di"), "Sc6")
        self.assertEqual(self._lido(["c6"], 0, "ch"), "c6")
        self.assertEqual(self._lido(["S", "o", "f3"], 2, "fa"), "Sof3", "`sofa` existe, e a casa fecha o lance")

    def test_outro_par_so_se_a_palavra_passa_a_existir(self) -> None:
        self.assertEqual(self._lido(list("shodd"), 3, "ul", p=0.4), "should")
        self.assertEqual(self._lido(list("xhodd"), 3, "ul", p=0.99), "xhodd")

    def test_onde_cabem_tres_letras_o_par_tem_de_ser_certo(self) -> None:
        self.assertEqual(self._lido(list("shodd"), 3, "ul", p=0.4, largura=38), "shodd")
        self.assertEqual(self._lido(list("shodd"), 3, "ul", p=0.7, largura=38), "should")

    def test_a_letra_de_largura_certa_nem_se_corta(self) -> None:
        self.assertEqual(self._lido(list("nidt"), 2, "ch", largura=20), "nidt")
        self.assertEqual(self._lido(list("nimt"), 2, "ch"), "nimt")
        self.assertEqual(self.pedidos, [])

    def test_a_reversao_desliga(self) -> None:
        with mock.patch.object(colados, "PAR_LARGO", False):
            self.assertEqual(self._lido(["n", "i", "c6", "t"], 2, "ch"), "nic6t")


class AlgarismoLargoTests(_ComParDeBlocos, unittest.TestCase):
    """`Kampf6` por `Kampfes`, `Besif2` por `Besitz`: não é algarismo o que é baixo e largo, nem casa o que está em palavra."""

    ETAPA = "algarismo_largo"
    LEXICO = frozenset({"kampfes", "aufzug", "nebst"})

    def test_o_par_baixo(self) -> None:
        for palavra, k, par, certo in ((["m", "a", "k", "6"], 3, "es", "makes"), (["h", "w", "a", "f2"], 3, "rz", "hwarz"), (["e", "f7", "o", "r"], 1, "rr", "error")):
            with self.subTest(certo):
                self.assertEqual(self._lido(palavra, k, par, altura=21), certo)

    def test_o_par_baixo_incerto_pede_o_dicionario(self) -> None:
        self.assertEqual(self._lido(list("Kampf6"), 5, "es", p=0.4, altura=21), "Kampfes")
        self.assertEqual(self._lido(list("xampf6"), 5, "es", p=0.4, altura=21), "xampf6")

    def test_o_x_e_a_captura(self) -> None:
        self.assertEqual(self._lido(["f", "4", "f3"], 1, "xc", altura=21), "f4f3")

    def test_o_algarismo_e_o_lance_ficam(self) -> None:
        self.assertEqual(self._lido(["S", "f3"], 1, "rs"), "Sf3", "alto, e não está em palavra")
        self.assertEqual(self._lido(["T", "e", "f2"], 2, "tz"), "Tef2")
        self.assertEqual(self._lido(["e", "2"], 1, "es", largura=18, altura=20), "e2", "o algarismo baixo, de estilo antigo")

    def test_o_lance_com_numero_figurina_ou_partida(self) -> None:
        for antes in ("S", "19.S", "Sg1-", "19.♘", "19.Ta"):
            with self.subTest(antes):
                self.assertEqual(self._lido([*antes, "e2"], len(antes), "ez", altura=17), f"{antes}e2")

    def test_a_linha_so_de_lances(self) -> None:
        """`2. Sf3 Sc6`, no *Gunderam*: a altura-de-x sai grande demais, e o `c6` parece baixo."""
        self.assertEqual(self._lido(["S", "c6"], 1, "ds", altura=21), "Sc6", "`sds` não é palavra")
        self.assertEqual(self._lido(["2", "e", "x", "6", "t"], 3, "es", altura=21), "2ex6t", "os dois algarismos têm a mesma altura")
        self.assertEqual(self._lido(["a", "e", "x", "6", "t"], 3, "es", altura=21), "aexest")
        self.assertEqual(self._lido(["N", "a", "c6", "2"], 2, "ch", altura=21), "Nach2", "lance nenhum se parte em `ch`")

    def test_o_tz_e_o_bs_altos(self) -> None:
        self.assertEqual(self._lido(["B", "e", "s", "i", "f2"], 4, "fz", p=0.3), "Besitz")
        self.assertEqual(self._lido(["a", "u", "f2", "u", "g"], 2, "fz", p=0.3), "aufzug", "a palavra com `fz` existe")
        self.assertEqual(self._lido(["A", "b6", "p", "i"], 1, "bs"), "Abspi")
        self.assertEqual(self._lido(["A", "b6", "p", "i"], 1, "bs", p=0.6), "Ab6pi")
        self.assertEqual(self._lido(["n", "e", "b6", "t"], 2, "bs", p=0.6), "nebst")

    def _com_hifen(self, palavra: str, *, linha: int = 28) -> str:
        """O algarismo na caixa 1, com um traço na linha `linha` encostado à direita dele."""
        binaria = np.zeros((60, 400), dtype=np.uint8)
        caixas = [Caixa(10, 20, 24, 40), Caixa(27, 10, 57, 40), *(Caixa(60 + 17 * n, 10, 74 + 17 * n, 40) for n in range(len(palavra) - 2))]
        binaria[10:40, 27:45] = 255
        binaria[linha : linha + 3, 45:57] = 255
        lidos = [(c, 0.5) for c in palavra]
        saida = colados.algarismo_largo(lidos, caixas, binaria, self.LEXICO, lambda pedacos: [[] for _ in pedacos], xh=self.XH)
        return "".join(t for t, _ in saida)

    def test_o_hifen_encostado(self) -> None:
        self.assertEqual(self._com_hifen("g6Verteidigung"), "g6-Verteidigung")
        self.assertEqual(self._com_hifen("g6verte"), "g6verte", "depois do hífen vem maiúscula")
        self.assertEqual(self._com_hifen("g6Verte", linha=10), "g6Verte", "o traço no alto é do algarismo")

    def test_a_reversao_desliga(self) -> None:
        with mock.patch.object(colados, "ALGARISMO_LARGO", False):
            self.assertEqual(self._lido(["m", "a", "k", "6"], 3, "es", altura=21), "mak6")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
