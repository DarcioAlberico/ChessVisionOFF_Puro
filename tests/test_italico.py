"""A linha em itálico, e o `l` que sai `/` dentro dela (S-211).

O diagnóstico veio do dono do projeto; a medição confirmou. O que estes testes travam é a régua --
e, principalmente, que ela **não dispara em texto em pé**, porque `1/2-1/2` é resultado de partida.
"""

from __future__ import annotations

import unittest

import numpy as np

from chess_diagram_ocr.text import documento
from chess_diagram_ocr.text import italico as it
from chess_diagram_ocr.text.boxes import Caixa
from chess_diagram_ocr.text.pagina import (
    BlocoDeTexto,
    Coluna,
    LinhaLida,
    PaginaInvalida,
    PaginaLida,
)

I2C = {0: "/", 1: "l", 2: "a"}


def _traco(inclinado: bool, altura: int = 24, largura: int = 9) -> np.ndarray:
    """Uma imagem com um traço: em pé, ou pendido para a direita como em itálico."""
    img = np.zeros((altura + 10, largura + 10), np.uint8)
    for y in range(altura):
        desloc = int((altura - y) * 0.35) if inclinado else 0
        img[5 + y, 5 + desloc : 5 + desloc + 3] = 255
    return img


class PendorTests(unittest.TestCase):
    def test_o_traco_pendido_da_pendor_positivo(self) -> None:
        img = _traco(True)
        self.assertGreater(it.pendor_do_box(img, Caixa(0, 0, img.shape[1], img.shape[0])), 0.05)

    def test_o_traco_em_pe_da_pendor_perto_de_zero(self) -> None:
        img = _traco(False)
        self.assertLess(abs(it.pendor_do_box(img, Caixa(0, 0, img.shape[1], img.shape[0]))), 0.05)

    def test_box_baixo_demais_nao_tem_duas_metades(self) -> None:
        self.assertIsNone(it.pendor_do_box(np.zeros((10, 10), np.uint8), Caixa(0, 0, 10, 3)))

    def test_box_sem_tinta_devolve_none(self) -> None:
        self.assertIsNone(it.pendor_do_box(np.zeros((30, 30), np.uint8), Caixa(0, 0, 20, 20)))


def _linha(inclinada: bool, n: int = 10) -> tuple[np.ndarray, list[Caixa]]:
    """Uma linha de `n` traços, todos em pé ou todos pendidos."""
    um = _traco(inclinada)
    alto, largo = um.shape
    img = np.zeros((alto, largo * n), np.uint8)
    caixas = []
    for i in range(n):
        img[:, i * largo : (i + 1) * largo] = um
        caixas.append(Caixa(i * largo, 0, (i + 1) * largo, alto))
    return img, caixas


class LinhaTests(unittest.TestCase):
    def test_a_linha_pendida_e_italica(self) -> None:
        img, caixas = _linha(True)
        self.assertTrue(it.e_italica(img, caixas))

    def test_a_linha_em_pe_nao_e(self) -> None:
        img, caixas = _linha(False)
        self.assertFalse(it.e_italica(img, caixas))

    def test_linha_curta_demais_nao_e_declarada_italica(self) -> None:
        """`1/2-1/2` é uma linha curta, e é onde a barra é legítima -- chutar ali seria caro."""
        img, caixas = _linha(True, n=3)
        self.assertIsNone(it.pendor_da_linha(img, caixas))
        self.assertFalse(it.e_italica(img, caixas))

    def test_o_corte_e_lido_na_chamada(self) -> None:
        img, caixas = _linha(True)
        original = it.PENDOR_DE_ITALICO
        try:
            it.PENDOR_DE_ITALICO = 9.0
            self.assertFalse(it.e_italica(img, caixas))
        finally:
            it.PENDOR_DE_ITALICO = original


class CorrigirTests(unittest.TestCase):
    def test_na_linha_italica_a_barra_vira_ele(self) -> None:
        img, caixas = _linha(True)
        probs = np.zeros((len(caixas), 3), np.float32)
        probs[:, 0] = 0.9
        probs[:, 1] = 0.03
        saida = it.corrigir([("/", 0.9)] * len(caixas), probs, caixas, I2C, img)
        self.assertEqual({c for c, _ in saida}, {"l"})

    def test_na_linha_em_pe_a_barra_fica(self) -> None:
        """É `1/2-1/2`, e trocá-lo apagaria resultado de partida."""
        img, caixas = _linha(False)
        probs = np.zeros((len(caixas), 3), np.float32)
        probs[:, 0] = 0.9
        saida = it.corrigir([("/", 0.9)] * len(caixas), probs, caixas, I2C, img)
        self.assertEqual({c for c, _ in saida}, {"/"})

    def test_o_que_nao_e_barra_passa_intacto(self) -> None:
        img, caixas = _linha(True)
        probs = np.zeros((len(caixas), 3), np.float32)
        probs[:, 2] = 0.9
        saida = it.corrigir([("a", 0.9)] * len(caixas), probs, caixas, I2C, img)
        self.assertEqual({c for c, _ in saida}, {"a"})

    def test_a_confianca_e_a_da_classe_escolhida(self) -> None:
        img, caixas = _linha(True)
        probs = np.zeros((len(caixas), 3), np.float32)
        probs[:, 0] = 0.90
        probs[:, 1] = 0.04
        _, conf = it.corrigir([("/", 0.90)] * len(caixas), probs, caixas, I2C, img)[0]
        self.assertAlmostEqual(conf, 0.04, places=3)

    def test_sem_a_classe_do_ele_devolve_intacto(self) -> None:
        img, caixas = _linha(True)
        probs = np.zeros((len(caixas), 3), np.float32)
        saida = it.corrigir([("/", 0.9)] * len(caixas), probs, caixas, {0: "/"}, img)
        self.assertEqual({c for c, _ in saida}, {"/"})

    def test_lista_vazia_devolve_vazia(self) -> None:
        self.assertEqual(it.corrigir([], np.empty((0, 3), np.float32), [], I2C, np.zeros((4, 4), np.uint8)), [])

    def test_so_a_barra_esta_na_tabela_de_troca(self) -> None:
        """`I` também sai `/`, e **não** entra: escolher entre `l` e `I` é do léxico."""
        self.assertEqual(it.TROCA, {"/": "l"})


class DeclararTests(unittest.TestCase):
    """Os três estados da S-236. `None` é "não se mediu", e não é o mesmo que "não é itálica"."""

    def test_a_linha_pendida_e_declarada_italica(self) -> None:
        img, caixas = _linha(True)
        self.assertIs(it.declarar(img, caixas), True)

    def test_a_linha_em_pe_e_declarada_em_pe(self) -> None:
        img, caixas = _linha(False)
        self.assertIs(it.declarar(img, caixas), False)

    def test_a_linha_curta_nao_e_declarada(self) -> None:
        """Uma linha de três boxes -- um número de lance, um rótulo de eixo -- não tem população."""
        img, caixas = _linha(True, n=it.MIN_BOXES_PARA_MEDIR - 1)
        self.assertIsNone(it.declarar(img, caixas))

    def test_e_italica_achata_o_desconhecido_em_falso(self) -> None:
        """No caminho da correção é isso que se quer: a dúvida não autoriza trocar `/` por `l`."""
        img, caixas = _linha(True, n=it.MIN_BOXES_PARA_MEDIR - 1)
        self.assertIsNone(it.declarar(img, caixas))
        self.assertFalse(it.e_italica(img, caixas))

    def test_o_corte_vale_para_declarar(self) -> None:
        img, caixas = _linha(True)
        self.assertIs(it.declarar(img, caixas, corte=9.0), False)


class MedirUmaVezTests(unittest.TestCase):
    """`corrigir` aceita a medição pronta -- é o que sustenta "a S-236 custa zero" (S-236)."""

    def _probs(self, n: int) -> np.ndarray:
        probs = np.zeros((n, len(I2C)), np.float32)
        probs[:, 0] = 0.9
        probs[:, 1] = 0.6
        return probs

    def test_a_medicao_passada_da_o_mesmo_que_medir_dentro(self) -> None:
        img, caixas = _linha(True)
        lidos = [("/", 0.9)] * len(caixas)
        probs = self._probs(len(caixas))
        dentro = it.corrigir(lidos, probs, caixas, I2C, img)
        passada = it.corrigir(lidos, probs, caixas, I2C, img, italica=it.declarar(img, caixas))
        self.assertEqual(dentro, passada)
        self.assertEqual([c for c, _ in passada], ["l"] * len(caixas))

    def test_a_medicao_passada_como_falsa_nao_troca(self) -> None:
        img, caixas = _linha(True)
        lidos = [("/", 0.9)] * len(caixas)
        saida = it.corrigir(lidos, self._probs(len(caixas)), caixas, I2C, img, italica=False)
        self.assertEqual([c for c, _ in saida], ["/"] * len(caixas))

    def test_a_medicao_desconhecida_nao_troca(self) -> None:
        """`None` chega de linha curta, e ali trocar `/` seria estragar `1/2-1/2`."""
        img, caixas = _linha(True)
        lidos = [("/", 0.9)] * len(caixas)
        saida = it.corrigir(lidos, self._probs(len(caixas)), caixas, I2C, img, italica=None)
        self.assertEqual([c for c, _ in saida], ["l"] * len(caixas))


class CampoNaPaginaTests(unittest.TestCase):
    """O campo que a S-236 acrescenta: como ele serializa, e o que ele **não** muda."""

    def _linha_lida(self, pendor: bool | None) -> LinhaLida:
        return LinhaLida("texto", (0.0, 0.0, 10.0, 10.0), 0.9, "glifo", italico=pendor)

    def test_o_campo_serializa_e_volta(self) -> None:
        for pendor in (True, False, None):
            with self.subTest(italico=pendor):
                volta = LinhaLida.de_json(self._linha_lida(pendor).para_json())
                self.assertIs(volta.italico, pendor)

    def test_a_pagina_antiga_carrega_sem_o_campo(self) -> None:
        """Arquivo gravado antes da S-236: ausente é "não se sabe", e não paga versão de esquema."""
        antigo = {"texto": "a", "bbox": [0, 0, 1, 1], "confianca": 1.0, "procedencia": "camada"}
        self.assertIsNone(LinhaLida.de_json(antigo).italico)

    def test_um_italico_que_nao_e_booleano_recusa(self) -> None:
        antigo = {"texto": "a", "bbox": [0, 0, 1, 1], "italico": "sim"}
        with self.assertRaises(PaginaInvalida):
            LinhaLida.de_json(antigo)

    def test_o_bloco_so_e_italico_se_todas_as_linhas_forem(self) -> None:
        todas = BlocoDeTexto.de_linhas([self._linha_lida(True), self._linha_lida(True)])
        self.assertIs(todas.italico, True)
        mista = BlocoDeTexto.de_linhas([self._linha_lida(True), self._linha_lida(False)])
        self.assertIsNone(mista.italico)
        duvida = BlocoDeTexto.de_linhas([self._linha_lida(True), self._linha_lida(None)])
        self.assertIsNone(duvida.italico)

    def test_a_camada_nao_declara_italico_pela_geometria(self) -> None:
        """A camada de texto não passa pela binária: sem pendor medido, o campo fica em `None`."""
        da_camada = LinhaLida("lido", (0.0, 0.0, 10.0, 10.0), 1.0, "camada")
        self.assertIsNone(da_camada.italico)

    def test_o_texto_da_pagina_nao_muda_com_o_campo(self) -> None:
        """O item acrescenta atributo, e não muda leitura -- é a promessa de CER inalterado."""
        textos = []
        for pendor in (True, False, None):
            bloco = BlocoDeTexto.de_linhas([self._linha_lida(pendor)])
            pagina = PaginaLida(colunas=(Coluna(indice=0, blocos=(bloco,)),))
            textos.append(documento.texto_para_arquivo(pagina, com_cabecalho=False))
        self.assertEqual(len(set(textos)), 1, "o campo mudou o texto que sai da página")


class InclinacaoTests(unittest.TestCase):
    """`pendor_do_box` e `inclinacao_do_box` são duas grandezas, e confundi-las já custou caro.

    Uma fórmula que multiplicava o pendor (larguras de box) por um Δy (pixels) chegou a ser
    publicada como conclusão conferida em `docs/metrics/texto_dicionario.json`. Estes testes são
    o que impede a confusão de voltar.
    """

    def _traco(self, inclinacao: float, espessura: int = 3, altura: int = 40):
        """Um traço reto de inclinação conhecida (`dx/dy`), no bbox apertado dele."""
        import numpy as np

        from chess_diagram_ocr.text.boxes import Caixa

        largura = int(abs(inclinacao) * altura) + espessura + 2
        img = np.zeros((altura, largura), np.uint8)
        for y in range(altura):
            x = int(round((altura - 1 - y) * inclinacao))
            img[y, x : x + espessura] = 255
        xs = np.nonzero(img.any(axis=0))[0]
        return img, Caixa(int(xs[0]), 0, int(xs[-1]) + 1, altura)

    def test_a_inclinacao_devolve_o_dx_por_dy_de_verdade(self) -> None:
        for real in (0.35, 0.20, 0.10):
            with self.subTest(inclinacao=real):
                img, caixa = self._traco(real)
                self.assertAlmostEqual(real, it.inclinacao_do_box(img, caixa), places=1)

    def test_a_inclinacao_nao_depende_da_espessura_do_traco_e_o_pendor_depende(self) -> None:
        """**É o motivo de a conversão existir**, e o número está no docstring da função.

        Num bbox apertado a largura cresce junto com o pendor, e o divisor cancela o sinal: o
        pendor bruto de um traço fino a 0,10 chega a passar o de um traço grosso a 0,35.
        """
        img, caixa = self._traco(0.35, espessura=3)
        outra_img, outra = self._traco(0.35, espessura=10)
        brutos = (it.pendor_do_box(img, caixa), it.pendor_do_box(outra_img, outra))
        convertidos = (it.inclinacao_do_box(img, caixa), it.inclinacao_do_box(outra_img, outra))
        self.assertGreater(abs(brutos[0] - brutos[1]), 0.05, "o pendor bruto deixou de variar")
        self.assertAlmostEqual(convertidos[0], convertidos[1], places=1)

    def test_a_linha_sem_boxes_bastantes_nao_declara_inclinacao(self) -> None:
        img, caixa = self._traco(0.20)
        self.assertIsNone(it.inclinacao_da_linha(img, [caixa] * (it.MIN_BOXES_PARA_MEDIR - 1)))
        medida = it.inclinacao_da_linha(img, [caixa] * it.MIN_BOXES_PARA_MEDIR)
        self.assertAlmostEqual(0.20, medida, places=1)

class _PaginaDeMentira:
    """Uma página com os spans que o teste quiser, no formato de `get_text("dict")`."""

    def __init__(self, spans: list[dict]) -> None:
        self._spans = spans

    def get_text(self, formato: str) -> dict:
        assert formato == "dict"
        return {"blocks": [{"lines": [{"spans": self._spans}]}]}


class _DocumentoDeMentira:
    def __init__(self, paginas: list[_PaginaDeMentira]) -> None:
        self._paginas = paginas

    @property
    def page_count(self) -> int:
        return len(self._paginas)

    def __getitem__(self, indice: int) -> _PaginaDeMentira:
        return self._paginas[indice]


def _haste(img: np.ndarray, x_na_base: int, y_topo: int, y_fundo: int, *, base: int = 30, s: float = 0.35) -> None:
    """Uma haste itálica de 3 px: na linha `y` ela está em `x_na_base + (base - y) * s`."""
    for y in range(y_topo, y_fundo):
        x = x_na_base + int((base - y) * s)
        img[y, x : x + 3] = 255


class EndireitadoTests(unittest.TestCase):
    """O vão que o retângulo reto perde em itálico: `on page` saía `onpage` (2026-12-13)."""

    def _n_e_p(self) -> tuple[np.ndarray, list[Caixa]]:
        # A haste direita do `n` (só altura de x) e a do `p` (desce abaixo da base): a cauda do `p` pende para a
        # esquerda e entra debaixo do `n`, e os dois retângulos ficam a 1 px um do outro.
        img = np.zeros((50, 50), np.uint8)
        _haste(img, 10, 10, 30)
        _haste(img, 24, 10, 40)
        n = Caixa(10, 10, 20, 30)
        p = Caixa(21, 10, 34, 40)
        self.assertTrue(img[:, 20].sum() == 0 and img[:, 21].any(), "o fixture mudou: os retângulos não estão a 1 px")
        return img, [n, p]

    def test_endireitada_a_haste_fica_da_largura_do_traco(self) -> None:
        img, caixas = self._n_e_p()
        (esq, dir_), _ = it.extremos_endireitados(img, caixas, 0.35)
        self.assertLess(dir_ - esq, 5.0)

    def test_o_vao_endireitado_e_o_que_o_retangulo_perdeu(self) -> None:
        img, (n, p) = self._n_e_p()
        (_, dir_n), (esq_p, _) = it.extremos_endireitados(img, [n, p], 0.35)
        self.assertEqual(1, p.x1 - n.x2)
        self.assertGreater(esq_p - dir_n, 9.0)

    def test_a_linha_itálica_ganha_o_espaco(self) -> None:
        from chess_diagram_ocr.text.linhas import texto_da_linha

        img, caixas = self._n_e_p()
        self.assertEqual("np", texto_da_linha(caixas, ["n", "p"]))
        endireitados = it.extremos_endireitados(img, caixas, 0.35)
        self.assertEqual("n p", texto_da_linha(caixas, ["n", "p"], endireitados=endireitados))

    def test_inclinacao_zero_e_o_retangulo(self) -> None:
        img, caixas = self._n_e_p()
        self.assertEqual([(c.x1, c.x2) for c in caixas], it.extremos_endireitados(img, caixas, 0.0))

    def test_caixa_sem_tinta_anda_pelo_centro(self) -> None:
        # A base é a mediana dos fundos (20); o centro da caixa está 10 px acima dela, e anda -0,1 x 10.
        extremos = it.extremos_endireitados(np.zeros((30, 30), np.uint8), [Caixa(0, 0, 10, 20)], 0.1)
        self.assertEqual([(-1.0, 9.0)], extremos)

    def test_sem_caixas_sem_extremos(self) -> None:
        self.assertEqual([], it.extremos_endireitados(np.zeros((5, 5), np.uint8), [], 0.3))


def _span(font: str = "Times", flags: int = 0, bbox=(0.0, 0.0, 100.0, 10.0)) -> dict:
    return {"font": font, "flags": flags, "bbox": bbox}


class CamadaTests(unittest.TestCase):
    """O itálico que a **camada de texto** declara -- a metade que faltava à S-237."""

    def test_o_nome_da_fonte_denuncia_o_pendor(self) -> None:
        for nome in ("Times-Italic", "Arial-Oblique", "FreeSerif-It", "Garamond-Kursiv"):
            with self.subTest(fonte=nome):
                self.assertTrue(it._span_e_italico(_span(font=nome)))

    def test_a_fonte_em_pe_nao(self) -> None:
        for nome in ("Times-Roman", "Arial", "Calibri-Bold"):
            with self.subTest(fonte=nome):
                self.assertFalse(it._span_e_italico(_span(font=nome)))

    def test_o_bit_vale_sem_o_nome(self) -> None:
        """Há PDF com o bit e sem o nome, e vice-versa -- por isso os dois valem."""
        self.assertTrue(it._span_e_italico(_span(font="Arial", flags=it.BIT_DE_ITALICO)))
        self.assertFalse(it._span_e_italico(_span(font="Arial", flags=0)))

    def test_o_bit_do_negrito_nao_e_o_do_italico(self) -> None:
        """`2**4` é peso e `2**1` é pendor: trocá-los marcaria itálico onde há negrito."""
        from chess_diagram_ocr.text import negrito as ne

        self.assertNotEqual(it.BIT_DE_ITALICO, ne.BIT_DE_NEGRITO)
        self.assertFalse(it._span_e_italico(_span(font="Arial", flags=ne.BIT_DE_NEGRITO)))

    def test_os_spans_saem_em_pontos(self) -> None:
        pagina = _PaginaDeMentira([_span(font="Times-Italic", bbox=(10.0, 20.0, 90.0, 30.0))])
        self.assertEqual(it.spans_de_italico(pagina), [(10.0, 20.0, 90.0, 30.0)])

    def test_a_pagina_sem_camada_nao_estoura(self) -> None:
        class Cega:
            def get_text(self, _formato: str) -> dict:
                raise RuntimeError("sem camada")

        self.assertEqual(it.spans_de_italico(Cega()), [])

    def test_o_documento_que_registra_e_o_que_separa_falso_de_desconhecido(self) -> None:
        com = _DocumentoDeMentira([_PaginaDeMentira([_span(font="Times-Italic")])] * 8)
        sem = _DocumentoDeMentira([_PaginaDeMentira([_span(font="Times")])] * 8)
        self.assertTrue(it.documento_registra_italico(com))
        self.assertFalse(it.documento_registra_italico(sem))

    def test_marcar_devolve_desconhecido_quando_o_livro_nao_registra(self) -> None:
        """**`False` ali seria afirmar que nada é itálico**, e ninguém mediu isso."""
        marcas = it.marcar_da_camada([(0.0, 0.0, 100.0, 10.0)], [], registra=False)
        self.assertEqual(marcas, [None])

    def test_a_maioria_da_largura_decide_a_linha(self) -> None:
        linha = (0.0, 0.0, 100.0, 10.0)
        pouco = it.marcar_da_camada([linha], [(0.0, 0.0, 30.0, 10.0)], registra=True)
        muito = it.marcar_da_camada([linha], [(0.0, 0.0, 70.0, 10.0)], registra=True)
        self.assertEqual(pouco, [False])
        self.assertEqual(muito, [True])

    def test_a_maquina_e_a_mesma_do_negrito(self) -> None:
        """Uma régua geométrica, um lugar: `text/camada.py`. Duas cópias divergiriam."""
        from chess_diagram_ocr.text import camada
        from chess_diagram_ocr.text import negrito as ne

        self.assertIs(ne.cobertura, camada.cobertura)
        self.assertIs(ne.marcar, camada.marcar)
        linha = (0.0, 0.0, 100.0, 10.0)
        span = [(0.0, 0.0, 80.0, 10.0)]
        self.assertEqual(
            it.marcar_da_camada([linha], span, registra=True),
            ne.marcar([linha], span, registra=True),
        )


class PrecedenciaTests(unittest.TestCase):
    """A régua da imagem responde onde ela roda; a camada responde onde ela não rodou."""

    def _cru(self, italico):  # noqa: ANN001, ANN202
        from chess_diagram_ocr.text.leitor import _Cru

        return _Cru(
            texto="uma linha",
            caixa=Caixa(0, 0, 100, 10),
            confianca=1.0,
            procedencia="camada",
            italico=italico,
        )

    def test_a_camada_preenche_o_que_esta_vazio(self) -> None:
        from chess_diagram_ocr.text.leitor import _com_italico_da_camada

        saida = _com_italico_da_camada(
            [self._cru(None)], [(0.0, 0.0, 100.0, 10.0)], registra=True, escala_px=1.0
        )
        self.assertEqual([c.italico for c in saida], [True])

    def test_a_camada_nao_sobrescreve_a_medicao_da_imagem(self) -> None:
        """Sobrescrever exigiria decidir qual erra menos, e isso ninguém mediu."""
        from chess_diagram_ocr.text.leitor import _com_italico_da_camada

        saida = _com_italico_da_camada(
            [self._cru(False)], [(0.0, 0.0, 100.0, 10.0)], registra=True, escala_px=1.0
        )
        self.assertEqual([c.italico for c in saida], [False])

    def test_sem_registro_o_campo_continua_desconhecido(self) -> None:
        from chess_diagram_ocr.text.leitor import _com_italico_da_camada

        saida = _com_italico_da_camada([self._cru(None)], [], registra=False, escala_px=1.0)
        self.assertEqual([c.italico for c in saida], [None])


    def test_na_folha_tipografica_a_camada_vence_o_pendor(self) -> None:
        """S-660: a régua do pendor errava a linha inteira num livro nascido digital lido pelo glifo.
        Na folha tipográfica a camada responde por cima -- nos dois sentidos -- e a linha que ela não
        sabe responder fica com a imagem."""
        from chess_diagram_ocr.text.leitor import _com_italico_da_camada

        saida = _com_italico_da_camada(
            [self._cru(False), self._cru(True)], [(0.0, 0.0, 100.0, 10.0)], registra=True, escala_px=1.0, por_cima=True
        )
        self.assertEqual(saida[0].italico, True, "o itálico declarado não venceu o pendor")
        sem_registro = _com_italico_da_camada([self._cru(True)], [], registra=False, escala_px=1.0, por_cima=True)
        self.assertEqual([c.italico for c in sem_registro], [True], "a camada que não sabe apagou a imagem")


class FolhaTipograficaTests(unittest.TestCase):
    """`camada.camada_tipografica`: a camada é do editor do livro, ou de outro OCR por cima de um scan?"""

    def folha(self, *, texto: bool = True, imagem: bool = False, fonte: str = "helv"):  # noqa: ANN202
        import fitz
        import numpy as np

        documento = fitz.open()
        pagina = documento.new_page(width=300, height=400)
        if imagem:
            pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 30, 40), False)
            pixmap.set_rect(pixmap.irect, (200, 200, 200))
            pagina.insert_image(pagina.rect, pixmap=pixmap)
            del np
        if texto:
            pagina.insert_text((20, 40), "um lance", fontname=fonte, fontsize=11)
        self.addCleanup(documento.close)
        return pagina

    def test_texto_composto_e_tipografico(self) -> None:
        from chess_diagram_ocr.text import camada

        self.assertTrue(camada.camada_tipografica(self.folha()))

    def test_scan_com_texto_por_cima_nao_e(self) -> None:
        from chess_diagram_ocr.text import camada

        self.assertFalse(camada.camada_tipografica(self.folha(imagem=True)))

    def test_folha_sem_texto_nao_tem_camada_de_ninguem(self) -> None:
        from chess_diagram_ocr.text import camada

        self.assertFalse(camada.camada_tipografica(self.folha(texto=False)))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
