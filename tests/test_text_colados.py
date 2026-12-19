"""O separador de glifo colado, e a regra que ele carrega: **sem árbitro, não mexer** (S-186).

O item chega com uma suspeita contra si mesmo, e ela é do projeto de origem: depois que as
classes de ligadura entraram no modelo, a vantagem do separador caiu de +0,3 para +0,1 de F1. O
modelo lê `fi` inteiro — e o que sobra para o separador é pouco.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence

import numpy as np

from chess_diagram_ocr.text.boxes import Caixa
from chess_diagram_ocr.text.colados import (
    AUTO,
    GANHO_MINIMO,
    NUNCA,
    PADRAO,
    SEMPRE,
    cortar_pelo_pingo,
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


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
