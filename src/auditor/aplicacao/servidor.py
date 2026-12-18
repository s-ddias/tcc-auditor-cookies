"""Servidor local da aplicação.

Só atende este computador e não guarda nada em disco: o trabalho vai e volta do
navegador a cada pedido. As exceções ficam na memória: as últimas demonstrações, a
visita em andamento e as fotos das duas últimas visitas.
"""

import errno
import json
import secrets
import sys
import webbrowser
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

from ..bloqueio import DADOS
from . import demonstracao, pacote
from .trabalho import EXEMPLO, ArquivoNaoReconhecido, Trabalho, abrir, visao
from .visita import Visita, VisitaRecusada

PORTA = 8765
TENTATIVAS = 20
TAMANHO_MAXIMO = 30_000_000  # um resultado de auditoria tem cerca de 100 KB
PASTA = DADOS / "aplicacao"
TIPOS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
# Nada de fora carrega, nem por engano: a demonstração também passa por esta regra.
SEGURANCA = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; frame-ancestors 'self'; form-action 'none'; base-uri 'none'"
)


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # no Windows, reutilizar deixaria dois programas na mesma porta

    def __init__(self, porta: int):
        super().__init__(("127.0.0.1", porta), Pedido)
        self.demonstracoes: dict[str, demonstracao.Demonstracao] = {}
        self.visita: Visita | None = None  # uma por vez
        self.fotos: dict[str, dict[str, bytes]] = {}  # visita: nome da foto: imagem

    def guardar_fotos(self, visita: Visita) -> None:
        """Só as das duas últimas visitas, para não encher a memória."""
        self.fotos[visita.codigo] = visita.fotos
        while len(self.fotos) > 2:
            del self.fotos[next(iter(self.fotos))]

    def server_close(self) -> None:
        """Encerra também o navegador que a visita abriu."""
        super().server_close()
        if self.visita:
            self.visita.cancelar()
            self.visita.esperar(10)

    @property
    def endereco(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/"


class Pedido(BaseHTTPRequestHandler):
    server: Servidor
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        if not self._deste_computador():
            return
        caminho = urlsplit(self.path).path
        if caminho.startswith("/demonstracao/"):
            self._demonstracao(caminho.removeprefix("/demonstracao/").split("/"))
            return
        if caminho.startswith("/fotos/"):
            visita, _, nome = caminho.removeprefix("/fotos/").partition("/")
            foto = self.server.fotos.get(visita, {}).get(nome)
            self._responder(200 if foto else 404, "image/png", foto or b"")
            return
        arquivo = PASTA / ("index.html" if caminho == "/" else caminho.removeprefix("/"))
        # Só arquivos da pasta da aplicação, sem subir de pasta.
        if arquivo.suffix in TIPOS and arquivo.resolve().is_relative_to(PASTA.resolve()) and arquivo.is_file():
            self._responder(200, TIPOS[arquivo.suffix], arquivo.read_bytes())
        else:
            self._responder(404, "text/plain", b"")

    def do_POST(self) -> None:
        if not self._deste_computador():
            return
        acao = ACOES.get(self.path)
        tamanho = int(self.headers.get("Content-Length") or 0)
        if not acao or tamanho > TAMANHO_MAXIMO or not (
            self.headers.get("Content-Type") or "").startswith("application/json"
        ):
            self._recusar(413 if tamanho > TAMANHO_MAXIMO else 400)
            return
        try:
            acao(self, json.loads(self.rfile.read(tamanho) or b"null"))
        except (ArquivoNaoReconhecido, VisitaRecusada) as erro:
            self._json({"erro": str(erro)}, 422)
        except (ValueError, KeyError, TypeError, AttributeError) as erro:
            # Um arquivo com o formato quase certo falha no meio do caminho.
            print(f"Arquivo com formato inesperado: {erro!r}", file=sys.stderr)
            self._json({"erro": "Não consegui ler este arquivo. Ele pode estar cortado ou ter sido alterado."}, 422)

    def _deste_computador(self) -> bool:
        """Recusa pedidos que outro site faria pelo navegador da pessoa."""
        porta = self.server.server_port
        daqui = {f"127.0.0.1:{porta}", f"localhost:{porta}"}
        origem = self.headers.get("Origin")
        if self.headers.get("Host") in daqui and (origem is None or urlsplit(origem).netloc in daqui):
            return True
        self._recusar(403)
        return False

    def _recusar(self, status: int) -> None:
        # No Windows, fechar com dados por ler derruba a conexão antes de a resposta chegar.
        self.rfile.read(min(int(self.headers.get("Content-Length") or 0), TAMANHO_MAXIMO))
        self.close_connection = True
        self._responder(status, "text/plain", b"")

    def _demonstracao(self, partes: list[str]) -> None:
        demo = self.server.demonstracoes.get(partes[0])
        if demo and partes[1:] == [""]:
            self._responder(200, "text/html", demo.pagina.encode())
        elif demo and len(partes) == 3 and partes[1] == "simulado" and partes[2].isdecimal() and int(
            partes[2]) < len(demo.pecas):
            tipo, corpo = demonstracao.resposta_simulada(demo.pecas[int(partes[2])])
            self._responder(200, tipo, corpo.encode())
        else:
            self._responder(404, "text/plain", b"")

    # Ações

    def _exemplo(self, _: object) -> None:
        self._abrir(json.loads(EXEMPLO.read_text(encoding="utf-8")))

    def _abrir(self, conteudo: object) -> None:
        trabalho = abrir(conteudo)
        self._json({"trabalho": trabalho, "visao": visao(Trabalho.de(trabalho))})

    def _auditar(self, conteudo: object) -> None:
        visita = Visita(str(conteudo["endereco"]))
        if self.server.visita:
            self.server.visita.cancelar()
        self.server.visita = visita
        self._json({"codigo": visita.codigo, "endereco": visita.endereco})

    def _andamento(self, conteudo: object) -> None:
        visita = self.server.visita
        if not visita or visita.codigo != conteudo["codigo"]:
            raise VisitaRecusada("Esta visita foi trocada por outra. Analise o site de novo.")
        if visita.erro:
            self._json({"erro_da_visita": visita.erro, "detalhe": visita.detalhe})
        elif visita.trabalho:
            self.server.guardar_fotos(visita)
            self._json({"trabalho": visita.trabalho, "visao": visao(Trabalho.de(visita.trabalho))})
        else:
            self._json({"etapa": visita.etapa, "segundos": visita.segundos})

    def _cancelar(self, conteudo: object) -> None:
        visita = self.server.visita
        if visita and visita.codigo == conteudo["codigo"]:
            visita.cancelar()
        self._json({})

    def _visao(self, conteudo: object) -> None:
        self._json(visao(Trabalho.de(conteudo)))

    def _montar_demonstracao(self, conteudo: object) -> None:
        demo = demonstracao.montar(Trabalho.de(conteudo))
        codigo = secrets.token_urlsafe(8)
        # Guarda as últimas: duas abas abertas não se atrapalham.
        guardadas = list(self.server.demonstracoes.items())[-3:]
        self.server.demonstracoes = dict(guardadas) | {codigo: demo}
        self._json({
            "endereco": f"/demonstracao/{codigo}/",
            "pecas": [
                {"nome": p.nome, "categoria": p.categoria, "cookies": p.cookies, "segurado": p.segurado,
                 "carregado": p.carregado} for p in demo.pecas
            ],
        })

    def _pacote(self, conteudo: object) -> None:
        trabalho = Trabalho.de(conteudo)
        self._responder(200, "application/zip", pacote.compactar(trabalho), {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(pacote.nome_do_pacote(trabalho))}",
        })

    def _arquivos(self, conteudo: object) -> None:
        trabalho = Trabalho.de(conteudo)
        self._json({"nome": pacote.nome_do_pacote(trabalho), "arquivos": pacote.arquivos(trabalho)})

    # Respostas

    def _json(self, valor: object, status: int = 200) -> None:
        self._responder(status, "application/json", json.dumps(valor, ensure_ascii=False).encode())

    def _responder(self, status: int, tipo: str, corpo: bytes, extras: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", tipo if tipo in ("application/zip", "image/png") else f"{tipo}; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Content-Security-Policy", SEGURANCA)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for nome, valor in (extras or {}).items():
            self.send_header(nome, valor)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def log_message(self, *_: object) -> None:
        pass  # a janela fica limpa: só o endereço e como encerrar


ACOES = {
    "/api/exemplo": Pedido._exemplo,
    "/api/abrir": Pedido._abrir,
    "/api/auditar": Pedido._auditar,
    "/api/andamento": Pedido._andamento,
    "/api/cancelar": Pedido._cancelar,
    "/api/visao": Pedido._visao,
    "/api/demonstracao": Pedido._montar_demonstracao,
    "/api/arquivos": Pedido._arquivos,
    "/api/pacote": Pedido._pacote,
}


def criar_servidor(porta: int = PORTA) -> Servidor:
    """Se a porta estiver ocupada, tenta as seguintes."""
    for tentativa in range(porta, porta + TENTATIVAS):
        try:
            return Servidor(tentativa)
        except OSError as erro:
            if erro.errno not in (errno.EADDRINUSE, errno.EACCES):
                raise
    raise OSError(f"Nenhuma porta livre entre {porta} e {porta + TENTATIVAS - 1}. Feche outros programas e tente de novo.")


def ja_aberta(porta: int) -> str | None:
    """Endereço da aplicação, se ela já estiver aberta em outra janela. O trabalho guardado no navegador é por porta."""
    endereco = f"http://127.0.0.1:{porta}/"
    try:
        with urlopen(endereco, timeout=2) as resposta:
            return endereco if resposta.read(TAMANHO_MAXIMO) == (PASTA / "index.html").read_bytes() else None
    except (OSError, HTTPException):
        return None


def executar(porta: int = PORTA, abrir_navegador: bool = True) -> None:
    if endereco := ja_aberta(porta):
        print(f"O Auditor de cookies já está aberto neste endereço: {endereco}")
        if abrir_navegador:
            webbrowser.open(endereco)
        return
    servidor = criar_servidor(porta)
    print("Auditor de cookies aberto no navegador.")
    print(f"Se a página não abrir sozinha, copie este endereço: {servidor.endereco}")
    print("Para encerrar, feche esta janela ou aperte Ctrl+C.", flush=True)
    if abrir_navegador:
        webbrowser.open(servidor.endereco)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
