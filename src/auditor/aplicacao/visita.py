"""Audita um site a partir do endereço que a pessoa digitou.

Usa o mesmo coletor, as mesmas regras e o mesmo robô da pesquisa. A visita roda em
segundo plano, para a tela mostrar o andamento. Os arquivos da coleta ficam em uma
pasta temporária e são apagados no fim. Só as fotos do aviso ficam, na memória.
"""

import re
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from ..avaliacao import avaliar_inspecao
from ..bloqueio import DADOS
from ..coletor import ColetaCancelada, ErroDeColeta, Registro, Site, Status, coletar_site, localizar_wec
from .cliques import testar_aviso
from .detalhes import detalhar
from .trabalho import ArquivoNaoReconhecido, abrir

BASE = DADOS / "cookie-db-pt.json"
CONFERINDO, VISITANDO, CLICANDO, COMPARANDO, PROCURANDO = "conferindo", "visitando", "clicando", "comparando", "procurando"

# O que a pessoa lê quando a visita não dá certo. O detalhe técnico vai à parte.
MOTIVOS = {
    Status.BLOQUEADO_ROBOTS:
        "Este site pede que programas automáticos não o visitem. A ferramenta respeita o pedido e não analisou nada. "
        "A TI do site pode liberar a visita no arquivo robots.txt.",
    Status.ROBOTS_NAO_CONFERIDO:
        "O site não respondeu. Confira o endereço e a sua internet, e tente de novo daqui a pouco.",
    Status.PAGINA_COM_ERRO:
        "O site mostrou uma página de erro ou recusou a visita. Veja se ele abre no seu navegador e tente de novo mais tarde.",
    Status.PAGINA_INCOMPLETA:
        "O site carregou só em parte, e o resultado sairia errado. Tente de novo mais tarde.",
    Status.FALHA: "A visita não terminou. Tente de novo. Se repetir, o site pode estar lento ou fora do ar.",
}


class VisitaRecusada(ValueError):
    """A mensagem aparece na tela: precisa dizer o que fazer."""

    def __init__(self, mensagem: str, detalhe: str = ""):
        super().__init__(mensagem)
        self.detalhe = detalhe


def enderecos_possiveis(digitado: str) -> list[str]:
    """Aceita o endereço como a pessoa escreve. Sem http ou https, tenta os dois, começando pelo seguro."""
    texto = digitado.strip()
    if not texto:
        raise VisitaRecusada("Escreva o endereço do site.")
    sem_esquema = not re.match(r"[a-z][a-z0-9+.-]*://", texto, re.I)
    try:
        partes = urlsplit(f"https://{texto}" if sem_esquema else texto)
        host, porta = (partes.hostname or "").encode("idna").decode(), partes.port
    except ValueError:  # inclui nome que não vira endereço
        host = ""
        partes, porta = urlsplit(""), None
    if partes.scheme not in ("http", "https") or "@" in partes.netloc or not re.fullmatch(
        r"localhost|[a-z0-9-]+(\.[a-z0-9-]+)+", host
    ):
        raise VisitaRecusada("Isto não parece o endereço de um site. Escreva como no exemplo: www.suacidade.sp.gov.br.")
    esquemas = ("https", "http") if sem_esquema else (partes.scheme,)
    local = f"{host}:{porta}" if porta else host
    return [urlunsplit((e, local, partes.path or "/", partes.query, "")) for e in esquemas]


def _com_nome_que_existe(enderecos: list[str]) -> list[str]:
    """Há site que só responde com "www.": se o nome digitado não existe, tenta com ele."""
    host = urlsplit(enderecos[0]).hostname
    for nome in (host,) if host.startswith("www.") else (host, f"www.{host}"):
        try:
            socket.getaddrinfo(nome, None)
        except OSError:
            continue
        return [e.replace(f"://{host}", f"://{nome}", 1) for e in enderecos]
    raise VisitaRecusada(f"Não achei o endereço “{host}”. Confira se está escrito certo e se a internet está funcionando.")


def auditar(digitado: str, cancelar: threading.Event, avisar=lambda etapa: None) -> dict:
    """Visita o site e devolve o resultado da auditoria. "fotos" traz as telas que o robô viu."""
    avisar(CONFERINDO)
    enderecos = _com_nome_que_existe(enderecos_possiveis(digitado))
    try:
        wec = localizar_wec()
    except ErroDeColeta as erro:
        raise VisitaRecusada(
            "Falta instalar neste computador o programa que visita os sites (Website Evidence Collector). "
            "As instruções estão no README do projeto.", str(erro)) from erro
    with _pasta_temporaria() as saida:
        for endereco in enderecos:
            registro = _visitar(endereco, saida, wec, cancelar, avisar)
            if registro.status != Status.ROBOTS_NAO_CONFERIDO or registro.url_final:
                break
        if registro.status != Status.COLETADO:
            raise VisitaRecusada(MOTIVOS[registro.status], " ".join(filter(None, (registro.detalhe, registro.robots))))
        avisar(CLICANDO)
        robo, fotos = testar_aviso(registro.url_final or endereco, saida / "robo", cancelar)
        avisar(COMPARANDO)
        coleta = saida / "site" / "output"
        dados = avaliar_inspecao(coleta / "inspection.json")[-1]
        avisar(PROCURANDO)
        return detalhar(dados, coleta, cancelar) | {"robo": robo, "fotos": fotos}


@contextmanager
def _pasta_temporaria() -> Iterator[Path]:
    """Some no fim, mesmo se a visita for cancelada: a coleta inclui fotos da página."""
    pasta = Path(tempfile.mkdtemp(prefix="auditor-"))
    try:
        yield pasta
    finally:
        # O Windows segura os arquivos por um instante depois que o navegador fecha.
        for _ in range(40):
            shutil.rmtree(pasta, ignore_errors=True)
            if not pasta.exists():
                break
            time.sleep(0.25)


def _visitar(endereco: str, saida: Path, wec: Path, cancelar: threading.Event, avisar) -> Registro:
    """O coletor só cria a pasta do site quando começa a visita: é assim que se sabe em que ponto está."""
    terminou = threading.Event()

    def acompanhar() -> None:
        while not terminou.wait(0.2):
            if (saida / "site").exists():
                avisar(VISITANDO)
                return

    threading.Thread(target=acompanhar, daemon=True).start()
    try:
        return coletar_site(Site("", "site", endereco, False), saida, wec, BASE, "aplicação", cancelar=cancelar)
    except ErroDeColeta as erro:
        raise VisitaRecusada(MOTIVOS[Status.FALHA], str(erro)) from erro
    finally:
        terminou.set()


class Visita:
    """Uma auditoria em andamento."""

    def __init__(self, digitado: str):
        self.endereco = enderecos_possiveis(digitado)[0]  # recusa já o que não é endereço
        self.codigo = secrets.token_urlsafe(8)
        self.etapa = CONFERINDO
        self.trabalho: dict | None = None
        self.fotos: dict[str, bytes] = {}  # não vão para o trabalho salvo: pesam e mostram o site inteiro
        self.erro: str | None = None
        self.detalhe = ""
        self._digitado = digitado
        self._inicio = time.monotonic()
        self._cancelar = threading.Event()
        self._tarefa = threading.Thread(target=self._executar, daemon=True)
        self._tarefa.start()

    @property
    def segundos(self) -> int:
        return int(time.monotonic() - self._inicio)

    def cancelar(self) -> None:
        self._cancelar.set()

    def esperar(self, limite: float) -> None:
        self._tarefa.join(limite)

    def _avisar(self, etapa: str) -> None:
        self.etapa = etapa

    def _executar(self) -> None:
        try:
            dados = auditar(self._digitado, self._cancelar, self._avisar)
            self.fotos = dados.pop("fotos", {})
            if self.fotos:
                dados["robo"]["fotos"] = {"codigo": self.codigo, "nomes": sorted(self.fotos)}
            self.trabalho = abrir(dados)
        except ColetaCancelada:
            self.erro = "Visita cancelada."
        except VisitaRecusada as erro:
            self.erro, self.detalhe = str(erro), erro.detalhe
        except ArquivoNaoReconhecido as erro:  # a coleta terminou, mas não serve para a política
            self.erro, self.detalhe = MOTIVOS[Status.PAGINA_INCOMPLETA], str(erro)
        except Exception as erro:  # sem isto, a tela esperaria para sempre
            print(f"Falha ao analisar o site: {erro!r}", file=sys.stderr)
            self.erro, self.detalhe = MOTIVOS[Status.FALHA], repr(erro)
