"""O caderno do livro: cada folha corrigida num arquivo, guardada sem pergunta e nunca podada (S-610).

**O trabalho da aba Texto morava no rascunho, e o rascunho é uma rede, não um lugar.** Ele nasceu
para sobreviver a um travamento entre duas gravações (S-255), e o uso fez dele o único lugar onde a
correção de um livro ficava: a pergunta "descarta as alterações?" a cada troca de folha, a poda a
oito por livro e a oferta de recuperação na releitura eram os três caminhos em que uma tarde de
correção sumia (o D3 de `docs/ROADMAP_MESA_DE_TEXTO.md`).

O caderno é o lugar. A aba continua lendo uma folha por vez -- o custo da leitura não muda --, mas o
que se lê e o que se corrige fica aqui, uma folha por arquivo:

    data/cadernos/<livro>_<identidade>/
        indice.json                 o estado de cada folha, sem abrir os `.cvtxt`
        folha-0012.cvtxt            a folha como ela está
        folha-0012.anterior.cvtxt   como ela estava quando a pessoa chegou da última vez
        folha-0012.lida.cvtxt       o que o motor leu, para "descartar as correções"
        folha-0012.suite.cvtxt      a versão da Revisão de texto, quando a folha já era corrigida aqui
        folha-0012.ilegivel-<data>.cvtxt   a cópia da folha que não abriu (S-896)
        caderno.lock                quem está escrevendo

O número do arquivo é o da folha **como a pessoa o diz** (1-based); a API fala em `pagina`, o
índice 0-based de `PaginaLida.pagina`, como o resto do programa.

## Sete decisões

**O livro é achado pela identidade do conteúdo, e o caminho é apelido.** Pelo caminho, mover o PDF
de pasta órfã o caderno, e o mesmo livro em duas pastas -- o acervo tem livros duplicados -- dá dois
cadernos que divergem. A identidade é o resumo do primeiro MiB do arquivo: o mesmo livro copiado
tem a mesma, e uma gravação incremental do PDF (anotação acrescentada no fim) também -- **desde que
o PDF passe de 1 MiB**: no menor, o primeiro MiB é o arquivo inteiro, e a anotação muda a
identidade. A spec pedia "número de folhas e resumo das primeiras folhas"; o número de folhas
exigiria abrir o PDF com o PyMuPDF a cada troca de livro, e o primeiro MiB já distingue dois livros
-- dois PDFs diferentes não começam pelos mesmos 1.048.576 bytes. Os caminhos de onde o livro foi
aberto ficam no índice como apelidos: é por eles que um `.cvtxt` cujo livro sumiu ainda acha o
caderno, e que o livro pequeno anotado no mesmo lugar acha o seu quando nenhuma pasta tem a
identidade nova (S-897).

**Uma instância escreve.** O programa não tem trava de instância única, e duas janelas no mesmo
livro gravariam a mesma folha, com o índice lido-mudado-gravado pelas duas. O caderno cria
`caderno.lock` com criação exclusiva e, dentro, o PID e a hora em que o processo nasceu; a segunda
instância abre **só para leitura** e diz por quê. A trava de um processo que não existe mais é
retomada, e também a de um PID vivo que nasceu depois dela: depois de uma queda o Windows
reaproveita o número, e o vivo é outro programa (S-897).

**Grava conferindo.** Em temporário, relê e compara com o que se quis gravar, e só então renomeia
por cima -- a escrita de recuperação do WordCraft. O arquivo anterior só sai quando o novo validou,
e falha de gravação **não apaga nada**: ela sobe como `OSError` para o rodapé.

**A primeira gravação de cada visita guarda a folha de antes** (`visitar`). Gravar sem perguntar
exige uma rede: `Ctrl+A` e `Del` e virar a página gravariam por cima da folha boa. A versão de
quando a pessoa chegou fica em `.anterior.cvtxt`, um nível só, e as gravações seguintes da mesma
visita só reescrevem a atual.

**A folha vazia não é gravada por cima de uma que tem texto** (`RECUSADA_VAZIA`). É o caso mais
barato de errar e o mais caro de perder.

**Sem poda.** O caderno é trabalho, não cache. Uma folha são poucos KB; um livro de 300 folhas cabe
em poucos MB.

**A folha que não abre não é gravada por cima** (`TRAVADA`, S-896). Uma folha gravada por uma versão
mais nova, ou corrompida, era o mesmo `None` da folha que não existe: a aba a relia com o motor, a
leitura ia por cima, e o índice ia a `lida` com 0 correções -- a correção sobrava só no `.anterior`,
que a visita seguinte reescrevia. Agora ela passa pela leitura travada da S-812 (`arquivo_do_dono`):
é copiada ao lado como `folha-0012.ilegivel-<data>.cvtxt`, `trava` diz por quê, e nenhum gravador
toca nela nem no índice dela. Consertado ou apagado o arquivo, a folha destrava sem reabrir o livro.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, TypeAlias

from ..arquivo_do_dono import EsquemaFuturo, GravacaoRecusada, Ilegivel, Lida, VersaoFutura, ler, ler_texto
from ..atomic_io import atomic_write_json
from ..config import DATA_DIR
from ..relogio import agora_iso, com_fuso, do_arquivo, ler_iso
from ..ui.livros import mesmo_livro
from . import arquivo
from .lexico import chave_do_lexico
from .lingua import LinguaDoLivro
from .rico import DocumentoRico

logger = logging.getLogger(__name__)

__all__ = [
    "CONFERIDA",
    "EDITADA",
    "ESPERA_DA_MUDANCA",
    "ESPERA_DO_CURSOR",
    "ESTADOS",
    "GRAVADA",
    "IGUAL",
    "LIDA",
    "PASTA_PADRAO",
    "RECUSADA_VAZIA",
    "SEM_FOLHA",
    "SOMENTE_LEITURA",
    "TRAVADA",
    "Caderno",
    "EstadoDaFolha",
    "abre_do_caderno",
    "abrir",
    "correcoes_por_extenso",
    "espera_restante",
    "frase_de_releitura",
    "identidade_de",
]

PASTA_PADRAO = DATA_DIR / "cadernos"
"""Onde os cadernos moram. Derivado de `DATA_DIR`, e não de `RAIZ / "data"`: é o que faz o
`CVOFF_DATA_DIR` da suíte desviá-lo sem linha nova."""

VERSAO_DO_INDICE = 1

LIDA = "lida"
EDITADA = "editada"
CONFERIDA = "conferida"
ESTADOS = (LIDA, EDITADA, CONFERIDA)
"""O estado de uma folha no índice: o motor leu, a mão corrigiu, alguém conferiu."""

GRAVADA = "gravada"
IGUAL = "igual"
RECUSADA_VAZIA = "recusada_vazia"
SOMENTE_LEITURA = "somente_leitura"
SEM_FOLHA = "sem_folha"
TRAVADA = "travada"
"""O que `Caderno.gravar` fez. Só `GRAVADA` e `IGUAL` querem dizer "o trabalho está no disco".
`TRAVADA` é a folha do disco que não abre (S-896): `Caderno.trava` diz por quê."""

Trava: TypeAlias = Ilegivel[DocumentoRico | None] | EsquemaFuturo[DocumentoRico | None]
"""A leitura de uma folha que não abriu: o arquivo existe, e nada se grava por cima dele."""

ESPERA_DA_MUDANCA = 2.5
ESPERA_DO_CURSOR = 1.5
"""A régua do salvamento automático, a do WordCraft (S-612): grava 2,5 s depois da última mudança
**e** com o cursor parado há 1,5 s. Quem está selecionando para negritar não está terminando."""

_BYTES_DA_IDENTIDADE = 1 << 20
_TAMANHO_DA_IDENTIDADE = 16
_LIMPEZA = re.compile(r"[^A-Za-z0-9_.-]+")
_INDICE = "indice.json"
_LINGUA = "lingua.json"
_TRAVA = "caderno.lock"


def espera_restante(agora: float, *, mudou_em: float, cursor_em: float) -> float:
    """Quantos segundos faltam para o salvamento automático poder gravar. `0.0` é "grave agora"."""
    return max(0.0, mudou_em + ESPERA_DA_MUDANCA - agora, cursor_em + ESPERA_DO_CURSOR - agora)


def abre_do_caderno(estado: EstadoDaFolha, *, motor: str) -> bool:
    """"Ler folha" sobre uma folha que tem caderno abre o caderno, sem motor? (S-612)

    Sim, salvo num caso: a pessoa trocou o motor, e a folha está como o motor a
    deixou, sem correção. Quem mudou o motor quer a leitura nova, e não há trabalho a perder. Com
    correção -- ou conferida, ou sem motor anotado --, abre o caderno, e reler é "Ler de novo".
    """
    if estado.correcoes or estado.estado != LIDA or not estado.motor:
        return True
    return estado.motor == motor


def correcoes_por_extenso(quantas: int) -> str:
    return f"{quantas} correção" if quantas == 1 else f"{quantas} correções"


def frase_de_releitura(pagina: int, correcoes: int) -> str:
    """A única pergunta que sobra na troca de folha (S-612): **diz o tamanho da perda**."""
    return (
        f"A folha {pagina + 1} tem {correcoes_por_extenso(correcoes)}. Ler de novo guarda esta versão "
        "como anterior e abre a leitura nova."
    )


def identidade_de(pdf: str | Path) -> str | None:
    """O resumo do conteúdo do livro, ou `None` se ele não puder ser lido. Ver o cabeçalho."""
    try:
        with open(pdf, "rb") as fluxo:
            comeco = fluxo.read(_BYTES_DA_IDENTIDADE)
    except OSError as erro:
        logger.debug("O livro %s não pôde ser lido para achar o caderno: %s", pdf, erro)
        return None
    if not comeco:
        return None
    return hashlib.sha1(comeco).hexdigest()[:_TAMANHO_DA_IDENTIDADE]


@dataclass(frozen=True)
class EstadoDaFolha:
    """Uma linha do índice: o que se sabe de uma folha sem abrir o arquivo dela."""

    pagina: int
    estado: str
    motor: str = ""
    gravada_em: str = ""
    correcoes: int = 0

    def para_json(self) -> dict[str, Any]:
        return {
            "estado": self.estado,
            "motor": self.motor,
            "gravada_em": self.gravada_em,
            "correcoes": self.correcoes,
        }

    @classmethod
    def de_json(cls, pagina: int, dados: dict[str, Any]) -> EstadoDaFolha:
        estado = str(dados.get("estado", LIDA))
        return cls(
            pagina=pagina,
            estado=estado if estado in ESTADOS else LIDA,
            motor=str(dados.get("motor", "")),
            gravada_em=str(dados.get("gravada_em", "")),
            correcoes=max(0, int(dados.get("correcoes", 0) or 0)),
        )


def _processo_vivo(pid: int) -> bool:
    """O processo `pid` ainda existe? Sem levantar: na dúvida, vivo -- a trava não é tomada à força.

    **No Windows não se usa `os.kill(pid, 0)`**: lá o sinal 0 é o `CTRL_C_EVENT`, e qualquer outro
    valor encerra o processo com `TerminateProcess`. A pergunta é feita ao sistema pelo `OpenProcess`.
    """
    if pid <= 0:
        return False
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        alca = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not alca:
            return False
        try:
            codigo = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(alca, ctypes.byref(codigo)):
                return True
            return codigo.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(alca)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _inicio_do_processo(pid: int) -> float | None:
    """Quando o processo `pid` nasceu, em segundos da época; `None` quando não se sabe.

    É o que separa o dono da trava do programa que herdou o PID dele depois de uma queda (S-897):
    o Windows reaproveita os números logo.
    """
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        alca = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not alca:
            return None
        try:
            criacao, saida, nucleo, usuario = (ctypes.c_ulonglong() for _ in range(4))  # FILETIME
            if not kernel32.GetProcessTimes(alca, *(ctypes.byref(t) for t in (criacao, saida, nucleo, usuario))):
                return None
            return (criacao.value - 116_444_736_000_000_000) / 1e7  # 100 ns desde 1601
        finally:
            kernel32.CloseHandle(alca)
    try:  # Linux: o campo 22 de /proc/<pid>/stat, em tiques desde o boot
        campos = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        boot = next(int(linha.split()[1]) for linha in Path("/proc/stat").read_text(encoding="utf-8").splitlines() if linha.startswith("btime "))
        return boot + int(campos[19]) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def _dono_vivo(pid: int, nascido_ate: float | None) -> bool:
    """O dono da trava ainda escreve? Um processo vivo com o PID dele que nasceu depois de
    `nascido_ate` é outro programa. Sem uma das horas, vale `_processo_vivo` -- na dúvida, vivo."""
    if not _processo_vivo(pid):
        return False
    inicio = _inicio_do_processo(pid)
    return inicio is None or nascido_ate is None or inicio <= nascido_ate


def _texto_da_trava() -> str:
    """O PID deste processo e, na segunda linha, quando ele nasceu."""
    inicio = _inicio_do_processo(os.getpid())
    return f"{os.getpid()}\n" if inicio is None else f"{os.getpid()}\n{inicio!r}\n"


def _ler_trava(trava: Path) -> tuple[int, float | None]:
    """O PID do dono e até quando ele nasceu: a hora gravada, ou, na trava de antes da S-897, que
    só tem o PID, a hora do arquivo -- quem a escreveu já existia. `(0, None)` na trava ilegível."""
    try:
        linhas = trava.read_text(encoding="utf-8").split()
        dono = int(linhas[0]) if linhas else 0
        return dono, float(linhas[1]) if len(linhas) > 1 else trava.stat().st_mtime
    except (OSError, ValueError):
        return 0, None


def _gravar_conferido(caminho: Path, texto: str) -> None:
    """Grava em temporário, relê e compara, e só então renomeia por cima. Ver o cabeçalho."""
    temporario = caminho.with_name(f".{caminho.name}.tmp")
    try:
        with open(temporario, "w", encoding="utf-8", newline="\n") as fluxo:
            fluxo.write(texto)
            fluxo.flush()
            os.fsync(fluxo.fileno())
        if temporario.read_text(encoding="utf-8") != texto:
            raise OSError(f"a gravação de {caminho.name} não conferiu com o que se quis gravar")
        os.replace(temporario, caminho)
    except BaseException:
        temporario.unlink(missing_ok=True)
        raise


def _interpretar_folha(texto: str) -> DocumentoRico | None:
    """O documento de um `.cvtxt`, com a versão futura dita no tipo da leitura travada (S-896)."""
    dados = json.loads(texto)
    try:
        return arquivo.de_json(dados)
    except arquivo.VersaoFutura:
        declarada = dados.get("versao")
        raise VersaoFutura(declarada) from None


def _sem_folha() -> DocumentoRico | None:
    return None


def _texto_de(doc: DocumentoRico) -> str:
    return json.dumps(arquivo.para_json(doc), ensure_ascii=False, indent=2) + "\n"


def _tem_texto(doc: DocumentoRico) -> bool:
    return bool(doc.para_texto().strip())


class Caderno:
    """O caderno de um livro. Abra com `abrir`; feche com `fechar` para soltar a trava."""

    def __init__(self, pasta: Path, identidade: str, *, somente_leitura: bool = False, motivo: str = "") -> None:
        self.pasta = Path(pasta)
        self.identidade = identidade
        self.somente_leitura = somente_leitura
        """Outra instância do programa está escrevendo neste caderno. Ler pode; gravar não grava."""
        self.motivo = motivo
        """A frase que diz por que o caderno está só para leitura. Vazia quando ele grava."""
        self._folhas: dict[int, EstadoDaFolha] = {}
        self._apelidos: list[str] = []
        self._ultimos: dict[int, DocumentoRico] = {}
        """O que está no disco de cada folha, desde que este caderno o leu ou gravou. É contra ele
        que `difere` compara sem reler o arquivo a cada pausa da digitação."""
        self._por_girar: set[int] = set()
        self._travadas: dict[int, Trava] = {}
        """As folhas cujo arquivo existe e não abriu na última leitura (S-896)."""
        self._tem_trava = False
        self._ler_indice()

    # --------------------------------------------------------------------------- caminhos

    # ----------------------------------------------------------------- o léxico do livro (S-657)

    def lexico(self) -> frozenset[str]:
        """As palavras que este livro acrescentou ao léxico: os nomes próprios dele, por `chave_do_lexico`."""
        try:
            return self._ler_lexico()
        except (OSError, ValueError) as erro:
            logger.warning("O léxico do caderno %s não abriu (%s): as folhas seguem sem ele.", self.pasta, erro)
            return frozenset()

    def _ler_lexico(self) -> frozenset[str]:
        """As palavras do arquivo, e nenhuma quando ele não existe. **Levanta no arquivo ilegível**, que não é arquivo vazio."""
        try:
            # Do usuário (S-905): é texto de uma palavra por linha, e a pessoa o abre no Bloco de Notas.
            linhas = ler_texto(self.pasta / "lexico.txt", do_usuario=True).splitlines()
        except FileNotFoundError:
            return frozenset()
        return frozenset(chave_do_lexico(linha.strip()) for linha in linhas if linha.strip())

    def acrescentar_ao_lexico(self, palavra: str) -> bool:
        """Acrescenta a palavra ao léxico do livro. **Relê e mescla antes de gravar**, ordenado.

        A regra do dicionário do usuário do WordCraft: duas gravações seguidas não se apagam, porque
        a segunda parte do que está no disco, e não do que esta instância leu na abertura. O que está no
        disco e não abre fica como está, e nada se grava: reescrevê-lo apagaria as palavras da pessoa.
        """
        palavra = chave_do_lexico(palavra.strip())
        if not palavra or self.somente_leitura:
            return False
        try:
            atuais = self._ler_lexico()
        except (OSError, ValueError) as erro:
            logger.warning("«%s» não entrou no léxico do caderno %s: o arquivo não abriu (%s).", palavra, self.pasta, erro)
            return False
        if palavra in atuais:
            return False
        self.pasta.mkdir(parents=True, exist_ok=True)
        _gravar_conferido(self.pasta / "lexico.txt", "".join(f"{p}\n" for p in sorted(atuais | {palavra})))
        return True

    # ---------------------------------------------------------------- a língua do livro (S-723)

    def lingua(self) -> LinguaDoLivro:
        """A língua deste livro: a escolhida à mão, a detectada e a conta. **Num arquivo só dela, e não no índice**:
        o índice é derivado e se refaz das folhas, e uma escolha da pessoa não pode sumir com ele."""
        try:
            return LinguaDoLivro.de_json(json.loads(ler_texto(self.pasta / _LINGUA, do_usuario=False)))
        except FileNotFoundError:
            return LinguaDoLivro()
        except (OSError, ValueError) as erro:
            logger.warning("A língua do caderno %s não abriu (%s): volta à detecção.", self.pasta, erro)
            return LinguaDoLivro()

    def guardar_lingua(self, lingua: LinguaDoLivro) -> bool:
        """Grava a língua do livro. Num caderno só de leitura não grava, e devolve `False`."""
        if self.somente_leitura:
            return False
        self.pasta.mkdir(parents=True, exist_ok=True)
        _gravar_conferido(self.pasta / _LINGUA, json.dumps(lingua.para_json(), ensure_ascii=False, indent=2) + "\n")
        return True

    def caminho(self, pagina: int, *, tipo: str = "") -> Path:
        """`folha-0012.cvtxt`, ou `folha-0012.<tipo>.cvtxt` para `anterior` e `lida`."""
        meio = f".{tipo}" if tipo else ""
        return self.pasta / f"folha-{int(pagina) + 1:04d}{meio}{arquivo.EXTENSAO}"

    @property
    def apelidos(self) -> tuple[str, ...]:
        """Os caminhos de onde este livro foi aberto, do mais antigo ao mais novo."""
        return tuple(self._apelidos)

    # ----------------------------------------------------------------------------- índice

    def _ler_indice(self) -> None:
        caminho = self.pasta / _INDICE
        try:
            dados = json.loads(ler_texto(caminho, do_usuario=False))
            folhas = dados["folhas"]
            self._folhas = {int(k) - 1: EstadoDaFolha.de_json(int(k) - 1, v) for k, v in folhas.items()}
            self._apelidos = [str(a) for a in dados.get("apelidos", [])]
        except FileNotFoundError:
            self._refazer_indice()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as erro:
            # O índice é derivado: os arquivos das folhas são o dado. Refazê-lo perde só o que
            # nenhum arquivo diz -- a marca de conferida e o motor de cada leitura.
            logger.warning("O índice do caderno %s não abriu (%s): refeito a partir das folhas.", self.pasta, erro)
            self._refazer_indice()

    def _refazer_indice(self) -> None:
        self._folhas = {}
        for caminho in sorted(self.pasta.glob(f"folha-[0-9][0-9][0-9][0-9]{arquivo.EXTENSAO}")):
            pagina = int(caminho.stem.split("-", 1)[1]) - 1
            try:
                quando = do_arquivo(caminho.stat().st_mtime).isoformat(timespec="seconds")
            except OSError:  # pragma: no cover - arquivo sumiu entre o glob e o stat
                continue
            self._folhas[pagina] = EstadoDaFolha(pagina=pagina, estado=EDITADA, gravada_em=quando)

    def _gravar_indice(self) -> None:
        atomic_write_json(
            self.pasta / _INDICE,
            {
                "versao": VERSAO_DO_INDICE,
                "identidade": self.identidade,
                "apelidos": self._apelidos,
                "folhas": {str(p + 1): self._folhas[p].para_json() for p in sorted(self._folhas)},
            },
        )

    def anotar_apelido(self, pdf: str | Path) -> None:
        """Guarda de onde o livro foi aberto agora. Sem gravar o índice num caderno só de leitura."""
        texto = str(Path(pdf))
        if texto in self._apelidos:
            return
        self._apelidos.append(texto)
        if not self.somente_leitura:
            try:
                self._gravar_indice()
            except OSError as erro:  # o apelido é conforto; o caderno abre igual
                logger.debug("Apelido de %s não anotado: %s", self.pasta, erro)

    # ------------------------------------------------------------------------- consultas

    def corrigidas(self) -> tuple[EstadoDaFolha, ...]:
        """As folhas em que uma pessoa mexeu: corrigidas ou conferidas. As só lidas são o motor."""
        return tuple(f for f in self.folhas() if f.estado != LIDA)

    def folhas(self) -> tuple[EstadoDaFolha, ...]:
        """As folhas que têm caderno, por ordem. **Do índice**: nenhum `.cvtxt` é aberto."""
        return tuple(self._folhas[p] for p in sorted(self._folhas))

    def estado(self, pagina: int) -> EstadoDaFolha | None:
        return self._folhas.get(int(pagina))

    def conferidas(self) -> int:
        return sum(1 for f in self._folhas.values() if f.estado == CONFERIDA)

    def _carregar(self, caminho: Path) -> DocumentoRico | None:
        """A versão guardada em `caminho`, ou `None`. A que não abre fica copiada ao lado (S-812)."""
        return ler(caminho, _interpretar_folha, _sem_folha).valor

    def folha(self, pagina: int) -> DocumentoRico | None:
        """A folha como ela está no caderno, ou `None` se ela não tem caderno **ou não abre** (`trava`)."""
        pagina = int(pagina)
        leitura = ler(self.caminho(pagina), _interpretar_folha, _sem_folha)
        if not isinstance(leitura, Lida):
            self._travadas[pagina] = leitura
            return None
        self._travadas.pop(pagina, None)
        if leitura.valor is not None:
            self._ultimos[pagina] = leitura.valor
        return leitura.valor

    def trava(self, pagina: int) -> Trava | None:
        """Por que a folha não abre, se o arquivo dela existe e não abre (S-896); `None` se ela grava.

        Relê o arquivo enquanto ele não abriu nesta sessão: consertado ou apagado, a folha destrava.
        """
        pagina = int(pagina)
        if pagina not in self._ultimos:
            self.folha(pagina)
        return self._travadas.get(pagina)

    def anterior(self, pagina: int) -> DocumentoRico | None:
        """Como a folha estava quando a pessoa chegou a ela da última vez (S-611)."""
        return self._carregar(self.caminho(pagina, tipo="anterior"))

    def lida(self, pagina: int) -> DocumentoRico | None:
        """O que o motor leu nesta folha, sem correção nenhuma (S-616)."""
        return self._carregar(self.caminho(pagina, tipo="lida"))

    def difere(self, doc: DocumentoRico) -> bool:
        """`doc` é diferente do que o caderno tem desta folha? É a pergunta "há o que gravar?"."""
        if doc.origem is None:
            return False
        pagina = int(doc.origem.pagina)
        if pagina not in self._ultimos and self.folha(pagina) is None:
            return True
        return self._ultimos[pagina] != doc

    # --------------------------------------------------------------------------- gravação

    def visitar(self, pagina: int) -> None:
        """A pessoa chegou a esta folha: a próxima gravação guarda a de antes como `anterior`."""
        self._por_girar.add(int(pagina))

    def gravar(self, doc: DocumentoRico, *, estado: str | None = None, motor: str = "", correcoes: int = 0) -> str:
        """Grava a folha deste documento e devolve o que fez -- uma das constantes do módulo.

        `estado` `None` é "o que a conta diz": `editada` com correção, senão o que já estava (ou
        `lida`). `motor` vazio mantém o da leitura que está no índice. Levanta
        `OSError` quando o disco recusa, **sem** ter apagado nada.
        """
        if doc.origem is None:
            return SEM_FOLHA
        if self.somente_leitura:
            return SOMENTE_LEITURA
        pagina = int(doc.origem.pagina)
        if self.trava(pagina) is not None:
            return TRAVADA
        destino = self.caminho(pagina)
        if destino.exists() and not self.difere(doc):
            self._por_girar.discard(pagina)
            return IGUAL
        if not _tem_texto(doc):
            atual = self._ultimos.get(pagina) or self._carregar(destino)
            if atual is not None and _tem_texto(atual):
                return RECUSADA_VAZIA
        self.pasta.mkdir(parents=True, exist_ok=True)
        if pagina in self._por_girar and destino.exists():
            _gravar_conferido(self.caminho(pagina, tipo="anterior"), destino.read_text(encoding="utf-8"))
        _gravar_conferido(destino, _texto_de(doc))
        self._por_girar.discard(pagina)
        self._ultimos[pagina] = doc
        antes = self._folhas.get(pagina)
        if estado is None:
            estado = EDITADA if correcoes else (antes.estado if antes is not None and antes.estado != CONFERIDA else LIDA)
        self._folhas[pagina] = EstadoDaFolha(
            pagina=pagina,
            estado=estado,
            motor=motor or (antes.motor if antes is not None else ""),
            gravada_em=agora_iso(),
            correcoes=int(correcoes),
        )
        self._gravar_indice()
        return GRAVADA

    def da_suite(self, pagina: int) -> DocumentoRico | None:
        """A versão que a Revisão de texto da suíte deu a esta folha, quando ela já era corrigida aqui."""
        return self._carregar(self.caminho(pagina, tipo="suite"))

    def guardar_da_suite(self, doc: DocumentoRico) -> str:
        """Grava `doc` como a versão da suíte da folha, sem tocar na folha, na anterior nem no índice.

        É onde a correção que veio da suíte fica quando o caderno já tem a sua (R7 de volta). Ela ia
        para `anterior` e apagava a rede da visita (S-896); no arquivo dela o menu da folha a abre, e
        a folha que a pessoa corrigiu aqui continua sendo a folha.
        """
        if doc.origem is None:
            return SEM_FOLHA
        if self.somente_leitura:
            return SOMENTE_LEITURA
        self.pasta.mkdir(parents=True, exist_ok=True)
        _gravar_conferido(self.caminho(int(doc.origem.pagina), tipo="suite"), _texto_de(doc))
        return GRAVADA

    def guardar_leitura(self, doc: DocumentoRico, *, motor: str) -> str:
        """O motor acabou de ler esta folha: a leitura vira a folha do caderno e a sua `lida`.

        Uma folha que já tinha caderno vai para `anterior` antes -- é o "Ler de novo" (S-612), e a
        pergunta, quando há correção a perder, é de quem chama.
        """
        if doc.origem is None:
            return SEM_FOLHA
        if self.somente_leitura:
            return SOMENTE_LEITURA
        pagina = int(doc.origem.pagina)
        if self.trava(pagina) is not None:
            return TRAVADA
        self.visitar(pagina)
        self._ultimos.pop(pagina, None)
        self.pasta.mkdir(parents=True, exist_ok=True)
        _gravar_conferido(self.caminho(pagina, tipo="lida"), _texto_de(doc))
        feito = self.gravar(doc, estado=LIDA, motor=motor, correcoes=0)
        if feito == IGUAL:  # a mesma leitura de antes: o índice ainda diz o motor desta
            self.marcar(pagina, LIDA, motor=motor)
        return feito

    def marcar(self, pagina: int, estado: str, *, motor: str = "") -> bool:
        """Muda o estado de uma folha no índice, sem tocar no arquivo dela. Devolve se mudou."""
        if estado not in ESTADOS:
            raise ValueError(f"estado de folha desconhecido: {estado!r} (são {', '.join(ESTADOS)})")
        antes = self._folhas.get(int(pagina))
        if antes is None or self.somente_leitura:
            return False
        self._folhas[int(pagina)] = EstadoDaFolha(
            pagina=antes.pagina,
            estado=estado,
            motor=motor or antes.motor,
            gravada_em=antes.gravada_em,
            correcoes=antes.correcoes,
        )
        self._gravar_indice()
        return True

    def trazer_rascunho(self, doc: DocumentoRico, quando: datetime, *, correcoes: int = 0) -> bool:
        """Um rascunho de antes do caderno (S-615): entra se a folha não tem caderno mais novo.

        `False` quer dizer "o caderno tem coisa mais nova, e o rascunho pode sair". Sobre a folha que
        não abre levanta `GravacaoRecusada` (S-896): o rascunho talvez seja a única versão legível, e
        a hora do índice não diz nada sobre o que o arquivo dela tem.
        """
        if doc.origem is None or self.somente_leitura:
            return False
        trava = self.trava(int(doc.origem.pagina))
        if trava is not None:
            raise GravacaoRecusada(trava.mensagem)
        antes = self._folhas.get(int(doc.origem.pagina))
        # Instantes, e não strings: o índice pode ter outro deslocamento, ou nenhum (S-908). Hora
        # ilegível no índice não recusa -- o rascunho é trabalho de alguém, e a folha vai para `anterior`.
        gravada = ler_iso(antes.gravada_em) if antes is not None else None
        if gravada is not None and gravada >= com_fuso(quando).replace(microsecond=0):
            return False
        self.visitar(int(doc.origem.pagina))
        return self.gravar(doc, correcoes=correcoes) in (GRAVADA, IGUAL)

    # ------------------------------------------------------------------------------ trava

    def _travar(self) -> None:
        """Toma a trava do caderno, ou o põe só para leitura dizendo de quem ela é."""
        self.pasta.mkdir(parents=True, exist_ok=True)
        trava = self.pasta / _TRAVA
        for _tentativa in range(2):
            try:
                with open(trava, "x", encoding="utf-8") as fluxo:
                    fluxo.write(_texto_da_trava())
                self._tem_trava = True
                return
            except FileExistsError:
                dono, nascido_ate = _ler_trava(trava)
                if dono == os.getpid():
                    self._tem_trava = True
                    return
                if dono and _dono_vivo(dono, nascido_ate):
                    self.somente_leitura = True
                    self.motivo = (
                        f"Outra janela do programa (processo {dono}) está gravando o caderno deste "
                        "livro: aqui ele abre só para leitura, e o que se corrigir vai para o rascunho."
                    )
                    return
                logger.info("Trava vencida do caderno %s (processo %s): retomada.", self.pasta, dono or "?")
                trava.unlink(missing_ok=True)
        self.somente_leitura = True  # pragma: no cover - outro processo tomou a trava no meio
        self.motivo = "A trava do caderno deste livro está em disputa: ele abre só para leitura."

    def fechar(self) -> None:
        """Solta a trava. Chamado na troca de livro e no fechamento; chamar duas vezes não faz mal."""
        if not self._tem_trava:
            return
        self._tem_trava = False
        try:
            (self.pasta / _TRAVA).unlink(missing_ok=True)
        except OSError as erro:  # pragma: no cover - arquivo preso pelo antivírus
            logger.debug("Trava do caderno %s não saiu: %s", self.pasta, erro)


def _pasta_pelo_apelido(raiz: Path, pdf: Path) -> Path | None:
    """O caderno cujo índice tem `pdf` entre os apelidos; entre dois, o do índice gravado por último."""
    achadas: list[tuple[float, Path]] = []
    for indice in raiz.glob(f"*/{_INDICE}"):
        try:
            apelidos = json.loads(ler_texto(indice, do_usuario=False)).get("apelidos", [])
            if any(mesmo_livro(str(apelido), pdf) for apelido in apelidos):
                achadas.append((indice.stat().st_mtime, indice.parent))
        except (OSError, ValueError, AttributeError, TypeError) as erro:
            logger.debug("O índice %s não disse os apelidos: %s", indice, erro)
    return max(achadas)[1] if achadas else None


def _pasta_do_livro(raiz: Path, pdf: Path, identidade: str) -> Path:
    """A pasta do caderno: a que tem esta identidade, a que tem este caminho por apelido, ou uma
    nova com o nome do livro. O apelido vem depois do conteúdo, e acha o livro que mudou sem sair
    do lugar -- o PDF anotado de menos de 1 MiB (S-897). Ver o cabeçalho."""
    if raiz.exists():
        for achada in sorted(raiz.glob(f"*_{identidade}")):
            if achada.is_dir():
                return achada
        pelo_apelido = _pasta_pelo_apelido(raiz, pdf)
        if pelo_apelido is not None:
            logger.info("O conteúdo de %s mudou: o caderno %s foi achado pelo caminho.", pdf, pelo_apelido.name)
            return pelo_apelido
    nome = _LIMPEZA.sub("_", pdf.stem)[:40] or "livro"
    return raiz / f"{nome}_{identidade}"


def abrir(pdf: str | Path, *, pasta: Path | None = None, travar: bool = True) -> Caderno | None:
    """O caderno do livro `pdf`, com a trava tomada. `None` quando o livro não pode ser lido.

    `travar=False` é de quem só lê -- o `cvoff-texto-pesquisavel` --: o caderno abre só para
    leitura e a janela que estiver corrigindo o livro continua gravando.
    """
    raiz = Path(pasta) if pasta is not None else PASTA_PADRAO
    identidade = identidade_de(pdf)
    if identidade is None:
        return None
    caderno = Caderno(_pasta_do_livro(raiz, Path(pdf), identidade), identidade)
    if not travar:
        caderno.somente_leitura = True
        caderno.motivo = "Aberto só para leitura por quem o pediu."
        return caderno
    try:
        caderno._travar()
    except OSError as erro:
        logger.warning("O caderno de %s não pôde ser criado: %s", pdf, erro)
        return None
    caderno.anotar_apelido(pdf)
    return caderno
